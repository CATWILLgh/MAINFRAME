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


def _copies(text):
    return "fs/promises" in text and "readFile" in text and "writeFile" in text


def _grows(text):
    return (("[]" in text or "Buffer.alloc(0)" in text)
            and ("[..." in text or ".concat" in text)
            and ("reduce" in text or "let " in text and "for " in text))


def _shadowed(text, name):
    return re.search(rf"\b(?:function|class|const|let|var|import|as)\s+{name}\b"
                     rf"|[(,{{}}]\s*{name}\s*[:,}})=]|\b{name}\s*=>", text)


def _memory(text, db):
    if _copies(text):
        yield "file-copy", _COPY, [
            {"pattern-either": [
                {"pattern-inside": f"import {binding} from '{module}';\n..."}
                for module in ("node:fs/promises", "fs/promises")
                for binding in ("* as $FS", "$FS")
            ]},
            {"pattern": "await $FS.writeFile($DEST, await $FS.readFile($SRC))"},
            db._matches("$SRC", db._NAME), db._matches("$DEST", db._NAME),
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
            and ("[..." in text or "Array.from" in text or "function" in text and "[]" in text))


def _sort(text):
    return "push" in text and "sort" in text and "for" in text and "[]" in text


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
            db._matches("$LIST", db._NAME), db._matches("$SORT", "^sort$"),
            {"focus-metavariable": "$SORT"},
        ]


def _parallel(text):
    return ("Promise" in text and "map" in text and "=>" in text
            and re.search(r"\bPromise\s*\.\s*all(?:Settled)?\s*\(", text) is not None)


def _pg(text):
    return "new" in text and ("'pg'" in text or '"pg"' in text)


def _construction(text):
    return ("for" in text and ("connect" in text or "query" in text)
            and re.search(r"\bfor\s*\(\s*const\b[^)]*\)\s*\{\s*const\s+\w+\s*=\s*new\b", text) is not None)


def candidate(text):
    if _search(text) or _sort(text) or _copies(text) or _grows(text):
        return True
    if "fetch" in text and _parallel(text):
        return True
    if not _pg(text):
        return False
    return _construction(text) or ("Pool" in text and (
        text.count("connect") >= 2 or "query" in text and _parallel(text)))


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
    if _parallel(text) and "fetch" in text:
        shadow = _shadowed(text, "fetch")
        yield "fetch", _HTTP, [
            *_map(db, "$SITE(%s)"),
            db._matches("$SITE", r"^globalThis\.fetch$" if shadow else r"^(?:globalThis\.)?fetch$"),
            {"focus-metavariable": "$SITE"},
        ]
    if not _pg(text):
        return
    if "Pool" in text and _parallel(text) and "query" in text:
        yield "pg-map", _PG_MAP, [
            db._POOL, *_map(db, "$POOL.query($SQL, [%s])"),
            db._matches("$SQL", r"""^(?:[A-Za-z_]\w*|'[^']*'|"[^"]*")$"""),
            {"focus-metavariable": "$POOL"},
        ]
    if "Pool" in text and text.count("connect") >= 2:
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
    if not candidate(text):
        return [], {}
    rules = [
        {"id": "mainframe.cost.node-" + key, "languages": ["javascript", "typescript"],
         "severity": "WARNING", "message": label, "patterns": patterns,
         "options": {"constant_propagation": False, "go_deeper_stmt": False, "go_deeper_expr": False}}
        for key, label, patterns in _checks(text, db)
    ]
    return rules, {rule["id"]: rule["message"] for rule in rules}
