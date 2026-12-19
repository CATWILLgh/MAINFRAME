"""Python list costs, memory pressure, concurrent I/O and resilience."""
import ast


_LIST = "builtins.list"
_EMPTY = "empty list"
_POOL = "asyncpg.Pool"
_CLIENT = "httpx.AsyncClient"
_CONNECTION = "asyncpg.Connection"
_QUERIES = {"fetch", "fetchrow", "fetchval", "execute", "executemany"}
_REQUESTS = {"get", "post", "put", "patch", "delete", "head", "request"}
_CLIENTS = {"httpx.Client", _CLIENT}
_GATES = {"asyncio.Semaphore", "asyncio.BoundedSemaphore", "aiolimiter.AsyncLimiter"}
_HTTP = {f"{lib}.{method}": lib for lib in ("requests", "httpx") for method in _REQUESTS}
_NETWORK = {
    "requests": {"requests.ConnectionError", "requests.Timeout", "requests.ConnectTimeout", "requests.ReadTimeout"},
    "httpx": {"httpx.TransportError", "httpx.NetworkError", "httpx.TimeoutException",
              "httpx.ConnectError", "httpx.ConnectTimeout", "httpx.ReadTimeout"},
}
_ASYNC_CONTEXTS = {_CLIENT: _CLIENT, "asyncpg.create_pool": _POOL}
_TIMEOUT = "Python resilience: check the outer deadline for HTTP timeout=None"
_CHECKOUT = "Python concurrency: check pool capacity before a second checkout"
_REUSE = "Python concurrency: check if isolation permits client or pool reuse"
FRONT = "Python CPU: each removal moves the list tail. Compare deque.popleft()"
_FUNCTION = (ast.FunctionDef, ast.AsyncFunctionDef)


def candidate(text):
    if "while" in text and ("pop" in text or "[" in text and "1" in text):
        return True
    if "asyncpg" in text and "acquire" in text:
        return True
    if "asyncio" in text and "CancelledError" in text and "except" in text:
        return True
    if ("requests" in text or "httpx" in text) and (
            "timeout" in text and "None" in text or "while" in text and "except" in text):
        return True
    if "httpx" in text and "with" in text and ("Semaphore" in text or "AsyncLimiter" in text):
        return True
    if "for" not in text:
        return False
    if ("open" in text and ".readlines" in text or "sqlite3" in text and ".fetchall" in text
            or "[]" in text and ("+ [" in text or "+[" in text)):
        return True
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


def _iterate(stmt, sources):
    """Only direct iteration, with no second use of the handle during the loop."""
    if not isinstance(stmt, ast.For) or not isinstance(stmt.iter, ast.Call):
        return
    call = stmt.iter
    name = _receiver(call)
    if not name or call.args or call.keywords or not isinstance(stmt.target, ast.Name):
        return
    if name == stmt.target.id or any(isinstance(n, (ast.Break, ast.Return, ast.Raise, ast.Yield, ast.YieldFrom))
                                     or isinstance(n, ast.Name) and n.id == name
                                     for step in stmt.body for n in ast.walk(step)):
        return
    if sources.get(name) == "sqlite3.Cursor" and call.func.attr == "fetchall":
        yield call.lineno, "Python memory: consider cursor iteration if read lifetime permits"
    if sources.get(name) == "file" and call.func.attr == "readlines":
        yield call.lineno, "Python memory: consider iterating the file without loading every line"


def _file_loop(stmt, imports):
    if len(stmt.items) != 1 or len(stmt.body) != 1:
        return
    item = stmt.items[0]
    call = item.context_expr
    if not isinstance(item.optional_vars, ast.Name) or not isinstance(call, ast.Call):
        return
    if _path(call.func, imports) != "builtins.open" or not 1 <= len(call.args) <= 2:
        return
    modes = call.args[1:] + [kw.value for kw in call.keywords if kw.arg == "mode"]
    if any(kw.arg is None for kw in call.keywords):
        return
    if any(not isinstance(m, ast.Constant) or m.value not in {"r", "rt", "rb"} for m in modes):
        return
    yield from _iterate(stmt.body[0], {item.optional_vars.id: "file"})


def _copy_loop(stmt, previous):
    """A fresh local list, immediately rebuilt with one more item on each pass."""
    if not isinstance(stmt.iter, ast.Name) or not isinstance(stmt.target, ast.Name):
        return
    match previous, stmt.body:
        case (ast.Assign(targets=[ast.Name(id=target)], value=ast.List(elts=[])),
              [ast.Assign(targets=[ast.Name(id=dest)], value=ast.BinOp(
                  left=ast.Name(id=source), op=ast.Add(), right=ast.List(elts=[ast.Name(id=item)])))]):
            if target == dest == source and item == stmt.target.id and target not in {item, stmt.iter.id}:
                yield stmt.body[0].lineno, "Python memory: consider append to avoid copying the growing list"


def _front_loop(stmt, objects):
    """Only unconditional front removal, with no other use of the queue."""
    if not isinstance(stmt.test, ast.Name) or objects.get(stmt.test.id) != _LIST:
        return
    queue = stmt.test.id
    step, *tail = stmt.body
    match step:
        case ast.Assign(targets=[ast.Name(id=item)], value=ast.Subscript(
                value=ast.Name(id=name), slice=ast.Constant(value=index))) if (
                item != queue and name == queue and type(index) is int and index == 0 and tail):
            step, *tail = tail  # Skip a leading item = queue[0].
    for action in tail:
        if not isinstance(action, ast.Expr) or not isinstance(action.value, ast.Call):
            return
        if any(isinstance(n, (ast.Yield, ast.YieldFrom)) or isinstance(n, ast.Name) and n.id == queue
               for n in ast.walk(action)):
            return
    match step:
        case ast.Assign(targets=[ast.Name(id=target)], value=ast.Subscript(
                value=ast.Name(id=source), slice=ast.Slice(
                    lower=ast.Constant(value=start), upper=None, step=None))):
            if target == source == queue and type(start) is int and start == 1:
                yield step.lineno, FRONT
            return
        case ast.Expr(value=ast.Call(func=ast.Name(id=consumer), args=[arg], keywords=[])) if consumer != queue:
            call = arg
        case ast.Expr():
            call = step.value
        case ast.Assign(targets=[ast.Name(id=item)]) if item != queue:
            call = step.value
        case _:
            return
    match call:
        case ast.Call(func=ast.Attribute(value=ast.Name(id=name), attr="pop"),
                      args=[ast.Constant(value=index)], keywords=[]):
            if name == queue and type(index) is int and index == 0:
                yield call.lineno, FRONT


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


def _fresh_gate(call, imports):
    if not isinstance(call, ast.Call) or call.keywords:
        return False
    kind = _path(call.func, imports)
    if kind not in _GATES:
        return False
    if kind == "aiolimiter.AsyncLimiter":
        if len(call.args) not in (1, 2):
            return False
    elif len(call.args) > 1:
        return False
    return all(isinstance(arg, ast.Constant) and type(arg.value) is int and arg.value > 0
               for arg in call.args)


def _scheduled(tasks, gather, imports, objects):
    """Only eagerly built task lists. A list of coroutine objects can still wait."""
    if _path(gather.func, imports) != "asyncio.gather" or len(gather.args) != 1:
        return False
    arg = gather.args[0]
    if not isinstance(arg, ast.Starred) or not isinstance(arg.value, ast.Name) or arg.value.id != tasks.targets[0].id:
        return False
    comp = tasks.value
    if not isinstance(comp, ast.ListComp) or len(comp.generators) != 1 or not isinstance(comp.elt, ast.Call):
        return False
    loop, task = comp.generators[0], comp.elt
    if (loop.ifs or loop.is_async or not isinstance(loop.iter, ast.Name) or not isinstance(loop.target, ast.Name)
            or _path(task.func, imports) != "asyncio.create_task" or len(task.args) != 1 or task.keywords):
        return False
    send, key = task.args[0], loop.target.id
    return (isinstance(send, ast.Call) and _receiver(send) != key and _http(send, True, imports, objects)
            and any(_item(arg, key) for arg in send.args) and _direct(send))


def _dispatch(body, imports, objects):
    stmt = body[-1]
    if not isinstance(stmt, ast.AsyncWith) or len(stmt.items) != 1 or len(stmt.body) != 1:
        return
    step, item = stmt.body[0], stmt.items[0]
    if item.optional_vars or not isinstance(step, (ast.Expr, ast.Return, ast.Assign)):
        return
    if not isinstance(step.value, ast.Await) or not isinstance(step.value.value, ast.Call):
        return
    work, gate = step.value.value, item.context_expr
    if isinstance(gate, ast.Name) and len(body) > 1:
        prior = body[-2]
        if not isinstance(prior, ast.Assign) or len(prior.targets) != 1 or not isinstance(prior.targets[0], ast.Name):
            return
        if prior.targets[0].id == gate.id:
            gate = prior.value
        elif objects.get(gate.id) in _GATES and _scheduled(prior, work, imports, objects):
            yield prior.lineno, "Python dispatch: acquire the limiter before scheduling HTTP tasks"
    if _fresh_gate(gate, imports) and _http(work, True, imports, objects):
        yield stmt.lineno, "Python dispatch: a fresh limiter cannot coordinate shared HTTP sends"


def _loop(stmt, imports, objects, bound):
    if not isinstance(stmt.iter, ast.Name) or not isinstance(stmt.target, ast.Name):
        return
    if any(isinstance(n, (ast.Return, ast.Raise, ast.Break, ast.Yield, ast.YieldFrom))
           for n in ast.walk(stmt)):
        return
    if isinstance(stmt, ast.For):
        yield from _list_loop(stmt, objects, bound)
    if isinstance(stmt.body[-1], ast.AsyncWith):
        yield from _dispatch(stmt.body, imports, {k: v for k, v in objects.items() if k not in bound})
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


def _disabled(call):
    return any(kw.arg == "timeout" and isinstance(kw.value, ast.Constant) and kw.value.value is None
               for kw in call.keywords)


def _http(call, awaited, imports, objects):
    if not awaited and (lib := _HTTP.get(_path(call.func, imports))):
        return lib
    receiver = _receiver(call)
    kind = objects.get(receiver)
    if receiver and kind in _CLIENTS and call.func.attr in _REQUESTS and awaited == (kind == _CLIENT):
        return "httpx"


def _handler(stmt, imports, objects):
    """Match one operation and one terminal action, with no hidden cleanup."""
    retry = isinstance(stmt, ast.While)
    if retry:
        if not isinstance(stmt.test, ast.Constant) or stmt.test.value is not True or len(stmt.body) != 1:
            return
        stmt = stmt.body[0]
    if (not isinstance(stmt, ast.Try) or stmt.finalbody or stmt.orelse or len(stmt.body) != 1
            or len(stmt.handlers) != 1 or len(stmt.handlers[0].body) != 1):
        return
    handler, step = stmt.handlers[0], stmt.body[0]
    if not isinstance(step, (ast.Expr, ast.Return)):
        return
    action, error = handler.body[0], _path(handler.type, imports)
    awaited = isinstance(step.value, ast.Await)
    call = step.value.value if awaited else step.value
    if not isinstance(call, ast.Call) or not _direct(call):
        return
    if retry and isinstance(step, ast.Return) and isinstance(action, (ast.Continue, ast.Pass)):
        if error in _NETWORK.get(_http(call, awaited, imports, objects), ()):
            yield handler.lineno, "Python resilience: bound immediate HTTP retries and check backoff"
    elif not retry and awaited and error == "asyncio.CancelledError":
        if isinstance(action, ast.Pass) or (isinstance(action, ast.Return) and (
                action.value is None or isinstance(action.value, ast.Constant) and action.value.value is None)):
            yield handler.lineno, "Python resilience: check cancellation propagation after cleanup"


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
        elif _fresh_gate(call, imports):
            kind = _path(call.func, imports)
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
    if _disabled(call) and (not awaited and factory in _CLIENTS or _http(call, awaited, imports, objects)):
        yield call.lineno, _TIMEOUT
    if awaited and factory == "asyncio.gather":
        if not any(isinstance(n, ast.NamedExpr) for n in ast.walk(call)):
            yield from _gather(call, objects)
    elif (held and held == _receiver(call) and objects.get(held) == _POOL and awaited
          and call.func.attr in _QUERIES | {"acquire"} and _direct(call)):
        yield call.lineno, _CHECKOUT
    elif (awaited and factory == "asyncpg.create_pool") or (not awaited and factory in _CLIENTS):
        if isinstance(target, ast.Name):
            objects[target.id] = _POOL if awaited else factory
            imports.pop(target.id, None)
            changed.discard(target.id)


def _function(stmt, imports, annotations):
    local, params = imports.copy(), {}
    for arg in ast.iter_child_nodes(stmt.args):
        if isinstance(arg, ast.arg):
            local.pop(arg.arg, None)
            annotation = arg.annotation
            if isinstance(annotation, ast.Subscript) and _path(annotation.value, annotations) == _LIST:
                annotation = annotation.value
            params[arg.arg] = _path(annotation, annotations)
    yield from _block(stmt.body, local, params)


def _last_bindings(body):
    """Later writes can change globals or captured names before invocation."""
    last = {}
    for stmt in body:
        bindings = (stmt.name,) if isinstance(stmt, (*_FUNCTION, ast.ClassDef)) else _changes(stmt)
        for name in bindings:
            last[name] = stmt.lineno
    return last


def _block(body, imports, objects, held=None, last=None):
    for index, stmt in enumerate(body):
        if isinstance(stmt, (ast.Import, ast.ImportFrom)):
            for alias in stmt.names:
                name = alias.asname or alias.name.split(".")[0]
                objects.pop(name, None)
                imports.pop(name, None)
                if alias.name == "*":
                    return
                module = alias.name if isinstance(stmt, ast.Import) else stmt.module
                if module not in {"asyncio", "asyncpg", "httpx", "sqlite3", "requests", "aiolimiter"}:
                    continue
                if isinstance(stmt, ast.Import):
                    imports[name] = alias.name
                elif not stmt.level:
                    imports[name] = f"{stmt.module}.{alias.name}"
            continue
        if isinstance(stmt, (*_FUNCTION, ast.ClassDef)):
            objects.pop(stmt.name, None)
            imports.pop(stmt.name, None)
            if last is None:
                last = _last_bindings(body)
            captured = {name: path for name, path in imports.items() if last.get(name, 0) <= stmt.lineno}
            if isinstance(stmt, _FUNCTION):
                yield from _function(stmt, captured, captured)
            elif not (stmt.bases or stmt.keywords or stmt.decorator_list):
                # Method bodies close over the enclosing scope. Annotations can
                # instead refer to class bindings, so drop shadowed names there.
                annotations = captured.copy()
                for member in stmt.body:
                    if isinstance(member, _FUNCTION):
                        if not member.decorator_list:
                            yield from _function(member, captured, annotations)
                        annotations.pop(member.name, None)
                    else:
                        for name in _changes(member):
                            annotations.pop(name, None)
            continue

        changed = set(_changes(stmt))
        if "*" in changed:
            return
        if isinstance(stmt, (ast.For, ast.AsyncFor)):
            if isinstance(stmt, ast.For):
                if index:
                    yield from _copy_loop(stmt, body[index - 1])
                else:
                    yield from _iterate(stmt, objects)
            yield from _loop(stmt, {k: v for k, v in imports.items() if k not in changed}, objects, changed)
        elif isinstance(stmt, (ast.Try, ast.While)):
            if isinstance(stmt, ast.While):
                yield from _front_loop(stmt, objects)
            yield from _handler(stmt, imports, objects)
        elif isinstance(stmt, (ast.With, ast.AsyncWith)):
            call = stmt.items[0].context_expr
            client = _CLIENT if isinstance(stmt, ast.AsyncWith) else "httpx.Client"
            if isinstance(call, ast.Call) and _path(call.func, imports) == client and _disabled(call):
                yield call.lineno, _TIMEOUT
            if isinstance(stmt, ast.With):
                yield from _file_loop(stmt, imports)
            else:
                if index == len(body) - 1:
                    yield from _dispatch(body, imports, objects)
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
    last = _last_bindings(tree.body)
    if "*" not in last:
        builtins = {name: f"builtins.{name}" for name in ("list", "open") if name not in last}
        yield from _block(tree.body, builtins, {}, last=last)
