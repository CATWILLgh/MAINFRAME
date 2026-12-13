"""Exact duplicate Python bodies need distinct, comparable definitions."""
import ast
from textwrap import indent
import unittest

from test_python_structure import STRUCTURE


BODY = '''clean = value.strip().lower()
if not clean:
    raise ValueError("empty")
parts = clean.split("-")
prefix = parts[0].strip()
return prefix + ":" + str(len(parts))
'''


def pair(body=BODY, *, method=False):
    parameter = "self, value" if method else "value"
    return "".join(f"def {name}({parameter}):\n" + indent(body, "    ") for name in ("left", "right"))


def scan(source):
    return STRUCTURE.clone_pair(ast.parse(source))


class PythonCloneTests(unittest.TestCase):
    def test_exact_body_ignores_positions_comments_and_definition_name(self):
        source = pair().replace("def right", "# next\ndef right").replace('"-"', "'-'", 1)
        tree = ast.parse(source + pair().replace("left", "third").replace("right", "fourth"))
        original = ast.dump(tree, include_attributes=True)
        self.assertEqual(STRUCTURE.clone_pair(tree), (1, 9))
        self.assertEqual(ast.dump(tree, include_attributes=True), original)

    def test_plain_methods_match_only_inside_the_same_class(self):
        methods = pair(method=True)
        source = "class Service:\n" + indent(methods, "    ")
        self.assertEqual(scan(source), (2, 9))
        self.assertIsNone(scan(source.replace("    def right", "class Other:\n    def right")))
        for owner in ("TestService", "ServiceTests", "Service(Base)", "Service(metaclass=Meta)"):
            self.assertIsNone(scan(source.replace("Service", owner)))
        self.assertIsNone(scan("@register\n" + source))
        self.assertIsNone(scan(source.replace("    def right", "    @abstractmethod\n    def right")))
        self.assertIsNone(scan(source + "class Service: pass"))

    def test_skip_large_and_inert_bodies_without_hiding_a_later_pair(self):
        long_body = pair("value += 1\n" * 250 + BODY).replace("left", "long1").replace("right", "long2")
        self.assertIsNone(scan(long_body))
        first = long_body.count("\n") + 1
        self.assertEqual(scan(long_body + pair()), (first, first + 7))
        self.assertIsNone(scan(pair('"Doc"\n' + "print(value)\n" * 20 + "return value\n")))

    def test_tiny_repeated_or_ambiguous_bodies_are_quiet(self):
        for source in (
            pair("x = value + 1\nreturn x\n"),
            pair("value += 1\n" * 20 + "return value\n"),
            pair("print(value)\n" * 20),
            pair("pass\n" * 100),
            pair().replace('"empty"', '"different"', 1),
            pair().replace("value.strip", "other.strip", 1),
            pair().replace("def right", "async def right"),
            pair().replace("def right", "def left"),
            pair() + "def left(value): pass",
            pair().replace("def left", "def __init__"),
            pair().replace("def left", "def test_left"),
            "@cached\n" + pair(),
            pair("def local(): pass\n" + BODY),
            pair("class Local: pass\n" + BODY),
            "def outer():\n" + indent(pair(), "    "),
            "class Root:\n    class Local:\n" + indent(pair(method=True), "        "),
        ):
            with self.subTest(source=source[:90]):
                self.assertIsNone(scan(source))
