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
_LITERAL_STDOUT_TARGET = re.compile(
    r"""(?:[^\s'"\\<>&;|()$`*?\[\]{}]|'[^']*'|"(?:[^"\\$`]|\\.)*"|\\.)+"""
)


def _strip_stdout_redirect(command: str, operator: int) -> str:
    """Remove one trailing stdout redirect with a literal destination."""
    width = 2 if command.startswith(">>", operator) else 1
    target = command[operator + width:].strip(" \t")
    if any(character in target for character in "\x00\r\n") or not _LITERAL_STDOUT_TARGET.fullmatch(target):
        return command
    try:
        fields = shlex.split(target, posix=True)
    except ValueError:
        return command
    if len(fields) != 1 or not fields[0]:
        return command
    start = operator
    if operator >= 2 and command[operator - 1] in "12" and command[operator - 2] in " \t":
        start -= 1
    return command[:start]


def _first_shell_command(command: str) -> str:
    """Keep direct set arguments and leave dynamic shell forms untouched."""
    quote = ""
    escaped = False
    stdout_redirect = None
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
            return command
        elif (character == "#" and index and command[index - 1] in " \t"
              and (index < 2 or command[index - 2] != "\\")):
            command = command[:index]
            break
        elif character == ">" and stdout_redirect is None:
            stdout_redirect = index
        elif character in ";&|\n":
            if character == "&" and index and command[index - 1] in "<>":
                continue
            command = command[:index]
            break
    if stdout_redirect is not None:
        return _strip_stdout_redirect(command, stdout_redirect)
    return command


def _direct_secret_tokens(command: str) -> list[str] | None:
    if not isinstance(command, str):
        return None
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
    tokens = _direct_secret_tokens(command)
    if tokens is None:
        return None

    if len(tokens) == 3 and tokens[1] == "get" and tokens[2]:
        return (
            "Standalone `mainframe-secret get NAME` exposes the credential to the agent. "
            "Use `mainframe-secret copy NAME` for the recipient’s clipboard or "
            "`mainframe-secret run NAME -- COMMAND` for one process."
        )

    if len(tokens) >= 4 and tokens[1] == "set" and tokens[2]:
        tokens = _direct_secret_tokens(_first_shell_command(command))
        if tokens is None or len(tokens) < 4:
            return None
        if len(tokens) == 4 and tokens[3] in SAFE_SET_MODES:
            return None
        return (
            "`mainframe-secret set NAME VALUE` exposes the value in arguments. "
            "Use `mainframe-secret set NAME --clipboard` with the copied value "
            "or fall back to protected `--prompt`."
        )

    return None
