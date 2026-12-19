"""Conservative class review signals and shared component boundaries."""
import ast
import importlib.util
from pathlib import Path
import unittest


SOURCE = Path(__file__).resolve().parents[1] / "quality" / "python_structure.py"
SPEC = importlib.util.spec_from_file_location("python_structure", SOURCE)
STRUCTURE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(STRUCTURE)


def example(left=4, right=4):
    return "class PrivateService:\n" + "".join(
        f"    def run{i}(self, item):\n        self.{field} += item\n        return self.{field}\n"
        for i, field in enumerate(["first"] * left + ["second"] * right)
    )


def scan(text):
    return list(STRUCTURE.findings(ast.parse(text)))


class GroupTests(unittest.TestCase):
    def test_components_and_transitive_links(self):
        methods = {str(i): {"a" if i < 4 else "b"} for i in range(8)}
        self.assertTrue(STRUCTURE.split_groups(methods))
        self.assertFalse(STRUCTURE.split_groups(methods, set(methods) - {"4"}))
        self.assertFalse(STRUCTURE.split_groups({**methods, "7": set()}))
        self.assertFalse(STRUCTURE.split_groups({**methods, "glue": {"1", "5"}}, set(methods)))
        self.assertFalse(STRUCTURE.split_groups({**methods, "1": {"a", "aux"}, "5": {"b", "aux"}}))
        self.assertTrue(STRUCTURE.split_groups(methods))

    def test_call_only_cycles_are_not_field_groups(self):
        methods = {str(i): {str(i ^ 1), str(i ^ 2)} for i in range(8)}
        self.assertFalse(STRUCTURE.split_groups(methods))
        self.assertFalse(STRUCTURE.split_groups({str(i): {f"field{i}"} for i in range(8)}))


class PythonStructureTests(unittest.TestCase):
    def test_one_private_signal_per_class_at_class_line(self):
        source = example(3, 5).replace("def run0", "async def run0")
        rows = scan(source + example().replace("PrivateService", "SecondService"))
        self.assertEqual([line for line, _ in rows], [1, 26])
        for _, label in rows:
            self.assertLessEqual(len(label), 80)
            self.assertTrue(label.startswith("Python structure:"))
            self.assertNotIn("Service", label)
            self.assertNotIn("first", label)

    def test_constructor_setup_does_not_merge_independent_behaviors(self):
        source = example() + "    def __init__(self):\n        self.first = self.second = 0\n"
        self.assertEqual(len(scan(source)), 1)

    def test_shared_fields_and_direct_or_transitive_calls_bridge_groups(self):
        for bridge in (
            "    def report(self): return self.first + self.second",
            "    def report(self): return self.run1(0) + self.run5(0)",
            "    def report(self): return self.first + self.helper()\n    def helper(self): return self.second",
            "    @property\n    def summary(self): return self.first + self.second",
        ):
            with self.subTest(bridge=bridge):
                self.assertEqual(scan(example() + bridge), [])
        self.assertEqual(scan(example().replace("return self.first", "return self.run5(0)", 1)), [])

    def test_no_claim_from_size_accessors_tests_or_uncertain_bindings(self):
        for text in (
            example(3, 4), example(2, 6), example(8, 0),
            example().replace("        return self.first", ""),
            example().replace("self.first += item", '"getter"'),
            example().replace("self.first += item", "self.first = item"),
            example().replace("self.first += item", "value = self.first").replace("return self.first", "return value"),
            example().replace("class PrivateService", "class TestPrivateService"),
            example().replace("class PrivateService", "class PrivateService(unittest.TestCase)"),
            example().replace("def run", "def test_run"),
            example().replace("def run", "@staticmethod\n    def run"),
            example().replace("def run", "@property\n    def run"),
            example().replace("def run7", "def run6"),
            example().replace("self.first += item", "self = item"),
            example().replace("return self.first", "return getattr(self, item)", 1),
            example().replace("self.first += item", "def work(): self.first += item"),
        ):
            with self.subTest(source=text[:100]):
                self.assertEqual(scan(text), [])
