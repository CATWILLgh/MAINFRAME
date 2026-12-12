#!/usr/bin/env python3
"""Recognize a small set of catastrophic shell and Git operations.

This is the canonical, product-agnostic detector for the
``mainframe-destructive-operations`` hook. Call :func:`decision_reason` immediately
before a shell action. A returned string is a hard-block reason. ``None``
means that this detector makes no decision and the receiving product's native
permission layer remains authoritative.

The detector protects the filesystem root, the current user's home root, the
active project root, and a narrow set of Git operations that bypass Git's own
safeguards or can destroy recovery data. It does not inspect conversation
history, infer authorization, create approval state, or replace the native
permission layer. If a blocked Git operation is genuinely intended, run it
manually outside the agent or deliberately change the installed policy.

This is not a complete shell parser or sandbox. If a compound command may
change its working directory before a relative recursive deletion, the
detector blocks that compound form and asks for a separate action with an
explicit working directory instead of trying to emulate a shell.

Adapter requirements:

* pass the exact command, tool working directory, active project root, and
  current user's home root when the native payload exposes them;
* translate a returned reason into the product's documented pre-action hard
  denial for both primary agents and subagents;
* emit nothing when the result is ``None``;
* treat missing required payload fields or detector failure as non-blocking
  unavailable protection, never as evidence that the command is dangerous;
* add no telemetry, persistent state, approval inference, or product-specific
  schema to this file.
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
SHELL_COMMANDS = {"sh", "bash", "zsh", "dash", "ksh"}
SIMPLE_WRAPPERS = {"command", "builtin", "exec", "nohup", "time"}
RUNTIME_WRAPPERS = {"sudo", "doas", "env", "timeout", "nice", "stdbuf"}
DIRECTORY_BUILTINS = {"cd", "pushd", "popd"}
RM_HINT_RE = re.compile(r"(?<![A-Za-z0-9_])rm(?=[\s<>]|$)")
GIT_HINT_RE = re.compile(r"(?<![A-Za-z0-9_])git(?=[\s<>]|$)")
GIT_GLOBAL_OPTIONS_WITH_VALUE = {
    "-C",
    "-c",
    "--config-env",
    "--exec-path",
    "--git-dir",
    "--namespace",
    "--super-prefix",
    "--work-tree",
}
GIT_VALUE_OPTIONS = {
    "commit": {
        "-m", "--message", "-F", "--file", "-C", "--reuse-message", "-c", "--reedit-message",
        "-t", "--template", "--author", "--date", "--fixup", "--squash", "--cleanup",
        "--trailer", "--pathspec-from-file",
    },
    "commit-tree": {"-m", "-F", "-p"},
    "push": {"-o", "--exec", "--push-option", "--receive-pack", "--repo"},
    "clean": {"-e", "--exclude"},
    "merge": {"-m", "-F", "--file", "-s", "--strategy", "-X", "--strategy-option"},
    "rebase": {"-x", "--exec", "-s", "--strategy", "-X", "--strategy-option", "--onto"},
    "symbolic-ref": {"-m"},
    "replace": {"--format"},
}
MANUAL_GIT_SUFFIX = (
    "If intended, only a human should run it manually outside the agent."
)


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


def _words(segment: str) -> list[str]:
    """Distinguish literal home operands from expansions before quotes disappear."""
    if "~" not in segment and "$" not in segment:
        return shlex.split(segment)
    lexer = shlex.shlex(segment, posix=True)
    lexer.whitespace_split = True
    lexer.commenters = ""
    words = []
    start = 0
    for word in lexer:
        end = lexer.instream.tell()
        raw = segment[start:end].strip()
        if re.fullmatch(r"""(?:'\$HOME'|'\$\{HOME\}'|\\\$HOME|'~/?'|"~/?"|\\~/?)""", raw):
            word = "./" + word
        words.append(word)
        start = end
    return words


def tokenize(command: str, *, depth: int = 0) -> list[tuple[str, bool]] | None:
    """Tokenize shell operators while preserving operators inside quotes."""
    try:
        text = _shell_lines(command, top_level=depth == 0)
        tokens: list[tuple[str, bool]] = []
        start = 0
        for match in _SHELL_CONTROL.finditer(text):
            if match.group(1) is not None:
                tokens.extend((word, False) for word in _words(text[start:match.start()]))
                tokens.append((match.group(1), True))
                start = match.end()
        tokens.extend((word, False) for word in _words(text[start:]))
        return list(_active_tokens(tokens))
    except ValueError:
        return None


def _scoped_commands(tokens, changed):
    stack = []
    current = []
    for token, control in tokens:
        if not control or token not in OPERATORS:
            current.append(token)
            continue
        if current:
            yield current, changed
            if token not in {"|", "|&", "&"} and _changes_directory(current):
                changed = True
            current = []
        if token == "(":
            stack.append(changed)
        elif token == ")" and stack:
            changed = stack.pop()
    if current:
        yield current, changed


def split_subcommands(tokens: list[tuple[str, bool]]) -> list[list[str]]:
    return [segment for segment, _ in _scoped_commands(tokens, False)]


def _basename(token: str) -> str:
    return os.path.basename(token)


def _is_assignment(token: str) -> bool:
    return bool(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", token))


def _direct_command_index(tokens: list[str]) -> int | None:
    index = 0
    while index < len(tokens) and _is_assignment(tokens[index]):
        index += 1
    while index < len(tokens) and _basename(tokens[index]) in SIMPLE_WRAPPERS:
        index += 1
    return index if index < len(tokens) else None


def _recursive_rm_at(tokens: list[str], index: int) -> bool:
    if index >= len(tokens) or _basename(tokens[index]) != "rm":
        return False
    recursive = False
    for token in tokens[index + 1 :]:
        if token == "--":
            break
        if token in {"--help", "--version"}:
            return False
        if token == "--recursive" or (token.startswith("-") and not token.startswith("--")
                                      and ("r" in token or "R" in token)):
            recursive = True
    return recursive


def _wrapped_command_index(tokens: list[str], index: int) -> int | None:
    """Locate a command behind the small supported runtime-wrapper set."""
    wrapper = _basename(tokens[index])
    cursor = index + 1
    options_with_value = {
        "sudo": {"-u", "-g", "-h", "-p", "-C", "-T", "--user", "--group"},
        "doas": {"-u"},
        "timeout": {"-k", "-s", "--kill-after", "--signal"},
        "nice": {"-n", "--adjustment"},
        "stdbuf": {"-i", "-o", "-e", "--input", "--output", "--error"},
    }.get(wrapper, set())
    while cursor < len(tokens) and tokens[cursor].startswith("-"):
        option = tokens[cursor].split("=", 1)[0]
        cursor += 1
        if option in options_with_value and "=" not in tokens[cursor - 1]:
            cursor += 1
    if wrapper == "env":
        while cursor < len(tokens) and _is_assignment(tokens[cursor]):
            cursor += 1
    elif wrapper == "timeout":
        cursor += 1
    return cursor if cursor < len(tokens) else None


def _executable_index(tokens: list[str]) -> int | None:
    """Locate the executable behind the small supported wrapper set."""
    index = _direct_command_index(tokens)
    while index is not None and index < len(tokens):
        executable = _basename(tokens[index])
        if executable in SIMPLE_WRAPPERS:
            index += 1
            continue
        if executable in RUNTIME_WRAPPERS:
            index = _wrapped_command_index(tokens, index)
            continue
        return index
    return None


def _direct_rm_index(tokens: list[str]) -> int | None:
    index = _executable_index(tokens)
    if index is not None and _basename(tokens[index]) == "rm":
        return index
    return None


def _git_invocation(tokens: list[str]) -> tuple[str, list[str]] | None:
    index = _executable_index(tokens)
    if index is None or _basename(tokens[index]) != "git":
        return None

    cursor = index + 1
    while cursor < len(tokens):
        token = tokens[cursor]
        if token in {"--help", "--version", "-h"}:
            return None
        if token == "--":
            cursor += 1
            break
        option = token.split("=", 1)[0]
        if option in GIT_GLOBAL_OPTIONS_WITH_VALUE:
            cursor += 1 if "=" in token else 2
            continue
        if token.startswith("-"):
            cursor += 1
            continue
        break

    if cursor >= len(tokens):
        return None
    return _basename(tokens[cursor]), tokens[cursor + 1 :]


def _git_options(subcommand: str, arguments: list[str]) -> tuple[set[str], list[str]]:
    """Separate guard flags from values and positional operands in one pass."""
    values = GIT_VALUE_OPTIONS.get(subcommand, ())
    flags: set[str] = set()
    operands: list[str] = []
    remaining = iter(arguments)
    for token in remaining:
        if token == "--":
            operands.extend(remaining)
            break
        if token.startswith("--"):
            name, equal, _ = token.partition("=")
            if name in values:
                if not equal:
                    next(remaining, None)
            else:
                flags.add(token if name in {"--prune", "--help"} else name)
        elif token.startswith("-") and token != "-":
            for index, letter in enumerate(token[1:], 2):
                option = "-" + letter
                if option in values:
                    if index == len(token):
                        next(remaining, None)
                    break
                # A signing key or untracked-files mode is optional and attached.
                if subcommand == "commit" and option in {"-S", "-u"}:
                    break
                if option != "-h" or token == "-h":
                    flags.add(option)
        else:
            operands.append(token)
    return flags, operands


def _git_destruction_reason(tokens: list[str]) -> str | None:
    invocation = _git_invocation(tokens)
    if invocation is None:
        return None
    subcommand, arguments = invocation
    flags, operands = _git_options(subcommand, arguments)
    if flags & {"-h", "--help"}:
        return None
    dry_run = flags & {"--dry-run", "-n"}
    force = flags & {"--force", "-f"}
    delete = flags & {"--delete", "-d"}

    if (
        subcommand in {"am", "commit", "merge", "push", "rebase"}
        and "--no-verify" in flags
    ) or (subcommand == "commit" and "-n" in flags):
        return "Git verification bypass is blocked. " + MANUAL_GIT_SUFFIX

    if subcommand in {"commit-tree", "send-pack"}:
        return (
            f"Low-level Git command {subcommand!r} bypasses ordinary safeguards. "
            + MANUAL_GIT_SUFFIX
        )

    if subcommand == "push" and not dry_run and (
        force or flags & {"--force-if-includes", "--force-with-lease", "--mirror"}
        or any(token.startswith("+") for token in operands)
    ):
        return "Force or mirror push is blocked. " + MANUAL_GIT_SUFFIX

    if subcommand == "reset" and "--hard" in flags:
        return "Git hard reset can discard uncommitted work. " + MANUAL_GIT_SUFFIX

    if subcommand == "clean" and not dry_run:
        return "Git clean can permanently delete untracked work. " + MANUAL_GIT_SUFFIX

    if subcommand == "reflog" and operands and operands[0] in {"delete", "expire"} and not dry_run:
        return "Deleting Git reflog recovery data is blocked. " + MANUAL_GIT_SUFFIX

    if subcommand == "prune" and not dry_run:
        return "Pruning unreachable Git objects is blocked. " + MANUAL_GIT_SUFFIX

    if subcommand == "gc" and flags & {"--prune=all", "--prune=now"}:
        return (
            "Immediate pruning of Git recovery objects is blocked. " + MANUAL_GIT_SUFFIX
        )

    if subcommand == "filter-branch":
        return "Mass Git history rewriting is blocked. " + MANUAL_GIT_SUFFIX

    if subcommand == "filter-repo" and not (dry_run or flags & {"--analyze", "--version"}):
        return "Mass Git history rewriting is blocked. " + MANUAL_GIT_SUFFIX

    if subcommand == "branch" and ("-D" in flags or (delete and force)):
        return "Forced Git branch deletion is blocked. " + MANUAL_GIT_SUFFIX

    if subcommand == "worktree" and operands[:1] == ["remove"] and force:
        return "Forced Git worktree removal is blocked. " + MANUAL_GIT_SUFFIX

    if subcommand == "stash" and operands[:1] == ["clear"]:
        return "Clearing every Git stash is blocked. " + MANUAL_GIT_SUFFIX

    if subcommand == "update-ref":
        return "Direct Git ref mutation is blocked. " + MANUAL_GIT_SUFFIX

    if subcommand == "symbolic-ref" and (delete or len(operands) > 1):
        return "Direct Git symbolic-ref mutation is blocked. " + MANUAL_GIT_SUFFIX

    if subcommand == "replace" and (
        delete or force or len(operands) > 1
        or flags & {"--convert-graft-file", "--edit", "-e", "--graft", "-g"}
    ):
        return "Direct Git replacement-ref mutation is blocked. " + MANUAL_GIT_SUFFIX

    return None


def _changes_directory(tokens: list[str]) -> bool:
    index = _direct_command_index(tokens)
    return index is not None and _basename(tokens[index]) in DIRECTORY_BUILTINS


def _paths_after_rm(tokens: list[str], index: int) -> list[str]:
    paths: list[str] = []
    after_separator = False
    for token in tokens[index + 1 :]:
        if after_separator:
            paths.append(token)
        elif token == "--":
            after_separator = True
        elif not token.startswith("-"):
            paths.append(token)
    return paths


def _nested_shell_command(tokens: list[str]) -> str | None:
    index = _executable_index(tokens)
    if index is None or _basename(tokens[index]) not in SHELL_COMMANDS | {"eval"}:
        return None
    if _basename(tokens[index]) == "eval":
        return " ".join(tokens[index + 1 :]) if len(tokens) > index + 1 else None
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


def _expand_home(path: str, home_root: str) -> str:
    if path == "~":
        return home_root
    if path.startswith("~/"):
        return os.path.join(home_root, path[2:])
    return os.path.expanduser(path)


def _depends_on_current_directory(path: str, home_root: str) -> bool:
    if path in {"$HOME", "${HOME}"}:
        return False
    if "$" in path or "`" in path or any(char in path for char in "?*[]{}"):
        return not os.path.isabs(path)
    return not os.path.isabs(_expand_home(path, home_root))


def _target_reason(
    path: str,
    cwd: str,
    project_root: str,
    home_root: str,
) -> str | None:
    if path in {"$HOME", "${HOME}"}:
        resolved = home_root
    elif "$" in path or "`" in path or any(char in path for char in "?*[]{}"):
        return None
    else:
        expanded = _expand_home(path, home_root)
        absolute = expanded if os.path.isabs(expanded) else os.path.join(cwd, expanded)
        # ``rm`` removes a symlink supplied as the final argument. A trailing
        # slash can traverse the link and therefore must resolve its target.
        if not path.endswith(os.sep) and os.path.islink(absolute):
            resolved = os.path.join(
                os.path.realpath(os.path.dirname(absolute)),
                os.path.basename(os.path.normpath(absolute)),
            )
        else:
            resolved = os.path.realpath(absolute)

    filesystem = os.path.realpath(os.sep)
    project = os.path.realpath(project_root)
    if resolved == filesystem:
        return "recursive rm targets the filesystem root"
    if resolved == home_root:
        return f"recursive rm targets the home root: {home_root}"
    if resolved == project:
        return f"recursive rm targets the active project root: {project}"
    return None


def _context_free_target_reason(path: str, home_root: str) -> str | None:
    """Recognize catastrophic absolute roots without assuming a shell cwd."""
    if path in {"$HOME", "${HOME}"}:
        resolved = home_root
    elif "$" in path or "`" in path or any(char in path for char in "?*[]{}"):
        return None
    else:
        expanded = _expand_home(path, home_root)
        if not os.path.isabs(expanded):
            return None
        if not path.endswith(os.sep) and os.path.islink(expanded):
            resolved = os.path.join(
                os.path.realpath(os.path.dirname(expanded)),
                os.path.basename(os.path.normpath(expanded)),
            )
        else:
            resolved = os.path.realpath(expanded)
    if resolved == os.path.realpath(os.sep):
        return "recursive rm targets the filesystem root"
    if resolved == home_root:
        return f"recursive rm targets the home root: {home_root}"
    return None


def context_free_decision_reason(
    command: str,
    home_root: str | None = None,
    *,
    depth: int = 0,
    _cwd_may_have_changed: bool = False,
) -> str | None:
    """Return only decisions whose correctness does not require the tool cwd.

    This degraded adapter boundary retains command-structural Git guards,
    filesystem/home-root deletion guards, and the fixed directory-change plus
    relative recursive-delete form. It deliberately cannot identify an active
    project root or resolve an ordinary relative target.
    """
    if not isinstance(command, str) or not command or depth > 3:
        return None
    if RM_HINT_RE.search(command) is None and GIT_HINT_RE.search(command) is None:
        return None
    home = os.path.realpath(home_root or os.path.expanduser("~"))
    tokens = tokenize(command, depth=depth)
    if tokens is None:
        return None
    for segment, directory_may_have_changed in _scoped_commands(tokens, _cwd_may_have_changed):
        nested = _nested_shell_command(segment)
        if nested is not None and (
            RM_HINT_RE.search(nested) or GIT_HINT_RE.search(nested)
        ):
            reason = context_free_decision_reason(
                nested,
                home,
                depth=depth + 1,
                _cwd_may_have_changed=directory_may_have_changed,
            )
            if reason:
                return reason
        git_reason = _git_destruction_reason(segment)
        if git_reason:
            return git_reason
        index = _direct_rm_index(segment)
        if index is not None and _recursive_rm_at(segment, index):
            for path in _paths_after_rm(segment, index):
                if directory_may_have_changed and _depends_on_current_directory(path, home):
                    return (
                        "recursive rm follows a working-directory change that "
                        "cannot be verified safely; run the deletion separately "
                        "with the intended working directory"
                    )
                reason = _context_free_target_reason(path, home)
                if reason:
                    return reason
    return None


def decision_reason(
    command: str,
    cwd: str,
    project_root: str,
    home_root: str | None = None,
    *,
    depth: int = 0,
    _cwd_may_have_changed: bool = False,
) -> str | None:
    """Return a hard-block reason, otherwise leave the decision to the host."""
    if not isinstance(command, str) or not command:
        return None
    if RM_HINT_RE.search(command) is None and GIT_HINT_RE.search(command) is None:
        return None
    if not isinstance(cwd, str) or not cwd:
        raise ValueError("mainframe-destructive-operations requires the shell working directory")
    if not isinstance(project_root, str) or not project_root:
        raise ValueError("mainframe-destructive-operations requires the active project root")
    if depth > 3:
        return None

    home = os.path.realpath(home_root or os.path.expanduser("~"))
    tokens = tokenize(command, depth=depth)
    if tokens is None:
        return None

    for segment, directory_may_have_changed in _scoped_commands(tokens, _cwd_may_have_changed):
        nested = _nested_shell_command(segment)
        if nested is not None and (
            RM_HINT_RE.search(nested) or GIT_HINT_RE.search(nested)
        ):
            reason = decision_reason(
                nested,
                cwd,
                project_root,
                home,
                depth=depth + 1,
                _cwd_may_have_changed=directory_may_have_changed,
            )
            if reason:
                return reason

        git_reason = _git_destruction_reason(segment)
        if git_reason:
            return git_reason

        index = _direct_rm_index(segment)
        if index is not None and _recursive_rm_at(segment, index):
            paths = _paths_after_rm(segment, index)
            for path in paths:
                if directory_may_have_changed and _depends_on_current_directory(
                    path, home
                ):
                    return (
                        "recursive rm follows a working-directory change that "
                        "cannot be verified safely; run the deletion separately "
                        "with the intended working directory"
                    )
                reason = _target_reason(path, cwd, project_root, home)
                if reason:
                    return reason


    return None
