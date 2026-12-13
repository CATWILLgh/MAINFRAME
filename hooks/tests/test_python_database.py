"""Small import-aware Python database and lock advisories."""
import ast
import unittest
from unittest.mock import patch

from test_code_quality import QUALITY as q


READ = 'db.execute("SELECT name FROM customers WHERE id = ?", (key,)).fetchone()'
HEADER = 'import sqlite3 as sql\ndef load(db: sql.Connection, key, keys):\n'


def scan(text):
    rows = q._database_findings(text, ".py")
    for row in rows:
        if row.blocking or len(row.label) > 80 or "customers" in row.label:
            raise AssertionError(row)
    return [(row.line, row.label.split(":")[0]) for row in rows]


class PythonDatabaseTests(unittest.TestCase):
    def test_incomplete_or_oversized_snapshot_is_unavailable(self):
        for source in ("import sqlite3\nsqlite3.connect(", "import sqlite3\nsqlite3.connect(path)\n#" + "x" * 128_000,
                       "import sqlite3\nsqlite3.connect(path)\n" + "\n" * 8_000):
            with self.assertRaises(ValueError):
                scan(source)

    def test_import_only_skips_large_irrelevant_file(self):
        self.assertEqual(scan("import sqlite3\n#" + "x" * 200_000), [])

    def test_dropped_connections_and_checkouts(self):
        text = """import sqlite3 as sql
from psycopg import connect as open_db
import asyncpg
async def work(pool: asyncpg.Pool):
    sql.connect(path)
    _ = open_db(dsn)
    await asyncpg.connect(dsn)
    await pool.acquire()
    async with pool.acquire() as db:
        return await db.fetchval("SELECT 1")
"""
        self.assertEqual(scan(text), [(i, "Python DB resource") for i in range(5, 9)])

    def test_transfers_managed_resources_and_shadowed_imports(self):
        text = """from sqlite3 import connect as start
import psycopg
import asyncpg
from . import sqlite3
def f(psycopg, pool):
    psycopg.connect(dsn)
    pool.acquire()
    sqlite3.connect(path)
    _ = start(path)
    _.close()
    return start(path)
async def g():
    asyncpg.connect(dsn)
    with psycopg.connect(dsn) as db:
        db.execute("SELECT 1")
    start = fake
    start(path)
"""
        self.assertEqual(scan(text), [])

    def test_keyed_reads_prioritize_loop_over_adjacent(self):
        text = HEADER + f"""    first = {READ}
    other = {READ}
    for key in keys:
        first = {READ}
        other = {READ}
"""
        self.assertEqual(scan(text), [
            (4, "Python DB repeat"), (6, "Python DB per-item"), (7, "Python DB per-item")])

    def test_connection_cursor_and_pool_provenance(self):
        text = """import psycopg as pg
import asyncpg
def sync(keys):
    with pg.connect(dsn) as db, db.cursor() as cur:
        for key in keys:
            cur.execute("SELECT name FROM customers WHERE tenant=%s AND id=%s", (tenant, key.id))
async def job(keys):
    pool = await asyncpg.create_pool(dsn)
    async with pool.acquire() as db:
        for key in keys:
            value = await db.fetchrow("SELECT name FROM customers WHERE id=$1", key)
"""
        self.assertEqual(scan(text), [(6, "Python DB per-item"), (11, "Python DB per-item")])

    def test_no_assumption_of_stable_inputs_or_repeated_work(self):
        for body in [
            f'    key = {READ}\n    result = {READ}',
            f'    a = {READ}\n    db.commit()\n    b = {READ}',
            f'    a = {READ}\n    b = {READ.replace("key", "other")}',
            f'    a = {READ}\n    b = {READ}'.replace("key", "next(keys)"),
            f'    for key in keys:\n        {READ}\n        break',
            f'    for key in keys:\n        return {READ}',
            f'    for key in keys:\n        key = fixed\n        {READ}',
            f'    for key in keys:\n        import key\n        {READ.replace("(key,", "(key.id,")}',
            f'    for key in keys:\n        db = other\n        {READ}',
            f'    for key in keys:\n        with other() as key:\n            {READ}',
            f'    for key in keys:\n        with other() as (db, tx):\n            {READ}',
            f'    for key in keys:\n        if (key := override):\n            {READ}',
            '    if test:\n        import fake as sql\n    sql.connect(path)',
            f'    for db in keys:\n        {READ.replace("key", "db")}',
            f'    for item in keys:\n        {READ}',
            f'    for key in keys:\n        def later():\n            {READ}',
            f'    for key in [first]:\n        {READ}',
            f'    for key in keys:\n        {READ.replace("?", "? FOR UPDATE")}',
            f'    for key in keys:\n        {READ.replace("?", "? LIMIT 1 OFFSET 2")}',
            f'    for key in keys:\n        {READ.replace("= ?", "IN (?)")}',
            f'    for key in keys:\n        {READ.replace("db.", "cache.")}',
        ]:
            with self.subTest(body=body):
                self.assertEqual(scan(HEADER + body), [])

    def test_waits_are_scoped_to_explicit_holds(self):
        text = """import threading, asyncio, asyncpg, psycopg
from requests import get as send
from time import sleep
guard = threading.RLock()
async def job(db: asyncpg.Connection, lock: asyncio.Lock):
    async with db.transaction():
        await asyncio.sleep(1)
    async with lock:
        send(url)
    await asyncio.sleep(1)
def sync():
    with psycopg.connect(dsn) as db:
        send(url)
        with db.transaction():
            sleep(1)
    with guard:
        response = send(url)
    send(url)
"""
        self.assertEqual(scan(text), [(i, "Python DB wait") for i in (7, 9, 15, 17)])

    def test_ambiguous_holds_and_deferred_waits_are_quiet(self):
        text = """import asyncio, requests, time
async def job(db, guard: asyncio.Lock):
    async with db.transaction():
        requests.get(url)
    async with guard:
        await asyncio.sleep(0)
        time.sleep(0.001)
        asyncio.sleep(3)
        callback = lambda: requests.get(url)
        def later():
            time.sleep(2)
        if done:
            guard.release()
        requests.get(url)
async def other(guard: asyncio.Lock, requests):
    async with guard:
        requests.get(url)
"""
        self.assertEqual(scan(text), [])

    def test_no_wait_claim_after_possible_release_or_rename(self):
        for prelude in ("released = lock.release()", "unlock = lock.release",
                        "cleanup(lock)", "cleanup(lock=lock)", "other = lock\n        other.release()"):
            text = f"""import time, threading
def worker(lock: threading.Lock):
    with lock:
        {prelude}
        time.sleep(2)
"""
            with self.subTest(prelude=prelude):
                self.assertEqual(scan(text), [])

    def test_wait_arguments_can_release_a_hold(self):
        text = """import requests, threading
def worker(lock: threading.Lock):
    with lock:
        try:
            requests.get(lock.release() or url)
        finally:
            lock.acquire()
    with lock:
        requests.get(build_and_release(lock))
"""
        self.assertEqual(scan(text), [])

    def test_late_module_rebinding_drops_function_assumptions_only(self):
        for later in ("sqlite3 = vendor", "import other as sqlite3", "if fake: sqlite3 = vendor",
                      "class sqlite3: pass", "sqlite3.connect = custom"):
            with self.subTest(later=later):
                source = f"""import sqlite3
sqlite3.connect(path)
def open(path):
    sqlite3.connect(path)
class Worker:
    def open(self, path): sqlite3.connect(path)
{later}
"""
                self.assertEqual(scan(source), [(2, "Python DB resource")])

    def test_class_namespace_is_not_the_method_global_scope(self):
        self.assertEqual(scan("""import sqlite3
class Worker:
    sqlite3 = other
    import psycopg
    def save(self, path):
        sqlite3.connect(path)
        psycopg.connect(path)
"""), [(6, "Python DB resource")])

    def test_cost_only_skips_database_walk_and_still_checks_limits(self):
        db = q._database_module("python")
        text = "import sqlite3\nsqlite3.connect(path)\nout = []\nfor x in values: out = out + [x]"
        cost = q._cost_module(text, ".py")
        with patch.object(db, "_block", side_effect=AssertionError("unexpected DB walk")):
            rows = list(db.findings(text, cost, database=False))
            self.assertEqual([(is_cost, line) for is_cost, line, _ in rows], [(True, 4)])
            with self.assertRaises(ValueError):
                list(db.findings(text + "\n#" + "x" * 128_000, cost, database=False))
        self.assertEqual([(is_cost, line) for is_cost, line, _ in db.findings(text)], [(False, 2)])

    def test_only_relevant_imports_survive_for_child_scopes(self):
        db = q._database_module("python")
        text = """import sqlite3 as sql, vendor as sql
from fake import adapter
import postgres as custom
from psycopg2.extensions import cursor as cur
import time, threading
from . import requests
"""
        names = {}
        self.assertEqual(list(db._block(ast.parse(text).body, names, True)), [])
        self.assertEqual(names, {"cur": "psycopg2.extensions.cursor", "time": "time", "threading": "threading"})
        self.assertEqual(scan(text + "sql.connect(path)\n"), [])

    def test_deferred_closures_use_final_enclosing_bindings(self):
        for later in ("sqlite3 = vendor", "import vendor as sqlite3", "from vendor import sqlite3",
                      "class sqlite3: pass", "def sqlite3(): pass"):
            with self.subTest(later=later):
                self.assertEqual(scan(f"""import sqlite3
def build(vendor):
    def load(path): sqlite3.connect(path)
    class Worker:
        def read(self, path): sqlite3.connect(path)
    {later}
    return load, Worker
"""), [])
        source = """import sqlite3
def build(sqlite3):
    def shadowed(path): sqlite3.connect(path)
    def local(path):
        import sqlite3
        sqlite3.connect(path)
    return shadowed, local
def stable():
    def load(path): sqlite3.connect(path)
    def other(sqlite3): return sqlite3
    return load
"""
        self.assertEqual(scan(source), [(6, "Python DB resource"), (9, "Python DB resource")])
