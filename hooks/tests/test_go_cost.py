"""Go concurrency and CPU advice through the hook's pinned native Semgrep runner."""
import unittest

from test_go_database import IMPORTS, q

go_cost = q._quality_module("go_cost")

HEADER = IMPORTS + 'import h "net/http"\n'


def scan(body, header=HEADER, prefix="Go concurrency:"):
    text = header + 'func work(db *s.DB, pool *p.Pool, client *h.Client) error {\n' + body + '\nreturn nil\n}'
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
