"""One local JS/TS scan for high-confidence node-postgres and Prisma patterns."""
import re

_RESOURCE = "Node DB resource: keep the pg client and release it in finally"
_LOOP = "Node DB per-item: measure query count as N grows and compare batching"
_REPEAT = "Node DB repeat: verify bindings and freshness before reusing the result"
_WAIT = "Node DB wait: move the wait outside the transaction if atomicity permits"
_NAME = r"^[A-Za-z_]\w*$"
_DISCARD = re.compile(r"(?m)(?:^|[;{}])[ \t]*(?:await\s+)?[\w$]+\s*\.\s*connect\s*\(\s*\)")
_SELECT = r"""(?is)^['"`]\s*select\s+[\w.*,"]+\s+from\s+[\w."]+\s+where\s+[\w."]+\s*=\s*\$1\s*;?\s*['"`]$"""
_FIND = r"find(?:Unique|First|Many)"
_WHERE = r"^\{\s*where\s*:\s*\{\s*\w+\s*(?::\s*[A-Za-z_]\w*\s*)?,?\s*\}\s*,?\s*\}$"


def _matches(name, regex):
    return {"metavariable-regex": {"metavariable": name, "regex": regex}}


def _either(*patterns):
    return {"pattern-either": [{"pattern": p} for p in patterns]}


def _pg(kind, var):
    # Require the actual import even when a local namespace happens to be called pg.
    return {"pattern-either": [
        {"pattern-inside": f"{binding}\n...\nconst {var} = new {module}.{kind}(...);\n..."}
        for binding, module in (
            (f"import {{ {kind} }} from 'pg';", "pg"),
            ("import $PG from 'pg';", "$PG"),
            ("import * as $PG from 'pg';", "$PG"),
            ("const $PG = require('pg');", "$PG"),
        )
    ]}


_POOL = _pg("Pool", "$POOL")
_CLIENT = {"pattern-either": [
    _pg("Client", "$DB"),
    {"patterns": [_POOL, {"pattern-inside": "const $DB = await $POOL.connect();\n..."}]},
]}
_PG_QUERY = {"pattern-either": [_pg("Pool", "$DB"), _CLIENT]}
_PRISMA = {"pattern-either": [
    {"pattern-inside": f"import {{ PrismaClient{alias} }} from '@prisma/client';\n...\n"
                       f"const $DB = new {constructor}(...);\n..."}
    for alias, constructor in (("", "PrismaClient"), (" as $CTOR", "$CTOR"))
]}


def _checkout():
    # A callback or a computed argument can take ownership of the client.
    # Only match a terminal return after a query with a simple argument.
    start = "const $C = await $POOL.connect(); "
    query = "$C.query($TEXT)"
    terminal = {"patterns": [
        _either(start + "return " + query + ";", start + "return await " + query + ";",
                start + f"const $R = await {query}; return $R;",
                start + f"const $R = await {query}; return $R.rows;"),
        _matches("$TEXT", r"""^(?:[A-Za-z_]\w*|['"][^'"]*['"])$"""),
    ]}
    return [
        _POOL, {"pattern-either": [_either("$POOL.connect();", "await $POOL.connect();"), terminal]},
        {"pattern-not-inside": "return ...;"},
    ]


def _reads(prisma, loop, repeat):
    # Serial awaits only. Promise.all and same-tick Prisma lookups may batch.
    owner = _PRISMA if prisma else _PG_QUERY
    constraint = _matches("$METHOD", f"^{_FIND}$") if prisma else _matches("$SQL", _SELECT)
    name = "prisma" if prisma else "pg"
    if loop:
        call = ("await $DB.$MODEL.$METHOD({ where: { $FIELD: %s } })" if prisma
                else "await $DB.query($SQL, [%s])")
        header = "for (const $ITEM of $LIST)"
        yield name + "-loop", _LOOP, [
            owner, constraint, _matches("$LIST", _NAME), _matches("$ITEM", _NAME),
            _either(*(f"{header} {{ {prefix}{call % key};\n... }}"
                      for prefix in ("", "const $RESULT = ") for key in ("$ITEM", "$ITEM.$PROP"))),
            *[{"pattern-not-inside": f"{header} {{ ...\n{stop}; }}"}
              for stop in ("break", "break $LABEL", "return ...", "throw ...")],
            {"focus-metavariable": "$DB"},
        ]
    if repeat:
        call = "$DB.$MODEL.$METHOD($ARGS)" if prisma else "$DB.query($SQL, [$KEY])"
        yield name + "-repeat", _REPEAT, [
            owner, constraint, _matches("$ARGS", _WHERE) if prisma else _matches("$KEY", _NAME),
            {"pattern": f"const $A = await {call};\nconst $B = await {call};"},
            {"pattern-not-inside": "for (...) { ... }"},
            {"pattern-not-inside": "while (...) { ... }"},
        ]


def _waits(text, prisma):
    # The wait must follow entry directly or one visible operation on the same
    # transaction. An intervening call can commit, release, or transfer ownership.
    if prisma:
        start = "$DB.$transaction(async ($TX) => { "
        query = "$TX.$MODEL.$METHOD(...)"
        end = "\n... }, ...)"
        constraints = [_PRISMA]
    else:
        start = "await $DB.query($BEGIN);\n"
        query = "$DB.query($STMT, ...)"
        end = ""
        constraints = [_CLIENT, _matches("$BEGIN", r"""(?i)^['"`]\s*begin\s*;?\s*['"`]$""")]
    waits = []
    if re.search(r"\bawait\s+(?:globalThis\.)?fetch\s*\(", text):
        shadow = re.search(r"\b(?:function|const|let|var|import)\s+fetch\b|[(,{}]\s*fetch\s*[:,})=]", text)
        waits.append(("fetch", "$SITE($URL, ...)", [
            _matches("$SITE", r"^globalThis\.fetch$" if shadow else r"^(?:globalThis\.)?fetch$"),
            _matches("$URL", r"""^(?:[\w.]+|['"][^'"]+['"])$"""),
            {"pattern-not-regex": r"\bfetch\s*\([^;]*\bawait\b"},
        ]))
    if "node:timers/promises" in text and "setTimeout" in text:
        waits.append(("timer", "$SITE($MS)", [
            {"pattern-either": [
                {"pattern-inside": "import { setTimeout as $SITE } from 'node:timers/promises';\n..."},
                {"patterns": [
                    {"pattern-inside": "import { $SITE } from 'node:timers/promises';\n..."},
                    _matches("$SITE", "^setTimeout$"),
                ]},
            ]},
            _matches("$MS", r"^[1-9][0-9]{3,8}$"),
        ]))
    for kind, wait, filters in waits:
        forms = [f"await {wait};", f"const $X = await {wait};"]
        choices = []
        for prior in ("", f"await {query};\n", f"const $R = await {query};\n"):
            patterns = [_either(*(start + prior + site + end for site in forms))]
            if prior and not prisma:
                patterns.append(_matches("$STMT", r"""(?is)^['"]\s*(?:select|insert|update|delete)\s+[^;]+['"]$"""))
            choices.append({"patterns": patterns})
        yield ("prisma-" if prisma else "pg-") + kind, _WAIT, [
            *constraints, {"pattern-either": choices}, *filters, {"focus-metavariable": "$SITE"},
        ]


def _checks(text):
    if "new" not in text:
        return
    loop = re.search(r"\bfor\s*\(\s*const\b", text)
    if re.search(r"""['"]pg['"]""", text):
        if "Pool" in text and "connect" in text and (_DISCARD.search(text) or "return" in text and "query" in text):
            yield "pg-resource", _RESOURCE, _checkout()
        if "query" in text and re.search(r"(?i)\bwhere\s+[\w.\"]+\s*=\s*\$1", text):
            yield from _reads(False, loop, len(re.findall(r"(?i)\bselect\s+", text)) > 1)
        if "query" in text and re.search(r"(?i)\bbegin\b", text):
            yield from _waits(text, False)
    if "@prisma/client" in text and "PrismaClient" in text:
        if "where" in text and re.search(_FIND, text):
            yield from _reads(True, loop, len(re.findall(_FIND, text)) > 1)
        if "$transaction" in text:
            yield from _waits(text, True)


def _rule(key, label, patterns):
    return {"id": key, "languages": ["javascript", "typescript"],
            "severity": "WARNING", "message": label, "patterns": patterns,
            "options": {"constant_propagation": False, "go_deeper_stmt": False, "go_deeper_expr": False}}


def _local_loaders():
    # Semgrep normalizes require("pg") even for a locally supplied loader.
    for arg in ("require", "require: $TYPE", "{require}"):
        yield {"pattern-not-inside": f"function $F(..., {arg}, ...) {{ ... }}"}
        yield {"pattern-not-inside": f"(..., {arg}, ...) => {{ ... }}"}
    for binding in ("const require = $X;", "const {require} = $X;", "function require(...) { ... }",
                    "import require from '$X';", "import {require} from '$X';"):
        yield {"pattern-not-inside": binding + "\n..."}


def rules_for(text, *, access=()):
    rules = [_rule("mainframe.node.db-" + key, label, patterns) for key, label, patterns in _checks(text)]
    if access and "query" in text and "new" in text and re.search(r"""['"]pg['"]""", text):
        shadows = list(_local_loaders()) if re.search(r"""\brequire\s*\(\s*['"]pg['"]""", text) else []
        for slug, regex, label in access:
            rules.append(_rule("mainframe.access.pg-" + slug, label, [
                _PG_QUERY, {"pattern": "$DB.query($SQL, ...)"}, *shadows,
                _matches("$SQL", r"""^['"]"""), _matches("$SQL", regex),
            ]))
    return rules, {rule["id"]: rule["message"] for rule in rules}
