"""Python list costs, direct I/O fan-out, repeated construction and overlapping checkouts."""
import ast
from collections import Counter


_LIST = "builtins.list"
_EMPTY = "empty list"
_POOL = "asyncpg.Pool"
_CLIENT = "httpx.AsyncClient"
_CONNECTION = "asyncpg.Connection"
_QUERIES = {"fetch", "fetchrow", "fetchval", "execute", "executemany"}
_REQUESTS = {"get", "post", "put", "patch", "delete", "head", "request"}
_CLIENTS = {"httpx.Client", _CLIENT}
_ASYNC_CONTEXTS = {_CLIENT: _CLIENT, "asyncpg.create_pool": _POOL}
_CHECKOUT = "Python concurrency: check pool capacity before a second checkout"
_REUSE = "Python concurrency: check if isolation permits client or pool reuse"
_FUNCTION = (ast.FunctionDef, ast.AsyncFunctionDef)


def candidate(text):
    if "asyncpg" in text and "acquire" in text:
        return True
    if "for" not in text:
        return False
    if ".append" in text and ".sort" in text:
        return True
    if ("list" in text or "[" in text) and (".index" in text or ".count" in text):
        return True
    return (("httpx" in text or "asyncpg" in text)
            and any(marker in text for marker in ("gather", "Client", "create_pool")))


def _path(expr, imports):
    if isinstance(expr, ast.Name):
        return imports.get(expr.id)
    if isinstance(expr, ast.Attribute) and isinstance(expr.value, ast.Name):
        return f"{imports.get(expr.value.id)}.{expr.attr}"
    return None


def _receiver(call):
    if isinstance(call.func, ast.Attribute) and isinstance(call.func.value, ast.Name):
        return call.func.value.id


def _item(expr, key):
    if isinstance(expr, ast.JoinedStr):
        return any(_item(part.value, key) for part in expr.values if isinstance(part, ast.FormattedValue))
    if isinstance(expr, ast.Attribute):
        expr = expr.value
    return isinstance(expr, ast.Name) and expr.id == key


def _gather(call, objects):
    for arg in call.args:
        if not isinstance(arg, ast.Starred) or not isinstance(arg.value, (ast.ListComp, ast.GeneratorExp)):
            continue
        comp = arg.value
        if len(comp.generators) != 1 or not isinstance(comp.elt, ast.Call):
            continue
        loop = comp.generators[0]
        if (loop.ifs or loop.is_async or not isinstance(loop.iter, ast.Name)
                or not isinstance(loop.target, ast.Name)):
            continue
        work, key = comp.elt, loop.target.id
        name = _receiver(work)
        if not name or name == key or not any(_item(value, key) for value in work.args):
            continue
        kind = objects.get(name)
        if kind in {_POOL, _CONNECTION} and work.func.attr in _QUERIES:
            yield work.lineno, "Python concurrency: check DB capacity before gathering per-item queries"
        if kind == _CLIENT and work.func.attr in _REQUESTS:
            yield work.lineno, "Python concurrency: check HTTP limits before gathering per-item requests"


def _changes(stmt):
    """Forget possible rebindings across control flow we do not follow."""
    for node in ast.walk(stmt):
        if isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
            yield node.id
        elif (isinstance(node, ast.Attribute) and not isinstance(node.ctx, ast.Load)
              and isinstance(node.value, ast.Name)):
            yield node.value.id
        elif isinstance(node, ast.alias):
            yield node.asname or node.name.split(".")[0]
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            yield node.name
        elif isinstance(node, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)):
            yield node.name


def _creation(expr, imports, valid, bound):
    if not isinstance(expr, ast.Call):
        return
    factory = _path(expr.func, imports)
    if factory not in valid:
        return
    values = [*expr.args, *(kw.value for kw in expr.keywords)]
    if all(isinstance(v, ast.Constant) or isinstance(v, ast.Name) and v.id not in bound for v in values):
        yield expr.lineno, _REUSE


def _list_loop(stmt, objects, bound):
    """Match complete loop bodies to exclude early exits and intermediate use."""
    first = stmt.body[0]
    if not isinstance(first, (ast.Assign, ast.Expr)) or not isinstance(first.value, ast.Call):
        return
    call = first.value
    name = _receiver(call)
    if not name or name in bound or len(call.args) != 1 or call.keywords:
        return
    if not isinstance(call.args[0], ast.Name) or call.args[0].id != stmt.target.id:
        return
    method = call.func.attr
    if len(stmt.body) == 1 and name == stmt.iter.id and objects.get(name) == _LIST:
        if isinstance(first, ast.Assign) and not all(isinstance(t, ast.Name) for t in first.targets):
            return
        if method == "index":
            yield call.lineno, "Python CPU: avoid repeated list scans while preserving first matches"
        if method == "count":
            yield call.lineno, "Python CPU: consider computing counts once for this list"
    elif (len(stmt.body) == 2 and isinstance(first, ast.Expr) and method == "append"
          and name != stmt.iter.id and objects.get(name) == _EMPTY):
        last = stmt.body[1]
        if (isinstance(last, ast.Expr) and isinstance(last.value, ast.Call)
                and _receiver(last.value) == name and last.value.func.attr == "sort"
                and not last.value.args and not last.value.keywords):
            yield last.lineno, "Python CPU: consider sorting once after all appends"


def _loop(stmt, imports, objects, bound):
    if not isinstance(stmt.iter, ast.Name) or not isinstance(stmt.target, ast.Name):
        return
    if any(isinstance(n, (ast.Return, ast.Raise, ast.Break, ast.Yield, ast.YieldFrom))
           for n in ast.walk(stmt)):
        return
    if isinstance(stmt, ast.For):
        yield from _list_loop(stmt, objects, bound)
    for step in stmt.body:
        if isinstance(step, (ast.Assign, ast.AnnAssign)):
            value = step.value
            awaited = isinstance(value, ast.Await)
            valid = {"asyncpg.create_pool"} if awaited else _CLIENTS
            yield from _creation(value.value if awaited else value, imports, valid, bound)
        elif isinstance(step, (ast.With, ast.AsyncWith)):
            for item in step.items:
                valid = _ASYNC_CONTEXTS if isinstance(step, ast.AsyncWith) else {"httpx.Client"}
                yield from _creation(item.context_expr, imports, valid, bound)


def _direct(call):
    # Argument evaluation could rebind an owner or release the held connection.
    return not any(isinstance(n, (ast.Call, ast.NamedExpr)) and n is not call for n in ast.walk(call))


def _context(stmt, imports, objects, held):
    for item in stmt.items:
        expr = item.context_expr
        if not isinstance(expr, ast.Call) or not _direct(expr):
            return
        kind = _ASYNC_CONTEXTS.get(_path(expr.func, imports))
        receiver = _receiver(expr)
        if receiver and objects.get(receiver) == _POOL and expr.func.attr == "acquire":
            if receiver == held:
                yield expr.lineno, _CHECKOUT
            held, kind = receiver, _CONNECTION
        elif not kind:
            return
        if isinstance(item.optional_vars, ast.Name):
            name = item.optional_vars.id
            if name == held:
                held = None
            imports.pop(name, None)
            objects[name] = kind
        elif item.optional_vars:
            return
    yield from _block(stmt.body, imports, objects, held)


def _expression(stmt, imports, objects, held, changed):
    awaited = isinstance(stmt.value, ast.Await)
    call = stmt.value.value if awaited else stmt.value
    target = stmt.targets[0] if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 else (
        stmt.target if isinstance(stmt, ast.AnnAssign) else None)
    if not awaited and isinstance(target, ast.Name):
        kind = None
        if isinstance(call, ast.List) and not call.elts:
            kind = _EMPTY
        elif isinstance(call, ast.ListComp):
            kind = _LIST
        elif isinstance(call, ast.Call) and _path(call.func, imports) == _LIST and not call.keywords:
            kind = _LIST if call.args else _EMPTY
        if kind:
            objects[target.id] = kind
            imports.pop(target.id, None)
            changed.discard(target.id)
            return
    if not isinstance(call, ast.Call):
        return
    factory = _path(call.func, imports)
    if awaited and factory == "asyncio.gather":
        if not any(isinstance(n, ast.NamedExpr) for n in ast.walk(call)):
            yield from _gather(call, objects)
    elif (held and held == _receiver(call) and objects.get(held) == _POOL and awaited
          and call.func.attr in _QUERIES | {"acquire"} and _direct(call)):
        yield call.lineno, _CHECKOUT
    elif (awaited and factory == "asyncpg.create_pool") or (not awaited and factory == _CLIENT):
        if isinstance(target, ast.Name):
            objects[target.id] = _POOL if awaited else _CLIENT
            imports.pop(target.id, None)
            changed.discard(target.id)


def _block(body, imports, objects, held=None, unstable=()):
    for stmt in body:
        if isinstance(stmt, (ast.Import, ast.ImportFrom)):
            for alias in stmt.names:
                name = alias.asname or alias.name.split(".")[0]
                objects.pop(name, None)
                imports.pop(name, None)
                if alias.name == "*":
                    return
                if name in unstable:
                    continue
                module = alias.name if isinstance(stmt, ast.Import) else stmt.module
                if module not in {"asyncio", "asyncpg", "httpx"}:
                    continue
                if isinstance(stmt, ast.Import):
                    imports[name] = alias.name
                elif not stmt.level:
                    imports[name] = f"{stmt.module}.{alias.name}"
            continue
        if isinstance(stmt, _FUNCTION):
            objects.pop(stmt.name, None)
            imports.pop(stmt.name, None)
            local, params = imports.copy(), {}
            for arg in ast.iter_child_nodes(stmt.args):
                if isinstance(arg, ast.arg):
                    local.pop(arg.arg, None)
                    annotation = arg.annotation
                    if isinstance(annotation, ast.Subscript) and _path(annotation.value, imports) == _LIST:
                        annotation = annotation.value
                    params[arg.arg] = _path(annotation, imports)
            yield from _block(stmt.body, local, params)
            continue

        changed = set(_changes(stmt))
        if "*" in changed:
            return
        if isinstance(stmt, (ast.For, ast.AsyncFor)):
            yield from _loop(stmt, {k: v for k, v in imports.items() if k not in changed}, objects, changed)
        elif isinstance(stmt, ast.AsyncWith):
            yield from _context(stmt, imports.copy(), objects.copy(), held)
        elif isinstance(stmt, (ast.Expr, ast.Assign, ast.AnnAssign, ast.Return)):
            yield from _expression(stmt, imports, objects, held, changed)
        if isinstance(stmt, (ast.Return, ast.Raise, ast.Break, ast.Continue)):
            return
        if held and (held in changed or any(isinstance(n, ast.Call) and
                (objects.get(_receiver(n)) not in {_POOL, _CONNECTION} or n.func.attr not in _QUERIES)
                for n in ast.walk(stmt))):
            held = None
        for name in changed:
            imports.pop(name, None)
            objects.pop(name, None)


def findings(tree):
    # Function globals resolve at call time, including later module rebindings.
    counts = Counter()
    for stmt in tree.body:
        if isinstance(stmt, (*_FUNCTION, ast.ClassDef)):
            counts[stmt.name] += 1
        else:
            counts.update(_changes(stmt))
    if "*" not in counts:
        builtins = {} if "list" in counts else {"list": _LIST}
        yield from _block(tree.body, builtins, {}, unstable={name for name, n in counts.items() if n > 1})
