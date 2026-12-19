#!/usr/bin/env python3
"""Advise when ripgrep's short ``-r`` replacement option is used.

Call :func:`advisory_message` immediately before a shell action. A returned
message is bounded non-blocking context. ``None`` means silence. The detector
parses actual command positions, option values, shell segments, and a small set
of nested shell forms so quoted examples and unrelated arguments stay quiet.

This canonical source has no product payload, output schema, state, telemetry,
or installation logic. The adapter owns native event mapping and duplicate
delivery suppression for the same event identity. Malformed input and detector
failure never block the shell action.
"""

from __future__ import annotations

import os
import re
import shlex


# Literal redirects are not command arguments. Keep heredocs and expansions visible.
_OUTPUT_PATH = r"""(?:[A-Za-z0-9_./-]+|'[^'\n]+'|"[A-Za-z0-9_./ -]+")"""
_REDIRECT = re.compile(r"(?:2>&1|(?:[12]?>>?|0?(?<!<)<(?!<))[ \t]*" + _OUTPUT_PATH + r")(?=[ \t\n;&|<>]|$)")
OPERATORS = {"&&", "||", ";", "|", "|&", "&", "(", ")"}
_SHELL_CONTROL = re.compile(r"""'[^']*'|"(?:[^"\\]|\\[\s\S])*"|\\[\s\S]|(&&|\|\||\|&|[;&|()])""")
# Only plain cat data, optionally counted by wc. Unquoted bodies may expand.
_CAT_OUTPUT = r"(?:>>?[ \t]*" + _OUTPUT_PATH + r"[ \t]*)?"
_LITERAL_CAT = re.compile(
    r"[ \t]*cat[ \t]*" + _CAT_OUTPUT
    + r"""<<(?P<tabs>-)?[ \t]*(?P<quote>['"]?)(?P<tag>[A-Za-z_][A-Za-z0-9_]*)(?P=quote)[ \t]*"""
    + _CAT_OUTPUT + r"(?:\|[ \t]*wc(?:[ \t]+-[lwc]+)?[ \t]*)?\n(?P<body>.*?)^(?(tabs)\t*)(?P=tag)(?:\n|\Z)",
    re.MULTILINE | re.DOTALL,
)
SHELLS = {"sh", "bash", "zsh", "dash", "ksh", "eval"}
SIMPLE_WRAPPERS = {"command", "builtin", "exec", "nohup", "time"}
SHORT_VALUE_OPTIONS = frozenset("efEmjgdtTABCMr")
LONG_VALUE_OPTIONS = frozenset(
    {
        "--after-context",
        "--before-context",
        "--color",
        "--colors",
        "--context",
        "--context-separator",
        "--dfa-size-limit",
        "--encoding",
        "--engine",
        "--field-context-separator",
        "--field-match-separator",
        "--file",
        "--generate",
        "--glob",
        "--hostname-bin",
        "--hyperlink-format",
        "--iglob",
        "--ignore-file",
        "--max-columns",
        "--max-count",
        "--max-depth",
        "--max-filesize",
        "--path-separator",
        "--pre",
        "--pre-glob",
        "--regex-size-limit",
        "--regexp",
        "--replace",
        "--sort",
        "--sortr",
        "--threads",
        "--type",
        "--type-add",
        "--type-clear",
        "--type-not",
    }
)
MAX_NESTED_DEPTH = 3


def _active_tokens(tokens):
    """Drop a simple skipped branch. Newlines after && or || continue the list."""
    part = []
    for index in range(len(tokens) + 1):
        if index < len(tokens) and tokens[index] != (";", True):
            part.append(tokens[index])
            continue
        if not part or part[-1] in (("&&", True), ("||", True)):
            continue
        if index == len(part) and part[0] == ("exit", False) and (
            len(part) == 1 or len(part) == 2 and part[1][0].isdigit()
        ):
            return
        skipped = part[:2] in ([("false", False), ("&&", True)], [("true", False), ("||", True)])
        if not skipped or any(control for _, control in part[2:]):
            yield from part
            if index < len(tokens):
                yield tokens[index]
        part.clear()


def _shell_lines(command: str, *, top_level: bool) -> str:
    """Preserve quoted text and continuations. Only a new word can start a comment."""
    result: list[str] = []
    quote: str | None = None
    boundary = True
    index = 0
    while index < len(command):
        character = command[index]
        if top_level and boundary and (index == 0 or command[index - 1] in ";\n"):
            doc = _LITERAL_CAT.match(command, index)
            if doc and (doc["quote"] or not re.search(r"[$`\\]", doc["body"])):
                index = doc.end()
                continue
        if quote is None and (character in "(`" or command.startswith("<<", index)):
            top_level = False
        if character == "#" and boundary:
            index = command.find("\n", index)
            if index < 0:
                break
            continue
        if character == "\\" and quote != "'" and index + 1 < len(command):
            following = command[index + 1]
            if following != "\n":
                result.extend((character, following))
                boundary = False
            index += 2
            continue
        if character in {"'", '"'}:
            if quote is None:
                quote = character
            elif quote == character:
                quote = None
        if quote is None and (character in "<>" or (boundary and character in "012")):
            target = _REDIRECT.match(command, index)
            if target:
                index = target.end()
                result.append(" ")
                boundary = True
                continue
        boundary = quote is None and character in " \t\n;&|()"
        result.append(" ; " if character == "\n" and quote is None else character)
        index += 1
    return "".join(result)


def _tokenize(command: str, *, depth: int = 0) -> list[tuple[str, bool]] | None:
    if not isinstance(command, str):
        return None
    try:
        command = _shell_lines(command, top_level=depth == 0)
        tokens: list[tuple[str, bool]] = []
        start = 0
        for match in _SHELL_CONTROL.finditer(command):
            if match.group(1) is not None:
                tokens.extend((word, False) for word in shlex.split(command[start:match.start()]))
                tokens.append((match.group(1), True))
                start = match.end()
        tokens.extend((word, False) for word in shlex.split(command[start:]))
        return list(_active_tokens(tokens))
    except ValueError:
        return None


def _segments(tokens: list[tuple[str, bool]]) -> list[list[str]]:
    segments: list[list[str]] = []
    current: list[str] = []
    for token, control in tokens:
        if control and token in OPERATORS:
            if current:
                segments.append(current)
                current = []
        else:
            current.append(token)
    if current:
        segments.append(current)
    return segments


def _is_assignment(token: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", token))


def _command_index(tokens: list[str]) -> int:
    index = 0
    while index < len(tokens) and _is_assignment(tokens[index]):
        index += 1
    while index < len(tokens) and os.path.basename(tokens[index]) in SIMPLE_WRAPPERS:
        index += 1
    return index


def _nested_command(tokens: list[str]) -> str | None:
    index = _command_index(tokens)
    if index >= len(tokens) or os.path.basename(tokens[index]) not in SHELLS:
        return None
    if os.path.basename(tokens[index]) == "eval":
        return " ".join(tokens[index + 1 :]) if index + 1 < len(tokens) else None
    cursor = index + 1
    while cursor < len(tokens):
        token = tokens[cursor]
        if token in {"-o", "+o", "-O", "+O", "--rcfile", "--init-file"}:
            cursor += 2
            continue
        if not token.startswith(("-", "+")) or token in {"-", "--", "+"}:
            break  # Remaining arguments belong to the script.
        if token.startswith("-") and not token.startswith("--") and "c" in token:
            if cursor + 1 >= len(tokens):
                return None
            return tokens[cursor + 1]
        cursor += 1
    return None


def _short_option_role(token: str) -> tuple[bool, bool]:
    """Return whether a short option uses ``-r`` and consumes the next argv."""
    if token == "-" or not token.startswith("-") or token.startswith("--"):
        return False, False
    cluster = token[1:]
    for index, option in enumerate(cluster):
        if option in {"h", "V"}:
            return False, False
        if option not in SHORT_VALUE_OPTIONS:
            continue
        consumes_next = index == len(cluster) - 1
        return option == "r", consumes_next
    return False, False


def _short_replace_options_in_rg(tokens: list[str]) -> list[str]:
    index = _command_index(tokens)
    if index >= len(tokens) or os.path.basename(tokens[index]) != "rg":
        return []
    risky: list[str] = []
    index += 1
    while index < len(tokens):
        token = tokens[index]
        if token == "--":
            break
        if token in {"--help", "--version", "-h", "-V"}:
            return []
        if token.startswith("--"):
            option = token.split("=", 1)[0]
            if option in LONG_VALUE_OPTIONS and "=" not in token:
                index += 2
            else:
                index += 1
            continue
        uses_replace, consumes_next = _short_option_role(token)
        if uses_replace:
            risky.append(token)
        index += 2 if consumes_next else 1
    return risky


def short_replace_options(command: str, *, depth: int = 0) -> list[str]:
    """Return ambiguous short replacement option tokens from actual rg calls."""
    if depth > MAX_NESTED_DEPTH:
        return []
    tokens = _tokenize(command, depth=depth)
    if tokens is None:
        return []
    findings: list[str] = []
    for segment in _segments(tokens):
        nested = _nested_command(segment)
        if nested is not None:
            findings.extend(short_replace_options(nested, depth=depth + 1))
        else:
            findings.extend(_short_replace_options_in_rg(segment))
    return list(dict.fromkeys(findings))


def advisory_message(command: str) -> str | None:
    """Return bounded correction context, or ``None`` when no issue is found."""
    if not short_replace_options(command):
        return None
    return (
        "rg: `-r` replaces output. Directory recursion is already the default. "
        "Use `--replace=...` or drop `r`. The command was not blocked by this check."
    )
