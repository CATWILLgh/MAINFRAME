"""Conservative Node concurrency advisories sharing the database scan."""
import re

_PG_MAP = "Node concurrency: measure pool waits and compare batched queries"
_HTTP = "Node concurrency: check request limits and bound concurrent fetches"
_NESTED = "Node concurrency: check pool capacity before a second checkout"
_LOOP = "Node concurrency: check if one pg pool can serve the loop"


def _parallel(text):
    return ("Promise" in text and "map" in text and "=>" in text
            and re.search(r"\bPromise\s*\.\s*all(?:Settled)?\s*\(", text) is not None)


def _pg(text):
    return "new" in text and ("'pg'" in text or '"pg"' in text)


def _construction(text):
    return ("for" in text and ("connect" in text or "query" in text)
            and re.search(r"\bfor\s*\(\s*const\b[^)]*\)\s*\{\s*const\s+\w+\s*=\s*new\b", text) is not None)


def candidate(text):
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
    if _parallel(text) and "fetch" in text:
        shadow = re.search(r"\b(?:function|const|let|var|import|as)\s+fetch\b|[(,{}]\s*fetch\s*[:,})=]|\bfetch\s*=>", text)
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
