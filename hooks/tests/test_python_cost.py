"""AST-only, import-backed Python concurrency advice."""
import ast
import importlib.util
from pathlib import Path
import unittest


SOURCE = Path(__file__).resolve().parents[1] / "quality" / "python_cost.py"
SPEC = importlib.util.spec_from_file_location("python_cost", SOURCE)
COST = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(COST)


def scan(text):
    if not COST.candidate(text):
        return []
    rows = list(COST.findings(ast.parse(text)))
    for _, label in rows:
        if len(label) > 80 or not label.startswith("Python concurrency:"):
            raise AssertionError(label)
    return rows


class PythonCostTests(unittest.TestCase):
    def test_imports_alone_are_not_candidates(self):
        for source in ("import httpx", "from asyncio import gather", "import asyncpg",
                       "import asyncpg\nfor key in keys: pass", "import httpx\nimport asyncio\nasyncio.gather()"):
            self.assertFalse(COST.candidate(source))

    def test_gather_direct_item_calls(self):
        rows = scan("""from asyncio import gather as join
import asyncpg as pg
from httpx import AsyncClient as Client
async def load(db: pg.Pool, keys):
    await join(*(db.fetchrow("SELECT secret WHERE id=$1", key) for key in keys))
    async with Client() as web:
        return await join(*[web.get(f"/secret/{key.id}") for key in keys])
""")
        self.assertEqual([line for line, _ in rows], [5, 7])
        self.assertIn("DB", rows[0][1])
        self.assertIn("HTTP", rows[1][1])
        self.assertNotIn("secret", str(rows))

    def test_no_assumption_about_wrappers_or_unknown_clients(self):
        for work in ("db.fetch(sql, fixed) for key in keys", "cache.get(key) for key in keys",
                     "db.fetch(sql, key) for key in keys[:4]", "web.get(key) for key in [url]",
                     "limited(web.get(key)) for key in keys", "db.fetch(sql, key) for db in keys",
                     "db.fetch(sql, key) for key in keys if enabled(key)"):
            with self.subTest(work=work):
                self.assertEqual(scan(f"""import asyncio, asyncpg, httpx
async def run(db: asyncpg.Pool, web: httpx.AsyncClient, cache, keys):
    await asyncio.gather(*({work}))
"""), [])

    def test_nested_same_pool_explicit_and_implicit_checkout(self):
        rows = scan("""import asyncpg
async def load(other: asyncpg.Pool):
    pool = await asyncpg.create_pool(dsn)
    async with pool.acquire() as db:
        await db.fetch(sql)
        await other.fetch(sql)
        await pool.fetchval(sql)
        async with pool.acquire() as second:
            await second.execute(sql)
    await pool.fetch(sql)
""")
        self.assertEqual([line for line, _ in rows], [7, 8])
        for _, label in rows:
            self.assertIn("checkout", label)

    def test_unknown_rebound_released_and_deferred_are_quiet(self):
        for action in ("await pool.release(db)", "await cleanup(db)", "pool = other",
                       "if ready: pool = other", "if ready: await pool.release(db)"):
            with self.subTest(action=action):
                self.assertEqual(scan(f"""import asyncpg
async def run(pool: asyncpg.Pool):
    async with pool.acquire() as db:
        async def later():
            await pool.fetch(sql)
        {action}
        await pool.fetch(sql)
"""), [])

    def test_loop_creation_only_for_known_clients_and_pools(self):
        rows = scan("""from httpx import Client as HTTP
import asyncpg, httpx
async def load(keys):
    for key in keys:
        async with httpx.AsyncClient() as client:
            await client.get(key)
    for key in keys:
        pool = await asyncpg.create_pool(dsn)
        await pool.close()
    for key in keys:
        with HTTP(timeout=3) as client:
            client.get(key)
""")
        self.assertEqual([line for line, _ in rows], [5, 8, 11])
        for _, label in rows:
            self.assertIn("reuse", label)

    def test_variable_configuration_shadowing_and_early_exits(self):
        for body in ("web = httpx.AsyncClient(base_url=key)", "pool = await asyncpg.create_pool(key)",
                     "web = httpx.AsyncClient()\n        break", "return httpx.AsyncClient()",
                     "httpx = other\n        web = httpx.Client()", "pool = asyncpg.create_pool(dsn)",
                     "httpx.Client = fake\n        web = httpx.Client()"):
            with self.subTest(body=body):
                self.assertEqual(scan(f"""import httpx, asyncpg
async def load(keys):
    for key in keys:
        {body}
"""), [])
        self.assertEqual(scan("""import httpx
from . import asyncpg
async def load(keys, httpx):
    for key in keys:
        client = httpx.AsyncClient()
        pool = await asyncpg.create_pool(dsn)
"""), [])

    def test_checkout_owner_can_change_during_argument_evaluation(self):
        for action in ("await pool.fetch(sql, await pool.release(db))",
                       "async with pool.acquire(timeout=await release(db)): pass",
                       "async with asyncpg.create_pool(dsn) as pool: await pool.fetch(sql)"):
            with self.subTest(action=action):
                self.assertEqual(scan(f"""import asyncpg
async def run(pool: asyncpg.Pool):
    async with pool.acquire() as db:
        {action}
"""), [])

    def test_class_names_and_rebound_modules_do_not_identify_instances(self):
        self.assertEqual(scan("""import asyncio, asyncpg, httpx
async def run(keys):
    await asyncio.gather(*(httpx.AsyncClient.get(key) for key in keys))
    await asyncio.gather(*(asyncpg.Pool.fetch(sql, key) for key in keys))
    for key in keys:
        client = httpx.Client()
httpx = fake
"""), [])
