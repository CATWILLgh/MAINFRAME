"""Attribute database access advice to execution of literal Python queries."""
import unittest

from test_code_quality import QUALITY as q


PAGE = "SELECT id FROM items ORDER BY id LIMIT 25 OFFSET 10000"
SAMPLE = "SELECT id FROM items ORDER BY random() LIMIT 1"


class PythonAccessTests(unittest.TestCase):
    def test_adjacent_literal_parts_are_one_query(self):
        source = '''import sqlite3
def page(db: sqlite3.Connection):
    return db.execute("SELECT id FROM items ORDER "
                      "BY id LIMIT 25 OFFSET 10000")
'''
        rows = q._database_findings(source, ".py")
        self.assertEqual([(r.line, r.label.partition(":")[0]) for r in rows],
                         [(3, "DB pagination")])

    def test_literal_queries_on_known_clients(self):
        source = f'''import sqlite3 as sql
import asyncpg
from psycopg import connect as open_db
def page(db: sql.Connection):
    return db.execute("{PAGE}").fetchall()
with open_db(dsn) as db, db.cursor() as cur:
    cur.execute("{SAMPLE}")
async def load(pool: asyncpg.Pool):
    async with pool.acquire() as db:
        return await db.fetch("{PAGE}")
'''
        rows = q._database_findings(source, ".py")
        self.assertEqual([(r.line, r.label.partition(":")[0]) for r in rows],
                         [(5, "DB pagination"), (7, "DB sampling"), (10, "DB pagination")])
        for row in rows:
            self.assertFalse(row.blocking)
            self.assertEqual(row.channel, q._ACCESS_CHANNEL)
            self.assertNotIn("items", row.label)

    def test_imported_type_is_evidence_for_parameters_only(self):
        source = f'''from sqlite3 import Connection as Database
Database.execute("{PAGE}")
def load(db: Database):
    return db.execute("{PAGE}")
'''
        rows = q._database_findings(source, ".py")
        self.assertEqual([r.line for r in rows], [4])

    def test_header_rebinding_invalidates_only_the_changed_client(self):
        for header in ("with (db := fake())", "for key in (db := fake()).items()",
                       "async with (db := fake())", "async for key in (db := fake()).items()"):
            source = f'''import sqlite3
async def load(db: sqlite3.Connection, other: sqlite3.Connection):
    {header}:
        db.execute("{PAGE}")
        other.execute("{SAMPLE}")
'''
            with self.subTest(header=header):
                self.assertEqual([r.line for r in q._database_findings(source, ".py")], [5])

    def test_dynamic_unexecuted_or_shadowed_queries_are_quiet(self):
        source = f'''import sqlite3, asyncpg
def run(db: sqlite3.Connection, other):
    sql = "{PAGE}"
    db.execute(sql)
    db.execute(f"{SAMPLE}{{suffix}}")
    db.execute("{PAGE}" + tail)
    db.execute("{PAGE.replace("10000", "1")}")
    other.execute("{PAGE}")
    db.fetch("{SAMPLE}")
    db = other
    db.execute("{PAGE}")
async def load(pool: asyncpg.Pool):
    pool.fetch("{PAGE}")
    await pool.query("{SAMPLE}")
def shadow(sqlite3):
    db = sqlite3.connect(path)
    db.execute("{PAGE}")
db = sqlite3.connect(path)
from vendor import *
db.execute("{PAGE}")
'''
        self.assertEqual(q._database_findings(source, ".py"), [])
