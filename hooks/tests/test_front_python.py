"""List front-removal advice needs a direct drain of a known list."""
import unittest

from test_code_quality import QUALITY as q
from test_python_cost import scan


QUEUE = """queue = list(items)
while queue:
    item = queue.pop(0)
    consume(item)
"""


class PythonFrontTests(unittest.TestCase):
    def test_list_drain_routes_to_advice_without_a_for_loop(self):
        rows = q._database_findings(QUEUE, ".py")
        self.assertEqual([row.line for row in rows], [3])
        self.assertEqual(rows[0].channel, q._FRONT_CHANNEL)
        self.assertFalse(rows[0].blocking)
        self.assertIn("deque", rows[0].label)

    def test_direct_pop_and_repeated_tail_copy(self):
        source = """def drain(pending: list[int]):
    while pending:
        consume(pending.pop(0))
    more = [item for item in items]
    while more:
        item = more[0]
        more = more[1:]
        consume(item)
"""
        self.assertEqual([line for line, _ in scan(source)], [3, 7])
        for removal in ("queue.pop(0)", "queue = queue[1:]"):
            self.assertEqual([line for line, _ in scan(f"queue = list(items)\nwhile queue: {removal}")], [2])

    def test_unknown_or_shadowed_receivers_and_other_removals(self):
        for source in (
            "while queue: queue.pop(0)",
            "queue = deque(items)\nwhile queue: queue.pop(0)",
            "def run(list):\n    queue = list(items)\n    while queue: queue.pop(0)",
            "def run(queue: list):\n    while queue: queue.pop(0)\nlist = custom",
            "queue = list(items)\nif flag: queue = custom\nwhile queue: queue.pop(0)",
            QUEUE.replace("while queue", "while ready"),
            QUEUE.replace("queue.pop", "other.pop"),
            QUEUE.replace("pop(0)", "pop()"),
            QUEUE.replace("pop(0)", "pop(False)"),
            QUEUE.replace("pop(0)", "pop(index)"),
            QUEUE.replace("item =", "queue ="),
            QUEUE.replace("consume(item)", "queue.clear()"),
            QUEUE.replace("consume(item)", "if stop: break"),
            QUEUE.replace("consume(item)", "raise Error"),
            QUEUE.replace("consume(item)", "yield item"),
            "queue = list(items)\nwhile queue: queue = other[1:]",
            "queue = list(items)\nwhile queue: queue = queue[1:5]",
        ):
            with self.subTest(source=source):
                self.assertEqual(scan(source), [])
