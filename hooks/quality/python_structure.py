"""Conservative connected-component review for plain Python classes."""
import ast
from collections import defaultdict


_METHOD = (ast.FunctionDef, ast.AsyncFunctionDef)
_MIN_METHODS = 8
_MIN_GROUP = 3


def split_groups(methods: dict[str, set[str]], substantive: set[str] | None = None) -> bool:
    """Connect methods through member references, including bridge-only helpers.

    Keys are method names and values are referenced fields or methods on the
    same receiver. Using fields as graph nodes avoids quadratic pair checks.
    """
    if len(methods) < _MIN_METHODS:
        return False
    counted = {name for name, refs in methods.items()
               if refs and (substantive is None or name in substantive)}
    if len(counted) < _MIN_METHODS:
        return False

    graph = defaultdict(set)
    for name, refs in methods.items():
        for member in refs:
            graph[name].add(member)
            graph[member].add(name)

    seen = set()
    groups = 0
    for start in counted:
        if start in seen:
            continue
        pending = [start]
        size = 0
        has_field = False
        while pending:
            node = pending.pop()
            if node in seen:
                continue
            seen.add(node)
            size += node in counted
            has_field |= node not in methods
            pending.extend(graph[node])
        if size >= _MIN_GROUP and has_field:
            groups += 1
            if groups == 2:
                return True
    return False


def _members(method, names):
    """Stop on ambiguous receiver use instead of guessing at hidden links."""
    positional = method.args.posonlyargs or method.args.args
    if not positional or positional[0].arg != "self":
        return None
    refs = set()
    pending = method.body.copy()
    while pending:
        node = pending.pop()
        if isinstance(node, (*_METHOD, ast.ClassDef, ast.Lambda)):
            return None
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "self":
            # Initializing all fields is not itself shared behavior.
            if method.name != "__init__" or not isinstance(node.ctx, ast.Store):
                refs.add(node.attr)
            continue
        if isinstance(node, ast.Name) and node.id == "self":
            return None  # Passed around, rebound or inspected dynamically.
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            receiver = node.func.value
            if isinstance(receiver, ast.Name) and receiver.id == "self" and node.func.attr not in names:
                return None
        pending.extend(ast.iter_child_nodes(node))
    return refs


def _substantive(method):
    if method.decorator_list or method.name.startswith("__"):
        return False
    body = method.body[1:] if ast.get_docstring(method, clean=False) is not None else method.body
    if len(body) < 2:
        return False
    return any(not isinstance(stmt, (ast.Assign, ast.AnnAssign, ast.Return))
               or not isinstance(stmt.value, (ast.Name, ast.Attribute, ast.Constant, type(None)))
               for stmt in body)


def _split_class(cls):
    if (cls.bases or cls.keywords or cls.decorator_list or cls.name.startswith("Test")
            or cls.name.endswith(("Test", "Tests", "TestCase"))):
        return False
    methods = [stmt for stmt in cls.body if isinstance(stmt, _METHOD)]
    if len(methods) < _MIN_METHODS:
        return False
    names = {method.name for method in methods}
    if len(names) != len(methods) or any(name.startswith("test_") for name in names):
        return False

    substantive = {method.name for method in methods if _substantive(method)}
    if len(substantive) < _MIN_METHODS:
        return False
    references = {}
    for method in methods:
        members = _members(method, names)
        if members is None:
            return False
        references[method.name] = members
    return split_groups(references, substantive)


def findings(tree: ast.Module):
    for stmt in tree.body:
        if isinstance(stmt, ast.ClassDef) and _split_class(stmt):
            yield stmt.lineno, "Python structure: review class boundaries for disconnected method groups"
