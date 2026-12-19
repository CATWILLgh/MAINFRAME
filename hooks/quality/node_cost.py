"""Conservative Node resource advisories sharing the database scan."""
import re

_PG_MAP = "Node concurrency: measure pool waits and compare batched queries"
_HTTP = "Node concurrency: check request limits and bound concurrent fetches"
_NESTED = "Node concurrency: check pool capacity before a second checkout"
_LOOP = "Node concurrency: check if one pg pool can serve the loop"
_SEARCH = "Node CPU: compare repeated array scans with an index preserving equality"
_SORT = "Node CPU: compare sorting once after the loop if order permits"
_ACCUMULATE = "Node memory: compare copying the growing result with collecting chunks"
_COPY = "Node memory: compare whole-file buffering with a direct file copy"
_FRONT = "Node memory: tail copied per item. Compare a head index and check retention"
_RACE = "Node resilience: a timer winning Promise.race does not abort fetch"
_RETRY = "Node resilience: bound retries and back off after fetch failures"
_SIGNAL = "Node resilience: pass the discarded timeout signal to fetch"
_EAGER = "Node dispatch: pass a callback so fetch starts only when admitted"
_LOCAL = "Node dispatch: a limiter per item cannot limit concurrent requests across items"
_SPLIT = "Node dispatch: check shared quotas and intent for repeated requests"


def _dispatch(text):
    return ("import" in text and ("p-limit" in text or "p-queue" in text)
            and ("Promise" in text and "all" in text
                 or re.search(r"\(\s*(?:globalThis\.)?fetch\s*\(", text)))


def _dispatch_rules(text, db, site):
    for package, constructor, method in (
        ("p-limit", "$MAKE($N)", ""),
        ("p-queue", "new $MAKE($N)", ".add"),
    ):
        if package not in text:
            continue
        binding = f"import $MAKE from '{package}';\n..."
        # Object patterns also match additional gates such as autoStart: false.
        fixed = db._matches("$N", r"^\{\s*concurrency\s*:\s*[1-9][0-9]*\s*,?\s*\}$"
                            if method else "^[1-9][0-9]*$")
        # Semgrep may unify a shadowing name with an imported default.
        exclusions = [{"pattern-not-inside": p} for p in (
            "function $F(..., $MAKE, ...) { ... }", "(..., $MAKE, ...) => ...",
            "const $MAKE = $X;\n...",
        )]
        created = "new $MAKE(...)" if method else "$MAKE(...)"
        yield package + "-eager", _EAGER, [
            {"pattern-inside": f"{binding}\nconst $LIMIT = {created};\n..."},
            {"pattern": f"$LIMIT{method}($SITE($URL, ...))"},
            *exclusions, site, {"focus-metavariable": "$SITE"},
        ]
        if text.count("fetch") >= 2 and re.search(r"\bPromise\.all\s*\(\s*\[", text):
            pair = f"const $A = {constructor};\nconst $B = {constructor};"
            send = f"{method}(() => $SITE($URL))"
            yield package + "-split", _SPLIT, [
                {"pattern-inside": f"{binding}\n{pair}\n..."}, *exclusions,
                {"pattern": f"Promise.all([$A{send}, $B{send}])"},
                fixed, site,
                db._matches("$URL", r"""^(?:[A-Za-z_]\w*|'[^']*'|"[^"]*")$"""),
            ]
        if _parallel(text):
            task = f"{method}(() => $SITE($ITEM, ...))"
            body = f"{{ const $LIMIT = {constructor}; return $LIMIT{task}; }}"
            yield package + "-local", _LOCAL, [
                {"pattern-inside": binding}, *exclusions,
                db._either(*(f"Promise.$JOIN($LIST.map($ITEM => {expr}))"
                             for expr in (constructor + task, body))),
                db._matches("$JOIN", "^(all|allSettled)$"),
                db._matches("$LIST", db._NAME), db._matches("$ITEM", db._NAME),
                fixed, site, {"focus-metavariable": "$SITE"},
            ]


def _race(text):
    return "setTimeout" in text and "race" in text and re.search(r"\bPromise\s*\.\s*race\s*\(", text)


def _retry(text):
    return ("catch" in text and "while" in text
            and re.search(r"\bwhile\s*\(\s*true\s*\)\s*\{\s*try\s*\{\s*return\s+await\s+"
                          r"(?:globalThis\.)?fetch\s*\(", text))


def _signal(text):
    # Do not rescan all following blank lines from every multiline anchor.
    return "AbortSignal" in text and re.search(r"(?m)(?:^|[;{}])[ \t]*AbortSignal\.timeout\s*\(", text)


def _resilience(text, db, site):
    call = "$SITE($URL)"
    direct = [site, db._matches("$URL", r"""^(?:[A-Za-z_]\w*|'[^']*'|"[^"]*")$"""),
              {"focus-metavariable": "$SITE"}]
    if _race(text) and not any(_shadowed(text, name) for name in ("Promise", "setTimeout")):
        timer = "setTimeout(() => $FAIL(new Error($MSG)), $MS)"
        timers = [f"new Promise(($OK, $FAIL) => {body})" for body in (timer, "{ " + timer + "; }")]
        yield "race", _RACE, [
            db._either(*(f"Promise.race([{left}, {right}])" for timeout in timers
                         for left, right in ((call, timeout), (timeout, call)))),
            db._matches("$MSG", r"""^('[^']*'|"[^"]*")$"""), *direct,
        ]
    if _retry(text):
        yield "retry", _RETRY, [
            db._either(*(f"while (true) {{ try {{ return await {call}; }} catch {arg} {{ {action} }} }}"
                         for arg in ("", "($ERR)") for action in ("", "continue;"))),
            *direct,
        ]
    if _signal(text) and not _shadowed(text, "AbortSignal"):
        yield "signal", _SIGNAL, [
            db._either(*(f"AbortSignal.timeout($MS);\n{prefix}{call};"
                         for prefix in ("return ", "return await ", "await ", "const $R = await "))),
            *direct,
        ]


def _copies(text):
    return ("fs/promises" in text and "readFile" in text and "writeFile" in text
            and re.search(r"\.writeFile\s*\([^();]{1,192},\s*await\s+\w+\s*\.\s*readFile\s*\(", text))


def _front(text):
    return ("while" in text and "slice" in text and "..." in text
            and not re.search(r"""\bArray\s*\.\s*prototype\s*(?:\.\s*slice|\[\s*['"]slice['"]\s*\])\s*=(?!=)""", text)
            and re.search(r"\blet\s+\w+\s*=\s*\[\s*\.\.\.\s*\w+\s*\]\s*(?:;\s*)?while\s*\(", text)
            and re.search(r"\b(\w+)\s*=\s*\1\s*\.\s*slice\s*\(\s*1\s*\)", text))


def _grows(text):
    return (("[]" in text or "Buffer.alloc(0)" in text)
            and ("[..." in text or ".concat" in text)
            and ("reduce" in text or "let " in text and "for " in text)
            and re.search(r"(?:\.reduce\s*\([^;]{0,192}=>\s*(?:\{\s*return\s+)?"
                          r"|\bfor\s*(?:await\s*)?\([^()]{1,128}\)\s*\{\s*\w+\s*=\s*)"
                          r"(?:\[\s*\.\.\.|\w+\.concat\s*\()", text))


def _shadowed(text, name):
    return re.search(rf"\b(?:function|class|const|let|var|import|as)\s+{name}\b"
                     rf"|[(,:{{}}]\s*{name}\s*[?:,}})=]|\b{name}\s*=>", text)


def _memory(text, db):
    if _front(text):
        def drain(read):
            return db._either(*(f"let $Q = [...$SOURCE];\nwhile ($Q.length{test}) {{ {read}$Q = $Q.$SLICE(1); }}"
                                for test in ("", " > 0")))

        yield "front", _FRONT, [
            {"pattern-either": [
                drain(""), {"patterns": [drain("$USE($Q[0]); "), db._matches("$USE", db._NAME)]},
            ]},
            db._matches("$Q", db._NAME), db._matches("$SOURCE", db._NAME),
            db._matches("$SLICE", "^slice$"), {"focus-metavariable": "$SLICE"},
        ]
    if _copies(text):
        # A FileHandle may read or write from its current position instead.
        path = r"""^(?:'[^']+'|"[^"]+")$"""
        copy = {"pattern": "await $FS.writeFile($DEST, await $FS.readFile($SRC))"}
        yield "file-copy", _COPY, [
            {"pattern-either": [
                {"pattern-inside": f"import {binding} from '{module}';\n..."}
                for module in ("node:fs/promises", "fs/promises")
                for binding in ("* as $FS", "$FS")
            ]},
            {"pattern-not": "await $FS.writeFile($SRC, await $FS.readFile($SRC))"},
            {"pattern-either": [
                {"patterns": [copy, db._matches("$SRC", path), db._matches("$DEST", path)]},
                {"patterns": [copy, {"pattern-inside": "async function $F($SRC: string, $DEST: string) { ... }"}]},
            ]},
        ]
    if not _grows(text):
        return
    forms = []
    if "[]" in text:
        forms.extend([("[]", "[...$A, $X]"), ("[]", "[...$A, ...$X]"), ("[]", "$A.concat($X)")])
    if "Buffer.alloc(0)" in text:
        rest = re.sub(r"""\bimport\s*\{\s*Buffer\s*\}\s*from\s*['"](?:node:)?buffer['"]""", "", text)
        if not _shadowed(rest, "Buffer"):
            forms.append(("Buffer.alloc(0)", "Buffer.concat([$A, $X])"))
    if forms:
        yield "accumulate", _ACCUMULATE, [
            db._either(*(pattern for seed, step in forms for pattern in (
                f"$LIST.reduce(($A, $X) => {step}, {seed})",
                f"let $A = {seed};\nfor (const $X of $LIST) {{ $A = {step}; }}",
                f"let $A = {seed};\nfor await (const $X of $LIST) {{ $A = {step}; }}",
            ))),
            db._matches("$LIST", db._NAME), db._matches("$A", db._NAME),
            {"focus-metavariable": "$LIST"},
        ]


def _search(text):
    return ("=>" in text and ("filter" in text or "map" in text)
            and any(name in text for name in ("includes", "indexOf", "find"))
            and ("[..." in text or "Array.from" in text or "function" in text and "[]" in text)
            and re.search(r"\b(\w+)\s*\.\s*(?:filter|map)\s*\([^;]{0,256}=>\s*(?:\{\s*return\s+)?"
                          r"\1\s*\.\s*(?:indexOf|includes|find)\s*\(", text))


def _sort(text):
    return ("push" in text and "sort" in text and "for" in text and "[]" in text
            and re.search(r"\.push\s*\(\s*\w+\s*\)(?:\s*;)?\s*\w+\s*\.\s*sort\s*\(", text))


def _cpu(text, db):
    if _search(text):
        yield "array-search", _SEARCH, [
            {"pattern-either": [
                {"pattern-inside": "function $F(..., $A: $T[], ...) { return ...; }"},
                {"patterns": [
                    {"pattern-either": [
                        {"pattern-inside": "const $A = [...$SOURCE];\n..."},
                        {"pattern-inside": "const $A = Array.from($SOURCE);\n..."},
                    ]},
                    db._matches("$SOURCE", db._NAME),
                ]},
            ]},
            db._either("$A.filter(($X, $I) => $A.indexOf($X) === $I)",
                       "$A.filter($X => $A.includes($X))",
                       "$A.map($X => $A.indexOf($X))",
                       "$A.map($X => $A.find($Y => $Y.$FIELD === $X.$FIELD))"),
            db._matches("$X", db._NAME),
        ]
    if _sort(text):
        yield "array-sort", _SORT, [
            {"pattern-inside": "const $A = [];\n..."},
            {"pattern": "for (const $X of $LIST) { $A.push($X); $A.$SORT(...); }"},
            {"pattern-not": "for (const $X of $A) { $A.push($X); $A.$SORT(...); }"},
            db._matches("$LIST", db._NAME), db._matches("$SORT", "^sort$"),
            {"focus-metavariable": "$SORT"},
        ]


def _parallel(text):
    return ("Promise" in text and "map" in text and "=>" in text
            and re.search(r"\bPromise\s*\.\s*all(?:Settled)?\s*\(\s*\w+\s*\.\s*map\s*\(", text) is not None)


def _fetch(text):
    return "fetch" in text and re.search(r"\bfetch\s*\(", text)


def _pg(text):
    return "new" in text and ("'pg'" in text or '"pg"' in text)


def _construction(text):
    return ("for" in text and ("connect" in text or "query" in text)
            and re.search(r"\bfor\s*\(\s*const\b[^()]*\)\s*\{\s*const\s+\w+\s*=\s*new\b", text) is not None)


def _two_checkouts(text):
    if text.count("connect") < 2:
        return False
    calls = re.finditer(r"\.\s*connect\s*\(\s*\)", text)
    return next(calls, None) is not None and next(calls, None) is not None


def candidate(text):
    if _search(text) or _sort(text) or _copies(text) or _grows(text) or _front(text):
        return True
    if _fetch(text) and (_parallel(text) or _race(text) or _retry(text) or _signal(text) or _dispatch(text)):
        return True
    if not _pg(text):
        return False
    return _construction(text) or ("Pool" in text and (
        _two_checkouts(text) or "query" in text and _parallel(text)))


def _map(db, call):
    # No nested expressions: a wrapper may already be limiting concurrency.
    return [
        db._either(*(f"Promise.$JOIN($LIST.map({prefix}{call % key}))"
                     for prefix in ("$ITEM => ", "async $ITEM => ", "async $ITEM => await ")
                     for key in ("$ITEM", "$ITEM.$PROP"))),
        db._matches("$JOIN", "^(all|allSettled)$"),
        db._matches("$LIST", db._NAME), db._matches("$ITEM", db._NAME),
    ]


def _checks(text, db):
    yield from _memory(text, db)
    yield from _cpu(text, db)
    if _fetch(text):
        yield from _fetch_checks(text, db)
    if not _pg(text):
        return
    yield from _pg_checks(text, db)


def _fetch_checks(text, db):
    sites = []
    if not _shadowed(text, "fetch"):
        sites.append("fetch")
    if "globalThis" in text and not _shadowed(text, "globalThis"):
        sites.append(r"globalThis\.fetch")
    if sites:
        site = db._matches("$SITE", "^(?:" + "|".join(sites) + ")$")
        if _dispatch(text):
            yield from _dispatch_rules(text, db, site)
        yield from _resilience(text, db, site)
        if _parallel(text):
            yield "fetch", _HTTP, [
                *_map(db, "$SITE(%s)"), site, {"focus-metavariable": "$SITE"},
            ]


def _pg_checks(text, db):
    if "Pool" in text and _parallel(text) and "query" in text:
        yield "pg-map", _PG_MAP, [
            db._POOL, *_map(db, "$POOL.query($SQL, [%s])"),
            db._matches("$SQL", r"""^(?:[A-Za-z_]\w*|'[^']*'|"[^"]*")$"""),
            {"focus-metavariable": "$POOL"},
        ]
    if "Pool" in text and _two_checkouts(text):
        first = "const $A = await $POOL.connect();\n"
        second = "const $B = await $POOL.connect();"
        yield "pg-nested", _NESTED, [
            db._POOL, db._either(first + second, first + "try { " + second +
                                 "\n... } finally { $A.release(); }"),
            {"focus-metavariable": "$B"},
        ]
    if not _construction(text):
        return
    header = "for (const $ITEM of $LIST)"
    for kind in ("Client", "Pool"):
        if kind not in text:
            continue
        uses = ["connect()"]
        if kind == "Pool":
            uses.append("query(...)")
        yield "pg-" + kind.lower(), _LOOP, [
            {"pattern-inside": f"import {{ {kind} }} from 'pg';\n..."},
            db._either(*(f"{header} {{ const $DB = new pg.{kind}();\nawait $DB.{use};\n... }}"
                         for use in uses)),
            db._matches("$LIST", db._NAME),
            *[{"pattern-not-inside": f"{header} {{ ...\n{stop}; }}"}
              for stop in ("break", "break $LABEL", "return ...", "throw ...")],
            {"focus-metavariable": "$DB"},
        ]


def rules_for(text, db):
    rules = [
        {"id": "mainframe.cost.node-" + key, "languages": ["javascript", "typescript"],
         "severity": "WARNING", "message": label, "patterns": patterns,
         "options": {"constant_propagation": False, "go_deeper_stmt": False, "go_deeper_expr": False}}
        for key, label, patterns in _checks(text, db)
    ]
    return rules, {rule["id"]: rule["message"] for rule in rules}
