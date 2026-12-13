"""Direct JDBC and PDO ownership, bound reads and synchronous waits."""
import re


_READ = (r"""(?i)^["']\s*select\s+[\w.*]+(?:\s*,\s*[\w.*]+)*\s+from\s+[\w.]+\s+where\s+"""
         r"""[\w.]+\s*=\s*\?\s*;?\s*["']$""")
_HINTS = {
    "per-item": "compare lookup count as input grows with a batched read",
    "repeat": "check bindings and freshness before reuse",
    "wait": "check hold time. Move waits out if atomicity permits",
}


def _match(name, regex):
    return {"metavariable-regex": {"metavariable": name, "regex": regex}}


def _typed(name, kind):
    return {"metavariable-type": {"metavariable": name, "type": kind}}


def _jdbc(text, java):
    # Reject foreign imports even when the package basename matches.
    if not re.search(r"(?m)^\s*import\s+java\.sql\.", text):
        return
    if re.search(r"\b(?:class|interface|object|typealias)\s+(?:Connection|DriverManager)\b"
                 r"|\bimport\s+(?!java\.sql\.)[\w.]+\.(?:Connection|DriverManager)\b", text):
        return
    end = ";" if java else ""
    if "getConnection" in text and re.search(r"\bimport\s+java\.sql\.(?:DriverManager|\*)", text):
        call = "DriverManager.getConnection($URL, ...)" + end
        returns = (["(...) -> DriverManager.getConnection(...)"] if java else
                   ["$F(...) { ... }", "if (...) { ... } else ..."])
        yield "resource", "connection", [
            {"pattern": call if java else "...\n" + call},
            {"pattern-not-inside": "return DriverManager.getConnection(...)" + end},
            *[{"pattern-not-inside": expr} for expr in returns],
            {"focus-metavariable": "$URL"},
        ]

    if "prepareStatement" not in text:
        return
    connection = _typed("$C", "java.sql.Connection")
    prepare = ("$T" if java else "val") + " $P = $C.prepareStatement($SQL)" + end
    if "executeQuery" in text and "select" in text.lower():
        if "for" in text:
            loop = ("for ($X $K : $L) { $P.$SET(1, $K); $R $ROW = $P.executeQuery(); ... }" if java else
                    "for ($K in $L) { $P.$SET(1, $K); val $ROW = $P.executeQuery(); ...; }")
            yield "per-item", "loop", [
                {"pattern": prepare + "\n" + loop}, connection, _match("$SQL", _READ),
                _match("$SET", r"^set(?:Int|Long|String|Object)$"),
                {"pattern-not-regex": r"\b(?:return|break)\b"}, {"focus-metavariable": "$ROW"},
            ]
        if text.count("executeQuery") >= 2:
            reads = ("$X $A = $P.executeQuery(); $Y $B = $P.executeQuery();" if java else
                     "val $A = $P.executeQuery()\nval $B = $P.executeQuery()")
            yield "repeat", "pair", [
                {"pattern": prepare + "\n...\n" + reads}, connection, _match("$SQL", _READ),
                {"pattern-not-regex": r"[;{}\n]\s*\w+\s*=(?!=)"},
                {"focus-metavariable": "$B"},
            ]

    # Disabling autocommit alone need not start a DB transaction. Require
    # a write on a statement prepared through the same connection.
    if "executeUpdate" not in text or "autocommit" not in text.lower():
        return
    start = "$C.setAutoCommit(false);" if java else "$C.autoCommit = false"
    for name, site, check in (
        ("sleep", "Thread.sleep($W)", _match("$W", r"^[1-9][0-9]{3,}[Ll]?$")),
        ("send", "$W.send($REQ, $HANDLER)", _typed("$W", "java.net.http.HttpClient")),
    ):
        if name not in text:
            continue
        yield "wait", name, [
            {"pattern": "\n".join((start, prepare, "$P.executeUpdate()" + end, site + end))},
            connection, check, {"focus-metavariable": "$W"},
            *([_match("$REQ", r"^\w+$"), _match("$HANDLER", r"^[\w.]+$")] if name == "send" else []),
        ]


def _pdo(text):
    if re.search(r"\b(?:class|interface|trait)\s+PDO\b|\bnamespace\s|\buse\s+[^;\n]+\bPDO\b", text):
        return
    connection = _typed("$C", "PDO")
    if "prepare" in text and not re.search(r"\bfn\s*\(", text):
        yield "resource", "statement", [
            {"pattern": "$C->prepare($SQL);"}, connection,
            {"pattern-not-inside": "return $C->prepare(...);"},
        ]
    if "execute" in text and "select" in text.lower():
        prefix = "$P = $C->prepare($SQL); "
        if "foreach" in text:
            yield "per-item", "loop", [
                {"pattern": prefix + "foreach ($L as $K) { $P->execute([$K]); ... }"},
                connection, _match("$SQL", _READ), {"pattern-not-regex": r"\b(?:return|break)\b"},
                {"focus-metavariable": "$K"},
            ]
        if text.count("execute") >= 2:
            yield "repeat", "pair", [
                {"pattern": prefix + "... $P->execute([$K]); $P->execute([$K]);"},
                connection, _match("$SQL", _READ), _match("$K", r"^\$\w+$"),
                {"pattern-not-regex": r"[;{}\n]\s*\$\w+\s*=(?!=)"},
                {"focus-metavariable": "$K"},
            ]
    if "beginTransaction" in text:
        for name, call in (("sleep", "sleep($W);"), ("curl_exec", "curl_exec($W);")):
            if name in text and not re.search(rf"\bfunction\s+{name}\b", text):
                yield "wait", name, [
                    {"pattern-either": [{"pattern": "$C->beginTransaction(); " + form}
                                        for form in (call, "$R = " + call)]},
                    connection, _match("$W", r"^[1-9][0-9]*$" if name == "sleep" else r"^\$\w+$"),
                    {"focus-metavariable": "$W"},
                ]


def rules_for(text, suffix):
    php = suffix == ".php"
    language = "php" if php else "java" if suffix == ".java" else "kotlin"
    owner = "PDO" if php else "JDBC"
    hints = {**_HINTS, "resource": ("retain the prepared statement or remove unused work" if php else
                                  "scope the dropped connection and close it")}
    rules, labels = [], {}
    for kind, name, patterns in (_pdo(text) if php else _jdbc(text, suffix == ".java")):
        if php:
            patterns.append({"pattern-not-inside": "$C = $V;\n..."})
        key = f"mainframe.{language}.db-{name}"
        labels[key] = f"{owner} DB {kind}: {hints[kind]}"
        rules.append({
            "id": key, "languages": [language], "message": hints[kind], "severity": "WARNING",
            "patterns": patterns, "options": {"go_deeper_stmt": False, "go_deeper_expr": False},
        })
    return rules, labels
