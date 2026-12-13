"""Go database checks for a single typed Semgrep scan per candidate snapshot."""
import re

# Group methods by actual receiver. Each candidate snapshot gets one Semgrep process.
_GO_DB_APIS = {
    "database/sql": ("sql", {
        "Query QueryRow": "*DB *Tx *Stmt",
        "QueryContext QueryRowContext": "*DB *Conn *Tx *Stmt",
        "Begin Conn Prepare": "*DB",
        "BeginTx PrepareContext": "*DB *Conn",
    }),
    "github.com/jackc/pgx/v5/pgxpool": ("pgxpool", {
        "Query QueryRow Begin BeginTx SendBatch": "*Pool *Conn",
        "Acquire": "*Pool",
    }),
    "github.com/jackc/pgx/v5": ("pgx", {
        "Query QueryRow Begin SendBatch": "*Conn Tx",
        "BeginTx": "*Conn",
    }),
}
_GO_DB_HINTS = {
    "Query": "call rows.Close and check rows.Err, or use Exec if no rows are needed",
    "QueryRow": "call Scan and check its error to finish the query",
    "Begin": "keep the transaction and ensure Commit or Rollback on every path",
    "Conn": "return the connection with Close after use",
    "Acquire": "return the connection with Release after use",
    "Prepare": "keep the statement and Close it after use",
    "SendBatch": "Close batch results and check the error before reusing the connection",
}
_GO_DB_DISCARD = re.compile(r"\b_\s*(?:,(?!\s*\w+\s*:?=\s*range\b)|=[^=])")
_GO_DB_METHODS = {name for _, groups in _GO_DB_APIS.values() for names in groups for name in names.split()}
_GO_DB_CALL = re.compile(r"\.\s*(" + "|".join(sorted(_GO_DB_METHODS)) + r")\s*\(")
_GO_HEADER = re.compile(r'//[^\n]*|/\*[\s\S]*?(?:\*/|\Z)|"[^"\n]*"|`[^`]*`|\w+|[^\s]')


def _go_db_imports(text):
    # Semgrep resolves both aliases and package basenames. A foreign path with
    # the same last segment can satisfy an otherwise correct type constraint.
    imports = {}
    previous = ""
    for match in _GO_HEADER.finditer(text):
        token = match[0]
        if token in {"const", "var", "type", "func"}:
            break
        if token.startswith(("//", "/*")):
            continue
        if token.startswith(('"', "`")):
            path = token[1:-1]
            if "\\" in path:
                return
            default = re.sub(r"/v[0-9]+$", "", path).rsplit("/", 1)[-1]
            alias = previous if previous not in {"import", "(", ";", ""} else default
            imports[path] = (alias, default)
            previous = ""
        else:
            previous = token
    for path, (alias, _) in imports.items():
        if path not in _GO_DB_APIS or alias == "_" or not re.fullmatch(r"[a-zA-Z_]\w*", alias):
            continue
        if not any(alias in names for other, names in imports.items() if other != path):
            yield alias, *_GO_DB_APIS[path]


def _discard(method):
    call = f"$DB.{method}(...)"
    if method.startswith("QueryRow") or method == "SendBatch":
        discard = {"pattern": f"_ = {call}"}
    else:
        assign = f"$RESOURCE, $ERR := {call}\n"
        # A short declaration can reuse a variable already captured by a cleanup.
        named = {"patterns": [
            {"pattern-either": [
                {"pattern": assign + "_ = $RESOURCE\nreturn $ERR"},
                {"pattern": assign + "if $ERR != nil { return $ERR }\n_ = $RESOURCE\nreturn nil"},
            ]},
            {"pattern-not-inside": "func $F(...) { ...; var $RESOURCE $TYPE; ... }"},
            {"pattern-not-inside": "func $F(...) { ...; defer $G(...); ... }"},
            {"pattern-not-inside": "func $F(...) { ...; $G(..., func(...) { ... }, ...); ... }"},
        ]}
        discard = {"pattern-either": [{"pattern": f"_, $ERR = {call}"}, named]}
    return discard


def _typed_rule(alias, receiver_types, rule_id, hint, patterns):
    types = [("*" if t.startswith("*") else "") + alias + "." + t.lstrip("*")
             for t in receiver_types.split()]
    return {
        "id": rule_id, "languages": ["go"], "message": hint, "severity": "WARNING",
        "patterns": [
            *patterns,
            {"metavariable-type": {"metavariable": "$DB", "types": types}},
        ],
    }


# Keep the read grammar intentionally narrow. Dynamic SQL, locks, pagination,
# set predicates and expressions with side effects need application evidence.
_SELECT = re.compile(r'(?i)["`]\s*select\s+')
_LOOP_SOURCE = re.compile(r"\brange\b|\.\s*Next\s*\(")
_KEY_FILTER = re.compile(r'(?i)\bwhere\s+[\w."]+\s*=\s*(?:\$\d+|\?)')
_POINT_READ = (
    r'(?is)^["`]\s*select\s+(?:[\w.*,"]+\s+|count\(\*\)\s+)+from\s+[\w."]+'
    r'(?:\s+\w+)?\s+where\s+[\w."]+\s*=\s*(?:\$\d+|\?)'
    r'(?:\s+and\s+[\w."]+\s*=\s*(?:\$\d+|\?))*\s*;?\s*["`]$'
)
_SIMPLE = r'^[A-Za-z_]\w*$'
_PER_ITEM = "per-item read. Check query count as input grows and compare a batched lookup"
_REPEAT = "possible repeated read. Verify bindings and freshness before reuse"


def _matches(name, regex):
    return {"metavariable-regex": {"metavariable": name, "regex": regex}}


def _per_item(call):
    def lookup(key):
        return {"pattern": call + ", ..., " + key + ", ...)"}

    return [
        {"pattern-either": [
            {"patterns": [
                {"pattern-inside": "for $INDEX, $KEY := range $LIST { ... }"},
                _matches("$LIST", _SIMPLE),
                {"pattern-either": [lookup("$KEY"), lookup("$KEY.$FIELD")]},
            ]},
            {"patterns": [
                {"pattern-inside": "for $INDEX := range $LIST { ... }"},
                _matches("$LIST", _SIMPLE),
                lookup("$LIST[$INDEX]"),
            ]},
            {"patterns": [
                {"pattern-inside": "for $ROWS.Next() {\n...\n$ROWS.Scan(..., &$KEY, ...)\n...\n}"},
                lookup("$KEY"),
            ]},
        ]},
        _matches("$SQL", _POINT_READ),
        {"pattern-not-inside": "func(...) { ... }"},
        {"pattern-not-inside": "return " + call + ", ...)"},
        {"pattern-not-inside": "return " + call + ", ...).Scan(...)"},
        {"pattern-not-inside": "for ... { ...; break }"},
        {"pattern-not-inside": "for ... { ...; break $LABEL }"},
        {"pattern-not-inside": "for ... { ...; return ... }"},
        {"pattern-not-inside": "if $COND { ...; " + call + ", ...).Scan(...); ...; return ... }"},
        {"pattern-not-inside": "if $COND { ...; " + call + ", ...).Scan(...); ...; break }"},
    ]


def _repeated(call):
    # Require adjacent statements. A write, a refreshed key, or even a helper
    # call between them can change the second result.
    read = call + ", $KEY).Scan"
    first, second = read + "(&$OUT)", read + "(&$OTHER)"
    return [
        {"pattern-either": [
            {"pattern": first + "\n" + second + "\n"},
            {"pattern": (f"if $E := {first}; $E != nil {{ return $E }}\n"
                         f"if $ERR := {second}; $ERR != nil {{ return $ERR }}\n")},
        ]},
        _matches("$SQL", _POINT_READ), _matches("$KEY", _SIMPLE),
        _matches("$OUT", _SIMPLE), _matches("$OTHER", _SIMPLE),
        *([_matches("$CTX", _SIMPLE)] if "$CTX" in call else []),
        {"pattern-not-inside": "for ... { ... }"},
        {"pattern-not-inside": "func $F(...) { ...; $KEY := &$OUT; ... }"},
        {"metavariable-comparison": {"metavariable": "$KEY", "comparison": "str($KEY) != str($OUT)"}},
    ]


def rules_for(text):
    discard = _GO_DB_DISCARD.search(text)
    # Text can only rule out an expensive scan. Semgrep must prove the match.
    first = _SELECT.search(text) if "Query" in text else None
    reads = first and _KEY_FILTER.search(text, first.end())
    loops = reads and "for" in text and _LOOP_SOURCE.search(text)
    repeat = reads and text.count("Scan") >= 2 and _SELECT.search(text, first.end())
    if not (discard or loops or repeat):
        return [], {}
    calls = {}
    in_loop = set()
    for match in _GO_DB_CALL.finditer(text):
        method = match[1]
        calls[method] = calls.get(method, 0) + 1
        if loops and match.start() >= loops.end():
            in_loop.add(method)
    rules, labels = [], {}
    for alias, package, groups in _go_db_imports(text):
        for methods, types in groups.items():
            for method in sorted(calls.keys() & set(methods.split())):
                key = f"mainframe.go.{package}-{method.lower()}"
                prefix = f"Go {package}.{method}: "
                if discard:
                    hint = _GO_DB_HINTS[method.removesuffix("Context").removesuffix("Tx")]
                    labels[key] = prefix + hint
                    rules.append(_typed_rule(alias, types, key, hint, [_discard(method)]))
                if not reads or not method.startswith("Query"):
                    continue
                # A prepared sql.Stmt takes bindings only, never SQL text.
                receivers = types.replace(" *Stmt", "")
                context = "$CTX, " if package != "sql" or method.endswith("Context") else ""
                call = f"$DB.{method}({context}$SQL"
                if method in in_loop:
                    labels[key + "-loop"] = prefix + _PER_ITEM
                    loop = _typed_rule(alias, receivers, key + "-loop", _PER_ITEM, _per_item(call))
                    # A conditional exit inside the loop is not a terminal statement.
                    loop["options"] = {"go_deeper_stmt": False}
                    rules.append(loop)
                if repeat and method.startswith("QueryRow") and calls[method] > 1:
                    labels[key + "-repeat"] = prefix + _REPEAT
                    rules.append(_typed_rule(alias, receivers, key + "-repeat", _REPEAT, _repeated(call)))
    return rules, labels
