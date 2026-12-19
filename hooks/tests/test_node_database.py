"""Node database advice through the hook's native Semgrep runner."""
import unittest
from unittest.mock import patch

from test_code_quality import QUALITY as q


PG = """import { Pool } from "pg";
const pool = new Pool();
"""
PRISMA = """import { PrismaClient } from "@prisma/client";
const db = new PrismaClient();
"""
SQL = "'SELECT name FROM customers WHERE id = $1'"
LOOKUP = "db.user.findUnique({ where: { id: key } })"


def sites(source, extension=".ts"):
    rows = q._database_findings(source, extension)
    if any(row.blocking or len(row.label) > 80 for row in rows):
        raise AssertionError(rows)
    return sorted((row.line, row.label.split(":")[0]) for row in rows)


class NodeDatabaseTests(unittest.TestCase):
    def test_all_families_share_one_advisory_scan(self):
        source = PG + PRISMA + f"""async function work(ids: number[], key: number) {{
  await pool.connect();
  for (const id of ids) {{
    const found = await pool.query({SQL}, [id]);
  }}
  const first = await {LOOKUP};
  const second = await {LOOKUP};
  await db.$transaction(async tx => {{
    await tx.user.update(change);
    const response = await fetch(url);
  }});
}}
"""
        with patch.object(q, "_run_scanner", wraps=q._run_scanner) as run:
            self.assertEqual(sites(source), [
                (6, "Node DB resource"), (8, "Node DB per-item"),
                (10, "Node DB repeat"), (14, "Node DB wait"),
            ])
        self.assertEqual(run.call_count, 1)

    def test_pool_discards_terminal_reads_and_transfers(self):
        source = """const { Pool } = require("pg");
const pool = new Pool();
async function leak() { await pool.connect() }
async function drop() { pool.connect() }
async function query() {
  const c = await pool.connect();
  return c.query(sql);
}
async function result() {
  const c = await pool.connect();
  const result = await c.query(sql);
  return result;
}
async function safe() {
  const c = await pool.connect();
  try { return await c.query(sql); } finally { c.release(); }
}
async function handoff() { return await pool.connect(); }
async function callback() {
  const c = await pool.connect();
  return c.query(sql, () => c.release());
}
async function dynamic() {
  const c = await pool.connect();
  return c.query(useAndRelease(c));
}
const acquire = async () => await pool.connect();
async function use() { consume(await pool.connect()); }
async function shadow(pool) { await pool.connect(); }
pool.connect((err, c, done) => done());
pool.connect().then(c => c.release());
"""
        self.assertEqual(sites(source, ".js"), [(line, "Node DB resource") for line in (3, 4, 6, 10)])

    def test_other_modules_clients_and_comments_do_not_prove_a_checkout(self):
        source = """import { Client } from "pg";
import { Pool } from "custom";
import { PrismaClient } from "mock";
const client = new Client();
const pool = new Pool();
const db = new PrismaClient();
// import { Pool } from 'pg';
// import { PrismaClient } from '@prisma/client';
async function run() {
  await client.connect();
  await pool.connect();
  await db.$transaction(async tx => { await fetch(url) });
}
"""
        self.assertEqual(sites(source), [])

    def test_pg_client_bindings_prisma_shorthand_and_relation_field(self):
        source = PG + PRISMA + f"""async function run(orders, ids, key) {{
  for (const id of ids) {{
    const user = await db.user.findUnique({{where: {{id}}}});
  }}
  for (const order of orders) {{
    await db.item.findMany({{where: {{orderId: order.id}}}});
  }}
  const c = await pool.connect();
  try {{
    const a = await c.query({SQL}, [key]);
    const b = await c.query({SQL}, [key]);
  }} finally {{ c.release(); }}
}}
"""
        self.assertEqual(sites(source, ".mjs"), [
            (7, "Node DB per-item"), (10, "Node DB per-item"), (14, "Node DB repeat"),
        ])

    def test_terminal_loops_uncertain_reads_and_changed_bindings_stay_quiet(self):
        call = f"pool.query({SQL}, [key])"
        cases = [
            f"for (const key of ids) {{ return await {call}; }}",
            f"for (const key of ids) {{ await {call}; break; }}",
            f"outer: for (const key of ids) {{ await {call}; break outer; }}",
            f"for (const key of ids) {{ const r = await {call}; return r; }}",
            f"for (const other of ids) {{ await {call}; }}",
            f"for (const key of ids) {{ const later = async () => {{ await {call}; }} }}",
            f"for (const key of ids) {{ await {call.replace('$1', '$1 FOR UPDATE')}; }}",
            f"for (const key of ids) {{ await {call.replace('$1', 'ANY($1)')}; }}",
            f"for (const key of ids) {{ await {call.replace(SQL, 'query')}; }}",
            f"for (const key of ids) {{ await {LOOKUP.replace('id: key', 'id: { in: key }')}; }}",
            f"await Promise.all(ids.map(key => {LOOKUP}));",
            f"const a = await {call}; const b = await {call.replace('[key]', '[id]')};",
            f"const a = await {call}; mutate(); const b = await {call};",
            f"const a = await {LOOKUP}; const b = await {LOOKUP.replace('id: key', 'id: other')};",
            f"const a = await {LOOKUP}; const b = await {LOOKUP.replace('user', 'product')};",
            f"const a = await {LOOKUP}; const b = await {LOOKUP};".replace("id: key", "id: next()"),
        ]
        source = PG + PRISMA + "\n".join(f"async function run{i}(ids, key) {{ {case} }}" for i, case in enumerate(cases))
        self.assertEqual(sites(source), [])

    def test_awaits_before_release_skip_handoffs_timers_and_deferred_work(self):
        source = PG + PRISMA + """import { setTimeout as sleep } from "node:timers/promises";
async function work() {
  const c = await pool.connect();
  try {
    await c.query('BEGIN');
    await c.query('select * from users for update');
    const req = await fetch(url);
    await c.query('COMMIT');
    await fetch(url);
    await c.query('BEGIN');
    await sleep(1000);
    await c.query('ROLLBACK');
    await sleep(1000);
    await c.query('BEGIN');
    await handoff(c);
    await fetch(url);
  } finally { c.release(); }
  await db.$transaction(async tx => { await sleep(2000); });
  await db.$transaction(async tx => { await sleep(999); });
  await db.$transaction(async tx => { sleep(2000); });
  await db.$transaction(async tx => { setImmediate(async () => { await fetch(url); }); });
  await db.$transaction(async tx => { await other.fetch(url); });
  await fetch(url);
}
"""
        self.assertEqual(sites(source), [(line, "Node DB wait") for line in (11, 15, 22)])

    def test_explicit_client_timer_and_shadowed_fetch(self):
        source = """import { Client as Store } from "pg";
import { setTimeout } from "node:timers/promises";
const c = new Store();
async function run(fetch) {
  await c.connect();
  await c.query("BEGIN");
  await setTimeout(1000);
  await c.query("COMMIT");
  await c.query("BEGIN");
  await fetch(url);
  await c.query("ROLLBACK");
  await c.query("BEGIN");
  await globalThis.fetch(url);
}
"""
        self.assertEqual(sites(source, ".cts"), [(7, "Node DB wait"), (13, "Node DB wait")])

    def test_no_scan_for_unrelated_files_or_isolated_reads(self):
        with patch.object(q, "_run_scanner") as run:
            for source in (PG, PG + "pool.query('select 1')", PG + f"pool.query({SQL}, [id])",
                           PG + "const c = await pool.connect(); try { await c.query(sql); } finally { c.release(); }",
                           PRISMA + LOOKUP, PRISMA + "db.$transaction(async tx => tx.user.update(change))",
                           "const pool = new Pool(); await pool.connect();"):
                self.assertEqual(sites(source), [])
        run.assert_not_called()

    def test_fetch_argument_may_end_the_transaction(self):
        source = PG + """async function work() {
    const client = await pool.connect();
    await client.query("BEGIN");
    await fetch(await finish(client));
}
"""
        self.assertEqual(sites(source), [])
