"""Go resource advice through the hook's pinned native Semgrep runner."""
import unittest

from test_go_database import IMPORTS, q

go_cost = q._quality_module("go_cost")

HEADER = IMPORTS + 'import h "net/http"\n'


def scan(body, header=HEADER, prefix="Go concurrency:", params="db *s.DB, pool *p.Pool, client *h.Client"):
    text = header + 'func work(' + params + ') error {\n' + body + '\nreturn nil\n}'
    rules, labels = go_cost.rules_for(text, q._database_module("go"))
    if not rules:
        return []
    assert go_cost.candidate(text)
    rows = q._semgrep_findings(text, ".go", {"rules": rules}, labels, "cost", native=True)
    assert all(not r.blocking and r.label.startswith(prefix) and len(r.label) <= 80 for r in rows)
    return [r.line - header.count("\n") - 1 for r in rows]


class GoCostTests(unittest.TestCase):
    def test_item_bound_fanout_only(self):
        self.assertEqual(scan("""for _, id := range ids { go func(){ db.Exec(query, id) }() }
for _, req := range reqs { go client.Do(req) }
for _, url := range urls { go func(){ resp, err := h.Get(url); handle(resp, err) }() }
for _, id := range ids { wg.Add(1); go func(){ defer wg.Done(); pool.Query(ctx, query, id) }() }
for _, id := range ids { go func(){ db.Exec(query, other) }() }
for _, req := range reqs { go fake.Do(req) }
for _, req := range reqs { sem <- true; go client.Do(req) }
for _, req := range reqs { go func(){ limit.Wait(); client.Do(req) }() }
for _, req := range reqs { go client.Do(req); wg.Wait() }
for _, req := range reqs { client.Do(req) }
for _, req := range reqs { go func(){ defer client.Do(req) }() }
for _, req := range reqs[:1] { go client.Do(req) }
for _, url := range []string{"a", "b"} { go h.Get(url) }
for _, req := range take(reqs, 2) { go client.Do(req) }
"""), [1, 2, 3, 4])

    def test_adjacent_same_pool_only(self):
        self.assertEqual(scan("""c, err := pool.Acquire(ctx)
if err != nil {return err}
defer c.Release()
pool.Exec(ctx, query)
tx, err := db.BeginTx(ctx, nil)
if err != nil {return err}
defer tx.Rollback()
rows, err := db.Query(query)
c2, err := db.Conn(ctx)
if err != nil {return err}
defer c2.Close()
next, err := db.Conn(ctx)
tx2, err := db.Begin()
if err != nil {return err}
defer tx2.Rollback()
tx2.Commit()
db.Query(query)
c3, err := pool.Acquire(ctx)
if err != nil {return err}
defer c3.Release()
other.Exec(ctx, query)
c4, err := pool.Acquire(ctx)
if err != nil {return err}
defer c4.Release()
c4.Exec(ctx, query)
"""), [4, 8, 12])

    def test_nested_checkout_rejects_releases_in_argument_evaluation(self):
        calls = [
            'db.Exec("UPDATE jobs SET done=true WHERE id=?", id)',
            'db.QueryRowContext(ctx, `SELECT name FROM jobs WHERE id=$1`, 123).Scan(&name)',
            'db.Query(query, row.ID, key, nil, "x")',
            '_, err = db.Begin()',
            'db.Exec(releaseAndBuild(tx))',
            'db.ExecContext(ctx, query, releaseAndReturn(tx))',
            'db.Exec(func() string { tx.Commit(); return query }())',
            'db.Query(query, <-released)',
        ]
        block = 'tx, err := db.Begin()\nif err != nil {return err}\ndefer tx.Rollback()\n'
        self.assertEqual(scan("\n".join(block + call for call in calls)), [4, 8, 12, 16])

    def test_deferred_cleanup_argument_runs_before_second_checkout(self):
        block = 'tx, err := pool.Begin(ctx)\nif err != nil {return err}\ndefer tx.Rollback({})\npool.Exec(ctx, query)'
        self.assertEqual(scan(block.replace('{}', 'ctx') + '\n' + block.replace('{}', 'releaseAndReturn(tx)')), [4])

    def test_new_pool_or_transport_only(self):
        self.assertEqual(scan("""for _, id := range ids { client := &h.Client{Transport: &h.Transport{}}; client.Get(id) }
for _, id := range ids { d, err := s.Open("pgx", dsn); d.Exec(query,id) }
for _, id := range ids { d, err := p.New(ctx, dsn); d.Exec(ctx,query,id) }
for _, dsn := range dsns { d, err := s.Open("pgx", dsn); d.Exec(query,id) }
for _, id := range ids { d, err := p.New(ctx, configs[id]); d.Exec(ctx,query,id) }
for _, id := range ids { client := &h.Client{}; client.Get(id) }
for _, id := range ids { client := &h.Client{Transport: shared}; client.Get(id) }
for _, id := range ids { client := &h.Client{Transport: &h.Transport{Proxy: id}}; client.Get(id) }
for _, id := range ids { d, err := s.Open("pgx", dsn); dsn = next(id); d.Exec(query,id) }
for _, id := range ids { d, err := s.Open("pgx", dsn); break }
for _, id := range ids { client := &h.Client{Transport: &h.Transport{}}; return nil }
"""), [1, 2, 3])

    def test_shadowed_or_foreign_package(self):
        loop = 'for _, url := range urls { go h.Get(url) }'
        self.assertEqual(scan('h := mock{}\n' + loop), [])
        self.assertEqual(scan(loop, HEADER.replace('"net/http"', '"example.org/net/http"')), [])

    def test_skip_irrelevant_sources(self):
        for body in ('go client.Do(req)', 'for _, req := range reqs { client.Do(req) }', 'db.Begin()'):
            self.assertFalse(go_cost.candidate(HEADER + body))

    def test_cpu_ignores_setup_before_and_sort_after_loop(self):
        source = '''package p
import ("regexp"; "slices")
func gather(keys []string) {
    re := regexp.MustCompile("abc")
    for _, key := range keys {
        out = append(out, re.FindString(key))
    }
    slices.Sort(out)
}
'''
        self.assertFalse(go_cost.candidate(source))
        self.assertFalse(q._database_findings(source, ".go"))

    def test_literal_regexp_compilation_only(self):
        header = 'package p\nimport re "regexp"\n'
        self.assertEqual(scan("""for _, key := range keys { r := re.MustCompile(`^[a-z]+`); use(r,key) }
for _, key := range keys { r, err := re.Compile("abc"); use(r,err,key) }
for _, key := range keys { if re.MustCompile("abc").MatchString(key) { use(key) } }
for _, key := range keys { r, err := re.Compile(key); use(r,err) }
for _, key := range keys { r := re.MustCompile("x"+key+"y"); use(r,key) }
for _, key := range keys { r := re.MustCompile("abc"); use(r,key); return nil }
for _, key := range keys { if cold { r := re.MustCompile("abc"); use(r,key) } }
for _, key := range keys { once.Do(func(){ r = re.MustCompile("abc") }) }
for _, key := range keys { r := mock.MustCompile("abc"); use(r,key) }
""", header, "Go CPU:"), [1, 2, 3])

    def test_slice_search_and_repeated_sort(self):
        header = 'package p\nimport "slices"\n'
        self.assertEqual(scan("""for _, key := range keys { i := slices.Index(keys, key); use(i) }
for _, key := range keys { out = append(out, key); slices.Sort(out) }
for _, key := range keys { i := slices.Index(other, key); use(i) }
for _, key := range keys { i := slices.Index(keys, other); use(i) }
for _, key := range keys { i := slices.Index(keys, key); use(i); break }
for _, key := range keys { out = append(out, key); slices.Sort(out); use(out[0]) }
for _, key := range keys { out = append(out, key); slices.Sort(other) }
for _, key := range keys { keys = append(keys, key); slices.Sort(keys) }
""", header, "Go CPU:"), [1, 2])

    def test_cpu_alias_or_package_collision(self):
        header = 'package p\nimport "regexp"\n'
        loop = 'for _, key := range keys { r := regexp.MustCompile("x"); use(r,key) }'
        self.assertEqual(scan('regexp := mock{}\n' + loop, header, "Go CPU:"), [])
        self.assertEqual(scan(loop, header.replace('"regexp"', '"example.org/regexp"'), "Go CPU:"), [])

    def test_copy_after_full_read_only(self):
        header = 'package p\nimport (stream "io"; b "bytes")\n'
        params = "src stream.Reader, dst stream.Writer"
        body = """data, err := stream.ReadAll(src)
if err != nil {return err}
_, err = stream.Copy(dst, b.NewReader(data))
return err"""
        cases = [
            body,
            body.replace("NewReader(data)", "NewReader(other)"),
            body.replace("NewReader(data)", "NewReader(data[:n])"),
            body.replace("_, err =", "validate(data)\n_, err ="),
            body.replace("return err", "return failure(data, err)"),
            body.replace("stream.Copy", "custom.Copy"),
        ]
        branches = "\n".join(f"if test{i} {{\n{case}\n}}" for i, case in enumerate(cases))
        self.assertEqual(scan(branches, header, "Go memory:", params), [2])
        for case in (
            body.replace("ReadAll(src)", "ReadAll(stream.LimitReader(src, 100))"),
            "src = stream.LimitReader(src, 100)\n" + body,
            "b := mock{}\n" + body,
        ):
            self.assertEqual(scan(case, header, "Go memory:", params), [], case)
        self.assertEqual(scan(body, header.replace('"io"', '"example.org/io"'), "Go memory:", params), [])

    def test_accumulating_string_without_other_loop_work(self):
        body = """out := ""
for _, part := range parts { out += part }
var all string
for _, part := range parts { all += part }
n := 0
for _, v := range values { n += v }
line := ""
for _, part := range parts { line += part; flush(line); line = "" }
buf := ""
for _, buf := range parts { buf += buf }
other := ""
for _, part := range parts { other += part; break }
"""
        self.assertEqual(scan(body, "package p\n", "Go memory:", "parts []string, values []int"), [2, 4])

    def test_explicit_cancel_discard_including_causes(self):
        header = 'package p\nimport c "context"\n'
        body = """child, _ := c.WithCancel(ctx)
child, _ = c.WithDeadline(ctx, at)
second, _ := c.WithTimeout(ctx, d)
third, _ := c.WithTimeoutCause(ctx, d, reason)
ok, cancel := c.WithCancel(ctx)
defer cancel()
another, cancel := c.WithTimeout(ctx, d)
return handoff(another, cancel)
"""
        self.assertEqual(scan(body, header, "Go resilience:", "ctx c.Context"), [1, 2, 3, 4])
        self.assertEqual(scan("c := fake{}\n" + body, header, "Go resilience:", ""), [])
        self.assertEqual(scan(body, header.replace('"context"', '"example.org/context"'), "Go resilience:", ""), [])
        self.assertFalse(go_cost.candidate(header + "ctx, cancel := c.WithCancel(ctx); defer cancel()"))

    def test_immediate_retry_on_error_without_bound(self):
        self.assertEqual(scan("""for { resp, err := client.Do(req); if err != nil { continue }; handle(resp); break }
for { resp, err := h.Get(url); if err != nil { continue }; return handle(resp) }
for { _, err := db.ExecContext(ctx, query); if err != nil { continue }; break }
for { _, err := pool.Exec(ctx, query); if err != nil { continue }; break }
for { resp, err := fake.Do(req); if err != nil { continue }; handle(resp); break }
for { resp, err := client.Do(req); if err != nil { sleep(); continue }; break }
for { wait(); resp, err := client.Do(req); if err != nil { continue }; break }
for { resp, err := client.Do(next()); if err != nil { continue }; break }
for { resp, err := client.Do(req); if other != nil { continue }; break }
for { resp, err := client.Do(req); if err != nil { return err }; break }
for ctx.Err() == nil { resp, err := client.Do(req); if err != nil { continue }; break }
for n := 0; n < 3; n++ { resp, err := client.Do(req); if err != nil { continue }; break }
for { _, err := db.ExecContext(ctx, next()); if err != nil { continue }; break }
""", HEADER, "Go resilience:"), [1, 2, 3, 4])

    def test_per_send_limiter_is_never_shared(self):
        header = HEADER + 'import (r "golang.org/x/time/rate"; "time")\n'
        body = """for _, req := range reqs { l := r.NewLimiter(2, 1); if err := l.Wait(ctx); err != nil {return err}; client.Do(req) }
for _, url := range urls { l := r.NewLimiter(r.Every(time.Second), 2); if l.Allow() { h.Get(url) } }
for _, req := range reqs { l := r.NewLimiter(1, 1); if !l.Allow() {continue}; client.Do(req) }
l := r.NewLimiter(2, 1)
for _, req := range reqs { if l.Allow() { client.Do(req) } }
for _, req := range reqs { l := r.NewLimiter(1, 0); if l.Allow() { client.Do(req) } }
for _, req := range reqs { l := r.NewLimiter(req.limit, 1); if l.Allow() { client.Do(req) } }
for _, req := range reqs { l := r.NewLimiter(2, 1); if l.Allow() { fake.Do(req) } }
for _, req := range reqs { l := r.NewLimiter(2, 1); if other.Allow() { client.Do(req) } }
for _, req := range reqs { l := r.NewLimiter(2, 1); if l.Allow() { client.Do(other) } }
for _, req := range reqs { l := r.NewLimiter(2, 1); if l.Allow() { client.Do(req) }; save(req, l) }
for _, req := range reqs[:1] { l := r.NewLimiter(2, 1); if l.Allow() { client.Do(req) } }
"""
        self.assertEqual(scan(body, header, "Go dispatch:"), [1, 2, 3])
        self.assertEqual(scan(body, header.replace('"golang.org/x/time/rate"', '"other/rate"'), "Go dispatch:"), [])
        self.assertEqual(scan('r := fake{}\n' + body, header, "Go dispatch:"), [])

    def test_per_launch_semaphore(self):
        header = HEADER + 'import sem "golang.org/x/sync/semaphore"\n'
        self.assertEqual(scan("""for _, req := range reqs { s := sem.NewWeighted(2); if err := s.Acquire(ctx, 1); err != nil {return err}; go func(){ defer s.Release(1); client.Do(req) }() }
for _, req := range reqs { s := make(chan struct{}, 4); s <- struct{}{}; go func(){ defer func(){ <-s }(); client.Do(req) }() }
s := sem.NewWeighted(2)
for _, req := range reqs { if err := s.Acquire(ctx, 1); err != nil {return err}; go func(){ defer s.Release(1); client.Do(req) }() }
for _, req := range reqs { s := sem.NewWeighted(2); if err := s.Acquire(ctx, 1); err != nil {return err}; go func(){ defer s.Release(1); client.Do(req) }(); save(s) }
for _, req := range reqs { s := make(chan struct{}, 4); s <- struct{}{}; go func(){ defer func(){ <-other }(); client.Do(req) }() }
""", header, "Go dispatch:"), [1, 2])
