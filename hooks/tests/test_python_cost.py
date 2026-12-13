"""AST-only, Python resource and resilience advice."""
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
        if len(label) > 80 or not label.startswith(("Python concurrency:", "Python CPU:", "Python memory:",
                                                    "Python resilience:", "Python dispatch:")):
            raise AssertionError(label)
    return rows


class PythonCostTests(unittest.TestCase):
    def test_imports_alone_are_not_candidates(self):
        for source in ("out = []\nfor i in items: out.append(i + 1)", "import httpx", "from asyncio import gather", "import asyncpg",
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

    def test_scans_repeat_on_the_list_being_traversed(self):
        rows = scan("""def run(items: list[int]):
    for item in items:
        position = items.index(item)
    values = list(items)
    for value in values:
        total = values.count(value)
    keys = [x.key for x in items]
    for key in keys:
        total = keys.count(key)
""")
        self.assertEqual([line for line, _ in rows], [3, 6, 9])
        self.assertTrue(all(label.startswith("Python CPU:") for _, label in rows))
        self.assertIn("first", rows[0][1])
        self.assertIn("count", rows[1][1])

    def test_append_then_sort_only_when_intermediate_order_is_unused(self):
        rows = scan("""result = []
for item in items:
    result.append(item)
    result.sort()
""")
        self.assertEqual([line for line, _ in rows], [4])
        self.assertTrue(rows[0][1].startswith("Python CPU:"))
        self.assertIn("sort", rows[0][1])
        for extra in ("    break", "    use(result)", "    result.pop()", "    result = []"):
            self.assertEqual(scan(f"result = []\nfor x in xs:\n    result.append(x)\n    result.sort()\n{extra}"), [])

    def test_no_list_claim_for_unknown_shadowed_or_changed_inputs(self):
        for source in (
            "for x in items: n = items.count(x)",
            "items = [1]\nfor x in items: n = items.index(x)",
            "def f(list):\n    items = list(data)\n    for x in items: n = items.index(x)",
            "def f(items: list):\n    for x in items: n = items.index(x)\nlist = Custom",
            "items = list(data)\nitems = other\nfor x in items: n = items.count(x)",
            "items = list(data)\nfor x in keys: n = items.count(x)",
            "items = list(data)\nfor x in items: n = items.index(x, 0, 3)",
            "items = list(data)\nfor x in items: n = items.index(x); break",
            "items = list(data)\nfor x in items: x = other; n = items.index(x)",
            "items = list(data)\nfor x in items: items = items.index(x)",
            "for x in data: result.append(x); result.sort()",
            "result = []\nfor x in data: result.append(x); other.sort()",
            "result = []\nfor x in data: result.append(x); result.sort(key=func)",
        ):
            with self.subTest(source=source):
                self.assertEqual(scan(source), [])

    def test_full_materialization_before_direct_iteration(self):
        rows = scan("""from sqlite3 import Cursor as Rows
def dump(cur: Rows):
    for row in cur.fetchall():
        process(row)
with open(path, "r", encoding="utf-8") as src:
    for line in src.readlines():
        process(line)
out = []
for item in items:
    out = out + [item]
""")
        self.assertEqual([line for line, _ in rows], [3, 6, 10])
        self.assertTrue(all(label.startswith("Python memory:") for _, label in rows))
        for (_, label), token in zip(rows, ("cursor", "file", "copy")):
            self.assertIn(token, label)

    def test_bounded_reads_transforms_shadowing_and_cursor_reuse(self):
        for source in (
            "for line in src.readlines(): use(line)",
            "with open(path) as src: data = src.readlines()",
            "with open(path) as src:\n    for line in src.readlines(4096): use(line)",
            "with open(path) as src:\n    for line in src.readlines(): src.seek(0)",
            "with open(path) as src:\n    for line in src.readlines(): break",
            "def f(open):\n    with open(path) as src:\n        for line in src.readlines(): use(line)",
            "with open(path, 'w') as src:\n    for line in src.readlines(): use(line)",
            "import sqlite3\ndef f(cur):\n    for row in cur.fetchall(): use(row)",
            "import sqlite3\ndef f(cur: sqlite3.Cursor):\n    for row in cur.fetchmany(20): use(row)",
            "import sqlite3\ndef f(cur: sqlite3.Cursor):\n    for row in cur.fetchall(): cur.execute(sql)",
            "import sqlite3\ndef f(cur: sqlite3.Cursor):\n    cur.execute('SELECT 1 LIMIT 1')\n    for row in cur.fetchall(): use(row)",
            "out = []\nfor x in values: out += [x]",
            "out = []\nfor x in values: out = other + [x]",
            "out = []\nfor x in values: out = out + [x]; break",
            "out = []\nalias = out\nfor x in values: out = out + [x]",
            "for x in values: out = out + [x]",
        ):
            with self.subTest(source=source):
                self.assertEqual(scan(source), [])

    def test_explicit_timeout_none_on_direct_http_calls(self):
        rows = scan("""from requests import get as send
import httpx
send(url, timeout=None)
httpx.post(url, timeout=None)
client = httpx.Client(timeout=None)
async def run(web: httpx.AsyncClient):
    await web.get(url, timeout=None)
""")
        self.assertEqual([line for line, _ in rows], [3, 4, 5, 7])
        self.assertTrue(all(label.startswith("Python resilience:") and "timeout" in label for _, label in rows))
        self.assertEqual(scan("""import requests, httpx
requests.get(url)
httpx.get(url, timeout=budget)
httpx.get(url, timeout=10)
other.get(url, timeout=None)
def run(httpx):
    httpx.get(url, timeout=None)
requests = fake
requests.get(url, timeout=None)
"""), [])

    def test_disabled_default_on_managed_httpx_clients(self):
        rows = scan("""import httpx
with httpx.Client(timeout=None) as client:
    use(client)
async def run():
    async with httpx.AsyncClient(timeout=None) as web:
        await work(web)
""")
        self.assertEqual([line for line, _ in rows], [2, 5])

    def test_cancelled_error_after_direct_await(self):
        for handler in ("pass", "return", "return None"):
            rows = scan(f"""from asyncio import CancelledError as Cancelled
async def run():
    try: await work()
    except Cancelled: {handler}
""")
            self.assertEqual([line for line, _ in rows], [4])
            self.assertIn("cancellation", rows[0][1])
        for operation, handler in (("job", "pass"), ("work()", "raise"), ("work()", "cleanup(); raise"),
                                   ("work()", "asyncio.current_task().uncancel()")):
            self.assertEqual(scan(f"""import asyncio
async def run():
    try: await {operation}
    except asyncio.CancelledError: {handler}
"""), [])

    def test_immediate_retry_requires_matching_network_exception(self):
        source = """import requests as api
def load():
    while True:
        try: return api.get(url, timeout=2)
        except api.Timeout: continue
"""
        rows = scan(source)
        self.assertEqual([line for line, _ in rows], [5])
        self.assertIn("retr", rows[0][1])
        for old, new in (("continue", "sleep(delay); continue"), ("continue", "raise"),
                         ("True", "budget.remaining()"), ("api.Timeout", "Exception"),
                         ("api.get", "cache.get"), ("api.get(url", "api.get(next(urls)")):
            with self.subTest(new=new):
                self.assertEqual(scan(source.replace(old, new)), [])
        self.assertEqual(scan(source + "        finally: sleep(delay)\n"), [])

    def test_gate_constructed_for_each_http_send(self):
        rows = scan("""from aiolimiter import AsyncLimiter as Limit
import asyncio, httpx
async def run(web: httpx.AsyncClient, url):
    async with asyncio.Semaphore(3):
        return await web.get(url)
async def batch(web: httpx.AsyncClient, urls):
    for url in urls:
        async with Limit(3, 10):
            await web.post(url)
async def other(web: httpx.AsyncClient, url):
    gate = asyncio.BoundedSemaphore(2)
    async with gate:
        return await web.get(url)
""")
        self.assertEqual([line for line, _ in rows], [4, 8, 12])
        self.assertTrue(all(label.startswith("Python dispatch:") for _, label in rows))

    def test_shared_or_unknown_gate_and_unrelated_work_are_quiet(self):
        for gate in ("shared", "policy(url)", "asyncio.Semaphore(0)", "asyncio.Semaphore(limit)"):
            self.assertEqual(scan(f"""import asyncio, httpx
async def run(web: httpx.AsyncClient, urls):
    shared = asyncio.Semaphore(2)
    for url in urls:
        async with {gate}: await web.get(url)
"""), [])
        self.assertEqual(scan("""import asyncio, httpx
async def run(web: httpx.AsyncClient, cache, urls):
    async with asyncio.Semaphore(2): await cache.get(url)
    async with asyncio.Semaphore(2): await limited(web.get(url))
    for web in urls:
        async with asyncio.Semaphore(2): await web.get(url)
"""), [])

    def test_http_tasks_scheduled_before_limiter(self):
        source = """import asyncio, httpx
async def run(web: httpx.AsyncClient, urls, gate: asyncio.Semaphore):
    tasks = [asyncio.create_task(web.get(url)) for url in urls]
    async with gate:
        return await asyncio.gather(*tasks)
"""
        rows = scan(source)
        self.assertEqual([line for line, _ in rows], [3])
        self.assertIn("before", rows[0][1])
        local = source.replace(", gate: asyncio.Semaphore", "").replace(
            "    tasks =", "    gate = asyncio.Semaphore(2)\n    tasks =")
        self.assertEqual([line for line, _ in scan(local)], [4])
        for old, new in (("asyncio.create_task(web.get(url))", "web.get(url)"),
                         ("gate: asyncio.Semaphore", "gate"), ("*tasks", "*other"),
                         ("for url", "for web"), ("web.get(url)", "work(url)")):
            with self.subTest(new=new):
                self.assertEqual(scan(source.replace(old, new)), [])

    def test_plain_methods_resolve_module_names_independently_of_class_body(self):
        source = """import requests, httpx
class Worker:
    requests = fake
    def load(self, url):
        return requests.get(url, timeout=None)
    async def fetch(self, web: httpx.AsyncClient, url):
        return await web.get(url, timeout=None)
    def local(self, requests, url):
        return requests.get(url, timeout=None)
"""
        self.assertEqual([line for line, _ in scan(source)], [5, 7])
        self.assertEqual(scan(source + "requests = vendor\nhttpx = vendor\n"), [])
        self.assertEqual(scan("""class Worker:
    import requests
    def load(self, url):
        return requests.get(url, timeout=None)
"""), [])
        self.assertEqual(scan("""import httpx
class Worker:
    httpx = other
    async def fetch(self, web: httpx.AsyncClient, url):
        return await web.get(url, timeout=None)
"""), [])

    def test_deferred_closures_use_final_enclosing_bindings(self):
        for later in ("requests = vendor", "import vendor as requests", "from vendor import requests",
                      "class requests: pass", "def requests(): pass"):
            with self.subTest(later=later):
                self.assertEqual(scan(f"""import requests
def build(vendor):
    def send(url): return requests.get(url, timeout=None)
    class Worker:
        def run(self, url): return requests.get(url, timeout=None)
    {later}
    return send, Worker
"""), [])
        source = """import requests
def build(requests):
    def shadowed(url): return requests.get(url, timeout=None)
    def local(url):
        import requests
        return requests.get(url, timeout=None)
    return shadowed, local
def stable():
    def send(url): return requests.get(url, timeout=None)
    def other(requests): return requests
    return send
"""
        self.assertEqual([line for line, _ in scan(source)], [6, 9])
