"""Go wait advisories require a typed, outstanding acquisition at the call."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from test_go_database import IMPORTS, inspect_snapshot, q

HEADER = IMPORTS + 'import ("net/http"; "sync"; "time")\n'
BEGIN = '''tx, err := db.BeginTx(ctx, nil)
if err != nil { return err }
defer tx.Rollback()'''
LOCK = 'mu.Lock()\ndefer mu.Unlock()'
HTTP = 'resp, err := http.Get(url)'
CLIENT = 'resp, err := client.Do(req)'
SLEEP = 'time.Sleep(2 * time.Second)'


def function(body, name="work"):
    return f'''func {name}(db *s.DB, pool *p.Pool, conn *x.Conn, mu *sync.Mutex, client *http.Client) error {{
{body}
return nil
}}
'''


def holds(source):
    result = inspect_snapshot(source)
    if result.issues:
        raise AssertionError(result.issues)
    return [row for row in result.rows if row.label.startswith(("Go open transaction:", "Go held lock:"))]


class GoHoldTests(unittest.TestCase):
    def test_typed_waits_use_one_pass_with_reads_and_discards(self):
        source = HEADER + function(f'''{BEGIN}
if _, err := tx.ExecContext(ctx, query); err != nil {{ return err }}
{HTTP}
{SLEEP}
if err := tx.Commit(); err != nil {{ return err }}
{LOCK}
{CLIENT}
for _, id := range ids {{ db.QueryRow("SELECT v FROM t WHERE k=?", id).Scan(&v) }}
_, _ = db.Begin()''')
        with patch.object(q, "_run_scanner", wraps=q._run_scanner) as run:
            result = inspect_snapshot(source)
        self.assertEqual(run.call_count, 1)
        self.assertFalse(result.issues)
        self.assertEqual([r.line for r in result.rows if "open transaction" in r.label], [13, 14])
        self.assertEqual([r.line for r in result.rows if "held lock" in r.label], [18])
        self.assertTrue(any("per-item" in r.label for r in result.rows))
        self.assertTrue(any("sql.Begin:" in r.label for r in result.rows))
        self.assertFalse(any(r.blocking for r in result.rows))

    def test_pgx_aliases_checked_begin_and_struct_rwmutex(self):
        source = HEADER.replace('"net/http"', 'h "net/http"').replace('"time"', 't "time"')
        source += '''type Worker struct { mu sync.RWMutex; api *h.Client }
func (w *Worker) work(pool *p.Pool, conn *x.Conn) error {
tx, err := pool.Begin(ctx)
if err != nil { return fail(err) }
defer tx.Rollback(ctx)
if resp, err := w.api.Do(req); err != nil { return err }
if err := tx.Commit(ctx); err != nil { return err }
next, err := conn.BeginTx(ctx, opts)
if err != nil { return err }
t.Sleep(t.Second)
next.Rollback(ctx)
w.mu.RLock()
defer w.mu.RUnlock()
resp, err := h.Post(url, mime, body)
return err
}
'''
        self.assertEqual([r.line for r in holds(source)], [13, 17, 21])

    def test_direct_timer_wait_but_not_scheduling_or_select_timeout(self):
        source = """package work
import ("sync"; t "time")
func job(mu *sync.Mutex, ctx context.Context) {
mu.Lock()
defer mu.Unlock()
timer := t.After(t.Minute)
select {
case <-t.After(5 * t.Second):
case <-ctx.Done():
}
<-t.After(t.Second)
}
"""
        self.assertEqual([r.line for r in holds(source)], [11])

    def test_default_client_and_reacquisition(self):
        source = HEADER + function('mu.Lock()\nmu.Unlock()\nmu.Lock()\nreturn http.DefaultClient.Do(req)')
        self.assertEqual([r.line for r in holds(source)], [12])

    def test_sync_without_database_and_explicit_release(self):
        source = '''package p
import ("sync"; "net/http"; "time")
func job(mu *sync.RWMutex) {
mu.Lock()
time.Sleep(time.Minute)
mu.Unlock()
http.Get(url)
}
'''
        self.assertEqual([r.line for r in holds(source)], [5])

    def test_release_paths_deferred_calls_and_wrong_types_are_silent(self):
        cases = [
            BEGIN + '\n' + end + '\n' + HTTP for end in (
                'tx.Commit()', '_ = tx.Rollback()', 'if err := tx.Commit(); err != nil {return err}',
                'if done { tx.Rollback() }', 'finish := tx.Commit; finish()', 'other := tx; other.Commit()',
            )
        ] + [
            BEGIN + '\nreturn nil\n' + HTTP,
            LOCK + '\nreturn nil\n' + CLIENT,
            BEGIN + '\nfinish(tx)\n' + HTTP,
            BEGIN + '\nerr = finish(tx)\n' + CLIENT,
            BEGIN + '\nif err := finish(tx); err != nil {return err}\n' + HTTP,
            'mu.Lock()\nrelease(mu)\n' + CLIENT,
            LOCK + '\nclient.Do(func() *http.Request { mu.Unlock(); return req }())',
            'mu.Lock()\nmu.Unlock()\n' + CLIENT,
            'mu.Lock()\nif done { mu.Unlock() }\n' + SLEEP,
            'mu.Lock()\nrelease := mu.Unlock; release()\n' + HTTP,
            'mu.Lock()\ngo http.Get(url)\ndefer http.Get(url)',
            BEGIN + '\nqueue(func(){ http.Get(url) })',
            BEGIN + '\nif ready { tx.Commit(); http.Get(url) }',
            BEGIN + '\nif err := tx.Commit(); err != nil { return err }\n' + SLEEP,
            BEGIN + '\nif ok { go client.Do(req) }',
            BEGIN + '\n' + CLIENT.replace('client.', 'mock.'),
            BEGIN.replace('db.', 'other.') + '\n' + HTTP,
            LOCK.replace('mu.', 'other.') + '\n' + CLIENT,
            'tx, err := db.Begin()\nif err != nil { http.Get(url); return err }',
            LOCK + '\ntime.Sleep(0)\ntime.Sleep(5 * time.Millisecond)\ntime.Sleep(-time.Second)',
            LOCK + '\n// http.Get(url)\nlog("time.Sleep(time.Second)")',
        ]
        controls = function(BEGIN + '\n' + HTTP + '\ntx.Commit()\n' + LOCK + '\n' + CLIENT + '\n' + SLEEP)
        source = HEADER + controls + ''.join(function(b, f'f{i}') for i, b in enumerate(cases))
        self.assertEqual([r.line for r in holds(source)], [12, 16, 17])

    def test_foreign_packages_and_shadowed_names(self):
        for before, body in [('http := fake{}', HTTP), ('var time clock', SLEEP),
                             ('var http = fake{}', HTTP), ('time, x, y := makeFake()', SLEEP),
                             ('http /* stub */ := fake{}', HTTP)]:
            self.assertFalse(holds(HEADER + function(f'{LOCK}\n{before}\n{body}')))
        for path in ('sync', 'net/http'):
            self.assertFalse(holds(HEADER.replace(f'"{path}"', f'"other/{path}"') + function(f'{LOCK}\n{HTTP}')))

    def test_unrelated_code_does_not_start_semgrep(self):
        with patch.object(q, '_run_scanner', side_effect=AssertionError('unexpected scan')):
            for body in (LOCK, HTTP, BEGIN, HTTP + '\n' + LOCK, 'mu.Lock(); time.Sleep(0)'):
                self.assertFalse(holds(HEADER + function(body)))
            cache = function(LOCK + '\ncache.Get(key)').replace('client *http.Client', 'cache Cache')
            self.assertFalse(holds(HEADER + cache))

    def test_existing_wait_edited_into_a_critical_section_is_attributed_once(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            work = root / 'repo'
            work.mkdir()
            path = work / 'job.go'
            state = dict(state_root=root / 'state')
            calls = HTTP + '\n' + HTTP.replace('resp, err :=', 'other, err :=')
            path.write_text(HEADER + function(calls))
            for i, body in enumerate((LOCK + '\n' + calls, LOCK + '\nlog()\n' + calls, calls)):
                args = ('scope', work, str(i))
                q.capture_before(*args, [path], **state)
                path.write_text(HEADER + function(body))
                advice = q.record_after(*args, **state).advisory or ''
                self.assertEqual(advice.count('held lock'), int(i == 0))
                if i == 0:
                    self.assertIn("job.go:11,12", advice)
                self.assertEqual(q.record_after(*args, **state), q.QualityResult())
                self.assertEqual(q.check_completion('scope', work, **state), q.QualityResult())

    def test_edit_across_rule_upgrade_cannot_claim_old_findings(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            work = root / 'repo'
            work.mkdir()
            path = work / 'job.go'
            state = dict(state_root=root / 'state')
            args = ('scope', work, 'upgrade')
            source = HEADER + function(LOCK + '\n' + HTTP + '\n_, _ = db.Begin()')
            path.write_text(source)
            old = frozenset(('semgrep-go-advice', 'go-read-advice'))
            with patch.object(q, '_GO_CHANNELS', old), patch.object(q, '_database_findings', return_value=[]):
                q.capture_before(*args, [path], **state)
            path.write_text(source + '\n')
            advice = q.record_after(*args, **state).advisory or ''
            self.assertNotIn('Go held lock:', advice)
            self.assertNotIn('Go sql.Begin:', advice)
