"""Conservative Go resource and CPU checks for the shared scan."""
import re

_SQL = "database/sql"
_PGX = "github.com/jackc/pgx/v5/pgxpool"
_HTTP = "net/http"
_POOLS = {_SQL: ("sql", "DB", "Conn"), _PGX: ("pgxpool", "Pool", "Acquire")}
_CHECKOUT = re.compile(r"\.\s*(BeginTx|Begin|Acquire|Conn)\s*\(")
_WORK = re.compile(r"\.\s*(?:(?:Query(?:Row)?|Exec)(?:Context)?|Begin(?:Tx)?|Conn|Acquire|Get|Post(?:Form)?|Do|Head)\s*\(")
_GO = re.compile(r"\bgo\s+")
_NEW = re.compile(r"\.\s*(?:Open|New)\s*\(|\.\s*Transport\s*\{")


def _copy_candidate(text):
    return ("ReadAll" in text and "NewReader" in text and "Copy" in text and "bytes" in text
            and not re.search(r"LimitReader|LimitedReader|MaxBytesReader|SectionReader", text))


def _concat_candidate(text):
    return ("+=" in text and "range" in text
            and re.search(r'(?:\bvar\s+\w+\s+string|:=\s*"")\s*(?:;\s*)?for\b', text))


def candidate(text):
    if _copy_candidate(text) or _concat_candidate(text):
        return True
    if "range" in text and (
        "regexp" in text and re.search(r'\.\s*(?:Must)?Compile\s*\(\s*["`]', text)
        or "slices" in text and re.search(r"\.\s*(?:Index|Sort)\s*\(", text)
    ):
        return True
    if not any(path in text for path in (*_POOLS, _HTTP)):
        return False
    if "range" in text:
        launch = _GO.search(text)
        if _NEW.search(text) or launch and _WORK.search(text, launch.end()):
            return True
    first = _CHECKOUT.search(text) if "defer" in text else None
    return bool(first and _WORK.search(text, first.end()))


def _rule(name, message, patterns, category="concurrency"):
    return {
        "id": "mainframe.cost.go-" + name, "message": f"Go {category}: {message}",
        "severity": "WARNING", "languages": ["go"], "patterns": patterns,
        "options": {"go_deeper_stmt": False, "go_deeper_expr": False},
    }


def _either(forms):
    return {"pattern-either": [{"pattern": form} for form in forms]}


def _fanout(name, methods, receiver, db):
    # The entire loop must launch work directly. A pacing operation before
    # dispatch, a wait after it or a limiter inside the closure breaks the match.
    call = "$SITE.$METHOD(..., $ITEM, ...)"
    launches = ["go " + call]
    for statement in (call, "$R, $ERR := " + call, call + ".Scan(...)"):
        launches.extend([
            "go func() { " + statement + "; ... }()",
            "$WG.Add(1); go func() { defer $WG.Done(); " + statement + "; ... }()",
        ])
    return _rule("fanout-" + name, "goroutine per item. Check limits and wait times", [
        _either("for $I, $ITEM := range $LIST { " + launch + " }" for launch in launches),
        db._matches("$METHOD", "^(" + methods + ")$"), receiver,
        {"focus-metavariable": "$SITE"},
    ])


def _nested(name, alias, kind, checkout, db):
    # No intervening statements: a helper might release the connection or
    # replace the pool. Anchor the finding at the second checkout.
    begin = "$C, $ERR := $DB.$OPEN(...)\nif $ERR != nil { return ... }\ndefer $C.$END(...)\n"
    call = "$DB.$METHOD(...)"
    return _rule("nested-" + name, "second request to held pool. Check capacity waits", [
        _either(begin + form + "\n" for form in (call, "$R, $E := " + call, call + ".Scan(...)")),
        {"metavariable-type": {"metavariable": "$DB", "type": "*" + alias + "." + kind}},
        db._matches("$DB", db._SIMPLE),
        db._matches("$OPEN", "^(BeginTx|Begin|" + checkout + ")$"),
        db._matches("$END", "^(Rollback|Commit|Close|Release)$"),
        db._matches("$METHOD", "^(BeginTx|Begin|Query(Row)?(Context)?|Exec(Context)?|" + checkout + ")$"),
        {"focus-metavariable": "$METHOD"},
    ])


def _build(name, alias, db):
    patterns = [db._matches("$PKG", "^" + alias + "$"), {"focus-metavariable": "$PKG"}]
    if name == "http":
        form = "$CLIENT := &$PKG.Client{Transport: &$PKG.Transport{}}"
        message = "fresh HTTP transport in loop. Check connection reuse"
    else:
        call = 'Open("...", $DSN)' if name == "sql" else "New($CTX, $DSN)"
        form = "$POOL, $ERR := $PKG." + call
        message = "pool created in loop. Check reuse for the same DSN"
        patterns.extend([
            {"pattern-not": "for ... { ...; $DSN = $NEXT; ... }"},
            db._matches("$DSN", r'^(?:[a-zA-Z_]\w*|"[^"]*"|`[^`]*`)$'),
            {"metavariable-comparison": {"metavariable": "$DSN",
             "comparison": "str($DSN) != str($ITEM) and str($DSN) != str($I)"}},
        ])
    return _rule("build-" + name, message, [
        {"pattern": "for $I, $ITEM := range $LIST { " + form + "; ... }"},
        {"pattern-not": "for ... { ...; return ... }"},
        {"pattern-not": "for ... { ...; break }"},
        *patterns,
    ])


def _cpu_rules(text, imports, db):
    # Only the first statement of a range body. A guarded initialization,
    # earlier mutation or deferred callback would need control-flow evidence.
    def loop(name, alias, message, forms, *constraints):
        return _rule(name, message, [
            _either("for $I, $ITEM := range $LIST { " + form + " }" for form in forms),
            db._matches("$LIST", db._SIMPLE), db._matches("$PKG", "^" + alias + "$"),
            {"pattern-not-regex": r"\b(?:break|return|goto|panic)\b"},
            *constraints, {"focus-metavariable": "$PKG"},
        ], category="CPU")

    regexp = imports.get("regexp")
    if regexp and db._unshadowed(text, regexp) and re.search(rf"\b{regexp}\s*\.\s*(?:Must)?Compile\s*\(", text):
        yield loop("regexp", regexp, "literal regexp in loop. Check safe reuse", [
            "$R := $PKG.MustCompile($PATTERN); ...",
            "$R, $ERR := $PKG.Compile($PATTERN); ...",
            "if $PKG.MustCompile($PATTERN).MatchString($ITEM) { ... }",
        ], db._matches("$PATTERN", r'^(?:"(?:[^"\\]|\\.)*"|`[^`]*`)$'))

    slices = imports.get("slices")
    if not slices or not db._unshadowed(text, slices):
        return
    if re.search(rf"\b{slices}\s*\.\s*Index\s*\(", text):
        yield loop("index", slices, "slice rescanned per item. Preserve first-match semantics", [
            "$POS := $PKG.Index($LIST, $ITEM); ...",
        ])
    if db._unshadowed(text, "append") and re.search(rf"\b{slices}\s*\.\s*Sort\s*\(", text) and "append" in text:
        yield loop("sort", slices, "growing slice sorted per append. Check if one sort suffices", [
            "$OUT = append($OUT, $ITEM); $PKG.Sort($OUT)",
        ], db._matches("$OUT", db._SIMPLE), {"metavariable-comparison": {
            "metavariable": "$OUT", "comparison": "str($OUT) != str($LIST)",
        }})


def _memory_rules(text, imports, db):
    if _concat_candidate(text) and not re.search(r"\btype\s+string\b", text):
        loop = "\nfor $I, $PART := range $PARTS { $OUT += $PART }\n"
        yield _rule("concat", "growing string copied in loop. Compare strings.Builder", [
            _either(['$OUT := ""' + loop, "var $OUT string" + loop]),
            db._matches("$PARTS", db._SIMPLE),
            {"metavariable-comparison": {"metavariable": "$OUT",
             "comparison": "str($OUT) != str($PART) and str($OUT) != str($I)"}},
            {"focus-metavariable": "$PART"},
        ], category="memory")

    io, buf = imports.get("io"), imports.get("bytes")
    if not (_copy_candidate(text) and io and buf and db._unshadowed(text, io) and db._unshadowed(text, buf)):
        return
    # Streaming can expose partial output on a read error. Restrict advice
    # to an immediate copy and return with no other visible use of the data.
    start = "$DATA, $ERR := $IO.ReadAll($SRC)\nif $ERR != nil { return $ERR }\n"
    copy = "$IO.Copy($DST, $BUF.NewReader($DATA))"
    yield _rule("buffer", "full read before copy. Check partial writes before streaming", [
        _either([start + "_, $ERR = " + copy + "\nreturn $ERR\n",
                 start.replace("return $ERR", "return 0, $ERR") + "return " + copy + "\n"]),
        db._matches("$IO", "^" + io + "$"), db._matches("$BUF", "^" + buf + "$"),
        db._matches("$SRC", db._SIMPLE), db._matches("$DST", db._SIMPLE),
        {"metavariable-type": {"metavariable": "$SRC", "types": [io + ".Reader", io + ".ReadCloser"]}},
        {"focus-metavariable": "$SRC"},
    ], category="memory")


def rules_for(text, db):
    if not candidate(text):
        return [], {}
    imports = dict(db._imports(text))
    rules = list(_cpu_rules(text, imports, db)) if "range" in text else []
    rules.extend(_memory_rules(text, imports, db))
    fanout = "range" in text and _GO.search(text) and _WORK.search(text)
    for path in (*_POOLS, _HTTP):
        alias = imports.get(path)
        if not alias:
            continue
        http = path == _HTTP
        name, kind, checkout = ("http", "Client", "") if http else _POOLS[path]
        if not http and _CHECKOUT.search(text) and "defer" in text:
            rules.append(_nested(name, alias, kind, checkout, db))
        if fanout:
            methods = db._HTTP_METHODS if http else "Query(Row)?(Context)?|Exec(Context)?"
            if http and db._unshadowed(text, alias):
                rules.append(_fanout("http-package", methods, db._matches("$SITE", "^" + alias + "$"), db))
            if alias + "." + kind in text:
                receiver = {"metavariable-type": {"metavariable": "$SITE", "type": "*" + alias + "." + kind}}
                rules.append(_fanout(name, methods + "|Do" if http else methods, receiver, db))
        construct = {"http": "Transport", "pgxpool": "New", "sql": "Open"}[name]
        if "range" in text and re.search(rf"\b{alias}\s*\.\s*{construct}\b", text) and db._unshadowed(text, alias):
            rules.append(_build(name, alias, db))
    return rules, {rule["id"]: rule["message"] for rule in rules}
