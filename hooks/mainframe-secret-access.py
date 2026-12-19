#!/usr/bin/env python3
"""Prevent direct secret output and value-bearing registration commands.

This is the canonical, product-agnostic detector for the ``mainframe-secret-access``
hook. Call :func:`decision_reason` immediately before a shell action. A
returned string is a hard-block reason. ``None`` means that this detector makes
no decision and the receiving product's native permission layer remains
authoritative.

The detector recognizes only direct invocations of the MAINFRAME ``mainframe-secret``
helper. It is a small guard against common agent mistakes, not a shell parser,
credential sandbox, authorization system, or protected-store access control.
Adapters should protect store paths with native permissions when available.

Adapter requirements:

* pass the exact shell command from the documented pre-action event;
* translate a returned reason into a native hard denial for primary agents and
  subagents;
* emit nothing when the result is ``None``;
* treat malformed input or detector failure as unavailable protection, never
  as evidence that the command is dangerous;
* add no telemetry, persistent state, transcript inspection, or intent
  inference to this file.
"""

from __future__ import annotations

import os
import re
import shlex


SIMPLE_WRAPPERS = {"builtin", "command", "exec"}
SAFE_SET_MODES = {"--clipboard", "--prompt"}
ASSIGNMENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=.*")
_REDIRECT = re.compile(
    r"""(?:2>&1|[012]?(?:>>?|<)[ \t]*(?:[^\s'"\\<>&;|()$`*?\[\]{}]|'[^']*'|"(?:[^"\\$`]|\\.)*"|\\.)+)"""
)


def _strip_redirect(command: str, operator: int, direct: bool) -> tuple[str, bool]:
    """Remove only trailing literal redirects, never positional arguments."""
    start = operator
    if operator >= 2 and command[operator - 1] in "012" and command[operator - 2] in " \t":
        start -= 1
    cursor = start
    while cursor < len(command):
        redirect = _REDIRECT.match(command, cursor)
        if not redirect:
            return command, False
        if not redirect[0].startswith(("2>", "<", "0<")):
            direct = False
        cursor = redirect.end()
        while cursor < len(command) and command[cursor] in " \t":
            cursor += 1
    return command[:start], direct


def _first_shell_command(command: str) -> tuple[str, bool]:
    """Return direct arguments and whether stdout still goes to the caller."""
    direct = True
    quote = ""
    escaped = False
    redirect = None
    for index, character in enumerate(command):
        if escaped:
            escaped = False
            continue
        if character == "\\" and quote != "'":
            escaped = True
            continue
        if quote:
            if character == quote:
                quote = ""
            continue
        if character in "'\"":
            quote = character
        elif character == "`" or command.startswith("$(", index):
            return command, False
        elif (character == "#" and index and command[index - 1] in " \t"
              and (index < 2 or command[index - 2] != "\\")):
            command = command[:index]
            break
        elif character in "<>" and redirect is None:
            redirect = index
        elif character in ";&|\n":
            if character == "&" and index and command[index - 1] in "<>":
                continue
            if character == "|" and not command.startswith("||", index):
                direct = False
            command = command[:index]
            break
    if redirect is not None:
        return _strip_redirect(command, redirect, direct)
    return command, direct


def _direct_secret_tokens(command: str) -> list[str] | None:
    try:
        tokens = shlex.split(command, posix=True)
    except ValueError:
        return None

    index = 0
    while index < len(tokens) and ASSIGNMENT_RE.fullmatch(tokens[index]):
        index += 1
    while index < len(tokens) and os.path.basename(tokens[index]) in SIMPLE_WRAPPERS:
        index += 1
    if index >= len(tokens) or os.path.basename(tokens[index]) not in {
        "mainframe-secret", "secret"
    }:
        return None
    return tokens[index:]


def decision_reason(command: str) -> str | None:
    """Return a hard-block reason for a recognized unsafe direct invocation."""
    if not isinstance(command, str):
        return None
    first, direct = _first_shell_command(command)
    tokens = _direct_secret_tokens(first)
    if tokens is None:
        return None

    if direct and len(tokens) == 3 and tokens[1] == "get" and tokens[2]:
        return (
            "Standalone `mainframe-secret get NAME` exposes the credential to the agent. "
            "Use `mainframe-secret copy NAME` for the recipient’s clipboard or "
            "`mainframe-secret run NAME -- COMMAND` for one process."
        )

    if len(tokens) >= 4 and tokens[1] == "set" and tokens[2]:
        if len(tokens) == 4 and tokens[3] in SAFE_SET_MODES:
            return None
        return (
            "`mainframe-secret set NAME VALUE` exposes the value in arguments. "
            "Use `mainframe-secret set NAME --clipboard` with the copied value "
            "or fall back to protected `--prompt`."
        )

    return None
