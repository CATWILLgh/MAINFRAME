"""Conservative Python checks for direct, import-backed calls in one snapshot."""
import ast
import re


_CONNECT = {
    "sqlite3.connect": "sqlite3.Connection",
    "psycopg.connect": "psycopg.Connection",
    "psycopg2.connect": "psycopg2.extensions.connection",
    "asyncpg.connect": "asyncpg.Connection",
    "asyncpg.create_pool": "asyncpg.Pool",
    "asyncpg.Pool.acquire": "asyncpg.Connection",
}
_CURSOR = {
    "sqlite3.Connection.cursor": "sqlite3.Cursor",
    "psycopg.Connection.cursor": "psycopg.Cursor",
    "psycopg2.extensions.connection.cursor": "psycopg2.extensions.cursor",
}
_LOCKS = {"threading.Lock", "threading.RLock", "asyncio.Lock"}
_OWNERS = _LOCKS | {"asyncpg.Connection", "psycopg.Connection"}
_HTTP = {f"{lib}.{method}" for lib in ("requests", "httpx")
         for method in ("get", "put", "post", "patch", "delete", "head", "request")}
_IMPORT_ROOTS = {path.partition(".")[0] for path in (*_CONNECT, *_CURSOR, *_LOCKS, *_HTTP, "time.sleep")}
_POINT = re.compile(
    r'\s*select\s+(?:[\w.*,"]+\s+|count\(\*\)\s+)+from\s+[\w."]+(?:\s+\w+)?'
    r'\s+where\s+[\w."]+\s*=\s*(?:\?|%s|\$\d+)'
    r'(?:\s+and\s+[\w."]+\s*=\s*(?:\?|%s|\$\d+))*\s*(?:;\s*)?', re.I)
_EXIT = (ast.Return, ast.Break, ast.Raise)


class _Instance(str):
    """Distinguish a client's qualified type from a direct import of that type."""


def _path(expr, names):
    if isinstance(expr, ast.Name):
        return names.get(expr.id, "")
    if isinstance(expr, ast.Attribute):
        return _path(expr.value, names) + "." + expr.attr
    return ""


def _call(expr, names):
    awaited = isinstance(expr, ast.Await)
    call = expr.value if awaited else expr
    if isinstance(call, ast.Call):
        return call, _path(call.func, names), awaited
    return None, "", False


def _kind(method, asynchronous):
    if method in _CONNECT and asynchronous == method.startswith("asyncpg."):
        return _CONNECT[method]
    if method in _LOCKS:
        return method
    return _CURSOR.get(method, "")


def _query(call, awaited, names):
    """Resolve direct SQL execution before classifying the literal query."""
    if call and isinstance(call.func, ast.Attribute) and call.func.attr in {"fetchone", "fetchall"}:
        if awaited or call.args or call.keywords:
            return
        call, _, awaited = _call(call.func.value, names)
    if not call or call.keywords or not call.args or not isinstance(call.func, ast.Attribute):
        return
    receiver = call.func.value
    if not isinstance(receiver, ast.Name):
        return
    kind = names.get(receiver.id)
    if not isinstance(kind, _Instance):
        return
    sql = call.args[0]
    if not isinstance(sql, ast.Constant) or not isinstance(sql.value, str):
        return
    if len(sql.value) > 2048:
        return
    if awaited and kind in {"asyncpg.Connection", "asyncpg.Pool"}:
        if call.func.attr not in {"fetchrow", "fetch", "fetchval", "execute"}:
            return
    elif (awaited or call.func.attr != "execute" or len(call.args) > 2
          or kind not in {"sqlite3.Connection", "sqlite3.Cursor", "psycopg.Connection",
                          "psycopg.Cursor", "psycopg2.extensions.cursor"}):
        return
    return call, sql.value, kind


def _read(call, sql, kind):
    """Return a literal point lookup and simple positional inputs only."""
    if len(call.args) < 2 or not _POINT.fullmatch(sql):
        return
    markers = re.findall(r'\?|%s|\$\d+', sql)
    if kind.startswith("asyncpg."):
        if call.func.attr == "execute":
            return
        args = call.args[1:]
        if markers != [f"${i + 1}" for i in range(len(args))]:
            return
    else:
        if not isinstance(call.args[1], (ast.List, ast.Tuple)):
            return
        args = call.args[1].elts
        if markers != ["?" if kind.startswith("sqlite3.") else "%s"] * len(args):
            return
    roots = [arg.value if isinstance(arg, ast.Attribute) else arg for arg in args]
    if roots and all(isinstance(root, ast.Name) for root in roots):
        return call, {root.id for root in roots}, all(isinstance(arg, ast.Name) for arg in args)


def _wait(call, method, awaited):
    if not awaited and method in _HTTP:
        return True
    if method == ("asyncio.sleep" if awaited else "time.sleep") and call.args:
        delay = call.args[0]
        return isinstance(delay, ast.Constant) and type(delay.value) in (float, int) and delay.value >= 0.1
    return False


def _binding(node):
    if isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
        return node.id
    if isinstance(node, ast.Attribute) and not isinstance(node.ctx, ast.Load) and isinstance(node.value, ast.Name):
        return node.value.id
    if isinstance(node, ast.alias):
        return node.asname or node.name.split(".")[0]
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef,
                         ast.ExceptHandler, ast.MatchAs, ast.MatchStar)):
        return node.name


def _last_bindings(body):
    """Later writes can change globals or captured names before invocation."""
    last = {}
    for stmt in body:
        nodes = (stmt,) if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) else ast.walk(stmt)
        for node in nodes:
            if name := _binding(node):
                last[name] = stmt.lineno
    return last


def _invalidate(stmt, names, key, hold):
    """A branch can rebind a name, release a hold or pass its owner elsewhere."""
    for node in ast.walk(stmt):
        changed = _binding(node)
        if changed == "*":
            # A wildcard import can replace any earlier client or module.
            names.clear()
            key = hold = ""
        elif changed:
            names.pop(changed, None)
            if key == changed:
                key = ""
        if hold and isinstance(node, ast.Attribute) and node.attr in {"release", "commit", "rollback", "close"}:
            hold = ""
        if hold and isinstance(node, ast.Call):
            arguments = [*node.args, *(kw.value for kw in node.keywords)]
            if any(_path(arg, names) in _OWNERS for arg in arguments):
                hold = ""
    return key, hold


def _block(body, names, unused, key="", hold="", *, enclosing=None, access=()):
    """Keep provenance local to a straight-line block. Drop it on uncertain joins."""
    previous = None
    last = None
    if any(isinstance(stmt, _EXIT) for stmt in body):
        key = ""
    for stmt in body:
        prior, previous = previous, None
        if isinstance(stmt, (ast.Import, ast.ImportFrom)):
            key, hold = _invalidate(stmt, names, key, hold)
            for item in stmt.names:
                if isinstance(stmt, ast.Import):
                    base = item.name.split(".")[0]
                    name, path = item.asname or base, item.name if item.asname else base
                else:
                    name = item.asname or item.name
                    path = "" if stmt.level else f"{stmt.module}.{item.name}"
                if path.partition(".")[0] in _IMPORT_ROOTS:
                    names[name] = path
                else:
                    # An alias may bind twice in one import statement.
                    names.pop(name, None)
            continue
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.pop(stmt.name, None)
            if stmt.name == key:
                key = ""
            local = (names if enclosing is None else enclosing).copy()
            if last is None and enclosing is None:
                last = _last_bindings(body)
            if last:
                local = {name: kind for name, kind in local.items()
                         if max(last.get(name, 0), last.get("*", 0)) <= stmt.lineno}
            if isinstance(stmt, ast.ClassDef):
                yield from _block(stmt.body, names.copy(), unused, enclosing=local, access=access)
            else:
                annotations = names if enclosing is not None else local.copy()
                for arg in ast.iter_child_nodes(stmt.args):
                    if isinstance(arg, ast.arg):
                        local[arg.arg] = _Instance(_path(arg.annotation, annotations))
                yield from _block(stmt.body, local, unused, access=access)
            continue

        output = kind = ""
        if isinstance(stmt, (ast.Expr, ast.Assign, ast.AnnAssign, ast.Return)):
            expr = stmt.value
            target = stmt.targets[0] if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 else (
                stmt.target if isinstance(stmt, ast.AnnAssign) else None)
            output = target.id if isinstance(target, ast.Name) else ""
            call, method, awaited = _call(expr, names)
            kind = _kind(method, awaited)
            if method in _CONNECT and kind and (isinstance(stmt, ast.Expr) or output == "_" and unused):
                if method == "asyncpg.Pool.acquire":
                    yield False, call.lineno, "Python DB resource: use async with or release the pool checkout"
                else:
                    yield False, call.lineno, "Python DB resource: keep and close the discarded connection or pool"
            if hold and _wait(call, method, awaited):
                # Arguments execute before the request and can release the owner.
                key, hold = _invalidate(call, names, key, hold)
                if hold:
                    yield False, call.lineno, f"Python DB wait: move HTTP or sleep outside the {hold} if safe"
            query = _query(call, awaited, names)
            if query and access:
                execution, sql, _ = query
                for _, pattern, label in access:
                    if re.fullmatch(pattern, sql):
                        yield "access", execution.lineno, label
            read = query and _read(*query)
            if read:
                lookup, roots, stable = read
                if key in roots:
                    yield False, lookup.lineno, "Python DB per-item: measure query count and consider batching"
                elif stable:
                    signature = ast.dump(expr)
                    if signature == prior:
                        yield False, lookup.lineno, "Python DB repeat: check freshness before reusing this lookup"
                    if (output and output not in roots) or isinstance(stmt, ast.Expr):
                        previous = signature
        elif isinstance(stmt, (ast.With, ast.AsyncWith)):
            local = names.copy()
            active = hold
            for item in stmt.items:
                expr = item.context_expr
                # Context expressions run before the next manager or body and may rebind a client.
                key, active = _invalidate(expr, local, key, active)
                asynchronous = isinstance(stmt, ast.AsyncWith)
                _, method, _ = _call(expr, local)
                kind = _kind(method, asynchronous)
                if method == ("asyncpg.Connection.transaction" if asynchronous else "psycopg.Connection.transaction"):
                    active = "transaction"
                lock = _path(expr, local)
                if lock in _LOCKS and asynchronous == (lock == "asyncio.Lock"):
                    active = "lock"
                if item.optional_vars:
                    key, active = _invalidate(item.optional_vars, local, key, active)
                if isinstance(item.optional_vars, ast.Name):
                    local[item.optional_vars.id] = _Instance(kind)
            yield from _block(stmt.body, local, unused, key, active, access=access)
        elif isinstance(stmt, (ast.For, ast.AsyncFor)):
            local = names.copy()
            _, active = _invalidate(stmt.iter, local, key, hold)
            _invalidate(stmt.target, local, key, hold)
            simple = isinstance(stmt.target, ast.Name) and isinstance(stmt.iter, ast.Name)
            item_key = stmt.target.id if simple else ""
            yield from _block(stmt.body, local, unused, item_key, active, access=access)
        elif isinstance(stmt, (ast.If, ast.Try, ast.While)):
            if isinstance(stmt, (ast.If, ast.While)):
                key, hold = _invalidate(stmt.test, names, key, hold)
            yield from _block(stmt.body, names.copy(), unused, key, hold, access=access)
            if isinstance(stmt, ast.If):
                yield from _block(stmt.orelse, names.copy(), unused, key, hold, access=access)

        if isinstance(stmt, _EXIT):
            break
        key, hold = _invalidate(stmt, names, key, hold)
        if output and kind:
            names[output] = _Instance(kind)


def findings(text, cost=None, *, database=True, parse=None, access=()):
    database = database and any(marker in text for marker in (
        "connect", "create_pool", "acquire", "execute", "fetch", "sleep", "requests", "httpx"))
    if not database and not cost:
        return
    if len(text) > 128_000 or text.count("\n") >= 8_000:
        raise ValueError("Python database analysis limit")
    try:
        tree = (parse or ast.parse)(text)
        if database:
            unused = not any(isinstance(n, ast.Name) and n.id == "_" and isinstance(n.ctx, ast.Load)
                             for n in ast.walk(tree))
            yield from _block(tree.body, {}, unused, access=access)
        if cost:
            for line, label in cost.findings(tree):
                yield True, line, label
    except (SyntaxError, RecursionError) as error:
        raise ValueError("Incomplete Python syntax") from error
