"""Node resource costs through the managed Semgrep runner."""
import unittest

from test_code_quality import QUALITY as q

cost = q._quality_module("node_cost")

PG = """import { Pool } from "pg";
const pool = new Pool();
"""


def sites(source, extension=".ts"):
    rules, labels = cost.rules_for(source, q._database_module("node"))
    if not rules:
        return []
    if not cost.candidate(source) or len(labels) != len(rules):
        raise AssertionError(labels)
    rows = q._semgrep_findings(source, extension, {"rules": rules}, labels, "cost", native=True)
    for row in rows:
        prefixes = ("Node concurrency:", "Node CPU:", "Node memory:", "Node resilience:", "Node dispatch:")
        if row.blocking or len(row.label) > 80 or not row.label.startswith(prefixes):
            raise AssertionError(row)
    return sorted(row.line for row in rows)


class NodeCostTests(unittest.TestCase):
    def test_unrelated_operations_do_not_start_semgrep(self):
        examples = (
            "function render(items: Item[]) { return items.filter(x => x.name.includes(query)); }",
            "const result = await fetch(req); while (true) { try { read(); } catch { break; } }",
            "const trace = Promise.resolve(fetch(req)); setTimeout(report, 10);",
            "const api = {fetch: fn}; Promise.all(tasks.map(run => run()));",
            "const rows = [...input]; rows.filter(item => allowed.includes(item));",
            "const ids = []; for (const row of rows) { ids.push(row); } ids.sort();",
            "let a = []; for (const row of rows) { send([...a, row]); }",
            "import p from 'p-limit'; const limit = p(3); await limit(() => fetch(url));",
            "import fs from 'node:fs/promises'; const d = await fs.readFile(x); await fs.writeFile(y, d);",
            PG.replace("new Pool()", "new Pool({connectionString})") + "const c = await pool.connect(); c.release();",
            "async function run(url) {" + "\n" * 8000 + "return fetch(url, {signal: AbortSignal.timeout(1)});}",
            PG + "pool.query(sql); /*" + "for (const x of " * 4000 + "*/",
        )
        for source in examples:
            with self.subTest(source=source[:60]):
                self.assertFalse(cost.candidate(source))
                self.assertEqual(cost.rules_for(source, q._database_module("node")), ([], {}))

    def test_multiline_operations_still_reach_semgrep(self):
        source = """import fs from 'node:fs/promises';
const rows = [...input];
rows.filter((row, i) =>
    rows.indexOf(row) === i);
const parts = rows.reduce((acc, item) =>
    [...acc, item], []);
const out = [];
for (const row of rows) {
    out.push(row)
    out.sort()
}
await fs.writeFile('dest',
    await fs.readFile('src'));
"""
        self.assertEqual(sites(source), [3, 5, 10, 12])

    def test_shadowed_global_object_does_not_prove_native_fetch(self):
        body = """async function send(urls, url) {
  await Promise.all(urls.map(item => globalThis.fetch(item)));
  await Promise.all(urls.map(item => fetch(item)));
  AbortSignal.timeout(1000);
  return globalThis.fetch(url);
}
"""
        self.assertEqual(sites(body), [2, 3, 5])
        self.assertEqual(sites(body.replace("send(urls", "send(globalThis, urls")), [3])
        self.assertEqual(sites("const globalThis = fake;\n" + body), [4])
        self.assertEqual(sites("const { fake: globalThis } = env;\n" + body), [4])
        self.assertEqual(sites(body.replace("send(urls, url)", "send(urls, url, globalThis?: Fake)")), [3])
        self.assertEqual(sites(body.replace("send(urls", "send(globalThis, fetch, urls")), [])

    def test_split_dispatch_needs_two_fresh_owners_and_identical_calls(self):
        source = """import Queue from 'p-queue';
import createLimit from 'p-limit';
const a = new Queue({concurrency: 1});
const b = new Queue({concurrency: 1});
Promise.all([a.add(() => fetch(url)), b.add(() => fetch(url))]);
Promise.all([a.add(() => fetch(url)), a.add(() => fetch(url))]);
Promise.all([a.add(() => fetch(url)), b.add(() => fetch(other))]);
Promise.all([a.add(() => fetch(url)), b.add(() => fetch(url, opts))]);
Promise.all([a.add(() => fetch(next())), b.add(() => fetch(next()))]);
const x = createLimit(1);
const y = createLimit(1);
Promise.all([x(() => fetch(url)), y(() => fetch(url))]);
"""
        self.assertEqual(sites(source), [5, 12])
        self.assertEqual(sites(source.replace("concurrency: 1", "concurrency: 1, autoStart: false")), [12])

    def test_queue_must_receive_a_function_instead_of_an_active_request(self):
        source = """import Queue from 'p-queue';
import createLimit from 'p-limit';
const queue = new Queue({concurrency: 2});
const limit = createLimit(1);
queue.add(fetch(url));
limit(globalThis.fetch(url, {method: 'POST'}));
queue.add(() => fetch(url));
limit(async () => fetch(url));
other.add(fetch(url));
queue.add(client.fetch(url));
function local(queue, limit) { queue.add(fetch(url)); limit(fetch(url)); }
"""
        self.assertEqual(sites(source, ".js"), [5, 6])
        self.assertEqual(sites("import p from 'p-limit'; const limit = p(1); limit(fetch, url);"), [])
        self.assertEqual(sites(source.replace("'p-", "'mock-") + "// p-limit p-queue"), [])
        self.assertEqual(sites(source.replace("const queue", "const fetch = local; const queue")), [6])

    def test_per_item_limit_requires_one_request_per_new_limiter(self):
        source = """import Queue from 'p-queue';
import createLimit from 'p-limit';
const shared = createLimit(4);
Promise.all(urls.map(url => createLimit(2)(() => fetch(url))));
Promise.all(urls.map(url => new Queue({concurrency: 1}).add(() => fetch(url))));
Promise.all(urls.map(url => {
  const limit = createLimit(2);
  return limit(() => fetch(url));
}));
Promise.all(urls.map(url => {
  const queue = new Queue({concurrency: 1});
  return queue.add(() => fetch(url));
}));
Promise.all(urls.map(url => shared(() => fetch(url))));
Promise.all(urls.map(url => getLimiter(url)(() => fetch(url))));
Promise.all(urls.map(url => createLimit(url.limit)(() => fetch(url))));
Promise.all(urls.map(url => createLimit(2)(() => fetch(other))));
Promise.all(urls.map(url => createLimit(2)(() => client.fetch(url))));
function local(createLimit) { return Promise.all(urls.map(url => createLimit(2)(() => fetch(url)))); }
const wrap = Queue => Promise.all(urls.map(url => new Queue({concurrency: 2}).add(() => fetch(url))));
function fake() {
  const createLimit = custom;
  return Promise.all(urls.map(url => createLimit(2)(() => fetch(url))));
}
"""
        self.assertEqual(sites(source), [4, 5, 8, 12])
        self.assertEqual(sites(source.replace("'p-", "'mock-") + "// p-limit p-queue"), [])

    def test_only_a_rejecting_timer_raced_against_direct_fetch(self):
        source = """async function load(url) {
  return Promise.race([
    fetch(url),
    new Promise((_, reject) => setTimeout(() => reject(new Error('late')), 5000))
  ]);
}
"""
        self.assertEqual(sites(source, ".js"), [3])
        block = source.replace("=> setTimeout", "=> { setTimeout").replace("5000))", "5000); })")
        self.assertEqual(sites(block), [3])
        self.assertEqual(sites(block.replace("{ setTimeout", "{ controller.abort(); setTimeout")), [])
        for safe in ("fetch(url, {signal})", "fetch(new Request(url, {signal}))", "http.fetch(url)",
                     "retry(() => fetch(url))"):
            self.assertEqual(sites(source.replace("fetch(url)", safe)), [])
        self.assertEqual(sites(source.replace("load(url)", "load(url, fetch)")), [])
        self.assertEqual(sites(source.replace("reject(new Error('late'))", "controller.abort()")), [])
        self.assertEqual(sites(source.replace("(_, reject)", "(reject, _)")), [])

    def test_unconditional_retry_of_a_rejected_request(self):
        source = """async function run(url) {
  while (true) { try { return await fetch(url); } catch (e) { continue; } }
  while (true) { try { return await globalThis.fetch(url); } catch {} }
  while (true) { try { return await fetch(url); } catch { await backoff(); } }
  while (true) { try { return await fetch(url); } catch { if (++n > 3) break; } }
  while (true) { try { return fetch(url); } catch { continue; } }
  while (tries--) { try { return await fetch(url); } catch { continue; } }
  while (true) { try { return await client.fetch(url); } catch { continue; } }
  while (true) { try { return await fetch(url); } catch { continue; } finally { await backoff(); } }
}
"""
        self.assertEqual(sites(source), [2, 3])
        self.assertEqual(sites(source.replace("run(url)", "run(url, fetch)")), [3])

    def test_discarded_timeout_signal_must_immediately_precede_fetch(self):
        source = """async function load(url) {
  AbortSignal.timeout(1000);
  return fetch(url);
}
"""
        self.assertEqual(sites(source), [3])
        self.assertEqual(sites(source.replace("  AbortSignal", "  const signal = AbortSignal")), [])
        self.assertEqual(sites(source.replace("fetch(url)", "fetch(url, {signal})")), [])
        self.assertEqual(sites(source.replace("load(url)", "load(url, AbortSignal)")), [])
        self.assertFalse(cost.candidate("async function load(url) { return fetch(url); }"))

    def test_accumulation_requires_copying_the_previous_result(self):
        source = """async function gather(chunks, stream) {
  let bytes = Buffer.alloc(0);
  for await (const chunk of stream) { bytes = Buffer.concat([bytes, chunk]); }
  let parts = [];
  for (const chunk of chunks) { parts = [...parts, chunk]; }
  chunks.reduce((acc, chunk) => [...acc, chunk], []);
  chunks.reduce((acc, chunk) => acc.concat(chunk), []);
  chunks.reduce((acc, chunk) => Buffer.concat([acc, chunk]), Buffer.alloc(0));
  const all = [...parts, suffix];
  const done = Buffer.concat(chunks);
  chunks.slice(0, 3).reduce((acc, chunk) => [...acc, chunk], []);
  [a,b].reduce((acc, chunk) => [...acc, chunk], []);
  chunks.reduce((acc, chunk) => [...prefix, chunk], []);
  chunks.reduce((acc, chunk) => limit([...acc, chunk]), []);
  let once = [];
  for (const item of chunks) { once = [...once, item]; break; }
}
"""
        self.assertEqual(sites(source), [3, 5, 6, 7, 8])
        self.assertEqual(sites(source.replace("gather(chunks", "gather(Buffer, chunks")), [5, 6, 7])
        self.assertEqual(sites("import {Buffer} from 'node:buffer';\n" + source, ".js"), [4, 6, 7, 8, 9])
        self.assertEqual(sites("import {Buffer} from 'mock';\n" + source, ".js"), [6, 7, 8])
        self.assertEqual(sites("let out = []; for (const chunk of chunks) { out = [...out, ...chunk]; }"), [1])
        self.assertFalse(cost.candidate("const all = [...items, extra];"))

    def test_untransformed_whole_file_copy_only(self):
        source = """import * as fs from 'node:fs/promises';
async function copy(src, dest) {
  await fs.writeFile(dest, await fs.readFile(src));
  await fs.writeFile(dest, encode(await fs.readFile(src)));
  await fs.writeFile(dest, await fs.readFile(src, 'utf8'));
  await fs.writeFile(dest, await fs.readFile(src), {flag: 'a'});
  await fs.writeFile(dest, await other.readFile(src));
}
async function shadow(fs, src, dest) { await fs.writeFile(dest, await fs.readFile(src)); }
"""
        literal = source.replace("(dest,", "('out',").replace("readFile(src", "readFile('in'")
        self.assertEqual(sites(literal, ".js"), [3])
        self.assertEqual(sites(literal.replace("node:fs/promises", "mock") + "// node:fs/promises"), [])
        self.assertEqual(sites(source, ".js"), [])
        self.assertEqual(sites(source.replace("src, dest", "src: FileHandle, dest: FileHandle")), [])
        self.assertEqual(sites(source.replace("src, dest", "src: string, dest: string")), [3])
        self.assertEqual(sites(literal.replace("'out'", "'in'")), [])

    def test_self_search_requires_a_known_array_and_the_same_item(self):
        source = """const rows = [...input];
rows.filter((row, i) => rows.indexOf(row) === i);
rows.map(row => rows.find(other => other.id === row.id));
rows.filter(row => rows.includes(row));
rows.filter((row, i) => rows.indexOf(row, i) === i);
rows.filter(row => allowed.includes(row));
rows.map(row => row.name.includes('x'));
rows.map(row => rows.indexOf(first));
rows.map(row => cond && rows.includes(row));
unknown.map(row => unknown.indexOf(row));
function local(rows) { return rows.map(row => rows.indexOf(row)); }
const batch = [...input.slice(0, 4)];
batch.map(row => batch.indexOf(row));
const tiny = [a, b];
tiny.map(row => tiny.indexOf(row));
"""
        self.assertEqual(sites(source, ".js"), [2, 3, 4])
        self.assertEqual(sites("function positions(ids: number[]) { return ids.map(id => ids.indexOf(id)); }"), [1])
        self.assertEqual(sites("const ids = Array.from(values); ids.map(id => ids.indexOf(id));"), [1])
        self.assertFalse(cost.candidate("const out = []; items.filter(row => row.name.includes('x'));"))

    def test_only_sorting_a_growing_array_without_intermediate_uses(self):
        source = """const out = [];
for (const item of items) {
  out.push(item);
  out.sort(compare);
}
for (const item of items) { out.push(item); out.sort(); break; }
for (const item of items) { out.push(item); out.sort(); out.pop(); }
for (const item of items) { out.push(item); other.sort(); }
for (const item of items) { unknown.push(item); unknown.sort(); }
for (const item of items) { if (item) { out.push(item); out.sort(); } }
"""
        self.assertEqual(sites(source), [4])
        self.assertEqual(sites("const out = []; for (const x of out) { out.push(x); out.sort(); }"), [])

    def test_skip_unrelated_parallelism_and_ordinary_checkout(self):
        for source in (
            "Promise.all(items.map(item => render(item)))",
            "Promise.all(ids.map(id => prisma.user.findUnique({where: {id}})))",
            "Promise.all([fetch(a), fetch(b)])",
            "Promise.race(urls.map(url => fetch(url)))",
            PG + "for (const id of ids) { await pool.query(sql, [id]); }",
            PG + "const c = await pool.connect(); try { await c.query(sql) } finally { c.release(); }",
        ):
            self.assertFalse(cost.candidate(source), source)
            self.assertEqual(sites(source), [])

    def test_direct_item_bound_requests_only(self):
        source = PG + """async function load(urls: string[], ids: number[]) {
  await Promise.all(urls.map(url => fetch(url)));
  await Promise.allSettled(urls.map(async url => await globalThis.fetch(url)));
  await Promise.all(ids.map(id => pool.query('SELECT * FROM t WHERE k=$1', [id])));
  await Promise.all(ids.map(async row => pool.query(sql, [row.id])));
  await Promise.all(ids.slice(0, 4).map(id => pool.query(sql, [id])));
  await Promise.all(ids.map(id => limit(() => pool.query(sql, [id]))));
  await Promise.all(ids.map(id => pool.query(sql, [other])));
  await Promise.all(ids.map(id => fake.query(sql, [id])));
  await Promise.all(urls.map(url => limit(() => fetch(url))));
  await Promise.all(urls.map(url => other.fetch(url)));
  await Promise.all(urls.map(url => fetch(shared)));
  await Promise.all(urls.map(async url => fetch(url, await rateLimit())));
  await Promise.all(urls.map(url => fetch(url, {dispatcher: limited})));
  await Promise.all(ids.map(async id => pool.query(await prepare(id), [id])));
  await Promise.all([a, b].map(url => fetch(url)));
  await Promise.all(ids.map(id => prisma.user.findUnique({where: {id}})));
}
"""
        self.assertEqual(sites(source), [4, 5, 6, 7])

    def test_shadowed_fetch_and_pg_do_not_imply_network_work(self):
        source = PG + """async function run(fetch, pool, urls) {
  await Promise.all(urls.map(url => fetch(url)));
  await Promise.all(urls.map(url => pool.query(sql, [url])));
  await Promise.all(urls.map(url => globalThis.fetch(url)));
}
"""
        self.assertEqual(sites(source, ".js"), [6])
        self.assertEqual(sites("const run = fetch => Promise.all(urls.map(url => fetch(url)))"), [])

    def test_second_checkout_before_release_only(self):
        source = PG + """const other = new Pool();
async function run() {
  const a = await pool.connect();
  const b = await pool.connect();
  b.release(); a.release();
  const c = await pool.connect();
  try {
    const d = await pool.connect();
    d.release();
  } finally { c.release(); }
  const e = await pool.connect();
  e.release();
  const f = await pool.connect();
  const g = await other.connect();
  const h = await pool.connect();
  await handoff(h);
  const i = await pool.connect();
  const later = async () => { const j = await pool.connect(); };
}
"""
        self.assertEqual(sites(source), [6, 10])

    def test_repeated_pg_construction_needs_direct_use_and_same_configuration(self):
        source = """import { Client, Pool } from 'pg';
async function work(rows) {
  for (const row of rows) {
    const client = new Client();
    await client.connect();
  }
  for (const row of rows) {
    const db = new Pool();
    await db.query(sql, [row.id]);
  }
  for (const row of rows) { const client = new Client(row); await client.connect(); }
  for (const row of rows) { const db = new Pool(); await other.query(sql); }
  for (const row of rows) { const db = new Pool(); await db.query(sql); break; }
  for (const row of rows) { const later = async () => { const db = new Pool(); await db.connect(); }; }
}
"""
        self.assertEqual(sites(source, ".js"), [4, 8])
        self.assertEqual(sites(source.replace("'pg'", "'custom'") + "// 'pg'"), [])
