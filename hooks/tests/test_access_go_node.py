"""Require driver ownership and a literal statement at the actual query site."""
import unittest
from unittest.mock import patch

from test_database_advice import TLS
from test_go_database import IMPORTS, q
from test_node_database import PG


PAGE = "SELECT id FROM items ORDER BY id LIMIT 25 OFFSET 10000"
SAMPLE = "SELECT id FROM items ORDER BY random() LIMIT 1"


class AccessGoNodeTests(unittest.TestCase):
    def check_sites(self, source, suffix, expected):
        with patch.object(q, "_run_scanner", wraps=q._run_scanner) as run:
            rows = q._database_findings(source, suffix)
        self.assertEqual(sorted((r.line, r.label.split(":")[0]) for r in rows), expected)
        self.assertTrue(all(not r.blocking and r.channel == q._ACCESS_CHANNEL for r in rows))
        self.assertEqual(run.call_count, 1)

    def test_go_query_positions_use_declared_driver_types(self):
        source = IMPORTS + f'''func load(db *s.DB, pool *p.Pool, tx x.Tx, conn *s.Conn, stmt *s.Stmt, fake *Mock) {{
    db.Query("{PAGE}")
    pool.Query(ctx, `{SAMPLE}`)
    tx.QueryRow(ctx, "{PAGE}").Scan(&id)
    conn.QueryRowContext(ctx, "{SAMPLE}").Scan(&id)
    fake.Query("{PAGE}")
    stmt.Query("{PAGE}")
    stmt.QueryContext(ctx, "{PAGE}")
    db.Query("SELECT id FROM items WHERE id = $1", "{PAGE}")
    const sql = "{PAGE}"
    db.Query(sql)
    db.Query("{SAMPLE}" + suffix)
    if ok {{ db := fake; db.Query("{PAGE}") }}
}}'''
        self.check_sites(source, ".go", [
            (8, "DB pagination"), (9, "DB sampling"), (10, "DB pagination"), (11, "DB sampling"),
        ])

    def test_pg_pool_and_clients_ignore_shadows_and_dynamic_sql(self):
        source = PG + f'''import {{ Client }} from "pg";
const client = new Client();
async function load(fake) {{
    await pool.query("{PAGE}");
    const c = await pool.connect();
    try {{ await c.query("{SAMPLE}"); }} finally {{ c.release(); }}
    await client.query('{SAMPLE}');
    fake.query("{PAGE}");
    const sql = "{PAGE}";
    pool.query(sql);
    pool.query("{SAMPLE}" + suffix);
    pool.query("SELECT id FROM items WHERE id = $1", ["{PAGE}"]);
    pool.query(`SELECT id FROM items ORDER BY id LIMIT 25 OFFSET ${{n}}`);
    pool.query(`{PAGE}${{suffix}}`);
    pool.query(`{SAMPLE}`);
}}
async function shadow(pool) {{ await pool.query("{PAGE}"); }}
const callback = client => client.query("{SAMPLE}");
function other(Pool) {{ const custom = new Pool(); custom.query("{PAGE}"); }}
'''
        self.check_sites(source, ".ts", [
            (6, "DB pagination"), (8, "DB sampling"), (9, "DB sampling"),
        ])

    def test_require_must_not_be_a_local_loader(self):
        source = f'''const {{ Pool }} = require("pg");
const db = new Pool();
db.query("{PAGE}");
function mock(require) {{
    const pg = require("pg");
    const other = new pg.Pool();
    other.query("{SAMPLE}");
}}
const fake = (require) => {{
    const pg = require("pg");
    const local = new pg.Client();
    local.query("{PAGE}");
}};
'''
        self.check_sites(source, ".js", [(3, "DB pagination")])
        self.check_sites(source.replace("mock(require)", "mock(require: Loader)")
                         .replace("(require) =>", "({require}) =>"), ".ts", [(3, "DB pagination")])
        self.check_sites('import require from "local";\n' + source, ".ts", [])

    def test_existing_advice_survives_the_same_scan(self):
        source = PG + TLS + f'await pool.connect();\nawait pool.query("{PAGE}");\n'
        with patch.object(q, "_run_scanner", wraps=q._run_scanner) as run:
            rows = q._database_findings(source, ".ts")
        self.assertEqual({r.channel for r in rows}, {q._SEMGREP_SECURITY_CHANNEL, q._DB_CHANNEL, q._ACCESS_CHANNEL})
        self.assertEqual(run.call_count, 1)

    def test_unrelated_offset_and_random_do_not_start_a_scan(self):
        source = PG + 'pool.query("SELECT id FROM items ORDER BY id"); const offset = Math.random();'
        with patch.object(q, "_run_scanner", side_effect=AssertionError("unexpected scanner")):
            self.assertEqual(q._database_findings(source, ".ts"), [])
