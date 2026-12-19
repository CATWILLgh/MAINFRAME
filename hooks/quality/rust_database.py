"""Narrow SQLx and lock advisories for the managed Rust Semgrep parser."""
import re


_NAME = r"^(?!_$)[a-zA-Z_]\w*$"
_LOOKUP = (
    r'(?i)^"\s*select\s+[\w.*]+(?:\s*,\s*[\w.*]+)*\s+from\s+[\w.]+\s+where\s+'
    r'[\w.]+\s*=\s*(?:\$1|\?)\s*;?\s*"$'
)
_READ = "sqlx::query($SQL).bind($KEY).$FETCH($POOL).await?"
_BEGIN = "let $OWNER = $DB.begin().await?;"
_POOLS = ("sqlx::PgPool", "sqlx::MySqlPool", "sqlx::SqlitePool", "sqlx::AnyPool")


def _matches(name, regex):
    return {"metavariable-regex": {"metavariable": name, "regex": regex}}


def _either(*patterns):
    return {"pattern-either": [{"pattern": item} for item in patterns]}


def _receiver(text, paths):
    # Rust type matching alone accepts unrelated modules with the same
    # basename. Require the exact parameter spelling or a direct use statement.
    def typed(names):
        return _matches("$TYPE", r"^(?:&\s*)?(?:" + "|".join(names) + r")(?:<.+>)?$")

    fn = {"pattern-inside": "fn $F(..., $DB: $TYPE, ...) { ... }"}
    types = [{"patterns": [fn, typed(paths)]}]
    for path in paths:
        if re.search(rf"\buse\s+{path}\s*;", text):
            types.append({"patterns": [
                fn, {"pattern-inside": f"use {path}; ..."},
                typed([path.split("::")[-1]]),
            ]})
    return [{"pattern-either": types}]


def _waits(start, transaction):
    # Adjacent statements only. Allow one direct SQLx operation borrowing
    # the transaction. An arbitrary intervening statement could move the guard.
    prefixes = [start]
    if transaction:
        prefixes.append(start + " $QUERY.execute(&mut *$OWNER).await?;")
    return [
        _either(*(f"{prefix} {site}" for prefix in prefixes for site in (
            "$WAIT.await;", "$WAIT.await?;", "let $RESPONSE = $WAIT.await?;", "let $RESPONSE = $WAIT.await;",
        ))),
        _matches("$OWNER", _NAME),
        {"metavariable-pattern": {"metavariable": "$WAIT", "pattern-either": [
            {"patterns": [
                {"pattern": "reqwest::get($URL)"},
                # Argument evaluation could release the guard before the request.
                _matches("$URL", r'^(?:&?[\w.]+|"[^"]+")$'),
            ]},
            {"patterns": [
                {"pattern": "tokio::time::sleep(std::time::Duration::from_secs($N))"},
                _matches("$N", r"^[1-9][0-9]*$"),
            ]},
        ]}},
        {"focus-metavariable": "$WAIT"},
    ]


def _access(text, plans):
    if not plans or "fetch_" not in text or "query" not in text or "Pool" not in text:
        return
    # A grouped self import also binds the module, e.g. drivers::sqlx::{self, Pool}.
    if re.search(r"\b(?:struct|enum|trait|type)\s+sqlx\b|[{,]\s*sqlx\s*[,}]"
                 r"|(?:\w\s*::|[{,])\s*sqlx\s*::\s*\{[^{};]*\bself\s*[,}]", text):
        return
    # Semgrep strips qualifiers from owned parameter types. Accept a basename
    # only if every use of that name in this file spells the SQLx path.
    pools = []
    for path in _POOLS:
        if path not in text:
            continue
        name = path.split("::")[-1]
        rest = re.sub(rf"(?<![\w:]){path}\b", "", text)
        if re.search(rf"(?:::|\b(?:struct|type|as|enum)\b)\s*{name}\b", rest):
            continue
        pools.append(path)
        if not re.search(rf"\b{name}\b", rest):
            pools.append(name)
    if not pools:
        return
    pool = _receiver(text, pools)
    for slug, regex, label in plans:
        yield slug, label, [
            _either("sqlx::query($SQL).$FETCH($DB).await", "sqlx::query($SQL).$FETCH(&$DB).await"),
            *pool, _matches("$SQL", regex), _matches("$FETCH", "^fetch_(one|optional|all)$"),
            {"pattern-not-inside": "async { ... }"},
            {"pattern-not-inside": "async move { ... }"},
            {"focus-metavariable": "$SQL"},
        ]


def rules_for(text, *, access=()):
    rules = []

    def add(key, label, patterns, *, plan=False):
        rules.append({
            "id": ("mainframe.access.rust-" if plan else "mainframe.rust.db-") + key, "languages": ["rust"],
            "message": label if plan else "Rust DB " + label, "severity": "WARNING", "patterns": patterns,
            "options": {"go_deeper_stmt": False, "go_deeper_expr": False},
        })

    if "await" not in text:
        return [], {}
    # Semgrep resolves a local module or renamed import as the real crate.
    sqlx = "sqlx" in text and not re.search(r"\b(?:mod|as)\s+sqlx\b|::\s*sqlx\s*;", text)
    if sqlx:
        for rule in _access(text, access):
            add(*rule, plan=True)
    begin = sqlx and "begin" in text and "Pool" in text
    if begin and re.search(r"\blet\s+_\s*=", text):
        pool = _receiver(text, _POOLS)
        add("discard", "resource: keep the SQLx transaction or remove the unused begin", [
            _either("let _ = $DB.begin().await?;", "let _ = $DB.begin().await;"),
            *pool,
        ])
        if "commit" in text:
            add("commit", "resource: handle the discarded SQLx commit result", [
                {"pattern": _BEGIN + " ... let _ = $OWNER.$COMMIT().await;"},
                *pool, _matches("$COMMIT", "^commit$"), {"focus-metavariable": "$COMMIT"},
            ])
    if sqlx and "bind" in text and "fetch_" in text and re.search(r'(?i)"\s*select\s+', text):
        read = [_matches("$SQL", _LOOKUP), _matches("$FETCH", "^fetch_(one|optional|all)$")]
        if re.search(r"\bfor\s+\w+\s+in\b", text):
            add("loop", "per-item: measure query count and compare a batched lookup", [
                _either(*("for $KEY in $ITEMS { let $ROW = " + call + "; ... }"
                          for call in (_READ, _READ.replace("$KEY", "$KEY.$FIELD")))),
                {"focus-metavariable": "$ROW"},
                *read, _matches("$ITEMS", r"^&?\w+(?:\.iter\(\))?$"),
                # Rust accepts both a statement and a final expression.
                *[{"pattern-not-inside": f"for $KEY in $ITEMS {{ ... {stop}{tail} }}"}
                  for stop in ("break", "break '$LABEL", "return ...") for tail in ("; ...", "")],
            ])
        if text.count("fetch_") > 1:
            add("repeat", "repeat: verify bindings and freshness before reusing this read", [
                {"pattern": f"let $OUT = {_READ}; let $OTHER = {_READ};"},
                *read, _matches("$KEY", _NAME), _matches("$POOL", r"^&?\w+$"),
                {"pattern-not-inside": "for $K in $LIST { ... }"},
                {"metavariable-comparison": {"metavariable": "$OUT",
                                             "comparison": "str($OUT) != str($KEY)"}},
            ])
    wait = "reqwest" in text or ("tokio" in text and "sleep" in text and "from_secs" in text)
    if wait and not re.search(r"\b(?:mod|as)\s+(?:tokio|reqwest)\b|::\s*(?:tokio|reqwest)\s*;", text):
        if begin:
            add("tx", "wait: move the wait outside the SQLx transaction if safe",
                _receiver(text, _POOLS) + _waits(_BEGIN, True))
        for kind, methods in (("Mutex", ("lock",)), ("RwLock", ("read", "write"))):
            if "tokio" in text and kind in text:
                for method in methods:
                    if re.search(rf"\.\s*{method}\s*\(", text):
                        start = f"let $OWNER = $DB.{method}().await;"
                        add(method, "wait: shorten the Tokio lock scope and recheck state",
                            _receiver(text, ["tokio::sync::" + kind]) + _waits(start, False))
    return rules, {rule["id"]: rule["message"] for rule in rules}
