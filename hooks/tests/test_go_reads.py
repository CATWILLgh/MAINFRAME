"""Static Go read pressure must be actionable, attributable and cheap to skip."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event, Lock
import tempfile
import time
import unittest
from unittest.mock import patch

from test_go_database import IMPORTS, q, scan

SQL = '"SELECT name FROM customers WHERE id = $1"'
CALL = f'db.QueryRowContext(ctx, {SQL}, id).Scan(&name)'
LOOP = f'for _, id := range ids {{ if err := {CALL}; err != nil {{ return err }} }}'


def function(body):
    return IMPORTS + '''func work(db *s.DB, pool *p.Pool, conn *x.Conn, rows *s.Rows) error {
''' + body + '\nreturn nil\n}\n'


class GoReadTests(unittest.TestCase):
    def test_range_index_and_cursor_share_one_pass_with_resource_check(self):
        body = f'''for _, id := range ids {{
    if err := {CALL}; err != nil {{ return err }}
}}
for _, order := range orders {{
    list, err := pool.Query(ctx, `select * from lines where order_id = $1`, order.ID)
}}
for i := range ids {{
    err := db.QueryRow({SQL}, ids[i]).Scan(&name)
}}
for rows.Next() {{
    var id int
    if err := rows.Scan(&id); err != nil {{ return err }}
    conn.QueryRow(ctx, {SQL}, id).Scan(&name)
}}
_, err := pool.Acquire(ctx)'''
        with patch.object(q, "_run_scanner", wraps=q._run_scanner) as run:
            results = scan(function(body))
        self.assertEqual(run.call_count, 1)
        self.assertEqual([r.line for r in results if "per-item" in r.label], [9, 12, 15, 20])
        self.assertEqual(sum("Acquire:" in r.label for r in results), 1)
        self.assertFalse(any(r.blocking for r in results))

    def test_struct_field_and_tenant_key_in_multiline_read(self):
        text = IMPORTS + '''type Repo struct { store *s.DB }
func (r Repo) load(ids []int) {
    for _, id := range ids {
        row := r.store.QueryRowContext(ctx,
            `SELECT name
              FROM customers WHERE tenant = $1 AND id = $2`, tenant, id)
        row.Scan(&name)
    }
}
'''
        self.assertEqual([r.line for r in scan(text) if "per-item" in r.label], [10])

    def test_adjacent_identical_reads_use_the_same_bound_value(self):
        body = f'''{CALL}
{CALL.replace("&name", "&other")}
trace()
if err := {CALL}; err != nil {{ return err }}
if err := {CALL.replace("&name", "&second")}; err != nil {{ return err }}
'''
        self.assertEqual(sum("repeated read" in r.label for r in scan(function(body))), 2)

    def test_similar_reads_with_new_inputs_or_intervening_work_stay_silent(self):
        cases = [
            CALL + '\n' + CALL.replace(', id)', ', otherID)'),
            CALL + '\ndb.Exec("UPDATE customers SET name = ?", name)\n' + CALL,
            CALL + '\n' + CALL.replace('customers', 'other'),
            CALL + '\n' + CALL.replace('db.', 'other.'),
            (CALL + '\n' + CALL).replace(', id)', ', nextID())'),
            CALL.replace('&name', '&id') + '\n' + CALL,
            f'if ok {{ {CALL} }} else {{ {CALL} }}',
        ]
        self.assertEqual(scan(function('\ntrace()\n'.join(cases))), [])

    def test_terminal_lookup_and_mutable_inputs_are_not_repeated_work(self):
        cases = [
            'for _, id := range ids { return db.QueryContext(ctx, '+SQL+', id) }',
            f'for _, id := range ids {{ if id < 1 {{ continue }}; err := {CALL}; return err }}',
            f'for _, id := range ids {{ {CALL}; break }}',
            f'Search: for _, id := range ids {{ {CALL}; break Search }}',
            f'for _, id := range ids {{ if valid(id) {{ {CALL}; return nil }} }}',
            (CALL + '\n' + CALL).replace('ctx,', 'nextContext(),'),
            'id := &name\n' + CALL + '\n' + CALL.replace('&name', '&other'),
        ]
        for body in cases:
            with self.subTest(body=body):
                self.assertEqual(scan(function(body)), [])

    def test_conditional_exit_can_still_read_every_item(self):
        body = f'for _, id := range ids {{ {CALL}; if found {{ break }} }}'
        self.assertEqual(len(scan(function(body))), 1)

    def test_loop_takes_precedence_over_same_adjacent_calls(self):
        body = f'for _, id := range ids {{\n{CALL}\n{CALL}\n}}\n_, _ = db.Begin()'
        results = scan(function(body))
        self.assertEqual(len(results), 3)
        message = q._review_advisory([(Path("store.go"), r) for r in results], Path("."))
        self.assertEqual(message.count("per-item"), 1)
        self.assertIn("store.go:9,10", message)
        self.assertIn("sql.Begin:", message)

    def test_loops_are_not_proof_of_per_item_reads(self):
        cases = [
            LOOP.replace('range ids', 'range []int{1}'),
            LOOP.replace('range ids', 'range batches').replace(', id)', ', id...)'),
            LOOP.replace(', id)', ', tenant)'),
            LOOP.replace('if err', 'id := fixed; if err'),
            LOOP.replace('db.', 'unknown.'),
            LOOP.replace(SQL, 'query'),
            LOOP.replace(SQL, '"DELETE FROM items WHERE id = $1 RETURNING name"'),
            LOOP.replace('$1"', '$1 FOR UPDATE"'),
            LOOP.replace('$1"', '$1 LIMIT 10 OFFSET $2"'),
            LOOP.replace('id = $1', 'id = ANY($1)'),
            LOOP.replace('id = $1', 'id > $1'),
            f'for retries > 0 {{ {CALL} }}',
            f'for rows.Next() {{ rows.Scan(&other); {CALL} }}',
            f'for _, id := range ids {{ callbacks = append(callbacks, func() {{ {CALL} }}) }}',
            f'for _, id := range ids {{ return {CALL} }}',
            'for _, id := range ids { pool.Exec(ctx, "UPDATE t SET value = 0 WHERE id=$1", id) }',
        ]
        self.assertEqual(scan(function('\n'.join(cases))), [])

    def test_skip_non_candidates_before_starting_a_scanner(self):
        with patch.object(q, "_semgrep_findings", return_value=[]) as run:
            scan(function(CALL))
            scan(function(CALL + '\nfor _, key := range keys { use(key) }'))
            scan(function('for _, id := range ids { db.QueryRow("SELECT 1", id).Scan(&n) }'))
            scan(function('for _, cursor := range cursors { db.QueryRow("SELECT v FROM t WHERE k > ?", cursor).Scan(&n) }'))
            scan(function(CALL + '\ndb.QueryRowContext(ctx, query, id).Scan(&out)'))
            scan(function('for _, id := range ids { batch.Queue("SELECT 1", id) }'))
            scan(function('for _, id := range ids { use(id) }'))
            scan(function('for _, id := range ids { db.QueryRowContext(ctx, query, id).Scan(&v) }'))
            scan(function('for _, id := range ids { db.Exec("DELETE FROM t WHERE id=?", id) }'))
            run.assert_not_called()

    def test_orphaned_slots_are_reusable_before_the_state_lease_expires(self):
        with tempfile.TemporaryDirectory() as temp:
            state = Path(temp)
            for i in range(8):
                name = q.hashlib.sha256(f"go-db-slot:{i}".encode()).hexdigest()[:32]
                (state / f"{name}.json.lock").mkdir(mode=0o700)
            deadline = q._SCAN_DEADLINE.set(time.monotonic() + 0.3)
            try:
                with q._database_scan_slot(state):
                    pass
            finally:
                q._SCAN_DEADLINE.reset(deadline)

    def test_changed_snapshot_does_not_receive_a_later_editors_advice(self):
        with patch.object(q, "_read_source", side_effect=[
                q.SourceSnapshot(function(CALL), True), q.SourceSnapshot(function(LOOP), True)]), \
             patch.object(q, "_scan_syntax_advice", return_value=([], set(), None)), \
             patch.object(q, "_semgrep_findings") as run:
            path = Path("worker.go")
            scan_result = q._read_edit_scans([path], Path("."), time.monotonic() + 5)[path]
            self.assertNotIn(q._GO_READ_CHANNEL, scan_result.channels)
            self.assertIn("scanner:semgrep-go", [issue.key for issue in scan_result.issues])
            run.assert_not_called()

    def test_scopes_share_bounded_scanner_capacity_and_release_it(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            work = root / "repo"
            work.mkdir()
            state = root / 'state'
            path = work / "store.go"
            path.write_text(function(LOOP))
            gate, ready = Event(), Event()
            counts = Counter()
            lock = Lock()

            def scanner(*args, **kwargs):
                with lock:
                    counts["active"] += 1
                    counts["started"] += 1
                    counts["peak"] = max(counts["active"], counts["peak"])
                    if counts["active"] == 8:
                        ready.set()
                gate.wait(3)
                with lock:
                    counts["active"] -= 1
                return []

            def capture(i):
                return q.capture_before(str(i), work, 'op', [path], state_root=state)

            # Saturate the independent path even when every input is compatible.
            with patch.object(q, "_peer_semgrep", return_value=None), \
                 patch.object(q, "_semgrep_findings", side_effect=scanner), \
                 patch.object(q, "_scan_syntax_advice", return_value=([], set(), None)), \
                 ThreadPoolExecutor(20) as pool:
                tasks = [pool.submit(capture, i) for i in range(20)]
                try:
                    self.assertTrue(ready.wait(2))
                    # With all slots occupied, a new edit must respect its own deadline.
                    other = work / "z.go"
                    other.write_text("package store\n// TODO: keep this guard\n")
                    denied = q._read_edit_scans([path, other], work, time.monotonic() + 0.2, state)
                    self.assertIn("scanner:semgrep-go", [issue.key for issue in denied[path].issues])
                    self.assertTrue(any(r.blocking and "TODO" in r.label for r in denied[other].rows))
                finally:
                    gate.set()
                self.assertTrue(all(t.result().advisory is None for t in tasks))
            self.assertEqual(counts["peak"], 8)
            self.assertEqual(counts["started"], 20)
            self.assertFalse(list(state.rglob("*.lock")))

    def test_add_loop_to_existing_call_once_and_remove_without_residue(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            repo = root / 'repo'
            repo.mkdir()
            path = repo / 'store.go'
            path.write_text(function(CALL))
            state = dict(state_root=root / 'state', state_namespace='go-reads')
            for i, body in enumerate((LOOP, 'trace()\n'+LOOP, CALL)):
                args = ('scope', repo, str(i))
                q.capture_before(*args, [path], **state)
                path.write_text(function(body))
                advice = q.record_after(*args, **state).advisory or ''
                self.assertEqual(advice.count("per-item"), int(i == 0))
                self.assertNotIn("customers", advice)
                self.assertEqual(q.record_after(*args, **state), q.QualityResult())
                self.assertEqual(q.check_completion("scope", repo, **state), q.QualityResult())
            for p in (root / 'state').rglob('*'):
                if p.is_file():
                    self.assertNotIn(b'customers', p.read_bytes())
