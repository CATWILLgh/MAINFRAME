"""Conservative Go resource and resilience checks for the shared scan."""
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


def _front_candidate(text):
    return ("copy" in text and "len" in text and "for" in text
            and re.search(r"\bcopy\s*\(\s*(\w+)\s*,\s*\1\s*\[\s*1\s*:\s*\]", text)
            and re.search(r"\bfor\s+len\s*\(\s*\w+\s*\)\s*>\s*0\s*\{", text))


_CANCEL = re.compile(r",\s*_\s*:?=\s*\w+\s*\.\s*With(?:Timeout|Cancel|Deadline)(?:Cause)?\s*\(")


def _retry_candidate(text):
    return ("continue" in text and re.search(r"\bfor\s*\{\s*\w+\s*,\s*\w+\s*:?=", text)
            and re.search(r"!=\s*nil\s*\{\s*continue\b", text) and _WORK.search(text))


def _dispatch_candidate(text):
    return (_HTTP in text and "range" in text and _WORK.search(text)
            and ("NewLimiter" in text or "NewWeighted" in text or "chan" in text and "<-" in text))


# Only first-statement work in a simple range body can qualify. Keep
# top-level regexp initialization and one final sort out of the scan.
_CPU_BODY = r"\brange\s+\w+\s*\{[^{}]*\.\s*"


def candidate(text):
    if _dispatch_candidate(text):
        return True
    if "context" in text and _CANCEL.search(text):
        return True
    if _copy_candidate(text) or _concat_candidate(text) or _front_candidate(text):
        return True
    if "range" in text and (
        "regexp" in text and re.search(_CPU_BODY + r'(?:Must)?Compile\s*\(\s*["`]', text)
        or "slices" in text and re.search(_CPU_BODY + r"(?:Index|Sort)\s*\(", text)
    ):
        return True
    if not any(path in text for path in (*_POOLS, _HTTP)):
        return False
    if _retry_candidate(text):
        return True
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
        db._matches("$LIST", db._SIMPLE), db._matches("$METHOD", "^(" + methods + ")$"), receiver,
        {"focus-metavariable": "$SITE"},
    ])


def _nested(name, alias, kind, checkout, db):
    # No intervening statements: a helper might release the connection or
    # replace the pool. Anchor the finding at the second checkout.
    begin = "$C, $ERR := $DB.$OPEN(...)\nif $ERR != nil { return ... }\ndefer $C.$END(...)\n"
    # Argument evaluation precedes checkout. A helper or channel receive may
    # already have released the first resource. Admit only direct values.
    arg = r'(?:[a-zA-Z_]\w*(?:\.\w+)*|-?[0-9]+(?:\.[0-9]+)?|"(?:[^"\\]|\\.)*"|`[^`]*`)'
    call = "$DB.$METHOD($...ARGS)"
    return _rule("nested-" + name, "second request to held pool. Check capacity waits", [
        {"pattern-either": [
            {"patterns": [
                _either(begin + form + "\n" for form in (call, "$R, $E = " + call, call + ".Scan(...)")),
                db._matches("$...ARGS", rf"^{arg}(?:\s*,\s*{arg})*$"),
            ]},
            # Semgrep leaves an empty argument-list metavariable unbound.
            _either(begin + lhs + "$DB.$METHOD()\n" for lhs in ("", "$R, $E = ")),
        ]},
        {"metavariable-type": {"metavariable": "$DB", "type": "*" + alias + "." + kind}},
        # Deferred arguments run now as well. Accept Close(), Release(),
        # Commit()/Rollback() or one simple context identifier.
        {"pattern-not-regex": r"\bdefer\b(?!\s+\w+\s*\.\s*\w+\s*\(\s*(?:\w+\s*)?\))"},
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


def _front_builtins(text, db):
    # Comments can separate a function declaration from its name.
    if "/*" in text or "//" in text:
        text = db._GO_HEADER.sub(lambda m: " " if m[0].startswith(("/*", "//")) else m[0], text)
    if not all(db._unshadowed(text, name) for name in ("copy", "len")):
        return False
    # Also exclude parenthesized callback types and dot imports.
    return not re.search(r'\bfunc\s+(?:copy|len)\b|\b(?:copy|len)\s*\(\s*func\b'
                         r'|(?:\bcopy|\blen|[\s(;]\.)\s*["`]', text)


def _memory_rules(text, imports, db):
    if _front_candidate(text) and _front_builtins(text, db):
        yield _rule("front", "tail copied per item. Compare a head index and check retention", [
            _either("for len($Q) > 0 { " + read +
                    "$COPY($Q, $Q[1:]); $Q = $Q[:len($Q)-1] }"
                    for read in ("", "$USE($Q[0]); ")),
            db._matches("$Q", db._SIMPLE), db._matches("$COPY", "^copy$"),
            {"focus-metavariable": "$COPY"},
        ], category="memory")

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


def _retry(name, methods, receiver, db):
    # Match the entire path to continue. Even argument evaluation could
    # throttle or stop the loop, so admit only simple bindings or literals.
    http = name.startswith("http")
    args = "$ARG" if http else "$CTX, $ARG"
    call = "$VALUE, $ERR := $SITE.$METHOD(" + args + ")"
    return _rule("retry-" + name, "immediate retry. Check bounds, cancellation and safe replay", [
        {"pattern": "for {\n" + call + "\nif $ERR != nil { continue }\n...\n}"},
        receiver, db._matches("$SITE", db._SIMPLE), db._matches("$METHOD", "^(" + methods + ")$"),
        db._matches("$ARG", r'^(?:[a-zA-Z_]\w*|"(?:[^"\\]|\\.)*"|`[^`]*`)$'),
        *([] if http else [db._matches("$CTX", db._SIMPLE)]),
        {"focus-metavariable": "$SITE"},
    ], category="resilience")


def _dispatch_rules(text, imports, db):
    # A fresh positive burst or semaphore slot covers just one dispatch.
    # Require the entire loop body: the limiter must not escape to a scheduler.
    http = imports.get(_HTTP)
    if not http or not _dispatch_candidate(text):
        return
    receivers = []
    if db._unshadowed(text, http) and "Get" in text:
        receivers.append(("get", "Get", db._matches("$SITE", "^" + http + "$")))
    if "Client" in text:
        receivers.append(("client", "$METHOD", {"metavariable-type": {
            "metavariable": "$SITE", "type": "*" + http + ".Client",
        }}))

    def dispatch(kind, forms, constraints):
        for name, method, site in receivers:
            yield _rule("dispatch-" + kind + "-" + name, "fresh limit per send. Check sharing across requests", [
                _either("for $I, $ITEM := range $LIST {\n" + form.replace("SEND", "$SITE." + method + "($ITEM)") +
                        "\n}" for form in forms),
                db._matches("$LIST", db._SIMPLE), db._matches("$SIZE", "^[1-9][0-9]*$"), site, *constraints,
                *([db._matches("$METHOD", "^(Get|Do)$")] if name == "client" else []),
                {"focus-metavariable": "$SITE"},
            ], category="dispatch")

    rate = imports.get("golang.org/x/time/rate")
    if rate and "NewLimiter" in text and db._unshadowed(text, rate):
        start = "$L := $PKG.NewLimiter($RATE, $SIZE)\n"
        clock = imports.get("time")
        rates = "[1-9][0-9]*"
        # The rate import itself contains "time/", which looks like shadowing.
        if clock and db._unshadowed(text.replace("golang.org/x/time/rate", ""), clock):
            rates += rf"|{rate}\.Every\({clock}\.(?:Second|Minute|Hour)\)"
        yield from dispatch("rate", [
            start + "if $ERR := $L.Wait($CTX); $ERR != nil { return $ERR }\nSEND",
            start + "if $L.Allow() { SEND }",
            start + "if !$L.Allow() { continue }\nSEND",
        ], [db._matches("$PKG", "^" + rate + "$"),
            db._matches("$RATE", "^(" + rates + ")$")])

    sem = imports.get("golang.org/x/sync/semaphore")
    if sem and "NewWeighted" in text and db._unshadowed(text, sem):
        yield from dispatch("semaphore", [
            "$L := $PKG.NewWeighted($SIZE)\nif $ERR := $L.Acquire($CTX, 1); $ERR != nil { return $ERR }\n"
            "go func() { defer $L.Release(1); SEND }()",
        ], [db._matches("$PKG", "^" + sem + "$")])
    if "chan" in text and db._unshadowed(text, "make"):
        yield from dispatch("channel", [
            "$L := make($CHAN, $SIZE)\n$L <- $TOKEN\n"
            "go func() { defer func() { <-$L }(); SEND }()",
        ], [db._matches("$CHAN", r"^chan\s+struct\s*\{\s*\}$"),
            db._matches("$TOKEN", r"^struct\s*\{\s*\}\s*\{\s*\}$")])


def rules_for(text, db):
    if not candidate(text):
        return [], {}
    imports = dict(db._imports(text))
    rules = list(_cpu_rules(text, imports, db)) if "range" in text else []
    rules.extend(_memory_rules(text, imports, db))
    rules.extend(_dispatch_rules(text, imports, db))
    context = imports.get("context")
    if context and _CANCEL.search(text) and db._unshadowed(text, context):
        rules.append(_rule("cancel", "cancel discarded. Call it when the operation finishes", [
            {"pattern": "$CHILD, _ = $PKG.$METHOD(...)"},
            db._matches("$PKG", "^" + context + "$"),
            db._matches("$METHOD", "^With(Timeout|Cancel|Deadline)(Cause)?$"),
        ], category="resilience"))
    retry = _retry_candidate(text)
    fanout = "range" in text and _GO.search(text) and _WORK.search(text)
    for path in (*_POOLS, _HTTP):
        alias = imports.get(path)
        if not alias:
            continue
        http = path == _HTTP
        name, kind, checkout = ("http", "Client", "") if http else _POOLS[path]
        if not http and _CHECKOUT.search(text) and "defer" in text:
            rules.append(_nested(name, alias, kind, checkout, db))
        if (retry or fanout) and http and db._unshadowed(text, alias):
            package = db._matches("$SITE", "^" + alias + "$")
            if retry:
                rules.append(_retry("http-package", "Get|Head", package, db))
            if fanout:
                rules.append(_fanout("http-package", db._HTTP_METHODS, package, db))
        if (retry or fanout) and alias + "." + kind in text:
            receiver = {"metavariable-type": {"metavariable": "$SITE", "type": "*" + alias + "." + kind}}
            if retry:
                methods = {"http": "Get|Head|Do", "sql": "ExecContext|QueryContext", "pgxpool": "Exec|Query"}
                rules.append(_retry(name, methods[name], receiver, db))
            if fanout:
                methods = db._HTTP_METHODS + "|Do" if http else "Query(Row)?(Context)?|Exec(Context)?"
                rules.append(_fanout(name, methods, receiver, db))
        construct = {"http": "Transport", "pgxpool": "New", "sql": "Open"}[name]
        if "range" in text and re.search(rf"\b{alias}\s*\.\s*{construct}\b", text) and db._unshadowed(text, alias):
            rules.append(_build(name, alias, db))
    return rules, {rule["id"]: rule["message"] for rule in rules}
