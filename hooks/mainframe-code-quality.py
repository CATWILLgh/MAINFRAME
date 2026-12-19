#!/usr/bin/env python3
"""Track newly introduced code residue and prevent incomplete completion.

This is the canonical, product-neutral implementation of one logical hook
component with fixed advisory and guard effects:

* before creation, it suggests checking a matching adjacent module for reuse;
* after an edit, it reports newly introduced high-confidence unfinished-code,
  suppression, disabled-test, debug, or security findings;
* a completion guard blocks only while an attributed blocking finding remains
  after re-reading and re-scanning the file;
* Ruff async and context-dependent Semgrep findings are review advice and
  never enter the completion guard;
* syntax errors and duplicate configuration keys are post-edit review advice;
* first size crossings and substantial further growth prompt a non-blocking
  review of file and function responsibilities;
* unavailable protection is reported once per execution scope and never
  becomes a hard lock.

Adapters call :func:`capture_before` immediately before a successful file-edit
tool, :func:`record_after` immediately afterwards, and :func:`check_completion`
from a native continuation-capable completion event.  Product event names,
payloads, result encoding, and installation remain adapter-owned.

State is one private temporary JSON file per adapter namespace, native
session/conversation scope, and workspace.  It contains hashes, counts, and
notice keys, not source text or event history.  The operation identity is used
only to pair one short-lived pre/post snapshot.  Missing input, parser limits,
scanner failures, state failures, and hook exceptions return a bounded
non-blocking protection advisory and never create a hard lock.
"""

from __future__ import annotations

import ast
from _thread import RLock
from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar, copy_context
from functools import lru_cache, partial
from itertools import islice
import fcntl
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from typing import Callable, Iterable, NamedTuple


MAX_FILE_BYTES = 2_000_000
MAX_FILES_PER_EDIT = 24
MAX_MESSAGE_ROWS = 6
MAX_ROW_CHARS = 240
MAX_ADVISORY_CHARS = 480
MAX_COMPLETION_CHARS = 1_600
SCAN_BUDGET_SECONDS = 5
MAX_COMPLETED_OPERATIONS = 512
_PEER_SCOPE = ContextVar("mainframe_scan_scope", default=None)
_SCAN_DEADLINE = ContextVar("mainframe_quality_deadline", default=None)
PENDING_MAX_AGE_SECONDS = 60 * 60
STATE_MAX_AGE_SECONDS = 7 * 24 * 60 * 60
LOCK_MAX_AGE_SECONDS = 60
LOCK_RETRIES = 100
LOCK_RETRY_SECONDS = 0.005

_TS_EXTENSIONS = frozenset({".ts", ".tsx", ".mts", ".cts"})
CODE_EXTENSIONS = _TS_EXTENSIONS | frozenset(
    {
        ".py", ".pyi", ".js", ".jsx", ".mjs", ".cjs",
        ".dart", ".go", ".rb", ".rs", ".java", ".kt", ".kts", ".swift",
        ".cs", ".cpp", ".cc", ".c", ".h", ".hpp", ".scala", ".php",
        ".lua", ".sh", ".bash", ".zsh", ".sql", ".vue", ".svelte",
    }
)


class QualityResult(NamedTuple):
    """A product-neutral result; at most one field is normally populated."""

    advisory: str | None = None
    block_reason: str | None = None


class Occurrence(NamedTuple):
    label: str
    line: int | None
    fingerprint: str
    channel: str = "markers"
    blocking: bool = True


class ScanIssue(NamedTuple):
    key: str
    message: str


class _ScanBudgetExpired(TimeoutError):
    """The hook's own scan deadline expired."""


class FunctionMetric(NamedTuple):
    name: str
    line: int
    lines: int


class GrowthMetrics(NamedTuple):
    lines: int
    functions: dict[str, FunctionMetric | None] | None


class _Review(NamedTuple):
    channels: frozenset[str]
    database: bool
    cost: object | None = None
    structure: bool = False


class ScanResult(NamedTuple):
    rows: list[Occurrence]
    channels: frozenset[str]
    issues: tuple[ScanIssue, ...]
    revision: str | None
    growth: GrowthMetrics | None = None
    inspect: Callable[[], str] | None = None  # Verified only for this pass. Never serialized.
    review_key: str | None = None
    pending: _Review | None = None  # Transient admission only. Never retain source or trees.

    @property
    def revalidation_channels(self) -> frozenset[str]:
        if any(row.channel == _SYNTAX_CHANNEL for row in self.rows):
            # Parser diagnostics can accompany a partial lint result. Keep the
            # before/after comparison, but require a complete parse to clear a
            # previously attributed security finding.
            return self.channels - {_PYTHON_SECURITY_CHANNEL, _NODE_SECURITY_CHANNEL}
        return self.channels


class SourceSnapshot(NamedTuple):
    text: str
    exists: bool

    @property
    def revision(self) -> str:
        if not self.exists:
            return "missing"
        return hashlib.sha256(self.text.encode("utf-8", errors="replace")).hexdigest()


class GrowthFinding(NamedTuple):
    path: Path
    kind: str
    name: str | None
    line: int | None
    before: int
    after: int


def _profile(
    line: tuple[str, ...],
    block: tuple[str, str] | None = None,
    *,
    nests: bool = False,
    backtick: bool = False,
    strings: str = "\"'",
    char: bool = False,
    lifetime: bool = False,
    sql_double: bool = False,
    no_escape: str = "",
    heredoc: bool = False,
    exotic: str | None = None,
) -> dict[str, object]:
    # Skip runs that cannot start a token. Include escapes outside literals.
    starts = set(strings) | {"\\"} | {delimiter[0] for delimiter in line}
    if block:
        starts.add(block[0][0])
    if char:
        starts.add("'")
    if backtick:
        starts.add("`")
    if heredoc:
        starts.add("<")
    return {
        "delimiter": "[" + re.escape("".join(sorted(starts))) + "]",
        "line": line,
        "block": block,
        "nests": nests,
        "backtick": backtick,
        "strings": set(strings),
        "char": char,
        "lifetime": lifetime,
        "sql_double": sql_double,
        "no_escape": set(no_escape),
        "heredoc": heredoc,
        "exotic": exotic,
    }


_C_BLOCK = ("/*", "*/")
_LANG_PROFILES = {
    ".c": _profile(("//",), _C_BLOCK, char=True),
    ".h": _profile(("//",), _C_BLOCK, char=True),
    ".cc": _profile(("//",), _C_BLOCK, char=True, exotic=r'R"'),
    ".cpp": _profile(("//",), _C_BLOCK, char=True, exotic=r'R"'),
    ".hpp": _profile(("//",), _C_BLOCK, char=True, exotic=r'R"'),
    ".cs": _profile(("//",), _C_BLOCK, char=True, exotic=r'@"|\$@"'),
    ".java": _profile(("//",), _C_BLOCK, char=True, exotic=r'"""'),
    ".kt": _profile(("//",), _C_BLOCK, nests=True, backtick=True, char=True, exotic=r'"""'),
    ".kts": _profile(("//",), _C_BLOCK, nests=True, backtick=True, char=True, exotic=r'"""'),
    ".swift": _profile(("//",), _C_BLOCK, nests=True, exotic=r'#"|"""'),
    ".scala": _profile(("//",), _C_BLOCK, char=True, exotic=r'"""'),
    ".dart": _profile(("//",), _C_BLOCK, exotic=r"r'|r\"|'''|\"\"\""),
    ".go": _profile(("//",), _C_BLOCK, backtick=True, char=True),
    ".rs": _profile(("//",), _C_BLOCK, nests=True, char=True, lifetime=True, exotic=r'r#*"|b"'),
    ".php": _profile(("//", "#"), _C_BLOCK, exotic=r"<<<"),
    ".js": _profile(("//",), _C_BLOCK, backtick=True),
    ".mjs": _profile(("//",), _C_BLOCK, backtick=True),
    ".cjs": _profile(("//",), _C_BLOCK, backtick=True),
    ".jsx": _profile(("//",), _C_BLOCK, backtick=True),
    **dict.fromkeys(_TS_EXTENSIONS, _profile(("//",), _C_BLOCK, backtick=True)),
    ".vue": _profile(("//",), _C_BLOCK, backtick=True),
    ".svelte": _profile(("//",), _C_BLOCK, backtick=True),
    ".sql": _profile(("--",), _C_BLOCK, strings="'", sql_double=True, no_escape="'"),
    ".sh": _profile(("#",), backtick=True, no_escape="'", heredoc=True),
    ".bash": _profile(("#",), backtick=True, no_escape="'", heredoc=True),
    ".zsh": _profile(("#",), backtick=True, no_escape="'", heredoc=True),
    ".lua": _profile(("--",), exotic=r"--\[\[|\[=*\[|\[\["),
}

_CHAR_LITERAL = r"'(?:\\.|[^'\\\n])'"
_HEREDOC = r"<<([-~]?)\s*\\?(['\"]?)([A-Za-z_]\w*)\2"


_PYTHON_PARSER = ContextVar("python_parser", default=None)


def _parse_python(text):
    return (_PYTHON_PARSER.get() or ast.parse)(text)


def _python_docstrings(text: str) -> list[tuple[int, str, str]]:
    rows: list[tuple[int, str, str]] = []
    try:
        tree = _parse_python(text)
        for node in ast.walk(tree):
            if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                value = ast.get_docstring(node, clean=False)
                if value is not None:
                    rows.append((node.body[0].lineno, value, "docstring"))
    except (SyntaxError, ValueError):
        pass
    return rows


def _blank(buffer: list[str], start: int, end: int) -> None:
    """Mask non-code while preserving offsets and line numbers."""
    for index in range(max(0, start), min(len(buffer), end)):
        if buffer[index] not in {"\n", "\r"}:
            buffer[index] = " "


def _line_offsets(text: str) -> list[int]:
    offsets = [0]
    for match in re.finditer("\n", text):
        offsets.append(match.end())
    return offsets


def _python_code_and_comments(text: str, spans=None) -> tuple[str, list[tuple[int, str, str]]] | None:
    import tokenize

    buffer = list(text)
    offsets = _line_offsets(text)
    comments: list[tuple[int, str, str]] = []

    def absolute(position: tuple[int, int]) -> int:
        row, column = position
        if row < 1 or row > len(offsets):
            raise ValueError("token position outside input")
        return min(len(text), offsets[row - 1] + column)

    try:
        for token in tokenize.generate_tokens(io.StringIO(text).readline):
            if token.type in {tokenize.COMMENT, tokenize.STRING}:
                _blank(buffer, absolute(token.start), absolute(token.end))
            if token.type == tokenize.COMMENT:
                comments.append((token.start[0], token.string, "comment"))
                if spans is not None:
                    spans.append((absolute(token.start), absolute(token.end)))
    except (tokenize.TokenError, IndentationError, SyntaxError, ValueError):
        return None
    try:
        if "'" in text or '"' in text:
            comments.extend(_python_docstrings(text))
    except Exception:
        comments.clear()
    return "".join(buffer), comments


def _generic_code_and_comments(
    text: str, profile: dict[str, object], spans=None,
) -> tuple[str, list[tuple[int, str, str]]] | None:
    """Collect comments while conservatively masking non-code text."""
    exotic = profile["exotic"]
    if exotic and re.search(exotic, text):
        return None

    buffer = list(text)
    comments: list[tuple[int, str, str]] = []
    size = len(text)
    index = 0
    line = 1
    line_delimiters = profile["line"]
    block = profile["block"]
    block_open, block_close = block if isinstance(block, tuple) else (None, None)
    strings = profile["strings"]
    no_escape = profile["no_escape"]
    pending_heredoc: tuple[str, str] | None = None

    search = re.compile(profile["delimiter"]).search
    heredoc = re.compile(_HEREDOC).match if profile["heredoc"] else None
    char_literal = re.compile(_CHAR_LITERAL).match if profile["char"] else None
    while index < size:
        if not pending_heredoc:
            match = search(text, index)
            if not match:
                break
            if match.start() > index:
                line += text.count("\n", index, match.start())
                index = match.start()
        char = text[index]
        if text.startswith(line_delimiters, index):
            end = text.find("\n", index)
            end = size if end == -1 else end
            comments.append((line, text[index:end].rstrip(), "comment"))
            if spans is not None:
                spans.append((index, end))
            _blank(buffer, index, end)
            index = end
            continue

        if heredoc and text.startswith("<<", index):
            match = heredoc(text, index)
            if match:
                pending_heredoc = (match.group(3), match.group(1))
                index = match.end()
                continue

        if block_open and text.startswith(block_open, index):
            start = index
            first_line = line
            index += len(block_open)
            depth = 1
            while index < size and depth:
                if profile["nests"] and text.startswith(block_open, index):
                    depth += 1
                    index += len(block_open)
                    continue
                if text.startswith(block_close, index):
                    depth -= 1
                    index += len(block_close)
                    continue
                if text[index] == "\n":
                    line += 1
                index += 1
            if depth:
                return None
            comments.append((first_line, text[start:index], "comment"))
            if spans is not None:
                spans.append((start, index))
            _blank(buffer, start, index)
            continue

        if profile["backtick"] and char == "`":
            start = index
            index += 1
            while index < size:
                current = text[index]
                if current == "\\":
                    index += 2
                    continue
                if current == "\n":
                    line += 1
                index += 1
                if current == "`":
                    break
            else:
                return None
            _blank(buffer, start, index)
            continue

        if char_literal and char == "'":
            match = char_literal(text, index)
            if match:
                _blank(buffer, index, match.end())
                index = match.end()
                continue
            if profile["lifetime"] and index + 1 < size and (
                text[index + 1].isalpha() or text[index + 1] == "_"
            ):
                index += 1
                continue
            return None

        if char in strings:
            start = index
            delimiter = char
            escaped = delimiter not in no_escape
            index += 1
            while index < size:
                current = text[index]
                if escaped and current == "\\":
                    index += 2
                    continue
                if (
                    profile["sql_double"]
                    and current == delimiter
                    and index + 1 < size
                    and text[index + 1] == delimiter
                ):
                    index += 2
                    continue
                if current == "\n":
                    line += 1
                index += 1
                if current == delimiter:
                    break
            else:
                return None
            _blank(buffer, start, index)
            continue

        if char == "\n" and pending_heredoc:
            sentinel, mode = pending_heredoc
            pending_heredoc = None
            content_start = index + 1
            index = content_start
            line += 1
            found = False
            while index < size:
                end = text.find("\n", index)
                line_end = end if end != -1 else size
                segment = text[index:line_end]
                terminator = (
                    segment.lstrip("\t")
                    if mode == "-"
                    else segment.strip()
                    if mode == "~"
                    else segment
                )
                index = end + 1 if end != -1 else size
                if end != -1:
                    line += 1
                if terminator == sentinel:
                    found = True
                    _blank(buffer, content_start, index)
                    break
            if not found:
                return None
            continue

        if char == "\\":
            if index + 1 < size and text[index + 1] == "\n":
                line += 1
            index += 2
            continue
        if char == "\n":
            line += 1
        index += 1

    return "".join(buffer), comments


def _code_and_comments(text: str, extension: str, spans=None) -> tuple[str, list[tuple[int, str, str]]] | None:
    if extension in {".py", ".pyi"}:
        return _python_code_and_comments(text, spans)
    profile = _LANG_PROFILES.get(extension)
    if profile is None:
        return None
    try:
        return _generic_code_and_comments(text, profile, spans)
    except Exception:
        return None


_UNFINISHED = r"(?:TODO|FIXME|HACK|XXX)\b"
_NODE_EXTENSIONS = _TS_EXTENSIONS | {".js", ".jsx", ".mjs", ".cjs"}
_JS_EXTENSIONS = _NODE_EXTENSIONS | {".vue", ".svelte"}
_WEB_EXTENSIONS = _JS_EXTENSIONS | {".css", ".html", ".htm"}
_WEB_MARKUP_EXTENSIONS = {".html", ".htm", ".jsx", ".tsx", ".vue", ".svelte"}
_WEB_STYLE_EXTENSIONS = {".css", ".html", ".htm", ".vue", ".svelte"}
_WEB_MAX_BYTES = 128_000
_WEB_MAX_LINE_CHARS = 2_000
_WEB_SCAN_BUDGET_SECONDS = 1
_WEB_CHANNEL = "modern-web-rules-v3"
_WEB_LABELS = {
    "review-control-reuse": "styled native control alongside a matching import. Check shared variants and a sibling screen before keeping custom markup",
    "explicit-transition-properties": "transition: all can animate unrelated changes. Name the properties and check interruption and reduced motion",
    "ime-safe-enter-submit": "review text-entry composition guards; ignore buttons and links",
    "validate-input-after-interaction": "error styling can appear before interaction; preserve validation timing and browser support",
    "secure-external-subresources": "review integrity and CORS for external scripts or styles",
}
_WEB_IGNORED_DIRS = {"node_modules", "vendor", "third_party", "dist", "build", "coverage", ".next", "generated"}

# The adapted rule program is Apache-2.0; see LICENSES/Apache-2.0.txt.
_WEB_MATCHER_META = r"""const meta = (id, hash, matcher) => {
  const guarded = {...matcher};
  for (const method of ['matchFile','matchElement','matchRule']) {
    const match = matcher[method];
    if (typeof match !== 'function') continue;
    guarded[method] = (...args) => {
      try { return match.apply(matcher,args); }
      catch (error) {
        matcherUnavailable ??= error instanceof Error ? error : new Error('web matcher failed');
        throw error;
      }
    };
  }
  return {id,guideId:id,guideHash:hash,summary:id,matcher:guarded,verifierRubric:{keepWhen:[],dropWhen:[]}};
};
"""

_WEB_VALIDATION_CSS_RULE = r"""const visual = /^(?:border(?:-(?:color|top|right|bottom|left)(?:-color)?)?|background(?:-color|-image)?|color|(?:-(?:webkit|moz)-)?box-shadow|outline(?:-color)?)$/;
const reset = /^(?:none|0(?:px)?|transparent|currentcolor|inherit|initial|unset|revert|normal|auto)$/;
const css = meta('validate-input-after-interaction','039f2593da67',{kind:'css',fastTokens:[':'],matchRule(rule){
  if (/@supports\s+not\s+selector\(\s*:user-invalid\s*\)/i.test(rule.parentAtRule ?? '')) return null;
  const selectors = rule.selectorText.split(',');
  const stateBase = s => s.replace(/:(?:valid|invalid)\b/gi,'').trim().replace(/\s+/g,' ');
  const valid = new Set(selectors.filter(s => /:valid\b/i.test(s)).map(stateBase));
  for (const raw of selectors) {
    if (valid.has(stateBase(raw))) continue;
    if (/:user-invalid\b|(?:::|:-)(?:webkit-input-|moz-|ms-input-)?placeholder\b|\.(?:was-validated|is-validated|validated|touched|is-touched|ng-touched|dirty|is-dirty|ng-dirty|interacted|submitted|submission-attempted)\b|\bform\.invalid\b|\[data-(?:touched|dirty|interacted|validated)\b/i.test(raw)) continue;
    const s = raw.replace(/:not\([^)]*\)/gi,'');
    if (!/(?:^|[\s>+~])(?:input|textarea)(?:[.#][\w-]+|\[[^\]]*\]|:[\w-]+)*:invalid\b/i.test(s)) continue;
    if (!rule.declarations.some(d => (visual.test(d.property.toLowerCase()) || (/:invalid\b[^,]*[+~]/.test(s) && /^(?:display|visibility|opacity)$/.test(d.property))) && !reset.test(d.value.replace(/\s*!important\s*$/i,'').trim().toLowerCase()))) continue;
    return {message:'Apply text-field error styling after interaction using :user-invalid or an explicit touched/validated gate.'};
  }
  return null;
}});
"""

_WEB_MOTION_RULE = r"""
const motion = meta('explicit-transition-properties','local-motion',{kind:'css',fastTokens:[':'],matchRule(rule){
  for (const {property,value} of rule.declarations) {
    if (property.toLowerCase() !== 'transition') continue;
    const tokens = value.replace(/\/\*[\s\S]*?\*\//g, ' ').trim();
    const duration = /^all\s+([+]?(?:\d*\.\d+|\d+)(?:e[+-]?\d+)?)m?s\b/i.exec(tokens);
    if (duration && Number(duration[1]) > 0) return {message:'Name the properties that should transition.'};
  }
  return null;
}});
"""

_WEB_RULES_PROGRAM = (r"""
// SPDX-License-Identifier: Apache-2.0
// Adapted from GoogleChrome modern-web-guidance 1.0.0 analyzing/rules (Apache-2.0):
// https://github.com/GoogleChrome/modern-web-guidance-src/tree/main/src/analyzing/rules
// MAINFRAME modifications: per-resource SRI, local same-event IME reachability,
// per-rule validation timing, and official-compiler Svelte template coverage.
// Evaluated by the managed launcher; all source parsing belongs to maintained parsers.
import { readFile, mkdtemp, writeFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { basename, join } from 'node:path';
import { pathToFileURL } from 'node:url';
const { runAnalyzeCli } = await import(pathToFileURL(process.argv[2]).href);
const args = process.argv.slice(4);
const guideIndex = args.indexOf('--guide');
const allows = id => guideIndex < 0 || args[guideIndex + 1] === id;
const kind = (n, name) => n?.getKindName() === name;
const unwrap = n => {
  while (n && ['ParenthesizedExpression', 'AsExpression', 'TypeAssertionExpression', 'NonNullExpression', 'SatisfiesExpression'].includes(n.getKindName())) n = n.getExpression();
  return n;
};
const descendants = (n, name) => n.getDescendants().filter(x => kind(x, name));
const literal = n => { n = unwrap(n); return n?.getLiteralValue?.(); };
function bindsName(pattern, name) {
  if (kind(pattern,'Identifier')) return pattern.getText() === name;
  return pattern?.getElements?.().some(e => bindsName(e.getNameNode?.(),name)) ?? false;
}
function resolve(n) {
  n = unwrap(n);
  if (!kind(n, 'Identifier')) return n;
  const name = n.getText();
  for (let p = n.getParent(); p; p = p.getParent()) {
    if (p.getParameters?.().some(param => bindsName(param.getNameNode(),name))) return null;
    if (!p.getStatements) continue;
    for (const stmt of p.getStatements()) {
      if (kind(stmt, 'FunctionDeclaration') && stmt.getName() === name) return stmt;
      for (const decl of stmt.getDeclarations?.() ?? []) if (decl.getName() === name) return unwrap(decl.getInitializer());
    }
  }
  return null;
}
const isFunction = n => n && ['ArrowFunction', 'FunctionExpression', 'FunctionDeclaration'].includes(n.getKindName());
const U = Symbol('unknown');
const canTrue = values => values.some(v => v === U || Boolean(v));
const canFalse = values => values.some(v => v === U || !v);
const pathOf = n => {
  n = unwrap(n);
  if (kind(n, 'Identifier')) return [n.getText()];
  if (kind(n, 'PropertyAccessExpression')) return [...pathOf(n.getExpression()), n.getName()];
  if (kind(n, 'ElementAccessExpression')) return [...pathOf(n.getExpression()), literal(n.getArgumentExpression())];
  return [];
};
let matcherUnavailable;
function unavailable(reason) {
  matcherUnavailable = new Error(`MAINFRAME web check unavailable: ${reason}`);
  throw matcherUnavailable;
}
// Only local if/return/short-circuit/switch paths are interpreted, never application code.
function reachableActions(fn, key) {
  const actions = new Map(), event = fn.getParameters?.()[0]?.getName();
  let budget = 4000;
  const spend = () => { if (--budget < 0) unavailable('handler exceeds 4000 AST evaluation steps'); };
  function expr(raw) {
    const n = unwrap(raw);
    if (!n) return [U];
    spend();
    if (kind(n, 'StringLiteral') || kind(n, 'NumericLiteral') || kind(n, 'NoSubstitutionTemplateLiteral')) return [literal(n)];
    if (kind(n, 'TrueKeyword')) return [true];
    if (kind(n, 'FalseKeyword')) return [false];
    if (kind(n, 'NullKeyword')) return [null];
    if (kind(n, 'PropertyAccessExpression') || kind(n, 'ElementAccessExpression')) {
      const p = pathOf(n);
      if (p[0] !== event || (p.length !== 2 && !(p.length === 3 && p[1] === 'nativeEvent'))) return [U];
      const field = p.at(-1);
      if (field === 'key' || field === 'code') return [key];
      if (field === 'isComposing') return [true];
      if (field === 'keyCode' || field === 'which') return [229];
      if (['ctrlKey', 'metaKey', 'altKey', 'shiftKey'].includes(field)) return [false];
      return [U];
    }
    if (kind(n, 'PrefixUnaryExpression') && n.getText().startsWith('!')) return expr(n.getOperand()).map(v => v === U ? U : !v);
    if (kind(n, 'BinaryExpression')) {
      const op = n.getOperatorToken().getText(), left = expr(n.getLeft());
      if (op === '&&') return [...(canFalse(left) ? [false] : []), ...(canTrue(left) ? expr(n.getRight()) : [])];
      if (op === '||') return [...(canTrue(left) ? [true] : []), ...(canFalse(left) ? expr(n.getRight()) : [])];
      const right = expr(n.getRight());
      if (['===', '==', '!==', '!='].includes(op)) return left.flatMap(a => right.map(b => a === U || b === U ? U : (op[0] === '!' ? a !== b : a === b)));
      return [U];
    }
    if (kind(n, 'ConditionalExpression')) {
      const c = expr(n.getCondition());
      return [...(canTrue(c) ? expr(n.getWhenTrue()) : []), ...(canFalse(c) ? expr(n.getWhenFalse()) : [])];
    }
    if (kind(n, 'CallExpression')) {
      for (const a of n.getArguments()) if (!isFunction(a)) expr(a);
      const p = pathOf(n.getExpression());
      if (!(p[0] === 'console' || (p[0] === event && ['preventDefault', 'stopPropagation', 'stopImmediatePropagation'].includes(p.at(-1))))) actions.set(n.getStart(), n);
      return [U];
    }
    if (kind(n, 'AwaitExpression') || kind(n, 'VoidExpression')) return expr(n.getExpression());
    return [U];
  }
  // Bit flags: 1 continues, 2 returns, 4 breaks out of a switch.
  function sequence(statements) {
    let state = 1;
    for (const s of statements) if (state & 1) state = (state & ~1) | stmt(s);
    return state;
  }
  function stmt(n) {
    if (!n) return 1;
    spend();
    if (kind(n, 'Block')) return sequence(n.getStatements());
    if (kind(n, 'ExpressionStatement')) { expr(n.getExpression()); return 1; }
    if (kind(n, 'ReturnStatement') || kind(n, 'ThrowStatement')) { expr(n.getExpression()); return 2; }
    if (kind(n, 'BreakStatement')) return 4;
    if (kind(n, 'IfStatement')) {
      const c = expr(n.getExpression());
      return (canTrue(c) ? stmt(n.getThenStatement()) : 0) | (canFalse(c) ? stmt(n.getElseStatement()) : 0);
    }
    if (kind(n, 'VariableStatement')) { for (const d of n.getDeclarations()) expr(d.getInitializer()); return 1; }
    if (kind(n, 'SwitchStatement')) {
      const values = expr(n.getExpression()), clauses = n.getCaseBlock().getClauses();
      let state = 0;
      for (const v of values) {
        const matched = clauses.findIndex(c => c.getExpression && literal(c.getExpression()) === v);
        const start = matched >= 0 ? matched : clauses.findIndex(c => kind(c, 'DefaultClause'));
        const indices = v === U ? clauses.map((_, i) => i) : [start];
        for (const i of indices) state |= i < 0 ? 1 : sequence(clauses.slice(i).flatMap(c => c.getStatements()));
      }
      return (state & 4 ? 1 : 0) | (state & ~4);
    }
    if (['ForStatement','ForInStatement','ForOfStatement','WhileStatement','DoStatement','TryStatement','WithStatement'].includes(n.getKindName()) && descendants(n,'CallExpression').some(c => c.getFirstAncestor(isFunction) === fn)) unavailable('executed loop/try control flow is outside local handler analysis');
    return 1;
  }
  const body = fn.getBody?.();
  if (kind(body, 'Block')) stmt(body); else expr(body);
  return actions;
}
function unsafeHandler(fn, enterOnly = false) {
  if (!isFunction(fn) || !fn.getBody?.()) return null;
  const event = fn.getParameters?.()[0]?.getName();
  const ownKey = n => { const p = pathOf(n); return p[0] === event && (p.length === 2 || (p.length === 3 && p[1] === 'nativeEvent')) && ['key','code'].includes(p.at(-1)); };
  function ownEnter(n) {
    return [n,...n.getDescendants()].some(x => {
      if (x.getFirstAncestor(isFunction) !== fn) return false;
      if (kind(x,'SwitchStatement')) return ownKey(x.getExpression()) && x.getCaseBlock().getClauses().some(c => c.getExpression && literal(c.getExpression()) === 'Enter');
      if (!kind(x,'BinaryExpression') || !['==','===','!=','!=='].includes(x.getOperatorToken().getText())) return false;
      return [[x.getLeft(),x.getRight()],[x.getRight(),x.getLeft()]].some(([a,b]) => ownKey(a) && literal(b) === 'Enter');
    });
  }
  if (!enterOnly && !ownEnter(fn.getBody())) return null;
  const enter = reachableActions(fn, 'Enter');
  const other = enterOnly ? new Map() : reachableActions(fn, '__mainframe_other_key__');
  function enterBranch(node) {
    for (let p = node.getParent(); p && p !== fn; p = p.getParent()) if (kind(p,'IfStatement') && ownEnter(p.getExpression())) return true;
    return false;
  }
  return [...enter].find(([site,node]) => !other.has(site) || enterBranch(node))?.[1] ?? null;
}
const nonTextRoles = /^(?:button|link|menuitem|tab|switch|checkbox|radio|option|listbox|treeitem)$/i;
function textElement(tag, attr) {
  if (['button', 'a', 'select', 'option'].includes(tag) || nonTextRoles.test(attr('role') ?? '')) return false;
  if (tag === 'textarea') return true;
  if (tag === 'input') return /^(?:text|search|email|url|tel|password|number)?$/i.test(attr('type') ?? '');
  return /^(?:true|plaintext-only)?$/i.test(attr('contenteditable') ?? '!') || attr('role') === 'textbox';
}
function textTarget(raw, seen = new Set()) {
  const n = unwrap(raw);
  if (!n || seen.has(n)) return false;
  seen.add(n);
  if (kind(n, 'Identifier')) return textTarget(resolve(n), seen);
  if (!kind(n, 'CallExpression')) return false;
  const p = pathOf(n.getExpression()), method = p.at(-1), value = literal(n.getArguments()[0]);
  if (typeof value !== 'string' || !['querySelector', 'createElement'].includes(method)) return false;
  if (method === 'createElement') return ['input', 'textarea'].includes(value.toLowerCase());
  if (value.includes(',')) return false;
  const subject = /(?:^|[\s>+~])((?:\[[^\]]*\]|[^\s>+~,])+)\s*$/.exec(value.trim())?.[1];
  if (!subject) return false;
  const tag = /^[a-z][\w-]*/i.exec(subject)?.[0].toLowerCase() ?? '';
  if (!['input','textarea'].includes(tag) && subject.includes('(')) return false;
  const attrs = new Map([...subject.matchAll(/\[\s*([\w-]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\]\s]+)))?\s*\]/g)]
    .map(m => [m[1].toLowerCase(),m[2] ?? m[3] ?? m[4] ?? '']));
  if (['type','role'].some(name => new RegExp('\\[' + name + '\\b','i').test(subject) && !attrs.has(name))) return false;
  return textElement(tag, name => attrs.get(name) ?? null);
}
const imeMessage = 'Enter action on a text field can run during IME composition; guard the same event with isComposing before the action.';
function controlReuse(sf) {
  if (!/\.[jt]sx$/i.test(target ?? '')) return [];
  const tags = new Map([['Button','button'],['Input','input'],['Select','select'],['Textarea','textarea']]);
  const imported = new Set();
  for (const decl of sf.getImportDeclarations()) {
    if (decl.isTypeOnly() || /(?:^|[-/@])icons?(?:[-/]|$)/i.test(decl.getModuleSpecifierValue())) continue;
    for (const spec of decl.getNamedImports()) {
      if (!spec.isTypeOnly() && !/Icon$/.test(spec.getAliasNode()?.getText() ?? '')) imported.add(tags.get(spec.getName()));
    }
    imported.add(tags.get(decl.getDefaultImport()?.getText()));
  }
  imported.delete(undefined);
  if (!imported.size) return [];
  const hits = [];
  for (const el of sf.getDescendants()) {
    if (!kind(el,'JsxOpeningElement') && !kind(el,'JsxSelfClosingElement')) continue;
    const tag = el.getTagNameNode().getText();
    if (!imported.has(tag)) continue;
    if (tag === 'input') {
      const type = el.getAttribute('type')?.getInitializer();
      if (/^hidden$/i.test(literal(kind(type,'JsxExpression') ? type.getExpression() : type))) continue;
    }
    if (el.getAttribute('className') || el.getAttribute('style')) {
      hits.push({line:el.getStartLineNumber(),message:'Check the imported control before restyling a native element.'});
    }
  }
  return hits;
}
function jsIme(sf) {
  const hits = [], record = (fn,site) => { if (unsafeHandler(resolve(fn))) hits.push({line:site.getStartLineNumber(), message:imeMessage}); };
  for (const call of descendants(sf, 'CallExpression')) {
    const access = unwrap(call.getExpression());
    if (!kind(access, 'PropertyAccessExpression') || access.getName() !== 'addEventListener' || literal(call.getArguments()[0]) !== 'keydown') continue;
    if (textTarget(access.getExpression())) record(call.getArguments()[1],call);
  }
  for (const attr of descendants(sf, 'JsxAttribute')) {
    if (!['onKeyDown', 'onkeydown'].includes(attr.getNameNode().getText())) continue;
    const el = attr.getFirstAncestor(n => kind(n,'JsxOpeningElement') || kind(n,'JsxSelfClosingElement')), attrs = el.getAttributes();
    const get = name => {
      const a = attrs.find(x => kind(x, 'JsxAttribute') && x.getNameNode().getText().toLowerCase() === name);
      const init = a?.getInitializer();
      return kind(init, 'JsxExpression') ? (literal(init.getExpression()) ?? (kind(init.getExpression(), 'TrueKeyword') ? 'true' : null)) : literal(init);
    };
    const dynamicType = attrs.some(a => kind(a,'JsxAttribute') && a.getNameNode().getText() === 'type') && get('type') === null;
    const tag = el.getTagNameNode().getText();
    if (tag === tag.toLowerCase() && !dynamicType && textElement(tag, get)) record(attr.getInitializer()?.getExpression?.(),attr);
  }
  for (const assignment of descendants(sf, 'BinaryExpression')) {
    const left = unwrap(assignment.getLeft());
    if (assignment.getOperatorToken().getText() === '=' && kind(left, 'PropertyAccessExpression') && left.getName() === 'onkeydown' && textTarget(left.getExpression())) record(assignment.getRight(),assignment);
  }
  return hits;
}
""" + _WEB_MATCHER_META + r"""const scripts = [];
let project, parsed = 0;
// Markup callbacks are synchronous. Reuse upstream script ASTs, acquiring its parser
// from one private seed only when a template has no script to supply a Project.
const target = args.find(a => !a.startsWith('-'));
const content = target ? await readFile(target, 'utf8') : '';
if (allows('ime-safe-enter-submit') && /\.(?:vue|svelte|html?)$/i.test(target ?? '') && /keydown/i.test(content)) {
  const collect = meta('mainframe-parser', '000000000000', {kind:'js',fastTokens:['function','const','let','var','=>'],matchFile(sf){project ??= sf.getProject();scripts.push(project.createSourceFile(`/__mainframe_script_${scripts.length}.ts`,sf.getFullText()));return [];}});
  await runAnalyzeCli([target, '--json'], {rules:[collect]});
  if (!project) {
    const dir = await mkdtemp(join(tmpdir(), 'mainframe-web-parser-'));
    try { const seed = join(dir,'seed.ts'); await writeFile(seed,'const seed = 0;',{mode:0o600}); await runAnalyzeCli([seed,'--json'],{rules:[collect]}); }
    finally { await rm(dir,{recursive:true,force:true}); }
  }
}
function templateHandler(raw, implicit) {
  const text = raw.trim().replace(/^\{([\s\S]*)\}$/, '$1').trim();
  const forwarding = /^([A-Za-z_$][\w$]*)\(\s*([A-Za-z_$][\w$]*)\s*\)$/.exec(text);
  const name = forwarding?.[2] === implicit ? forwarding[1] : text;
  if (/^[A-Za-z_$][\w$]*$/.test(name)) {
    for (const sf of scripts) {
      for (const n of sf.getStatements()) {
        if (kind(n,'FunctionDeclaration') && n.getName() === name) return n;
        const d = n.getDeclarations?.().find(d => d.getName() === name);
        if (d) return resolve(d.getInitializer());
      }
    }
    return null;
  }
  if (!project) return null;
  const sf = project.createSourceFile(`/__mainframe_handler_${parsed++}.ts`, `const handler = (${text});`);
  let fn = unwrap(sf.getStatements()[0]?.getDeclarations?.()[0]?.getInitializer());
  if (!isFunction(fn)) { project.removeSourceFile(sf); return project.createSourceFile(`/__mainframe_handler_${parsed++}.ts`, `const handler = (${implicit}) => {${text}\n};`).getStatements()[0].getDeclarations()[0].getInitializer(); }
  return fn;
}
const imeDom = meta('ime-safe-enter-submit','99e3b42fb16a',{kind:'dom',selector:'*',fastTokens:['<'],matchElement(el,ctx){
  if (/\.svelte$/i.test(ctx.filePath) || el.isJsx || el.hasDynamicAttribute?.('type') || !textElement(el.tagName, n => el.getAttribute(n))) return null;
  for (const [name, raw] of Object.entries(el.attributes)) {
    if (!/^(?:@keydown|v-on:keydown|on:keydown|onkeydown)(?:[.|]|$)/i.test(name) || /[.|](?:ctrl|meta|alt|shift)\b/i.test(name)) continue;
    const fn = templateHandler(raw, name.startsWith('@') || name.startsWith('v-on:') ? '$event' : 'event');
    if (unsafeHandler(fn, /\.enter\b/i.test(name))) return {message:imeMessage};
  }
  return null;
}});
function secureResource(el) {
  if (!['script','link'].includes(el.tagName) || (el.tagName === 'link' && el.getAttribute('rel')?.trim().toLowerCase() !== 'stylesheet')) return null;
  const url = el.getAttribute(el.tagName === 'script' ? 'src' : 'href')?.trim() ?? '';
  if (el.hasSpreadAttribute || el.hasAttribute('importance') || ['importance','integrity','crossorigin','crossOrigin','src','href'].some(a => el.hasDynamicAttribute?.(a))) return null;
  if (el.hasAttribute('integrity')) return !el.hasAttribute('crossorigin') && !el.hasAttribute('crossOrigin') && /\bsha(?:256|384|512)-[A-Za-z0-9+/=]+/.test(el.getAttribute('integrity') ?? '') && /^https:\/\//i.test(url) ? {message:'External integrity-protected resource needs crossorigin for browser SRI verification.'} : null;
  if (!/^https:\/\/(?:cdnjs\.cloudflare\.com|cdn\.jsdelivr\.net|unpkg\.com|code\.jquery\.com|maxcdn\.bootstrapcdn\.com|stackpath\.bootstrapcdn\.com|ajax\.googleapis\.com)\//i.test(url) || /\/combine\/|@(?:latest|next|main|master)\b|[?#{}<>]|<%|\$\{/i.test(url) || !/(?:\/|@|-)v?\d+\.\d+\.\d+(?:-[0-9a-zA-Z.-]+)?(?:\/|\.|-)/.test(url)) return null;
  return (el.tagName === 'script' ? /\.(?:js|mjs)$/i : /\.css$/i).test(url) ? {message:'Immutable public CDN resource needs Subresource Integrity and crossorigin.'} : null;
}
const sri = meta('secure-external-subresources','dfe6b556317c',{kind:'dom',selector:'script[src], link[rel="stylesheet"][href]',fastTokens:['<'],skipIfHasSpread:true,skipIfDynamicAttributes:['integrity','crossorigin','crossOrigin','src','href'],matchElement:(el,ctx) => /\.svelte$/i.test(ctx.filePath) ? null : secureResource(el)});
""" + _WEB_VALIDATION_CSS_RULE + _WEB_MOTION_RULE + r"""
const reuse = meta('review-control-reuse','local-reuse',{kind:'js',fastTokens:['import'],matchFile:controlReuse});
const rules = [meta('ime-safe-enter-submit','99e3b42fb16a',{kind:'js',fastTokens:['keydown','onKeyDown'],matchFile:jsIme}),imeDom,sri,css,motion,reuse];
const svelteHits = [];
if (/\.svelte$/i.test(target ?? '') && ((allows('ime-safe-enter-submit') && /keydown/i.test(content)) || (allows('secure-external-subresources') && /<(?:script|link)\b/i.test(content)))) {
  const imported = await import(pathToFileURL(process.argv[3]).href);
  const ast = (imported.default ?? imported).parse(content,{modern:true});
  function visit(node) {
    if (!node || typeof node !== 'object') return;
    if (node.type === 'RegularElement' || node.type === 'Script') {
      const tag = node.type === 'Script' ? 'script' : node.name.toLowerCase();
      const attrs = node.attributes;
      const attribute = name => attrs.find(a => a.type === 'Attribute' && a.name.toLowerCase() === name.toLowerCase());
      const get = name => {
        const a = attribute(name);
        if (a?.value === true) return '';
        const values = Array.isArray(a?.value) ? a.value : a?.value ? [a.value] : [];
        if (values.length === 1 && values[0].type === 'ExpressionTag' && values[0].expression.type === 'Literal') return String(values[0].expression.value);
        return values.length && values.every(v => v.type === 'Text') ? values.map(v => v.data).join('') : null;
      };
      const dynamicType = Boolean(attribute('type')) && get('type') === null;
      const hit = (guideId, offset, message) => {
        const line = content.slice(0,offset).split('\n').length;
        svelteHits.push({guideId,finding:{file:basename(target),line,message,lineContent:content.split('\n')[line-1].trim()}});
      };
      if (allows('secure-external-subresources')) {
        const match = secureResource({tagName:tag,getAttribute:get,hasAttribute:name=>Boolean(attribute(name)),hasSpreadAttribute:attrs.some(a=>a.type === 'SpreadAttribute'),hasDynamicAttribute:name=>Boolean(attribute(name)) && get(name) === null});
        if (match) hit('secure-external-subresources',node.start,match.message);
      }
      if (allows('ime-safe-enter-submit') && !dynamicType && !attrs.some(a => a.type === 'SpreadAttribute') && textElement(tag,get)) {
        for (const a of attrs) {
          const expression = a.type === 'OnDirective' && a.name === 'keydown' ? a.expression : a.type === 'Attribute' && a.name === 'onkeydown' ? (Array.isArray(a.value) ? a.value[0]?.expression : a.value?.expression) : null;
          if (!expression || !['Identifier','ArrowFunctionExpression','FunctionExpression'].includes(expression.type)) continue;
          const fn = templateHandler(content.slice(expression.start,expression.end),'event');
          if (unsafeHandler(fn)) hit('ime-safe-enter-submit',a.start,imeMessage);
        }
      }
    }
    for (const [key,value] of Object.entries(node)) {
      if (['loc','expression','attributes','instance','module','css','content'].includes(key)) continue;
      if (Array.isArray(value)) value.forEach(visit); else if (value && typeof value === 'object') visit(value);
    }
  }
  visit(ast.fragment);
  visit(ast.instance);visit(ast.module);
}
const result = await runAnalyzeCli(args,{rules});
// Upstream catches matcher exceptions per file; preserve bounded-unavailable
// failures instead of allowing its empty result to appear successfully clean.
if (matcherUnavailable) throw matcherUnavailable;
// The upstream markup scanner drops brace-arrow Svelte attributes. Merge only
// official-compiler DOM matches into its unchanged public wire schema.
if (result.data && svelteHits.length) {
  for (const {guideId,finding} of svelteHits) {
    let guide = result.data.guides.find(g => g.guideId === guideId);
    if (!guide) { guide = {guideId,retrieveCommand:`npx modern-web-guidance retrieve ${guideId}`,count:0,rules:[]}; result.data.guides.push(guide); }
    let rule = guide.rules.find(r => r.ruleId === guideId);
    if (!rule) { rule = {ruleId:guideId,summary:guideId,verifierRubric:{keepWhen:[],dropWhen:[]},count:0,findings:[]};guide.rules.push(rule); }
    rule.findings.push(finding);rule.count = rule.findings.length;
    guide.count = guide.rules.reduce((n,r) => n + r.findings.length,0);
  }
  result.data.totalFindings = result.data.guides.reduce((n,g) => n + g.count,0);
  result.output = JSON.stringify(result.data,null,2) + '\n';
}
process.stdout.write(result.output);
process.exitCode = result.exitCode;
""")

_WEB_CSS_PROGRAM = (r"""
// SPDX-License-Identifier: Apache-2.0
import {readFile} from 'node:fs/promises';
import {pathToFileURL} from 'node:url';
let matcherUnavailable;
""" + _WEB_MATCHER_META + _WEB_VALIDATION_CSS_RULE + r"""const args = process.argv.slice(4);
const target = args.find(a => !a.startsWith('-'));
const content = target ? await readFile(target, 'utf8') : '';
const scanner = pathToFileURL(process.argv[2]);
async function prepareStandaloneCss() {
  // source.css is the hook's private snapshot. Give the original dispatcher
  // potentially minified or vendored content and markup-like line excerpts.
  if (target !== 'source.css' || args.length !== 4 || args[1] !== '--json' ||
      args[2] !== '--guide' || args[3] !== 'validate-input-after-interaction') return null;
  const lines = content.split('\n');
  if (lines.some(line => line.length > 1200 || line.trimStart().startsWith('<')) ||
      (/^\s*(?:\/[/*]|<!--)/.test(content) &&
       /\/\*!|@license|@preserve|@copyright|all rights reserved|licensed under/i.test(content.slice(0,2000)))) return null;
  // Only the peer of the scanner in its prepared npm distribution is eligible.
  // An old installation or another scanner build uses its own bundled parser.
  if (!scanner.pathname.endsWith('/node_modules/modern-web-guidance/skills/modern-web-guidance/legacy-scan.mjs')) return null;
  const cssPackage = new URL('../../../cssomnom/', scanner);
  try {
    const manifest = JSON.parse(await readFile(new URL('package.json', cssPackage), 'utf8'));
    if (manifest.name !== 'cssomnom' || manifest.version !== '0.1.11') return null;
    const {createHash} = await import('node:crypto');
    const digest = createHash('sha256').update(await readFile(scanner)).digest('hex');
    if (digest !== 'd752acf0c5a723a8d9cdf89b3187fdb594ab17947c60770a9f871b00119903df') return null;
    const parser = await import(new URL('dist/index.js', cssPackage).href);
    const required = ['parse', 'getRules', 'resolveSelector', 'getPropertyValues', 'CSSStyleRule',
      'CSSNestedDeclarations', 'CSSKeyframeRule', 'CSSGroupingRule', 'CSSKeyframesRule', 'CSSAtRule'];
    if (required.some(name => typeof parser[name] !== 'function')) return null;
    return {parser, rules:parser.getRules(parser.parse(content)), lines};
  } catch {
    return null;
  }
}
// Adapted from GoogleChrome/modern-web-guidance-src at 544c250575f7811d87fef8b1c064bc9571cbfb80,
// src/analyzing/scanners/css-scanner.ts (Apache-2.0). Use only the normalized fields
// our single CSS matcher consumes. Selector and value expansion belong to cssomnom.
function scanStandaloneCss({parser, rules, lines}) {
  const findings = [];
  for (const rule of rules) {
    if (!(rule instanceof parser.CSSStyleRule || rule instanceof parser.CSSNestedDeclarations ||
          rule instanceof parser.CSSKeyframeRule)) continue;
    const selectorText = parser.resolveSelector(rule);
    if (selectorText === null) continue;
    let parentAtRule = null;
    for (let parent = rule.parentRule; parent; parent = parent.parentRule) {
      if (parent instanceof parser.CSSStyleRule) continue;
      if (parent instanceof parser.CSSGroupingRule || parent instanceof parser.CSSKeyframesRule ||
          parent instanceof parser.CSSAtRule) {
        const text = parent.cssText;
        const brace = text.indexOf('{');
        if (brace !== -1) { parentAtRule = text.slice(0, brace).trim(); break; }
      }
    }
    const match = css.matcher.matchRule({
      selectorText, parentAtRule,
      get declarations() {
        return Array.from(rule.style).flatMap(property => {
          const values = parser.getPropertyValues(rule.style, property, {logical:false, shorthands:false});
          return (values.length ? values : [rule.style.getPropertyValue(property)]).map(value => ({property, value}));
        });
      }
    });
    if (match) {
      const line = rule.location?.line ?? 1;
      findings.push({file:target, line, message:match.message, lineContent:(lines[line-1] ?? '').trim()});
    }
  }
  findings.sort((a,b) => a.line-b.line);
  const count = findings.length;
  const rule = {ruleId:css.id, summary:css.summary, verifierRubric:css.verifierRubric, count, findings};
  const guide = {guideId:css.guideId, retrieveCommand:`npx modern-web-guidance retrieve ${css.guideId}`, count, rules:[rule]};
  const data = {targetDir:target, totalFindings:count, guides:count ? [guide] : [], activeRuleCount:1, activeGuideCount:1};
  return {data, exitCode:0, output:JSON.stringify(data,null,2) + '\n'};
}
const standaloneCss = await prepareStandaloneCss();
const result = standaloneCss ? scanStandaloneCss(standaloneCss) :
  await (await import(scanner.href)).runAnalyzeCli(args, {rules:[css]});
if (matcherUnavailable) throw matcherUnavailable;
process.stdout.write(result.output);
process.exitCode = result.exitCode;
""")
_CODE_MARKERS = (
    (
        "skipped/focused test (.skip/.only/xit/fit)",
        (
            r"(?m)^[ \t]*(?:(?:it|test|describe|suite|context)\.(?:skip|only)"
            r"|(?:xit|fit|xdescribe|fdescribe))\s*\("
        ),
        _JS_EXTENSIONS,
    ),
    (
        "pytest/unittest skip",
        r"(?m)^[ \t]*@(?:pytest\.mark\.skip|unittest\.skip)\b",
        {".py", ".pyi"},
    ),
)

_DEBUG_MARKERS = (
    ("debugger statement", r"(?m)^[ \t]*debugger[ \t]*(?:;[ \t]*)?$", _JS_EXTENSIONS),
    ("console.debug", r"(?m)^[ \t]*console\.debug\s*\(", _JS_EXTENSIONS),
    ("breakpoint()", r"(?m)^[ \t]*breakpoint\s*\(", {".py", ".pyi"}),
    ("pdb.set_trace()", r"(?m)^[ \t]*pdb\.set_trace\s*\(", {".py", ".pyi"}),
    ("var_dump()", r"(?m)^[ \t]*var_dump\s*\(", {".php"}),
    ("dd()", r"(?m)^[ \t]*(?:\$[A-Za-z_]\w*->)?dd\s*\(", {".php"}),
)


# Idle callbacks and comment-free files never need these matchers.
@lru_cache(maxsize=1)
def _comment_patterns():
    markers = (
        ("TODO/FIXME/HACK/XXX comment", re.compile(
            rf"^[ \t]*(?:\#+|//+|/\*+|\*+|--+|<!--)?[ \t]*{_UNFINISHED}"
            rf"|(?<![\w/]){_UNFINISHED}[ \t]*(?=[:(])",
            re.IGNORECASE | re.MULTILINE,
        )),
        ("@ts-ignore / @ts-nocheck", re.compile(r"@ts-(?:ignore|nocheck)\b")),
        ("eslint-disable", re.compile(r"eslint-disable\b")),
        ("# type: ignore", re.compile(r"#\s*type:\s*ignore\b")),
        ("# noqa", re.compile(r"#\s*noqa\b")),
        ("pylint: disable", re.compile(r"pylint:\s*disable\b")),
    )
    ordinal = re.compile(
        r"\b(?i:phase|stage|step|part|iteration|milestone)"
        r"\s*[-#:]?\s*(?:\d+|(?!I\b)[A-Z]\b|[IVX]{2,4}\b)(?!\s*[=<>])"
    )
    ephemeral = re.compile(
        r"\bas (?:discussed|requested|agreed|we discussed|per our discussion)\b"
        r"|\b(?:per|from|see|in|follow) the (?:plan|to-?do(?: list)?|task list)\b",
        re.IGNORECASE,
    )
    divider = re.compile(r"={4,}|-{4,}|\*{4,}|#{4,}|_{4,}")
    return markers, ordinal, ephemeral, divider


def _line_for(text: str, start_line: int, offset: int) -> int:
    return start_line + text.count("\n", 0, offset)


def _fingerprint(label: str, kind: str, evidence: str) -> str:
    normalized = " ".join(evidence.strip().split())[:1000]
    raw = f"{label}\0{kind}\0{normalized}".encode("utf-8", errors="replace")
    return hashlib.sha256(raw).hexdigest()[:24]


def _occurrence(
    label: str,
    line: int | None,
    kind: str,
    evidence: str,
    *,
    channel: str = "markers",
    blocking: bool = True,
) -> Occurrence:
    fingerprint = _fingerprint(label, f"{channel}:{kind}", evidence)
    return Occurrence(label, max(1, line) if line is not None else None, fingerprint, channel, blocking)


FILE_LENGTH_THRESHOLD = 400
NATIVE_FUNCTIONS = None  # Optional transport factory supplied by the adapter.
_PHP_EXTENSIONS = {".php", ".phtml"}
_GROWTH_ONLY_EXTENSIONS = _PHP_EXTENSIONS - CODE_EXTENSIONS
_PHP_CASE = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")
_NATIVE_DIALECT = {
    **dict.fromkeys(_NODE_EXTENSIONS - _TS_EXTENSIONS, "js"),
    **dict.fromkeys(_TS_EXTENSIONS, "ts"), ".tsx": "tsx", ".go": "go", ".rs": "rust",
    **dict.fromkeys(_PHP_EXTENSIONS, "php"),
    ".java": "java", ".kt": "kotlin", ".kts": "kotlin",
    ".css": "css", ".sh": "bash", ".bash": "bash",
}
_FUNCTION_KIND = {
    "js": "JavaScript function", "ts": "TypeScript function", "tsx": "TypeScript function",
    "go": "Go function", "rust": "Rust function", "php": "PHP function",
    "java": "Java method", "kotlin": "Kotlin function", "css": "CSS rule", "bash": "Shell function",
}
FUNCTION_LIMITS = {"Python function": 60, **dict.fromkeys(_FUNCTION_KIND.values(), 100)}
FILE_GROWTH_STEPS = ((3000, 25), (2000, 50), (1200, 100), (0, 200))
FUNCTION_GROWTH_STEP = 40
MAX_GROWTH_PATHS = 64
MAX_GROWTH_BASES = 32
_FILE_GROWTH_EXTENSIONS = (CODE_EXTENSIONS - {".sql"}) | _PHP_EXTENSIONS | {".css"}
_PYTHON_SECURITY_CHANNEL = "python-security"
_PYTHON_ASYNC_CHANNEL = "python-async-advice"
_PYTHON_ERROR_CHANNEL = "python-error-advice"
_PYTHON_CORRECTNESS_CHANNEL = "python-correctness-advice"
_NODE_SECURITY_CHANNEL = "node-security"
_NODE_CORRECTNESS_CHANNEL = "node-correctness-advice"
_NODE_TEST_CHANNEL = "node-test-advice"
_SEMGREP_SECURITY_CHANNEL = "semgrep-security-advice"
# Labels participate in fingerprints. Old pending edits cannot establish the
# baseline for the shorter resource and read messages.
_SEMGREP_GO_CHANNEL = "semgrep-go-advice-v2"
_GO_READ_CHANNEL = "go-read-advice-v2"
_GO_HOLD_CHANNEL = "go-hold-advice"
_GO_CHANNELS = frozenset((_SEMGREP_GO_CHANNEL, _GO_READ_CHANNEL, _GO_HOLD_CHANNEL))
_SYNTAX_CHANNEL = "syntax"
_DUPLICATE_KEY_CHANNEL = "duplicate-key"
_WORKFLOW_DIRECTORY = (".github", "workflows")
_YAML_EXTENSIONS = {".yaml", ".yml"}
_JSON_EXTENSIONS = {".json", ".jsonc"}
_CONFIG_EXTENSIONS = _YAML_EXTENSIONS | _JSON_EXTENSIONS | {".toml"}
_EDIT_EXTENSIONS = CODE_EXTENSIONS | _CONFIG_EXTENSIONS | _WEB_EXTENSIONS | _PHP_EXTENSIONS
_SDK_SYNTAX_TOOLS = {
    ".go": ("Go", "gofmt"),
    ".dart": ("Dart", "dart"),
    ".rs": ("Rust", "rustfmt"),
}
_RUST_EDITIONS = ("2015", "2018", "2021", "2024")
_SHELL_EXTENSIONS = {".sh", ".bash"}
_SHELLCHECK_LABELS = {
    1072: "shell parser could not read this statement",
    1073: "shell parser could not read this construct",
    2155: "a declaration can mask the command's failed exit status",
    2164: "a failed cd can leave subsequent commands in the wrong directory",
    2094: "this pipeline reads and overwrites the same file",
}
# These diagnostics are intrinsic to the workflow and do not need repository
# metadata for local actions, reusable workflows, or self-hosted runners.
_ACTIONLINT_LABELS = {
    "syntax-check": "invalid workflow YAML or schema",
    "job-needs": "job dependency is missing or cyclic",
    "matrix": "invalid job matrix",
    "expression": "invalid workflow expression",
    "if-cond": "invalid condition",
    "id": "invalid or duplicate identifier",
}
_KUBE_LABELS = {
    "mismatching-selector": "workload selector does not match pod labels",
    "no-readiness-probe": "container has no readiness probe",
}
_KUBE_WORKLOAD = (
    r"(?m)^kind:[ \t]*['\"]?(?:Deployment|StatefulSet|DaemonSet)['\"]?[ \t]*(?:#.*)?$"
)
_KUBE_API = r"(?m)^apiVersion:[ \t]*['\"]?apps/v1['\"]?[ \t]*(?:#.*)?$"
_KUBE_CONTAINER = r"(?m)^[ \t]+containers[ \t]*:"
_SQUAWK_LABELS = {
    "ban-drop-table": "dropping a table can remove data and break existing clients",
    "ban-drop-column": "dropping a column can remove data and break existing clients",
    "ban-drop-schema": "dropping a schema can remove objects used by existing clients",
    "ban-drop-database": "dropping a database removes its data",
    "ban-truncate-cascade": "TRUNCATE CASCADE can erase related tables",
    "changing-column-type": "changing a column type can block access while rewriting the table",
    "ban-concurrent-index-creation-in-transaction": "a concurrent index operation cannot run inside an explicit transaction",
    "require-concurrent-index-creation": "ordinary index creation can block writes on a live table; review CONCURRENTLY and runner transaction mode",
    "require-concurrent-index-deletion": "ordinary index deletion can block table access; review online removal and constraint dependencies",
    "require-concurrent-reindex": "ordinary REINDEX can block table access; check target/version, constraints and runner before using CONCURRENTLY",
    "identifier-too-long": "SQL identifier exceeds the default 63-byte limit; truncation can cause name collisions",
    "syntax-error": "Squawk parser could not parse this statement; check syntax and analyzer/server version support",
    "constraint-missing-not-valid": "immediate constraint validation can block writes during a table scan; separate the short add from later validation",
    "disallowed-unique-constraint": "adding uniqueness can build an index while blocking writes; review concurrent index creation followed by constraint attachment",
    "adding-not-nullable-field": "SET NOT NULL can scan existing rows; verify prior constraint validation and bounded lock acquisition",
    "adding-required-field": "a required column without a default can reject existing rows; use a compatible staged addition and backfill",
    "adding-field-with-default": "this column default can rewrite existing rows; verify volatility, server version, and a staged backfill",
    "renaming-column": "renaming a column can break active readers and writers during a rolling deployment",
    "renaming-table": "renaming a table can break active readers and writers during a rolling deployment",
    "require-lock-timeout": "a finite lock_timeout is not declared before this DDL; verify the migration runner's connection setting or declare a scoped timeout",
}
_PYTHON_EXTENSIONS = {".py", ".pyi"}
_RUFF_SECURITY_LABELS = {
    "S102": "Python security S102: dynamic exec()",
    "S307": "Python security S307: dynamic eval()",
    "S506": "Python security S506: unsafe YAML loading",
    "S602": "Python security S602: subprocess shell execution",
    "S605": "Python security S605: shell process execution",
    "S501": "Python security S501: TLS verification disabled",
    "S324": "Python security S324: weak cryptographic hash",
}
_RUFF_ASYNC_LABELS = {
    "ASYNC210": "Python ASYNC210: blocking HTTP call in async function",
    "ASYNC212": "Python ASYNC212: synchronous HTTPX call in async function",
    "ASYNC221": "Python ASYNC221: blocking process call in async function",
    "ASYNC230": "Python ASYNC230: blocking open() in async function",
    "ASYNC251": "Python ASYNC251: blocking time.sleep() in async function",
}
_RUFF_ERROR_LABELS = {
    "S110": "Python S110: exception silently discarded by except ... pass",
    "B012": "Python B012: control flow in finally can suppress an exception",
}
_RUFF_CORRECTNESS_LABELS = {
    "F631": "Python F631: an assert on a non-empty tuple always passes",
    "PT012": "Python PT012: an earlier statement in pytest.raises can make the test pass",
    "RUF006": "Python RUF006: the background task may be collected before it finishes",
}
_RUFF_SHELL_RULES = {"S602", "S605"}
_OXLINT_SECURITY_LABELS = {
    "no-eval": "JavaScript security: eval()",
    "no-new-func": "JavaScript security: dynamic Function()",
    "no-script-url": "JavaScript security: javascript URL",
    "no-implied-eval": "JavaScript security: implicit string evaluation",
}
_OXLINT_CORRECTNESS_LABELS = {
    "no-unsafe-finally": (
        "JavaScript no-unsafe-finally: control flow in finally can suppress an exception"
    ),
    "no-async-promise-executor": (
        "JavaScript no-async-promise-executor: an async executor rejection can leave the Promise pending"
    ),
}
_OXLINT_ASYNC_ASSERTION_LABEL = (
    "JavaScript valid-expect: the test discards an async assertion; await or return it"
)
_JS_CALL_END = rb"(?!(?:if|for|while|with|switch|catch)\()[\w.$]+\([^\r\n]*\)"
_JS_ASYNC_ASSERTION_END = rb"\s*(?:[;}]|\Z)"
_OXLINT_CONFIG = {
    "globals": {
        "setInterval": "readonly",
        "setTimeout": "readonly",
        "window": "readonly",
    }
}
_SEMGREP_LABELS = {
    "mainframe.javascript.dynamic-child-process-exec": (
        "JavaScript security review: dynamic child-process command"
    ),
    "mainframe.javascript.tls-verification-disabled": (
        "JavaScript security review: TLS verification disabled"
    ),
}
_SEMGREP_CONFIG = {
    "rules": [
        {
            "id": "mainframe.javascript.dynamic-child-process-exec",
            "languages": ["javascript", "typescript"],
            "message": "Review dynamically constructed child-process command.",
            "severity": "WARNING",
            "pattern-either": [
                {"pattern": "child_process.exec(`...${$VALUE}...`, ...)"},
                {"pattern": "child_process.execSync(`...${$VALUE}...`, ...)"},
                {"pattern": 'require("child_process").exec(`...${$VALUE}...`, ...)'},
                {"pattern": 'require("child_process").execSync(`...${$VALUE}...`, ...)'},
                {"pattern": 'require("node:child_process").exec(`...${$VALUE}...`, ...)'},
                {"pattern": 'require("node:child_process").execSync(`...${$VALUE}...`, ...)'},
            ],
        },
        {
            "id": "mainframe.javascript.tls-verification-disabled",
            "languages": ["javascript", "typescript"],
            "message": "Review an HTTPS agent with TLS verification disabled.",
            "severity": "WARNING",
            "pattern-either": [
                {"pattern": "new https.Agent({..., rejectUnauthorized: false, ...})"},
                {
                    "pattern": (
                        'new require("https").Agent('
                        "{..., rejectUnauthorized: false, ...})"
                    )
                },
                {
                    "pattern": (
                        'new require("node:https").Agent('
                        "{..., rejectUnauthorized: false, ...})"
                    )
                },
            ],
        },
    ]
}
_SEMGREP_EXEC_CANDIDATE = (
    r"\b(?:child_process|require\s*\(\s*['\"](?:node:)?child_process['\"]\s*\))"
    r"[\s\S]{0,400}?\.exec(?:Sync)?\s*\("
)
_SEMGREP_TLS_CANDIDATE = r"\brejectUnauthorized\s*:\s*false\b"


def _state_key(name: str) -> str:
    return hashlib.sha256(name.encode("utf-8", errors="replace")).hexdigest()[:24]


class _FunctionMetricVisitor(ast.NodeVisitor):
    def __init__(self) -> None:
        self.stack: list[str] = []
        self.functions: dict[str, FunctionMetric | None] = {}

    def _visit_scope(self, node: ast.AST, *, record: bool) -> None:
        name = getattr(node, "name", None)
        if not isinstance(name, str):
            return
        qualified = ".".join([*self.stack, name])
        if record:
            start = getattr(node, "lineno", None)
            end = getattr(node, "end_lineno", None)
            if isinstance(start, int) and isinstance(end, int) and end >= start:
                # Conditional definitions and overloads share a name, not an identity.
                key = _state_key(qualified)
                self.functions[key] = None if key in self.functions else FunctionMetric(qualified, start, end - start + 1)
        self.stack.append(name)
        self.generic_visit(node)
        self.stack.pop()

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self._visit_scope(node, record=False)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_scope(node, record=True)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_scope(node, record=True)


def _scan_batch(groups, workspace, deadline):
    if len(groups) > len(set(groups.values())):
        try:
            return _quality_module("scan_batch").Batch(groups, workspace, deadline, _read_source)
        except (OSError, ImportError, AttributeError, RuntimeError, SyntaxError):
            pass  # Older or incomplete installs retain per-file checks.
    return None


def _add_native_growth(scans: dict[Path, ScanResult], workspace: Path, deadline: float, *, after_edit=False) -> None:
    if NATIVE_FUNCTIONS is None:
        return
    candidates = {}
    for path, scan in scans.items():
        lang = _NATIVE_DIALECT.get(path.suffix.lower())
        if not lang or not scan.growth or any(row.channel == _SYNTAX_CHANNEL for row in scan.rows):
            continue
        if scan.revision == "missing":
            # A confirmed creation has no prior functions. Unknown or invalid
            # snapshots cannot establish that baseline.
            scans[path] = scan._replace(growth=GrowthMetrics(0, {}))
            continue
        # A short result cannot cross the threshold. Keep existing inputs
        # for exact before sizes and allow a trailing newline at the boundary.
        if after_edit and scan.growth.lines < FUNCTION_LIMITS[_FUNCTION_KIND[lang]]:
            continue
        candidates[path] = lang
    if not candidates or time.monotonic() >= deadline:
        return
    # A newly installed macOS executable can spend >600 ms starting once.
    # Share one cold launch allowance across the phase, within the edit deadline.
    cold = sys.platform == "darwin"
    limit = min(deadline, time.monotonic() + (1.75 if cold else 0.85))

    def run_parser(command, *, grouped=False, **options):
        nonlocal cold
        if cold:
            cold = False
            options["timeout"] = 1.5
        if grouped:
            # Even a cold batch must leave time for a single-file retry.
            remaining = limit - time.monotonic() - 0.15
            if remaining <= 0:
                raise TimeoutError
            options["timeout"] = min(options["timeout"], remaining)
        return _run_scanner(command, **options)

    def unavailable(path):
        lang = candidates[path]
        issue = ScanIssue(f"scanner:{lang}-functions", f"{_FUNCTION_KIND[lang]} growth review was unavailable.")
        scan = scans[path]
        scans[path] = scan._replace(issues=scan.issues + (issue,))

    try:
        transport = NATIVE_FUNCTIONS()
        if transport is None:
            return
        # A content-only update can retain an older transport with a closed dialect map.
        languages = set(candidates.values())
        languages.update("structure-" + lang for lang in languages - {"css", "bash"})
        pins = getattr(transport, "ALL_PINS", getattr(transport, "PINS", None))
        if isinstance(pins, dict):
            languages.update("batch-" + lang for lang, count in Counter(candidates.values()).items() if count > 1)
            languages.intersection_update(pins)
        binaries = transport.resolve(languages) if languages else {}
        if not binaries:
            return
        max_bytes, analyze = transport.MAX_SOURCE, transport.spans
        if type(max_bytes) is not int or not 0 < max_bytes <= MAX_FILE_BYTES or not callable(analyze):
            raise ValueError("invalid function transport")
    except Exception:  # Optional adapter loading must never invalidate completed scans.
        unavailable(next(iter(candidates)))
        return
    token = _SCAN_DEADLINE.set(limit)
    try:
        groups = {p: lang for p, lang in candidates.items()
                  if binaries.get(lang) and binaries[lang] == binaries.get("batch-" + lang)}
        many = getattr(transport, "batch_spans", None)
        batch = _scan_batch(groups, workspace, limit) if callable(many) else None
        # Preserve earlier checks' order within the shared budget.
        priority = {"go": 0, "rust": 2, "php": 3, "java": 4, "kotlin": 4, "bash": 5, "css": 5}
        for path, lang in sorted(candidates.items(), key=lambda item: priority.get(item[1], 1)):
            try:
                if lang not in binaries:
                    continue
                if time.monotonic() >= limit:
                    unavailable(path)
                    break
                scan = scans[path]
                source = _read_source(path, workspace, max_bytes=max_bytes)
                if source is None or source.revision != scan.revision:
                    continue
                rows = NotImplemented
                if batch is not None and path in groups:
                    rows = batch.spans(path, source.text, lang, binaries[lang], many,
                                       partial(run_parser, grouped=True))
                if rows is NotImplemented:
                    rows = analyze(binaries[lang], lang, source.text, run=run_parser)
                if rows is None:
                    continue
                functions = {}
                for name, line, lines in rows:
                    key = _state_key(name.translate(_PHP_CASE) if lang == "php" else name)
                    functions[key] = None if key in functions else FunctionMetric(name, line, lines)
                inspect = None
                if len(functions) >= 2 and binaries.get("structure-" + lang):
                    inspect = partial(_structure_hint, path, workspace, scan.revision, limit,
                                      transport, binaries["structure-" + lang], lang)
                scans[path] = scan._replace(growth=scan.growth._replace(functions=functions), inspect=inspect)
            except Exception:  # Keep transport failures local to this path.
                unavailable(path)
    finally:
        _SCAN_DEADLINE.reset(token)


def _growth_metrics(text: str, extension: str, *, review=None) -> GrowthMetrics | None:
    if extension not in _FILE_GROWTH_EXTENSIONS:
        return None
    functions = None
    if extension in _PYTHON_EXTENSIONS:
        try:
            tree = _parse_python(text)
            visitor = _FunctionMetricVisitor()
            visitor.visit(tree)
            functions = visitor.functions
            if review is not None and extension == ".py" and len(text) <= 128_000 and text.count("def ") >= 8:
                review(tree)
        except (SyntaxError, ValueError, RecursionError):
            functions = None
    return GrowthMetrics(len(text.splitlines()), functions)


def _serialize_growth(metrics: GrowthMetrics | None) -> dict[str, object] | None:
    if metrics is None:
        return None
    functions = None
    if metrics.functions is not None:
        functions = {
            key: metric.lines if metric else None
            for key, metric in metrics.functions.items()
        }
    return {"lines": metrics.lines, "functions": functions}


def _growth_history(state: dict) -> dict:
    """Keep the optional review window independent of blocking findings."""
    history = state.get("growth")
    now = time.time()
    if not isinstance(history, dict):
        return {}
    return {
        key: entry for key, entry in history.items()
        if isinstance(entry, dict) and isinstance(entry.get("bases"), dict)
        and len(entry["bases"]) <= MAX_GROWTH_BASES
        and isinstance(entry.get("updated"), (int, float))
        and now - PENDING_MAX_AGE_SECONDS < entry["updated"] <= now
    }


def _growth_findings(
    path: Path, before: dict, scan: ScanResult, history: dict, captured: float,
) -> list[GrowthFinding]:
    """Track only unreported net growth along a continuous chain of snapshots."""
    current, previous = scan.growth, before.get("growth")
    path_key = _state_key(str(path))
    prior = history.get(path_key, {})
    if prior.get("revision") == scan.revision and prior.get("updated", 0) >= captured:
        return []  # An overlapping callback already measured this exact result.
    history.pop(path_key, None)
    if current is None or not isinstance(previous, dict) or before.get("available") is not True:
        return []
    contiguous = before.get("revision") and prior.get("revision") == before["revision"]
    bases = prior["bases"] if contiguous else {}
    findings = []
    remaining = {}

    kind = _FUNCTION_KIND.get(_NATIVE_DIALECT.get(path.suffix.lower()), "Python function")

    def measure(key, old, size, limit, function=None):
        if type(old) is not int or old < 0 or size <= limit:
            return
        base = bases.get(key, old)
        if type(base) is not int or not limit < base <= old:
            base = old
        step = FUNCTION_GROWTH_STEP if function else next(
            delta for minimum, delta in FILE_GROWTH_STEPS if base >= minimum)
        if old <= limit or size - base >= step:
            if function is None:
                findings.append(GrowthFinding(path, "file", None, None, base, size))
            else:
                findings.append(GrowthFinding(path, kind, function.name, function.line, base, size))
        elif size > base and len(remaining) < MAX_GROWTH_BASES:
            remaining[key] = base

    measure("file", previous.get("lines"), current.lines, FILE_LENGTH_THRESHOLD)
    functions = previous.get("functions", previous.get("python_functions"))
    if isinstance(functions, dict) and current.functions:
        for key, metric in current.functions.items():
            if metric:
                measure(key, functions.get(key, 0), metric.lines, FUNCTION_LIMITS[kind], metric)
    if remaining or findings:
        history[path_key] = {"revision": scan.revision, "bases": remaining, "updated": time.time()}
    return findings


def _source_excerpt(text: str, row: int, end_row: int) -> str:
    return _line_excerpt(text.splitlines(), row, end_row)


def _line_excerpt(lines: list[str], row: int, end_row: int) -> str:
    if not lines:
        return ""
    start = max(0, row - 1)
    end = min(len(lines), max(start + 1, end_row))
    return "\n".join(line.strip() for line in lines[start:end])[:1000]


def _run_scanner(command, *, runner=None, **options):
    deadline = _SCAN_DEADLINE.get()
    if deadline is not None:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise _ScanBudgetExpired("code-quality scan budget exhausted")
        options["timeout"] = min(options["timeout"], remaining)
    return (runner or subprocess.run)(command, **options)


def _syntax_finding(language: str, line: int, message: str, text: str | list[str]) -> Occurrence:
    lines = text.splitlines() if isinstance(text, str) else text
    return _occurrence(
        f"{language} syntax error", line, "parser",
        message + "\n" + _line_excerpt(lines, line, line),
        channel=_SYNTAX_CHANNEL, blocking=False,
    )


def _python_findings(text: str, path: Path, *, include_advisory: bool = True) -> list[Occurrence]:
    if not text:
        return []
    executable = shutil.which("ruff")
    if executable is None:
        raise RuntimeError("ruff unavailable")
    labels = _RUFF_SECURITY_LABELS
    if include_advisory:
        labels = labels | _RUFF_ASYNC_LABELS | _RUFF_ERROR_LABELS | _RUFF_CORRECTNESS_LABELS
    completed = _run_scanner(
        [
            executable,
            "check",
            "--isolated",
            "--select",
            ",".join(labels),
            "--output-format",
            "json",
            "--no-cache",
            "--ignore-noqa",
            "--stdin-filename",
            str(path),
            "-",
        ],
        input=text,
        capture_output=True,
        text=True,
        timeout=10,
        cwd=path.parent,
        check=False,
    )
    if completed.returncode not in {0, 1}:
        raise RuntimeError("ruff scan failed")
    try:
        raw = json.loads(completed.stdout)
    except json.JSONDecodeError as error:
        raise RuntimeError("invalid Ruff output") from error
    if not isinstance(raw, list) or any(not isinstance(item, dict) for item in raw):
        raise RuntimeError("invalid Ruff result")

    rows: list[Occurrence] = []
    lines = text.splitlines() if raw else []
    for item in raw:
        code = item.get("code")
        if code == "invalid-syntax":
            line = int(item["location"]["row"])
            rows.append(_syntax_finding("Python", line, item["message"], lines))
            continue
        if code not in labels:
            continue
        message = str(item.get("message") or "")
        if code in _RUFF_SHELL_RULES and "seems safe" in message:
            continue
        row = int((item.get("location") or {}).get("row") or 0)
        end_row = int((item.get("end_location") or {}).get("row") or row)
        security = code in _RUFF_SECURITY_LABELS
        if security:
            channel = _PYTHON_SECURITY_CHANNEL
        elif code in _RUFF_ASYNC_LABELS:
            channel = _PYTHON_ASYNC_CHANNEL
        elif code in _RUFF_ERROR_LABELS:
            channel = _PYTHON_ERROR_CHANNEL
        else:
            channel = _PYTHON_CORRECTNESS_CHANNEL
        rows.append(
            _occurrence(
                labels[code],
                row,
                "scanner",
                _line_excerpt(lines, row, end_row),
                channel=channel,
                blocking=security,
            )
        )
    return rows


def _normalized_oxlint_code(value: object) -> str:
    code = str(value or "")
    if "(" in code and code.endswith(")"):
        code = code.split("(", 1)[1][:-1]
    return code


def _js_test_file(path: Path) -> bool:
    return path.stem.endswith((".test", ".spec")) or "__tests__" in path.parts


def _discarded_async_assertion(item: dict, span: dict, source: bytes) -> bool:
    if item.get("message") != "Async assertions must be awaited.":
        return False
    start, length = span.get("offset"), span.get("length")
    if not isinstance(start, int) or not isinstance(length, int):
        return False
    end = start + length
    if not 0 <= start < end <= len(source):
        return False
    # The pinned rule also flags valid awaits through parentheses or a variable.
    # Require an unambiguous statement boundary on both sides of its byte span.
    prefix = source[:start]
    before = prefix.rstrip()
    if before.endswith(b"{"):
        # JSX and template interpolations also start with a brace.
        at_boundary = before[:-1].rstrip().endswith((b")", b"=>"))
    elif before.endswith(b")") and b"\n" in prefix[len(before):]:
        # A completed call on the preceding line can omit its semicolon.
        previous_line = before.rsplit(b"\n", 1)[-1].strip()
        at_boundary = re.fullmatch(_JS_CALL_END, previous_line) is not None
    else:
        at_boundary = not before or before.endswith(b";")
    if not at_boundary:
        return False
    return re.compile(_JS_ASYNC_ASSERTION_END).match(source, end) is not None


def _run_oxlint(sources, labels, check_tests, *, timeout=15):
    executable = shutil.which("oxlint")
    if executable is None:
        raise RuntimeError("oxlint unavailable")
    with tempfile.TemporaryDirectory(prefix="mainframe-node-quality-") as directory:
        root = Path(directory)
        config = root / "oxlint.json"
        config.write_text(json.dumps(_OXLINT_CONFIG), encoding="utf-8")
        for name, text in sources.items():
            (root / name).write_text(text, encoding="utf-8")
        command = [
            executable,
            "--config",
            str(config),
            "-A",
            "all",
            "--disable-nested-config",
            "--threads=1",
            "--no-ignore",
            "--format=json",
        ]
        for rule in labels:
            command.extend(["-D", rule])
        if check_tests:
            command.extend(["--vitest-plugin", "-D", "vitest/valid-expect"])
        command.extend(sources)  # Resolve only generated names against the isolated cwd.
        completed = _run_scanner(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=root,
            check=False,
        )
    if completed.returncode not in {0, 1}:
        raise RuntimeError("Oxlint scan failed")
    try:
        raw = json.loads(completed.stdout)
    except json.JSONDecodeError as error:
        raise RuntimeError("invalid Oxlint output") from error
    if not isinstance(raw, dict) or not isinstance(raw.get("diagnostics"), list):
        raise RuntimeError("invalid Oxlint result")
    if any(not isinstance(item, dict) for item in raw["diagnostics"]):
        raise RuntimeError("invalid Oxlint diagnostic")
    return raw


def _peer_result(tool, profile, text, submit):
    scope = _PEER_SCOPE.get()
    if scope is None:
        return None
    try:
        peers = _quality_module("scan_peers")
        deadline = _SCAN_DEADLINE.get()

        def run(inputs):
            # Leave room for the original two-second scan and security recovery.
            token = _SCAN_DEADLINE.set(min(deadline - peers.RESERVE, time.monotonic() + peers.BATCH_TIME))
            try:
                return submit(inputs)
            finally:
                _SCAN_DEADLINE.reset(token)

        return peers.exchange(scope, deadline, tool, profile, text, run)
    except (OSError, ImportError, AttributeError, RuntimeError, SyntaxError, subprocess.SubprocessError):
        return None


class _ScanScope(NamedTuple):
    state: Path
    workspace: Path
    after_edit: bool
    grouped: bool


def _admitted_oxlint(path, sources, labels, check_tests):
    scope = _PEER_SCOPE.get()
    if scope and scope.after_edit and not scope.grouped:
        # Only the process starting Oxlint consumes a launch slot.
        with _node_edit_slot(scope.state, [path], _SCAN_DEADLINE.get()):
            return _run_oxlint(sources, labels, check_tests)
    return _run_oxlint(sources, labels, check_tests)


def _peer_oxlint(text, path, labels, check_tests):
    suffix = path.suffix.lower()

    def submit(inputs):
        names = {f"source{i}{suffix}": i for i in range(len(inputs))}
        sources = {name: inputs[i] for name, i in names.items()}
        state = _PEER_SCOPE.get().state
        with _scan_slot(state, "node-edit", 10, _SCAN_DEADLINE.get() - 0.5) as acquired:
            if not acquired:
                raise _ScanBudgetExpired("Shared Oxlint admission timed out")
            # Keep individual recovery time even if a fresh batch stalls.
            report = _run_oxlint(sources, labels, check_tests, timeout=1)
        rows = _quality_module("scan_batch").split_oxlint(report, names)
        return [json.dumps(rows[i]).encode() for i in range(len(inputs))]

    profile = ("oxlint", suffix, _OXLINT_CONFIG, labels, check_tests)
    data = _peer_result(shutil.which("oxlint"), profile, text, submit)
    if data is not None:
        try:
            rows = json.loads(data)
            if isinstance(rows, list) and all(isinstance(row, dict) for row in rows):
                return rows
        except ValueError:
            pass
    return NotImplemented


def _node_findings(text: str, path: Path, *, include_advisory: bool = True, batch=None) -> list[Occurrence]:
    if not text:
        return []
    labels = _OXLINT_SECURITY_LABELS
    if include_advisory:
        labels = labels | _OXLINT_CORRECTNESS_LABELS
    check_tests = include_advisory and _js_test_file(path)
    diagnostics = NotImplemented
    if batch is not None:
        run = _run_oxlint
        if _PEER_SCOPE.get() and hasattr(batch, "group_oxlint"):
            run = partial(batch.group_oxlint, run=run, exchange=_peer_result, config=_OXLINT_CONFIG)
        diagnostics = batch.diagnostics(path, text, run, labels, check_tests)
    elif (scope := _PEER_SCOPE.get()) and not scope.grouped:
        shared = _peer_oxlint(text, path, labels, check_tests)
        if shared is not NotImplemented:
            try:
                return _node_rows(shared, text, path, labels, check_tests)
            except (KeyError, AttributeError, IndexError, TypeError, ValueError, OverflowError):
                pass
    if diagnostics is NotImplemented:
        source = {f"source{path.suffix.lower()}": text}
        diagnostics = _admitted_oxlint(path, source, labels, check_tests)["diagnostics"]
    return _node_rows(diagnostics, text, path, labels, check_tests)


def _node_rows(diagnostics, text, path, labels, check_tests):
    rows: list[Occurrence] = []
    source_bytes = text.encode("utf-8") if check_tests else b""
    lines = text.splitlines() if diagnostics else []
    for item in diagnostics:
        code = _normalized_oxlint_code(item.get("code"))
        parser_error = not code and item.get("severity") == "error"
        if not (parser_error or code in labels or (check_tests and code == "valid-expect")):
            continue
        diagnostic_labels = item.get("labels") or []
        span = (
            diagnostic_labels[0].get("span", {})
            if diagnostic_labels and isinstance(diagnostic_labels[0], dict)
            else {}
        )
        row = int(span.get("line") or 0)
        if parser_error:
            language = "TypeScript" if path.suffix.lower() in _TS_EXTENSIONS else "JavaScript"
            rows.append(_syntax_finding(language, row, item["message"], lines))
            continue
        end_row = int(span.get("line_end") or row)
        security = code in _OXLINT_SECURITY_LABELS
        if code == "valid-expect":
            if not _discarded_async_assertion(item, span, source_bytes):
                continue
            label = _OXLINT_ASYNC_ASSERTION_LABEL
            channel = _NODE_TEST_CHANNEL
        else:
            label = labels[code]
            channel = _NODE_SECURITY_CHANNEL if security else _NODE_CORRECTNESS_CHANNEL
        rows.append(
            _occurrence(
                label,
                row,
                "scanner",
                _line_excerpt(lines, row, end_row),
                channel=channel,
                blocking=security,
            )
        )
    return rows


def _run_review_command(tool: str, args: list[str], text: str) -> subprocess.CompletedProcess[str]:
    executable = shutil.which(tool)
    if executable is None:
        raise RuntimeError(f"{tool} unavailable")
    environment = {**os.environ}
    environment.pop("SHELLCHECK_OPTS", None)
    with tempfile.TemporaryDirectory(prefix=f"mainframe-{tool}-") as root:
        completed = _run_scanner(
            [executable, *args], input=text, capture_output=True, encoding="utf-8",
            cwd=root, env=environment, timeout=1, check=False,
        )
    if completed.returncode not in {0, 1}:
        raise RuntimeError(f"{tool} execution failed")
    return completed


def _run_review_tool(tool: str, args: list[str], text: str) -> object:
    return json.loads(_run_review_command(tool, args, text).stdout)


def _read_bounded(handle, limit: int, *, size: int | None = None) -> bytes:
    """Read up to limit + 1 without reserving the full budget for small files."""
    if size is None:
        # Scanner stdout is a seekable temporary file.
        size = handle.seek(0, os.SEEK_END)
        handle.seek(0)
    data = handle.read(min(size, limit) + 1)
    if size < len(data) <= limit:  # Grew after measuring. Keep the overflow byte.
        data += handle.read(limit + 1 - len(data))
    return data


def _web_guides(text: str, path: Path, workspace: Path) -> list[str]:
    extension = path.suffix.lower()
    if extension not in _WEB_EXTENSIONS or not text:
        return []
    relative = path.relative_to(workspace)
    if (set(relative.parts[:-1]) & _WEB_IGNORED_DIRS
            or re.search(r"\.(?:min|bundle|generated)\.", path.name)
            or _js_test_file(path)):
        return []
    lower = text.lower()
    guides = []
    if (extension in {".jsx", ".tsx"} and "import" in text
            and ("className" in text or "style" in text)
            and re.search(r"\b(?:Button|Input|Select|Textarea)\b", text)
            and re.search(r"<(?:button|input|select|textarea)\b", text)):
        guides.append("review-control-reuse")
    if (extension in _JS_EXTENSIONS | _WEB_MARKUP_EXTENSIONS
            and "keydown" in lower and ("Enter" in text or (
                extension == ".vue" and re.search(r"(?:@|v-on:)keydown(?:\.[\w-]+)*\.enter\b", lower)
            ))):
        guides.append("ime-safe-enter-submit")
    style_candidate = extension in _WEB_STYLE_EXTENSIONS or (
        extension in _NODE_EXTENSIONS and re.search(r"\bcss\s*`", text)
    )
    if style_candidate and re.search(r"(?<![\w-])transition\s*(?:/\*|:\s*(?:all\b|/\*))", lower):
        guides.append("explicit-transition-properties")
    if style_candidate and ":invalid" in lower and ("input" in lower or "textarea" in lower):
        guides.append("validate-input-after-interaction")
    if extension in _WEB_MARKUP_EXTENSIONS and "https://" in lower and re.search(r"<(?:script|link)\b", lower):
        guides.append("secure-external-subresources")
    return guides


def _modern_web_findings(text: str, path: Path, workspace: Path) -> list[Occurrence]:
    extension = path.suffix.lower()
    guides = _web_guides(text, path, workspace)
    if not guides:
        return []
    if len(text.encode("utf-8")) > _WEB_MAX_BYTES or any(len(line) > _WEB_MAX_LINE_CHARS for line in text.splitlines()):
        raise ValueError("web snapshot exceeds the bounded parser input")
    executable = shutil.which("modern-web-guidance")
    if executable is None:
        raise RuntimeError("modern-web-guidance unavailable")
    suffix = ".ts" if extension in {".mts", ".cts"} else ".html" if extension == ".htm" else extension
    environment = {**os.environ, "DISABLE_TELEMETRY": "1", "ENABLE_FILE_LOGGING": "false"}
    environment.pop("NODE_OPTIONS", None)
    environment.pop("NODE_PATH", None)
    with tempfile.TemporaryDirectory(prefix="mainframe-web-review-") as directory:
        root = Path(directory)
        environment["TMPDIR"] = str(root)
        source = root / ("source" + suffix)
        source.write_text(text, encoding="utf-8")
        validation_only = suffix == ".css" and guides == ["validate-input-after-interaction"]
        program = _WEB_CSS_PROGRAM if validation_only else _WEB_RULES_PROGRAM
        command = [executable, "--mainframe-rules", program, source.name, "--json"]
        if len(guides) == 1:
            command.extend(["--guide", guides[0]])
        # The upstream dispatcher calls process.exit before piped stdout drains.
        # Node writes stdout synchronously when it targets a regular file.
        with tempfile.TemporaryFile() as output:
            completed = _run_scanner(command, stdout=output, stderr=subprocess.DEVNULL,
                                     cwd=root, env=environment, timeout=1, check=False)
            data = _read_bounded(output, MAX_FILE_BYTES)
    if completed.returncode != 0:
        raise RuntimeError("web scanner failed")
    if len(data) > MAX_FILE_BYTES:
        raise ValueError("web scanner output exceeds the bounded parser input")
    raw = json.loads(data)
    if (not isinstance(raw, dict) or raw.get("error") or raw.get("targetDir") != source.name
            or type(raw.get("activeRuleCount")) is not int or raw["activeRuleCount"] < 1
            or not isinstance(raw.get("guides"), list)):
        raise ValueError("invalid web scanner output")
    rows = []
    source_lines = text.splitlines()
    line_count = len(source_lines)
    for guide in raw["guides"]:
        if not isinstance(guide, dict) or not isinstance(guide.get("rules"), list):
            raise ValueError("invalid web guide output")
        if guide.get("guideId") not in guides:
            continue
        for rule in guide["rules"]:
            if not isinstance(rule, dict) or not isinstance(rule.get("findings"), list):
                raise ValueError("invalid web rule output")
            identity = rule.get("ruleId")
            if identity not in _WEB_LABELS or identity != guide["guideId"]:
                raise ValueError("unsupported web rule output")
            for finding in rule["findings"]:
                if (not isinstance(finding, dict) or finding.get("file") != source.name
                        or type(finding.get("line")) is not int or not 1 <= finding["line"] <= line_count):
                    raise ValueError("unattributed web finding")
                line = finding["line"]
                rows.append(_occurrence(
                    f"Modern Web {identity}: {_WEB_LABELS[identity]}", line, "scanner",
                    source_lines[line - 1].strip()[:1000], channel=_WEB_CHANNEL, blocking=False,
                ))
    return rows


def _duplicate_key_finding(language: str, line: int | None, key: str) -> Occurrence:
    return _occurrence(
        f"{language} duplicate key", line, "mapping",
        key, channel=_DUPLICATE_KEY_CHANNEL, blocking=False,
    )


_JSON_STRING = r'"(?:[^"\\]|\\.)*"'
_JSONC_COMMENTS = _JSON_STRING + r"|//[^\r\n]*|/\*[\s\S]*?\*/"
_JSONC_TRAILING_COMMAS = _JSON_STRING + r"|,(?=\s*[}\]])"


def _json_findings(text: str, path: Path) -> list[Occurrence]:
    def blank_comment_or_comma(match: re.Match[str]) -> str:
        value = match[0]
        return value if value.startswith('"') else re.sub(r"[^\r\n]", " ", value)

    def count_keys(pairs: list[tuple[str, object]]) -> None:
        # The stdlib gives the decoded key and its owning object, not a position.
        for key, count in Counter(key for key, _ in pairs).items():
            if count > 1:
                rows.extend(_duplicate_key_finding("JSON", None, key) for _ in range(count - 1))

    rows: list[Occurrence] = []
    text = text.removeprefix("\ufeff")
    if (
        path.suffix.lower() == ".jsonc"
        or re.fullmatch(r"(?:tsconfig|jsconfig)(?:\.[^.]+)*\.json", path.name)
        or path.name == "devcontainer.json"
        or path.parent.name == ".vscode"
    ):
        text = re.sub(_JSONC_COMMENTS, blank_comment_or_comma, text)
        text = re.sub(_JSONC_TRAILING_COMMAS, blank_comment_or_comma, text)

    def read_constant(value: str) -> None:
        constants.add(value)

    constants: set[str] = set()
    try:
        json.loads(text, object_pairs_hook=count_keys, parse_constant=read_constant,
                   parse_int=str, parse_float=str)
    except json.JSONDecodeError as error:
        return [_syntax_finding("JSON", error.lineno, error.msg, text)]
    if constants:
        return [_occurrence("JSON syntax error", None, "parser", value,
                            channel=_SYNTAX_CHANNEL, blocking=False) for value in sorted(constants)]
    return rows


def _toml_findings(text: str) -> list[Occurrence]:
    import tomllib

    try:
        tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        # Python 3.11 and 3.12 expose the location only in the exception message.
        message = str(error)
        location = re.search(r" \(at (?:(?:line (\d+), column \d+)|end of document)\)$", message)
        line = getattr(error, "lineno", None)
        if location and line is None:
            line = int(location[1]) if location[1] else 1 + text.count("\n")
        if location:
            message = message[:location.start()]
        if message.startswith(("Cannot overwrite a value", "Cannot declare ",
                               "Cannot redefine namespace", "Duplicate inline table key ")):
            evidence = message + "\n" + _source_excerpt(text, line or 1, line or 1).split("=", 1)[0]
            return [_duplicate_key_finding("TOML", line, evidence)]
        return [_syntax_finding("TOML", line or 1, message, text)]
    return []


_YAML_DIAGNOSTIC = r"^stdin:(\d+):\d+: \[error\] (.*?) \((syntax|key-duplicates)\)(?:\n|\Z)"


def _yaml_findings(text: str) -> list[Occurrence]:
    result = _run_review_command(
        "yamllint", ["--format", "parsable", "--config-data",
                     '{"rules":{"key-duplicates":{"forbid-duplicated-merge-keys":true}}}', "-"],
        text,
    )
    rows = []
    offset = 0
    for match in re.finditer(_YAML_DIAGNOSTIC, result.stdout, re.MULTILINE | re.DOTALL):
        if match.start() != offset:
            break
        offset = match.end()
        line, message, rule = int(match[1]), match[2], match[3]
        if rule == "key-duplicates":
            rows.append(_duplicate_key_finding("YAML", line, message))
        else:
            rows.append(_syntax_finding("YAML", line, message, text))
    if offset != len(result.stdout) or bool(result.returncode) != bool(rows):
        raise RuntimeError("invalid yamllint output")
    return rows


def _rustfmt_executable() -> str | None:
    executable = shutil.which("rustfmt")
    if executable:
        return executable
    # Desktop PATH may omit rustup's proxies even when an SDK is installed.
    root = Path(os.environ.get("RUSTUP_HOME") or Path.home() / ".rustup")
    installed = [path for path in root.glob("toolchains/*/bin/rustfmt")
                 if path.is_file() and os.access(path, os.X_OK)]
    stable = [path for path in installed if path.parent.parent.name.startswith("stable-")]
    candidates = stable or installed
    return str(candidates[0]) if len(candidates) == 1 else None


def _rust_edition(path: Path, workspace: Path) -> str:
    import tomllib

    edition = _RUST_EDITIONS[-1]
    inherited = False
    for parent in path.parents:
        if not parent.is_relative_to(workspace):
            break
        manifest = _read_source(parent / "Cargo.toml", workspace)
        if manifest is None:
            raise RuntimeError("Cargo manifest is unavailable")
        if not manifest.exists:
            continue
        data = tomllib.loads(manifest.text)
        if not inherited:
            package = data.get("package")
            if not isinstance(package, dict):
                continue
            edition = package.get("edition", "2015")
            inherited = edition == {"workspace": True}
            if not inherited:
                break
            if "workspace" in package:
                root = (parent / package["workspace"]).resolve()
                referenced = _read_source(root / "Cargo.toml", workspace)
                if not referenced or not referenced.exists:
                    raise RuntimeError("Cargo workspace manifest is unavailable")
                data = tomllib.loads(referenced.text)
                edition = data["workspace"]["package"]["edition"]
                break
        if "workspace" in data:
            edition = data["workspace"]["package"]["edition"]
            break
    if edition not in _RUST_EDITIONS:
        raise RuntimeError("Cargo edition is unsupported or missing")
    return edition


def _sdk_syntax_findings(text: str, path: Path, workspace: Path) -> list[Occurrence]:
    extension = path.suffix.lower()
    language, tool = _SDK_SYNTAX_TOOLS[extension]
    executable = _rustfmt_executable() if tool == "rustfmt" else shutil.which(tool)
    if executable is None:
        raise RuntimeError(f"{tool} unavailable")
    with tempfile.TemporaryDirectory(prefix=f"mainframe-{tool}-") as directory:
        root = Path(directory)
        source = root / f"source{extension}"
        environment = {**os.environ}
        input_text = None
        if tool != "rustfmt":
            source.write_text(text, encoding="utf-8")
        if tool == "dart":
            # Take the already installed SDK behind Flutter's launcher, which
            # can otherwise initialize or update the Flutter cache.
            resolved = Path(executable).resolve()
            sdk = resolved.parent / "cache/dart-sdk/bin/dart"
            if (resolved.parent / "internal/shared.sh").is_file():
                executable = shutil.which(sdk)
                if executable is None:
                    raise RuntimeError("Flutter's Dart SDK is unavailable")
            args = ["--suppress-analytics", "format", "--output=none", source.name]
        elif tool == "gofmt":
            (root / "mode").write_text("off\n", encoding="utf-8")
            environment["TEST_TELEMETRY_DIR"] = directory
            args = ["-l", source.name]
        else:
            config = root / "rustfmt.toml"
            config.touch()
            args = ["--emit", "stdout", "--edition", _rust_edition(path, workspace),
                    "--color", "never", "--config-path", str(config)]
            environment["RUSTUP_AUTO_INSTALL"] = "0"
            input_text = text
        result = _run_scanner(
            [executable, *args], input=input_text, capture_output=True, encoding="utf-8",
            cwd=root, env=environment, timeout=1, check=False,
        )
    if not result.returncode:
        return []
    if tool == "dart" and result.returncode == 65:
        pattern = r"(?m)^line (?P<line>\d+), column \d+ of source\.dart: (?P<message>.+)$"
    elif tool == "gofmt" and result.returncode == 2:
        pattern = r"(?m)^source\.go:(?P<line>\d+):\d+: (?P<message>.+)$"
    elif tool == "rustfmt" and result.returncode == 1:
        pattern = r"(?m)^error: (?P<message>.+)\n *--> <stdin>:(?P<line>\d+):\d+$"
    else:
        pattern = None
    match = re.search(pattern, result.stderr) if pattern else None
    if match is None:
        raise RuntimeError(f"{tool} did not report a syntax diagnostic")
    return [_syntax_finding(language, int(match["line"]), match["message"], text)]


def _diagnostic_rows(raw: object) -> list[dict]:
    if not isinstance(raw, list) or any(not isinstance(item, dict) for item in raw):
        raise ValueError("invalid analyzer diagnostics")
    return raw


def _shellcheck_findings(text: str, extension: str) -> list[Occurrence]:
    shebang = text.partition("\n")[0] if text.startswith("#!") else ""
    interpreter = re.match(
        r"^#![ \t]*(?:\S*/env[ \t]+(?:-S[ \t]+)?)?(?:\S*/)?(bash|sh|dash|ksh|busybox)(?=\s|$)",
        shebang,
    )
    if shebang and interpreter is None:
        return []
    args = ["--norc", "--format=json",
            "--include=" + ",".join(f"SC{code}" for code in _SHELLCHECK_LABELS), "-"]
    if interpreter:
        args.insert(0, f"--shell={interpreter.group(1)}")
    elif extension == ".bash":
        args.insert(0, "--shell=bash")
    raw = _run_review_tool("shellcheck", args, text)
    rows = []
    for item in _diagnostic_rows(raw):
        code = item.get("code")
        if code not in _SHELLCHECK_LABELS:
            continue
        line, end_line = int(item["line"]), int(item["endLine"])
        rows.append(_occurrence(
            f"ShellCheck SC{code}: {_SHELLCHECK_LABELS[code]}", line, "scanner",
            _source_excerpt(text, line, end_line), channel="shellcheck", blocking=False,
        ))
    return rows


def _github_workflow(path: Path, workspace: Path) -> bool:
    return path.suffix.lower() in _YAML_EXTENSIONS and path.parent.relative_to(workspace).parts == _WORKFLOW_DIRECTORY


def _actionlint_findings(text: str) -> list[Occurrence]:
    raw = _run_review_tool(
        "actionlint",
        ["-config-file", os.devnull, "-shellcheck=", "-pyflakes=",
         "-no-color", "-format", "{{json .}}", "-"],
        text,
    )
    rows = []
    for item in _diagnostic_rows(raw):
        kind = item.get("kind")
        if kind not in _ACTIONLINT_LABELS:
            continue
        line = int(item["line"])
        message = " ".join(str(item["message"]).split())
        # The analyzer may repeat input values. Put identity in the fingerprint
        # and send only the fixed rule description to the agent.
        rows.append(_occurrence(
            f"actionlint {kind}: {_ACTIONLINT_LABELS[kind]}", line, "scanner",
            message + "\n" + _source_excerpt(text, line, line),
            channel="actionlint", blocking=False,
        ))
    return rows


def _kube_candidate(text: str, path: Path, workspace: Path) -> bool:
    relative = path.relative_to(workspace)
    if (
        {"templates", "patches", "overlays"}.intersection(relative.parts[:-1])
        or path.stem.startswith(("patch-", "patch_")) or "{{" in text
    ):
        return False
    api, workload, containers = (re.compile(pattern).search for pattern in (_KUBE_API, _KUBE_WORKLOAD, _KUBE_CONTAINER))
    return any(
        api(document) and workload(document) and containers(document)
        for document in re.split(r"(?m)^---[ \t]*(?:#.*)?$", text)
    )


def _kube_findings(text: str) -> list[Occurrence]:
    raw = _run_review_tool(
        "kube-linter", ["lint", "--with-color=false", "--format=json", "--fail-if-no-objects-found",
                       "--do-not-auto-add-defaults", "--include=" + ",".join(_KUBE_LABELS), "-"],
        text,
    )
    if not isinstance(raw, dict) or "Reports" not in raw:
        raise ValueError("invalid KubeLinter report")
    rows = []
    reports = [] if raw["Reports"] is None else raw["Reports"]
    for item in _diagnostic_rows(reports):
        check = item.get("Check")
        if check not in _KUBE_LABELS:
            continue
        diagnostic = item["Diagnostic"]["Message"]
        resource = item["Object"]["K8sObject"]
        kind, name = resource["GroupVersionKind"]["Kind"], resource["Name"]
        namespace = resource.get("Namespace") or "default"
        identity = f"{kind} {namespace}/{name}"
        safe_identity = all(
            isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,63}", value)
            for value in (kind, name, namespace)
        )
        container = re.fullmatch(r'container "([A-Za-z0-9_.-]{1,63})" does not specify a readiness probe', diagnostic)
        if container and check == "no-readiness-probe":
            identity += f", container {container.group(1)}"
        label = f"{identity}: " if safe_identity else ""
        rows.append(_occurrence(
            f"KubeLinter {check}: {label}{_KUBE_LABELS[check]}", None, "scanner",
            identity, channel="kube-linter", blocking=False,
        ))
    return sorted(rows, key=lambda row: row.label)


def _migration_metadata(path: Path, workspace: Path) -> str:
    try:
        source = _read_source(path, workspace)
        return source.text if source else ""
    except RuntimeError:
        return ""


def _postgres_migration(path: Path, workspace: Path) -> bool:
    import tomllib

    relative = path.relative_to(workspace)
    if (
        relative.parts[-4:-2] == ("prisma", "migrations")
        and path.name == "migration.sql"
        and re.fullmatch(r"\d{14}_.+", path.parent.name)
    ):
        try:
            lock = tomllib.loads(_migration_metadata(path.parent.parent / "migration_lock.toml", workspace))
        except ValueError:
            return False
        return lock.get("provider") == "postgresql"
    if not re.fullmatch(r"[0-9]{4}_.+\.sql", path.name):
        return False
    journal = _migration_metadata(path.parent / "meta/_journal.json", workspace)
    try:
        metadata = json.loads(journal or "null")
    except ValueError:
        return False
    if isinstance(metadata, dict):
        return metadata.get("dialect") == "postgresql"
    # The known CSS migration runner embeds its repository's SQL and uses pgx.
    # A numbered path or a Go dependency alone cannot identify its dialect.
    if len(relative.parts) != 2 or path.parent.name != "migrations":
        return False
    module = _migration_metadata(workspace / "go.mod", workspace)
    embedded = _migration_metadata(path.parent / "migrations.go", workspace)
    return (
        re.search(r"(?m)^module[ \t]+icover-vozvrat[ \t]*$", module) is not None
        and re.search(r"(?m)^[ \t]*github\.com/jackc/pgx/v5[ \t]", module) is not None
        and re.search(r"(?m)^//go:embed[ \t]+\*\.sql[ \t]*$", embedded) is not None
    )


def _squawk_findings(text: str) -> list[Occurrence]:
    raw = _run_review_tool(
        "squawk", ["--config", os.devnull, "--reporter=json", "--no-assume-in-transaction",
                   "--stdin-filepath=source.sql"], text,
    )
    diagnostics = _diagnostic_rows(raw)
    rows = []
    parse_reported = False
    # Keep the specific schema risk visible ahead of connection-setting advice.
    for item in sorted(diagnostics, key=lambda item: item.get("rule_name") == "require-lock-timeout"):
        rule = item.get("rule_name")
        if rule not in _SQUAWK_LABELS:
            continue
        if rule == "syntax-error":
            # Parser recovery can emit several follow-on errors for one typo.
            if parse_reported:
                continue
            parse_reported = True
        line = int(item["line"]) + 1
        end_line = int(item["line_end"]) + 1
        rows.append(_occurrence(
            f"Squawk {rule}: {_SQUAWK_LABELS[rule]}", line, "scanner",
            _source_excerpt(text, line, end_line), channel="squawk", blocking=False,
        ))
    return rows


def _scan_file_advice(
    text: str, extension: str, path: Path, workspace: Path,
) -> tuple[str | None, list[Occurrence], ScanIssue | None]:
    if extension in _SHELL_EXTENSIONS:
        tool, scan, args = "shellcheck", _shellcheck_findings, (text, extension)
    elif _github_workflow(path, workspace):
        tool, scan, args = "actionlint", _actionlint_findings, (text,)
    elif extension in _YAML_EXTENSIONS:
        if not _kube_candidate(text, path, workspace):
            # Plain YAML can become a manifest during this edit.
            return "kube-linter", [], None
        tool, scan, args = "kube-linter", _kube_findings, (text,)
    elif extension == ".sql":
        # A Prisma or Drizzle lock can be created alongside a new migration.
        if not text:
            return "squawk", [], None
        if not _postgres_migration(path, workspace):
            return None, [], None
        tool, scan, args = "squawk", _squawk_findings, (text,)
    else:
        return None, [], None
    if not text:
        return tool, [], None
    try:
        return tool, scan(*args), None
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError):
        return None, [], ScanIssue(f"scanner:{tool}", f"{tool} review was unavailable for the edited file.")


def _semgrep_candidate(text: str) -> bool:
    # Each expression requires its exact literal, including the node: alias.
    return bool(("child_process" in text and re.search(_SEMGREP_EXEC_CANDIDATE, text))
                or ("rejectUnauthorized" in text and re.search(_SEMGREP_TLS_CANDIDATE, text)))


def _semgrep_security_findings(
    text: str,
    extension: str,
    state: Path | None = None,
    *,
    recovery_native: bool | None = None,
) -> list[Occurrence]:
    if not _semgrep_candidate(text):
        return []
    # Use the same disposable parser suffix as combined Node scans.
    args = (text, _DB_SUFFIXES.get(extension, extension), _SEMGREP_CONFIG,
            _SEMGREP_LABELS, _SEMGREP_SECURITY_CHANNEL)
    if recovery_native is not None:
        return _semgrep_findings(*args, native=recovery_native)
    shared = _peer_semgrep(*args, state)
    if shared is not None:
        return shared
    admitted = False
    try:
        with _database_scan_slot(state, reserve=0.8):
            admitted = True
            return _semgrep_findings(*args, native=True)
    except OSError:
        # A busy or inaccessible slot must not remove independent security coverage.
        if admitted:
            raise
        return _semgrep_findings(*args, native=True)
    except (RuntimeError, subprocess.TimeoutExpired):
        # A native parser failure should not remove existing security coverage.
        # Both invocations share the original edit deadline.
        return _semgrep_findings(*args, native=False)


_COST_CHANNEL = "resource-cost"
_FRONT_CHANNEL = "queue-front-v1"
_OBJECT_CHANNEL = "object-members-v1"
_DB_CHANNEL = "database-advice"
_ACCESS_CHANNEL = "db-plan-v1"
_DB_OWNERS = {
    ".go": "go", ".py": "python", ".rs": "rust",
    **dict.fromkeys(_NODE_EXTENSIONS, "node"),
    **dict.fromkeys(_PHP_EXTENSIONS, "php"),
    ".java": "jdbc", ".kt": "jdbc", ".kts": "jdbc",
}
_DB_SUFFIXES = {".mts": ".ts", ".cts": ".ts", ".mjs": ".js", ".cjs": ".js",
                ".kts": ".kt", ".phtml": ".php"}


def _database_candidate(text, extension):
    owner = _DB_OWNERS.get(extension)
    if owner == "go":
        return ("database/sql" in text or "github.com/jackc/pgx/v5" in text or
                ("sync" in text and "Lock" in text and ("net/http" in text or "time" in text)))
    if owner == "python":
        return ("sqlite3" in text or "psycopg" in text or "asyncpg" in text or
                ("Lock" in text and ("threading" in text or "asyncio" in text)))
    if owner == "node":
        return "'pg'" in text or '"pg"' in text or "@prisma/client" in text
    if owner == "rust":
        return "sqlx" in text or "Mutex" in text or "RwLock" in text
    if owner == "jdbc":
        return "java.sql" in text or "javax.sql" in text
    if owner == "php":
        return "PDO" in text
    return False


_MODULE_LOCK = RLock()


def _quality_module(name):
    # Oxlint and Semgrep can both reach the same cold cache. Serialize
    # the lookup and load only, never the analyzers or the peer exchange.
    with _MODULE_LOCK:
        return _load_quality_module(name)


@lru_cache(maxsize=len(_DB_OWNERS))
def _load_quality_module(name):
    path = Path(__file__).parent / "quality" / f"{name}.py"
    if path.parent.is_symlink() or path.is_symlink():
        raise RuntimeError("linked quality rules")
    spec = importlib.util.spec_from_file_location(f"mainframe_{name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _database_module(owner):
    return _quality_module(f"{owner}_database")


def _cost_module(text, extension):
    owner = _DB_OWNERS[extension]
    if owner in ("go", "node", "python"):
        module = _quality_module(f"{owner}_cost")
        return module if module.candidate(text) else None
    module = _quality_module("resource_cost")
    return module if module.candidate(text, _DB_SUFFIXES.get(extension, extension)) else None


def _object_candidate(text, extension):
    return extension != ".py" and text.count("{") >= 8 and _quality_module("object_structure").candidate(
        text, _DB_SUFFIXES.get(extension, extension))


def _review(text, extension, issues, *, production=True):
    database = _database_candidate(text, extension)
    channels = frozenset(_GO_CHANNELS if extension == ".go" else {_DB_CHANNEL})
    # Never credit a skipped snapshot. Shrinking a file must not make old
    # findings look like new edits. Existing DB and security limits still apply.
    if len(text) > 128_000 or extension == ".py" and text.count("\n") >= 8_000:
        return _Review(channels, database)
    channels |= {_ACCESS_CHANNEL}
    cost, structure = None, False
    try:
        cost = _cost_module(text, extension)
        channels |= {_COST_CHANNEL, _FRONT_CHANNEL}
    except (OSError, ImportError, SyntaxError, RuntimeError, AttributeError):
        if issues is None:
            raise
        issues.append(ScanIssue("scanner:cost", "Resource cost review unavailable."))
    if production:
        try:
            candidate = _object_candidate(text, extension)
            if candidate:
                # The shared graph reducer must be available before adding
                # native rules. Its absence must not discard other results.
                structure = callable(_quality_module("python_structure").split_groups)
            if candidate is False or structure:
                channels |= {_OBJECT_CHANNEL}
        except (OSError, ImportError, SyntaxError, RuntimeError, AttributeError):
            if issues is None:
                raise
            issues.append(ScanIssue("scanner:object", "Class structure review unavailable."))
    return _Review(channels, database, cost, structure)


@contextmanager
def _database_scan_slot(state: Path | None, *, reserve=0.0):
    """Bound concurrent native scans per private adapter state, across processes."""
    deadline = _SCAN_DEADLINE.get()
    if state is None or deadline is None:
        yield  # Isolated analyzer probe outside a hook.
        return
    with _scan_slot(state, "go-db-slot", 8, deadline - reserve) as acquired:
        if not acquired:
            raise _ScanBudgetExpired("Database scan admission timed out")
        yield


@contextmanager
def _node_edit_slot(state: Path, paths, deadline: float):
    """Stagger bursts of single-file JS/TS edits before they start Oxlint together."""
    if len(paths) != 1 or next(iter(paths)).suffix.lower() not in _NODE_EXTENSIONS:
        yield
        return
    # Leave at least three seconds of a fresh edit budget for actual work.
    # This is soft admission. A busy pool must never suppress a safety scan.
    entered = False
    try:
        with _scan_slot(state, "node-edit", 10, deadline - 3):
            entered = True
            yield
    except OSError:
        if entered:
            raise
        yield


@contextmanager
def _scan_slot(state: Path, group: str, capacity: int, deadline: float):
    # Use the existing short-lived claim lifecycle, including stale cleanup.
    # Rotate the first choice so simultaneous edits spread across the slots.
    slots = [state / (hashlib.sha256(f"{group}:{i}".encode()).hexdigest()[:32] + ".json.lock")
             for i in range(capacity)]
    offset, attempts = os.getpid(), len(slots)
    while time.monotonic() < deadline:
        # A slot freed outside the last pair would otherwise sit unused
        # through the cutoff. Check the full pool on the last tick only.
        if deadline - time.monotonic() <= 0.025:
            attempts = capacity
        for _ in range(attempts):
            if time.monotonic() >= deadline:
                break
            offset += 1
            with _try_claim(slots[offset % len(slots)], lease=False) as acquired:
                if acquired and time.monotonic() < deadline:
                    yield True
                    return
        # Probe only a pair per intermediate tick to limit contention.
        attempts = 2
        remaining = deadline - time.monotonic()
        if remaining > 0:
            time.sleep(min(0.025, remaining))
    yield False


def _python_channel(kind, label, cost):
    if kind == "access":
        return _ACCESS_CHANNEL
    if not kind:
        return _DB_CHANNEL
    return _FRONT_CHANNEL if label == getattr(cost, "FRONT", None) else _COST_CHANNEL


def _database_findings(text, extension, state=None, *, review=None):
    owner = _DB_OWNERS[extension]
    module = _database_module("statement" if owner in ("jdbc", "php") else owner)
    review = review or _review(text, extension, None)
    cost = review.cost
    access = ()
    if (review.database and _ACCESS_CHANNEL in review.channels
            and (owner == "python" or re.search(r"(?i)\border\s+by\s+", text))):
        access = _quality_module("sql_access").patterns(text, python=owner == "python")
    if owner == "python":
        lines = text.splitlines()
        return [_occurrence(label, line, "scanner", _line_excerpt(lines, line, line),
                            channel=_python_channel(kind, label, cost), blocking=False)
                for kind, line, label in module.findings(
                    text, cost, database=review.database, parse=_parse_python, access=access)]

    suffix = _DB_SUFFIXES.get(extension, extension)
    rules, labels = [], {}
    if review.database:
        rules, labels = (module.rules_for(text, suffix, access=access) if owner in ("jdbc", "php")
                         else module.rules_for(text, access=access))
    if cost:
        extra, messages = (cost.rules_for(text, module) if owner in ("go", "node")
                           else cost.rules_for(text, suffix, module))
        rules = rules + extra
        labels = {**labels, **messages}
    if review.structure:
        extra = _quality_module("object_structure").rules_for(suffix)
        rules = rules + extra
        labels = {**labels, **{r["id"]: "" for r in extra}}
    security = owner == "node" and _semgrep_candidate(text)
    if security:
        rules = rules + _SEMGREP_CONFIG["rules"]
        labels = {**labels, **_SEMGREP_LABELS}
    if not rules:
        return []
    channel = _SEMGREP_GO_CHANNEL if owner == "go" else _DB_CHANNEL
    args = (text, suffix, {"rules": rules}, labels, channel)
    shared = _peer_semgrep(*args, state)
    if shared is not None:
        return shared
    with _database_scan_slot(state, reserve=0.8 if security else 0.0):
        return _semgrep_findings(*args, native=True)


def _go_db_findings(text: str, state: Path | None = None) -> list[Occurrence]:
    return _database_findings(text, ".go", state)


def _peer_semgrep(text, extension, config, labels, channel, state):
    scope = _PEER_SCOPE.get()
    if not scope or scope.grouped:
        return None
    executable = shutil.which("semgrep")

    def submit(inputs):
        # The peer deadline already excludes 2.85 s for individual checks
        # and recovery. Reserve only the minimum shared launch window here.
        with _database_scan_slot(state, reserve=0.25):
            data, paths = _semgrep_report(executable, inputs, extension, config, native=True)
        return _quality_module("semgrep_batch").split(data, paths)

    profile = ("semgrep-native", extension, config, labels, channel)
    data = _peer_result(executable, profile, text, submit)
    if data is not None:
        try:
            return _parse_semgrep_findings(data, text, labels, channel)
        except (KeyError, ValueError, TypeError, RuntimeError):
            pass
    return None


def _semgrep_findings(
    text: str, extension: str, config: dict, labels: dict[str, str], channel: str,
    *, native: bool = False,
) -> list[Occurrence]:
    executable = shutil.which("semgrep")
    if executable is None:
        raise RuntimeError("semgrep unavailable")
    data, _ = _semgrep_report(executable, [text], extension, config, native=native)
    return _parse_semgrep_findings(data, text, labels, channel)


def _run_semgrep(command, *, timeout, **options):
    # Both CLI modes may start a separate core. Keep the leader unreaped
    # until its private group has been signalled, before returning the slot.
    import signal

    with subprocess.Popen(command, start_new_session=True, **options) as child:
        try:
            stdout, stderr = child.communicate(timeout=timeout)
        except BaseException:
            # communicate may already have reaped the leader on interruption.
            # Never signal a group whose ID could have been reused.
            if child.returncode is None:
                try:
                    os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                child.wait()
            raise
        return subprocess.CompletedProcess(command, child.returncode, stdout, stderr)


def _semgrep_report(executable, inputs, extension, config, *, native):
    # The pinned native CLI avoids Python startup for database candidates.
    native_cli = ["--experimental"] if native else []
    with tempfile.TemporaryDirectory(prefix="mainframe-semgrep-") as directory, tempfile.TemporaryFile() as output:
        root = Path(directory)
        rules = root / "rules.json"
        paths = []
        rules.write_text(json.dumps(config), encoding="utf-8")
        for i, text in enumerate(inputs):
            source = root / (f"source{i}{extension}" if len(inputs) > 1 else f"source{extension}")
            source.write_text(text, encoding="utf-8")
            paths.append(str(source))
        environment = {
            **os.environ,
            "XDG_CONFIG_HOME": str(root),
            "XDG_CACHE_HOME": str(root),
            "SEMGREP_LOG_FILE": str(root / "semgrep.log"),
            "SEMGREP_SETTINGS_FILE": str(root / "settings.yml"),
        }
        environment.pop("SEMGREP_APP_TOKEN", None)
        completed = _run_scanner(
            [
                executable,
                "scan",
                *native_cli,
                "--config",
                str(rules),
                "--oss-only",
                "--metrics",
                "off",
                "--disable-version-check",
                "--json",
                "--quiet",
                "--jobs",
                "1",
                "--timeout",
                "2",
                "--timeout-threshold",
                "1",
                "--max-memory",
                "256",
                "--max-target-bytes",
                str(MAX_FILE_BYTES),
                "--max-lines-per-finding",
                "1",
                "--max-chars-per-line",
                "120",
                *paths,
            ],
            stdout=output,
            # Keep the quiet diagnostic stream selectable. With both streams
            # redirected Python polls waitpid, adding up to 50 ms per file.
            stderr=subprocess.PIPE,
            # Concurrent native startups share CPU. The edit deadline still wins.
            timeout=2 if native else 12,
            cwd=root,
            env=environment,
            runner=_run_semgrep,
        )
        if completed.returncode != 0:
            raise RuntimeError("Semgrep scan failed")
        data = _read_bounded(output, MAX_FILE_BYTES)
    if len(data) > MAX_FILE_BYTES:
        raise ValueError("Semgrep output exceeds the bounded parser input")
    return data, paths


def _rule_channel(rule_id, default):
    if rule_id.startswith("mainframe.access."):
        return _ACCESS_CHANNEL
    if rule_id.startswith("mainframe.cost."):
        return _FRONT_CHANNEL if rule_id.endswith("-front") else _COST_CHANNEL
    if rule_id in _SEMGREP_LABELS:
        return _SEMGREP_SECURITY_CHANNEL
    if rule_id.startswith("mainframe.go.hold-"):
        return _GO_HOLD_CHANNEL
    if default == _SEMGREP_GO_CHANNEL and rule_id.endswith(("-loop", "-repeat")):
        return _GO_READ_CHANNEL
    return default


def _parse_semgrep_findings(output: bytes, text: str, labels: dict[str, str], channel: str) -> list[Occurrence]:
    try:
        raw = json.loads(output)
    except json.JSONDecodeError as error:
        raise RuntimeError("invalid Semgrep output") from error
    if (
        not isinstance(raw, dict)
        or not isinstance(raw.get("results"), list)
        or raw.get("errors")
    ):
        raise RuntimeError("invalid Semgrep result")

    rows: list[Occurrence] = []
    groups = []
    lines = text.splitlines() if raw["results"] else []
    for item in raw["results"]:
        if not isinstance(item, dict):
            raise RuntimeError("invalid Semgrep finding")
        raw_id = str(item.get("check_id") or "")
        marker = raw_id.find("mainframe.")
        rule_id = raw_id[marker:] if marker >= 0 else raw_id
        if rule_id not in labels:
            continue
        if rule_id.startswith("mainframe.object."):
            groups.append(item)
            continue
        start, end = item.get("start"), item.get("end")
        row = start.get("line") if isinstance(start, dict) else None
        end_row = end.get("line") if isinstance(end, dict) else None
        if type(row) is not int or type(end_row) is not int or not 1 <= row <= end_row <= len(lines):
            raise RuntimeError("invalid Semgrep location")
        rows.append(
            _occurrence(
                labels[rule_id],
                row,
                "scanner",
                _line_excerpt(lines, row, end_row),
                channel=_rule_channel(rule_id, channel),
                blocking=False,
            )
        )
    if groups:
        split = _quality_module("python_structure").split_groups
        for line, owner in _quality_module("object_structure").groups(groups, text, split):
            rows.append(_occurrence("Object structure: trace separate groups of explicit member uses",
                                    line, "scanner", owner, channel=_OBJECT_CHANNEL, blocking=False))
    return rows


def _review_key(text, spans):
    # Compare advisory cost, access and cohesion. Retain string literals, which
    # can change imports and SQL. Keep comments visible to the marker guards.
    if spans:
        pieces, offset = [], 0
        for start, end in spans:
            if start > offset:
                pieces.append(text[offset:start])
            offset = end
            if "\n" in text[start:end]:
                pieces.append("\n")
            elif pieces and end < len(text):
                # Only collapse whitespace at the removed comment. Never join
                # adjacent identifiers or combine operators such as + and +.
                left, right = pieces[-1][-1], text[end]
                if left in " \t":
                    while offset < len(text) and text[offset] in " \t":
                        offset += 1
                elif re.fullmatch(r"[\w$]{2}|[+*/%<>=!&|?^-]{2}", left + right):
                    pieces.append(" ")
        pieces.append(text[offset:])
        text = "".join(pieces)
    return _state_key("\n".join(line.rstrip() for line in text.split("\n") if line.strip()))


def _scan_text(text: str, extension: str, spans=None) -> list[Occurrence] | None:
    """Return findings, or None when code-only parsing is not trustworthy."""
    if not isinstance(text, str) or extension.lower() not in CODE_EXTENSIONS:
        return []
    extension = extension.lower()
    parsed = _code_and_comments(text, extension, spans)
    if parsed is None:
        return None
    code, comments = parsed
    findings: list[Occurrence] = []

    if comments:
        markers, ordinal, ephemeral, divider = _comment_patterns()
    for start_line, value, kind in comments:
        value_lines = value.splitlines()
        for label, pattern in markers:
            for match in pattern.finditer(value):
                line = _line_for(value, start_line, match.start())
                evidence = value_lines[max(0, line - start_line)] if value_lines else value
                findings.append(_occurrence(label, line, kind, evidence))

        process_match = ephemeral.search(value)
        if process_match is None and kind == "comment":
            process_match = ordinal.search(value) or divider.search(value)
        if process_match is not None:
            line = _line_for(value, start_line, process_match.start())
            evidence = value_lines[max(0, line - start_line)] if value_lines else value
            findings.append(_occurrence("temporary process comment", line, kind, evidence))

    for label, pattern, extensions in (*_CODE_MARKERS, *_DEBUG_MARKERS):
        if extension not in extensions:
            continue
        line, offset = 1, 0
        for match in re.finditer(pattern, code):
            line += text.count("\n", offset, match.start())
            offset = match.start()
            findings.append(_occurrence(label, line, "code", match.group(0)))

    return findings


def scan_text(text: str, extension: str) -> list[Occurrence]:
    """Return high-confidence findings without returning their source text."""
    return _scan_text(text, extension) or []


def _state_root(state_root: str | os.PathLike[str] | None) -> Path:
    return Path(state_root) if state_root is not None else Path(tempfile.gettempdir()) / "mainframe-code-quality"


def _require_identity(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} is required")
    return value


def _workspace(value: object) -> Path:
    if isinstance(value, os.PathLike):
        raw = os.fspath(value)
    else:
        raw = _require_identity(value, "workspace_root")
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError("workspace_root is required")
    path = Path(raw).expanduser().resolve()
    if not path.is_absolute():
        raise ValueError("workspace_root must be absolute")
    return path


def _state_path(
    scope_id: str,
    workspace_root: Path,
    state_namespace: str,
    state_root: str | os.PathLike[str] | None,
) -> Path:
    workspace_root = workspace_root.resolve()
    raw = f"{state_namespace}\0{scope_id}\0{workspace_root}".encode("utf-8", errors="replace")
    return _state_root(state_root) / f"{hashlib.sha256(raw).hexdigest()[:32]}.json"


def _empty_state() -> dict[str, object]:
    return {"version": 1, "pending": {}, "findings": {}, "notices": {}}


def _ensure_private_directory(path: Path) -> None:
    try:
        info = path.lstat()
    except FileNotFoundError:
        path.mkdir(parents=True, exist_ok=True, mode=0o700)
        info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError("quality state requires a private directory")


@contextmanager
def _try_claim(lock: Path, *, lease=True):
    """Keep the legacy mkdir lease for state. Scan slots only need a live flock."""
    stale = None
    try:
        lock.mkdir(mode=0o700)
    except FileExistsError:
        # Only state leases depend on the previously observed inode. For
        # scan slots the live flock and current path identity alone decide
        # ownership, including cleanup of a just-recreated directory.
        if lease:
            try:
                stale = lock.lstat()
            except FileNotFoundError:
                yield False
                return
            if time.time() - stale.st_mtime <= LOCK_MAX_AGE_SECONDS:
                yield False
                return
    try:
        fd = os.open(lock, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except FileNotFoundError:
        yield False
        return
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            current = os.fstat(fd)
            if (not os.path.samestat(current, lock.lstat())
                    or stale and not os.path.samestat(current, stale)):
                yield False
                return
        except (BlockingIOError, FileNotFoundError):
            yield False
            return
        try:
            yield True
        finally:
            try:
                lock.rmdir()
            except OSError:
                # A scan slot is released by closing the live flock. Preserve
                # any foreign contents and the scan result. State leases differ.
                if lease:
                    raise
    finally:
        os.close(fd)


@contextmanager
def _locked(path: Path):
    _ensure_private_directory(path.parent)
    for attempt in range(LOCK_RETRIES):
        with _try_claim(Path(f"{path}.lock")) as acquired:
            if acquired:
                yield
                return
        if attempt + 1 < LOCK_RETRIES:
            time.sleep(LOCK_RETRY_SECONDS)
    raise TimeoutError("temporary state lock is unavailable")


def _load(path: Path) -> tuple[dict[str, object], bool]:
    try:
        if time.time() - path.stat().st_mtime > STATE_MAX_AGE_SECONDS:
            return _empty_state(), True
        value = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(value, dict) or value.get("version") != 1:
            raise ValueError("invalid state version")
        if not isinstance(value.get("pending"), dict) or not isinstance(value.get("findings"), dict):
            raise ValueError("invalid state shape")
        notices = value.setdefault("notices", {})
        if not isinstance(notices, dict):
            raise ValueError("invalid notice state")
        return value, False
    except FileNotFoundError:
        return _empty_state(), False
    except (OSError, ValueError, json.JSONDecodeError, TypeError):
        return _empty_state(), True


def _refresh_receipt(path: Path) -> bool:
    # Preserve the idle TTL without replacing identical bytes. Never touch
    # a link, a shared inode or a file needing a permissions repair.
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                    or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600):
                return False
            os.utime(fd)
            return True
        finally:
            os.close(fd)
    except (OSError, NotImplementedError, TypeError):
        return False


def _save(path: Path, state: dict[str, object], *, unchanged=False) -> None:
    if not state.get("pending") and not state.get("findings") and not state.get("notices"):
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        return
    _ensure_private_directory(path.parent)
    if unchanged and _refresh_receipt(path):
        return
    descriptor, temporary_name = tempfile.mkstemp(prefix=".quality-", dir=path.parent, text=True)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(state, handle, separators=(",", ":"), sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            temporary.chmod(0o600)
        except OSError:
            pass
        os.replace(temporary, path)
    except BaseException:
        # A successful rename consumed our name. It may now belong to a peer.
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass
        raise


def _cleanup_stale(root: Path) -> None:
    # Only housekeeping shares this nonblocking lock. Never delay a scan
    # or a state writer for another callback's directory sweep.
    try:
        fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            _sweep_stale(root)
        finally:
            os.close(fd)
    except OSError:
        return


def _sweep_stale(root: Path) -> None:
    # Path.iterdir can materialize the entire directory before slicing.
    with os.scandir(root) as directory:
        entries = list(islice(directory, 512))
    now = time.time()
    for entry in entries:
        if not re.fullmatch(r"[a-f0-9]{32}\.json(?:\.lock|\.[a-f0-9]{24}\.lock)?", entry.name):
            continue
        try:
            info = entry.stat(follow_symlinks=False)
            age = now - info.st_mtime
            if entry.name.endswith(".lock"):
                if age <= LOCK_MAX_AGE_SECONDS or not stat.S_ISDIR(info.st_mode):
                    continue
                with _try_claim(Path(entry)):
                    pass
            elif age > STATE_MAX_AGE_SECONDS and stat.S_ISREG(info.st_mode):
                # A sibling may have replaced this snapshot since directory enumeration.
                path = Path(entry)
                with _try_claim(Path(f"{path}.lock")) as acquired:
                    if not acquired:
                        continue
                    current = path.lstat()
                    if (stat.S_ISREG(current.st_mode) and os.path.samestat(info, current)
                            and now - current.st_mtime > STATE_MAX_AGE_SECONDS):
                        path.unlink()
        except OSError:
            continue


def _inside_workspace(path: Path, workspace: Path) -> bool:
    try:
        path.relative_to(workspace)
        return True
    except ValueError:
        return False


def _normalize_paths(
    paths: Iterable[str | os.PathLike[str]],
    workspace: Path,
) -> tuple[list[Path], bool]:
    result: list[Path] = []
    deferred: list[Path] = []
    truncated = False
    for raw in paths:
        try:
            candidate = Path(raw).expanduser()
            candidate = (candidate if candidate.is_absolute() else workspace / candidate).resolve()
        except (OSError, TypeError, ValueError):
            continue
        if not _inside_workspace(candidate, workspace):
            continue
        extension = candidate.suffix.lower()
        if extension not in _EDIT_EXTENSIONS:
            continue
        bucket = deferred if extension in _GROWTH_ONLY_EXTENSIONS else result
        if candidate not in bucket:
            if len(bucket) >= MAX_FILES_PER_EDIT:
                truncated = True
                continue
            bucket.append(candidate)
    remaining = MAX_FILES_PER_EDIT - len(result)
    return result + deferred[:remaining], truncated or len(deferred) > remaining


def _read_source(path: Path, workspace: Path, *, max_bytes: int = MAX_FILE_BYTES) -> SourceSnapshot | None:
    try:
        resolved = path.resolve()
        if resolved != path or not _inside_workspace(resolved, workspace) or path.is_symlink():
            return None
        descriptor = os.open(path, os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(descriptor, "rb", buffering=8192) as handle:
            info = os.fstat(handle.fileno())
            if not stat.S_ISREG(info.st_mode) or not 0 <= info.st_size <= max_bytes:
                return None
            raw = _read_bounded(handle, max_bytes, size=info.st_size)
        if len(raw) > max_bytes:
            return None
        source = SourceSnapshot(raw.decode("utf-8", errors="replace"), True)
    except FileNotFoundError:
        source = SourceSnapshot("", False)
    except OSError:
        return None
    try:
        resolved_after = path.resolve()
        if (
            resolved_after != path
            or not _inside_workspace(resolved_after, workspace)
            or path.is_symlink()
        ):
            return None
    except OSError:
        return None
    return source


def _is_helm_template(text: str, path: Path, workspace: Path) -> bool:
    if "{{" not in text:
        return False
    for parent in path.parents:
        if parent == workspace:
            break
        if parent.name == "templates" and (parent.parent / "Chart.yaml").is_file():
            return True
    return False


def _scan_syntax_advice(
    source: SourceSnapshot, extension: str, path: Path, workspace: Path,
) -> tuple[list[Occurrence], tuple[str, ...], ScanIssue | None]:
    text = source.text
    channels = (_SYNTAX_CHANNEL,)
    if extension in _SDK_SYNTAX_TOOLS:
        _, tool = _SDK_SYNTAX_TOOLS[extension]
        scanner, args = _sdk_syntax_findings, (text, path, workspace)
    else:
        channels += (_DUPLICATE_KEY_CHANNEL,)
        if extension in _JSON_EXTENSIONS:
            tool, scanner, args = "JSON parser", _json_findings, (text, path)
        elif extension == ".toml":
            tool, scanner, args = "TOML parser", _toml_findings, (text,)
        elif _is_helm_template(text, path, workspace):
            # Rendered Helm output is YAML. The template source is not.
            return [], (), None
        else:
            tool, scanner, args = "yamllint", _yaml_findings, (text,)
    if not source.exists or (extension == ".rs" and not text.strip()):
        return [], channels, None
    try:
        return scanner(*args), channels, None
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError):
        issue = ScanIssue(f"scanner:{tool}", f"{tool} syntax or key review was unavailable for the edited file.")
        return [], (), issue


def _scan_oxlint(text, path, include_advisory, node_batch, check_tests, result):
    rows, channels, issues = result
    try:
        rows.extend(_node_findings(text, path, include_advisory=include_advisory, batch=node_batch))
        channels.add(_NODE_SECURITY_CHANNEL)
        if include_advisory:
            channels.update((_SYNTAX_CHANNEL, _NODE_CORRECTNESS_CHANNEL))
        if check_tests:
            channels.add(_NODE_TEST_CHANNEL)
    except Exception:
        message = "JavaScript security scanning is unavailable; Oxlint safety rules were not checked."
        if include_advisory:
            message += " JavaScript and TypeScript syntax, error-handling, and Promise rules were also unavailable."
        if check_tests:
            message += " Async test assertions were not checked."
        issues.append(
            ScanIssue(
                "scanner:node-security",
                message,
            )
        )


def _scan_node(text, extension, path, include_advisory, node_batch, state, pending):
    ox = [], set(), []
    lint = partial(_scan_oxlint, text, path, include_advisory, node_batch,
                   include_advisory and _js_test_file(path), ox)
    worker = None
    security = include_advisory and _semgrep_candidate(text)
    # Single-file Oxlint and Semgrep have independent admission limits.
    # Preserve the enclosing deadline, batch ownership and diagnostic order.
    if security and state is not None and node_batch is None and _SCAN_DEADLINE.get() is not None:
        from threading import Thread

        worker = Thread(target=copy_context().run, args=(lint,))
        try:
            worker.start()
        except (RuntimeError, OSError):
            worker = None
    if worker is None:
        lint()

    rows, channels, issues = [], set(), []
    try:
        if include_advisory:
            recovery_native = None
            if pending and security:
                # Brief contention should not launch a standalone process per
                # caller. Reserve time for security if the combined pass fails.
                try:
                    rows.extend(_database_findings(text, extension, state, review=pending))
                    channels.add(_SEMGREP_SECURITY_CHANNEL)
                    channels.update(pending.channels)
                except Exception as error:
                    # If admission failed no native process ran. Otherwise
                    # recover security directly through the standard parser.
                    recovery_native = isinstance(error, _ScanBudgetExpired)
                    issues.append(ScanIssue("scanner:database-node", "Node database and resource review unavailable."))
                pending = None
            if _SEMGREP_SECURITY_CHANNEL not in channels:
                try:
                    rows.extend(_semgrep_security_findings(text, extension, state, recovery_native=recovery_native))
                    channels.add(_SEMGREP_SECURITY_CHANNEL)
                except Exception:
                    issues.append(ScanIssue("scanner:semgrep-security",
                                            "Semgrep security advice is unavailable for a candidate change."))
    finally:
        if worker is not None:
            worker.join()
    ox_rows, ox_channels, ox_issues = ox
    return ox_rows + rows, ox_channels | channels, ox_issues + issues, pending


def _scan_source(
    source: SourceSnapshot,
    extension: str,
    path: Path,
    workspace: Path,
    *,
    include_advisory: bool,
    node_batch=None,
    state: Path | None = None,
) -> ScanResult:
    text = source.text
    rows: list[Occurrence] = []
    channels: set[str] = set()
    issues: list[ScanIssue] = []

    pending = None
    spans = None
    if include_advisory and extension in _DB_OWNERS:
        pending = _review(text, extension, issues, production=not _test_source(path, workspace))
        if pending.channels & {_COST_CHANNEL, _OBJECT_CHANNEL}:
            spans = []
        if not (pending.database or pending.cost or pending.structure):
            channels.update(pending.channels)
            pending = None
    marker_rows = _scan_text(text, extension, spans)
    review_key = _review_key(text, spans) if spans is not None and marker_rows is not None else None
    if marker_rows is None:
        issues.append(
            ScanIssue(
                f"parser:{extension}",
                f"Code marker parsing is unavailable for {extension} source.",
            )
        )
    else:
        rows.extend(marker_rows)
        channels.add("markers")

    if extension in _PYTHON_EXTENSIONS:
        try:
            rows.extend(_python_findings(text, path, include_advisory=include_advisory))
            channels.add(_PYTHON_SECURITY_CHANNEL)
            if include_advisory:
                channels.update((_SYNTAX_CHANNEL, _PYTHON_ASYNC_CHANNEL, _PYTHON_ERROR_CHANNEL,
                                 _PYTHON_CORRECTNESS_CHANNEL))
        except Exception:
            message = "Python security scanning is unavailable; Ruff safety rules were not checked."
            if include_advisory:
                message += " Python syntax, async, error-handling, and test rules were also unavailable."
            issues.append(
                ScanIssue(
                    "scanner:python-security",
                    message,
                )
            )

    if extension in _NODE_EXTENSIONS:
        node_rows, node_channels, node_issues, pending = _scan_node(
            text, extension, path, include_advisory, node_batch, state, pending)
        rows.extend(node_rows)
        channels.update(node_channels)
        issues.extend(node_issues)

    if include_advisory:
        # Resolve small non-candidates on the snapshot already in hand. A later
        # expired web budget should not report an unavailable check for them.
        if (extension in _NODE_EXTENSIONS and len(text) <= _WEB_MAX_BYTES
                and not _web_guides(text, path, workspace)):
            channels.add(_WEB_CHANNEL)
        if extension in _CONFIG_EXTENSIONS or extension in _SDK_SYNTAX_TOOLS:
            findings, syntax_channels, issue = _scan_syntax_advice(source, extension, path, workspace)
            rows.extend(findings)
            channels.update(syntax_channels)
            if issue:
                issues.append(issue)
        channel, findings, issue = _scan_file_advice(text, extension, path, workspace)
        if channel:
            channels.add(channel)
            rows.extend(findings)
        if issue:
            issues.append(issue)

    def review_object(tree):
        if spans is None or "class " not in text or _test_source(path, workspace):
            return
        try:
            lines = text.splitlines()
            for line, label in _quality_module("python_structure").findings(tree):
                rows.append(_occurrence(label, line, "scanner", lines[line - 1],
                                        channel=_OBJECT_CHANNEL, blocking=False))
        except (OSError, ImportError, SyntaxError, RuntimeError, AttributeError):
            issues.append(ScanIssue("scanner:object", "Class structure review unavailable."))

    growth = None
    if include_advisory:
        try:
            growth = _growth_metrics(text, extension, review=review_object)
        except Exception:
            growth = None
    return ScanResult(rows, frozenset(channels), tuple(issues), source.revision, growth,
                      review_key=review_key, pending=pending)


def _python_clone_hint(path, workspace, revision, deadline):
    # Defer optional work until a growth notice is actually due, after
    # releasing the writer. Never retain a source or tree in the callback.
    try:
        if time.monotonic() >= deadline:
            return ""
        source = _read_source(path, workspace)
        if not source or source.revision != revision or "\ufffd" in source.text:
            return ""
        tree = _parse_python(source.text)
        if next(islice(ast.walk(tree), 8192, None), None) is not None or time.monotonic() >= deadline:
            return ""
        pair = _quality_module("python_structure").clone_pair(tree)
        if pair:
            return f"compare matching bodies at {pair[0]}/{pair[1]}"
    except Exception:  # As for optional native inspection, keep size and quality evidence.
        pass
    return ""


def _with_python_pair(scan, source, path, workspace, deadline):
    growth = scan.growth
    if (not growth or not growth.functions or len(growth.functions) < 2
            or len(source.text) > 128_000 or time.monotonic() >= deadline or _test_source(path, workspace)
            or None in growth.functions.values()):
        return scan
    if growth.lines <= FILE_LENGTH_THRESHOLD and not any(
            row.lines > FUNCTION_LIMITS["Python function"] for row in growth.functions.values()):
        return scan
    return scan._replace(inspect=partial(_python_clone_hint, path, workspace, scan.revision, deadline))


def _read_scan(
    path: Path,
    workspace: Path,
    *,
    include_advisory: bool,
    deadline: float | None = None,
    node_batch=None,
    after_edit=False,
    state: Path | None = None,
) -> ScanResult:
    if deadline is not None and time.monotonic() >= deadline:
        return ScanResult([], frozenset(), (ScanIssue(
            "boundary:scan-budget", "The edit reached its code-quality scan time budget.",
        ),), None)
    source = _read_source(path, workspace)
    if source is None:
        return ScanResult(
            [],
            frozenset(),
            (
                ScanIssue(
                    "boundary:file-inspection",
                    "At least one changed file could not be inspected within the workspace boundary.",
                ),
            ),
            None,
        )
    token = _SCAN_DEADLINE.set(deadline)
    try:
        scan = _scan_source(
            source, path.suffix.lower(), path, workspace, include_advisory=include_advisory,
            state=state, node_batch=node_batch,
        )
        if after_edit and path.suffix.lower() == ".py" and deadline is not None:
            return _with_python_pair(scan, source, path, workspace, deadline)
        return scan
    finally:
        _SCAN_DEADLINE.reset(token)


def _revision_matches(path: Path, workspace: Path, revision: str | None) -> bool:
    if revision is None:
        return False
    source = _read_source(path, workspace)
    return source is not None and source.revision == revision


def _add_database_advice(scans, workspace, deadline, state):
    # Finish core checks for every file before waiting for a shared scan slot.
    token = _SCAN_DEADLINE.set(deadline)
    try:
        for path, scan in scans.items():
            extension = path.suffix.lower()
            if scan.pending is None or scan.revision is None:
                continue
            try:
                if time.monotonic() >= deadline:
                    raise _ScanBudgetExpired("database review has no remaining edit budget")
                source = _read_source(path, workspace)
                if source is None or source.revision != scan.revision:
                    raise ValueError("review snapshot changed after core scanning")
                rows = _database_findings(source.text, extension, state, review=scan.pending)
                scans[path] = scan._replace(rows=scan.rows + rows, channels=scan.channels | scan.pending.channels,
                                            pending=None)
            except (OSError, ValueError, ImportError, SyntaxError, AttributeError, RecursionError,
                    TypeError, KeyError, RuntimeError, subprocess.SubprocessError):
                owner = _DB_OWNERS[extension]
                key = "semgrep-go" if owner == "go" else f"database-{owner}"
                message = ("Semgrep Go database and lock review unavailable." if owner == "go"
                           else f"DB and resource review unavailable for {extension}.")
                issue = ScanIssue(f"scanner:{key}", message)
                scans[path] = scan._replace(issues=scan.issues + (issue,))
            finally:
                if len(scans) > 1 and extension == ".py" and (parse := _PYTHON_PARSER.get()):
                    parse.cache_clear()
    finally:
        _SCAN_DEADLINE.reset(token)


@contextmanager
def _python_parses():
    # Keep one exact parse for this operation. Batches evict it between files.
    parse = lru_cache(maxsize=1)(ast.parse)
    token = _PYTHON_PARSER.set(parse)
    try:
        yield
    finally:
        _PYTHON_PARSER.reset(token)
        parse.cache_clear()


def _read_edit_scans(paths: Iterable[Path], workspace: Path, deadline: float,
                     state: Path | None = None, *, after_edit=False) -> dict[Path, ScanResult]:
    paths = list(paths)
    single = len(paths) == 1 and _DB_OWNERS.get(paths[0].suffix.lower()) not in (None, "python")
    group = 2 <= len(paths) <= 8 and all(p.suffix.lower() in _NODE_EXTENSIONS for p in paths)
    if state is not None and (single or group):
        token = _PEER_SCOPE.set(_ScanScope(state, workspace, after_edit, group))
        try:
            return _scan_edits(paths, workspace, deadline, state, after_edit)
        finally:
            _PEER_SCOPE.reset(token)
    if _PYTHON_PARSER.get() is not None or not any(path.suffix.lower() in _PYTHON_EXTENSIONS for path in paths):
        return _scan_edits(paths, workspace, deadline, state, after_edit)
    with _python_parses():
        return _scan_edits(paths, workspace, deadline, state, after_edit)


def _scan_edits(paths, workspace, deadline, state, after_edit):
    # State serialization sorts paths. Keep growth-only files behind established checks on both passes.
    scans = {}
    deferred = []
    batch = None
    if len(paths) > 1:
        nodes = {p: _js_test_file(p) for p in paths if p.suffix.lower() in _NODE_EXTENSIONS}
        batch = _scan_batch(nodes, workspace, deadline)
    for path in paths:
        if path.suffix.lower() in _GROWTH_ONLY_EXTENSIONS:
            deferred.append(path)
        else:
            scans[path] = _read_scan(path, workspace, include_advisory=True, deadline=deadline,
                                     state=state, node_batch=batch, after_edit=after_edit)
            if len(paths) > 1 and path.suffix.lower() in _PYTHON_EXTENSIONS:
                _PYTHON_PARSER.get().cache_clear()
    web_deadline = min(deadline, time.monotonic() + _WEB_SCAN_BUDGET_SECONDS)
    token = _SCAN_DEADLINE.set(web_deadline)
    try:
        for path, scan in scans.items():
            if _WEB_CHANNEL in scan.channels or path.suffix.lower() not in _WEB_EXTENSIONS or scan.revision is None:
                continue
            try:
                if time.monotonic() >= web_deadline:
                    raise _ScanBudgetExpired("web review has no remaining edit budget")
                source = _read_source(path, workspace)
                if source is None or source.revision != scan.revision:
                    raise ValueError("web review snapshot changed after core scanning")
                rows = _modern_web_findings(source.text, path, workspace)
                scans[path] = scan._replace(rows=scan.rows + rows, channels=scan.channels | {_WEB_CHANNEL})
            except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError) as error:
                message = "Modern web review was unavailable for the edited file"
                if isinstance(error, (_ScanBudgetExpired, subprocess.TimeoutExpired)):
                    message += " because the scan time budget expired"
                issue = ScanIssue("scanner:modern-web", message + ".")
                scans[path] = scan._replace(issues=scan.issues + (issue,))
    finally:
        _SCAN_DEADLINE.reset(token)
    for path in deferred:
        scans[path] = _read_scan(path, workspace, include_advisory=True, deadline=deadline, state=state)
    _add_database_advice(scans, workspace, deadline, state)
    for path, scan in scans.items():
        if _OBJECT_CHANNEL not in scan.channels:
            continue
        if (_test_source(path, workspace) or any(row.channel == _SYNTAX_CHANNEL for row in scan.rows)
                or any(issue.key == "scanner:object" for issue in scan.issues)
                or path.suffix.lower() == ".py" and (scan.growth is None or scan.growth.functions is None)):
            scans[path] = scan._replace(rows=[row for row in scan.rows if row.channel != _OBJECT_CHANNEL],
                                        channels=scan.channels - {_OBJECT_CHANNEL})
    _add_native_growth(scans, workspace, deadline, after_edit=after_edit)
    return scans


def _serialize_counts(rows: list[Occurrence]) -> dict[str, dict[str, object]]:
    counts = Counter(row.fingerprint for row in rows)
    by_key = {row.fingerprint: row for row in rows}
    return {
        key: {
            "label": by_key[key].label,
            "count": count,
            "channel": by_key[key].channel,
            "blocking": by_key[key].blocking,
        }
        for key, count in counts.items()
    }


def _deserialize_counts(value: object) -> dict[str, tuple[str, int, str, bool]]:
    if not isinstance(value, dict):
        raise ValueError("invalid snapshot counts")
    result: dict[str, tuple[str, int, str, bool]] = {}
    for key, record in value.items():
        if not isinstance(key, str) or not isinstance(record, dict):
            raise ValueError("invalid snapshot finding")
        label = record.get("label")
        count = record.get("count")
        channel = record.get("channel", "markers")
        blocking = record.get("blocking", True)
        if (
            not isinstance(label, str)
            or not isinstance(count, int)
            or count < 0
            or not isinstance(channel, str)
            or not channel
            or not isinstance(blocking, bool)
        ):
            raise ValueError("invalid snapshot finding data")
        result[key] = (label, count, channel, blocking)
    return result


def _display_path(path: Path, workspace: Path) -> str:
    try:
        return str(path.relative_to(workspace))
    except ValueError:
        return path.name


def _bounded_row(value: str, limit: int = MAX_ROW_CHARS) -> str:
    value = "".join(char if char.isprintable() else "?" for char in value)
    if len(value) <= limit:
        return value
    if limit < 5:
        return value[:max(0, limit)]
    # Preserve both the directory prefix and the file/line/diagnostic suffix.
    half = (limit - 3) // 2
    return value[:half] + " … " + value[-half:]


def _unavailable(stage: str) -> QualityResult:
    return QualityResult(
        advisory=(
            f"Code-quality protection unavailable during {stage}. "
            "No block or clean result. Verify the changed code directly."
        )
    )


def _claim_issues(state: dict[str, object], issues: Iterable[ScanIssue]) -> list[str]:
    notices = state.get("notices")
    if not isinstance(notices, dict):
        raise ValueError("invalid notice state")
    claimed: list[str] = []
    for issue in issues:
        if issue.key in notices:
            continue
        notices[issue.key] = time.time()
        claimed.append(issue.message)
    return claimed


def _issue_advisory(messages: Iterable[str]) -> str | None:
    unique = list(dict.fromkeys(messages))
    if not unique:
        return None
    shown = unique[:MAX_MESSAGE_ROWS]
    body = "\n".join(f"  - {message}" for message in shown)
    if len(unique) > MAX_MESSAGE_ROWS:
        body += f"\n  - … {len(unique) - MAX_MESSAGE_ROWS} more unavailable checks"
    return "Code-quality protection unavailable (non-blocking), verify directly:\n" + body


def _join_notes(*notes: str | None) -> str | None:
    sections = list(dict.fromkeys(section for note in notes if note for section in note.split("\n\n") if section))
    if not sections:
        return None
    available = MAX_ADVISORY_CHARS - 2 * (len(sections) - 1)
    if sum(map(len, sections)) <= available:
        return "\n\n".join(sections)
    limits = {}
    for section in sorted(sections, key=len):
        limit = min(len(section), available // (len(sections) - len(limits)))
        limits[section] = limit
        available -= limit
    compact = []
    for section in sections:
        limit = limits[section]
        if len(section) <= limit:
            compact.append(section)
            continue
        lines = section.splitlines()
        rows = [line for line in lines[1:] if line.startswith("  - ")]
        if not rows:
            compact.append(_bounded_row(section, limit))
            continue
        heading = lines[0]
        findings = heading + "\n" + "\n".join(rows)
        if len(findings) <= limit:
            compact.append(findings)
            continue
        marker = "\n  - … more findings" if len(rows) > 1 else ""
        # Keep decision boundaries intact even when all five channels compete.
        if len(heading) + len(marker) + 32 > limit:
            heading = heading.replace(" · keep assertions visible", "").replace(" (non-blocking), verify", ", verify")
            if marker:
                marker = " …"
        heading = _bounded_row(heading, max(0, limit - len(marker) - 24))
        row_limit = limit - len(heading) - len(marker) - 1
        first = _bounded_row(rows[0], row_limit)
        compact.append(heading + "\n" + first + marker)
    return "\n\n".join(compact)


def _prune_pending(state: dict[str, object]) -> bool:
    pending = state.get("pending")
    if not isinstance(pending, dict):
        raise ValueError("invalid pending state")
    cutoff = time.time() - PENDING_MAX_AGE_SECONDS
    notices = state["notices"]
    operations = [
        key for key, timestamp in notices.items()
        if key.startswith("operation:") and isinstance(timestamp, (int, float))
    ]
    for key in operations:
        if notices[key] < cutoff:
            del notices[key]
    operations = [key for key in operations if key in notices]
    for key in sorted(operations, key=notices.get)[:-MAX_COMPLETED_OPERATIONS]:
        del notices[key]
    removed = False
    for key, value in list(pending.items()):
        created = value.get("created") if isinstance(value, dict) else None
        if not isinstance(created, (int, float)) or created < cutoff:
            del pending[key]
            removed = True
    return removed


def _module_candidates(path: Path):
    # Check only alternative entrypoints with the same import stem.
    suffix = path.suffix
    if suffix in _NODE_EXTENSIONS:
        for js, ts in ((".mjs", ".mts"), (".cjs", ".cts")):
            if suffix in (js, ts):
                yield path.with_suffix(ts if suffix == js else js)
                return
        entry, extensions = "index", (".ts", ".tsx", ".js", ".jsx")
        for ext in extensions:
            if ext != suffix:
                yield path.with_suffix(ext)
    elif suffix in {".rs", ".py"}:
        entry, extensions = ("mod" if suffix == ".rs" else "__init__"), (suffix,)
    else:
        return
    for ext in extensions:
        if path.stem != entry:
            yield path.with_suffix("") / (entry + ext)
        elif path.parent.name:
            yield path.parent.with_name(path.parent.name + ext)


def _reuse_advice(snapshots, workspace, deadline):
    remaining = 32
    for raw, snapshot in snapshots.items():
        if snapshot.get("revision") != "missing":
            continue
        path = Path(raw)
        for candidate in _module_candidates(path):
            if remaining <= 0 or time.monotonic() >= deadline:
                return None
            if candidate == path or not _inside_workspace(candidate, workspace):
                continue
            remaining -= 1
            try:
                if candidate.resolve() != candidate or not stat.S_ISREG(candidate.lstat().st_mode):
                    continue
            except (OSError, RuntimeError):
                continue
            pair = f"{path.relative_to(workspace)} and {candidate.relative_to(workspace)}"
            return "Check imports for reuse or shadowing before adding a module:\n  - " + _bounded_row(pair)
    return None


def capture_before(
    scope_id: str,
    workspace_root: str | os.PathLike[str],
    operation_id: str,
    paths: Iterable[str | os.PathLike[str]],
    *,
    state_namespace: str = "mainframe",
    state_root: str | os.PathLike[str] | None = None,
) -> QualityResult:
    """Capture finding fingerprints immediately before one file-edit operation."""
    try:
        scope = _require_identity(scope_id, "scope_id")
        operation = _require_identity(operation_id, "operation_id")
        namespace = _require_identity(state_namespace, "state_namespace")
        workspace = _workspace(workspace_root)
        path = _state_path(scope, workspace, namespace, state_root)
        operation_key = _state_key(operation)
        _ensure_private_directory(path.parent)
        # Atomic replacement permits a read-only replay check before expensive scans.
        if path.is_file():
            previous, _ = _load(path)
            _prune_pending(previous)
            if operation_key in previous["pending"] or "operation:" + operation_key in previous["notices"]:
                return QualityResult()
        selected, truncated = _normalize_paths(paths, workspace)
        deadline = time.monotonic() + SCAN_BUDGET_SECONDS
        snapshots: dict[str, object] = {}
        issues: list[ScanIssue] = []
        if truncated:
            issues.append(
                ScanIssue(
                    "boundary:path-limit",
                    "The edit named more code paths than one bounded hook pass can inspect.",
                )
            )
        for selected_path, scan in _read_edit_scans(selected, workspace, deadline, path.parent).items():
            issues.extend(scan.issues)
            snapshots[str(selected_path)] = {
                "available": scan.revision is not None,
                "channels": sorted(scan.channels),
                "counts": _serialize_counts(scan.rows),
                "growth": _serialize_growth(scan.growth),
                "review_key": scan.review_key,
                "revision": scan.revision,
            }

        with _locked(path):
            state, recovered = _load(path)
            _prune_pending(state)
            pending = state["pending"]
            if operation_key in pending or "operation:" + operation_key in state["notices"]:
                return QualityResult()
            claimed = _claim_issues(state, issues)
            pending[operation_key] = {"created": time.time(), "paths": snapshots}
            _save(path, state)
        _cleanup_stale(path.parent)
        note = _join_notes(
            _issue_advisory(claimed), _reuse_advice(snapshots, workspace, deadline),
            _unavailable("before-edit capture").advisory if recovered else None,
        )
        return QualityResult(advisory=note)
    except Exception:
        return _unavailable("before-edit capture")


def _active_records(state: dict[str, object]) -> dict[str, dict[str, dict[str, object]]]:
    findings = state.get("findings")
    if not isinstance(findings, dict):
        raise ValueError("invalid finding state")
    return findings


def _revalidate_path(
    active: dict[str, dict[str, dict[str, object]]],
    path: Path,
    scan: ScanResult,
) -> bool:
    records = active.get(str(path))
    if not records:
        return False
    counts = Counter(row.fingerprint for row in scan.rows)
    revalidation_channels = scan.revalidation_channels
    unavailable = False
    for fingerprint, record in list(records.items()):
        baseline = record.get("baseline") if isinstance(record, dict) else None
        channel = record.get("channel", "markers") if isinstance(record, dict) else None
        if not isinstance(channel, str) or channel not in revalidation_channels:
            unavailable = True
            continue
        if not isinstance(baseline, int) or counts.get(fingerprint, 0) <= baseline:
            del records[fingerprint]
    if not records:
        active.pop(str(path), None)
    return unavailable


def _bounded_locations(locations: list[str]) -> str:
    body = "\n".join(f"  - {_bounded_row(location)}" for location in locations[:MAX_MESSAGE_ROWS])
    if len(locations) > MAX_MESSAGE_ROWS:
        body += f"\n  - … {len(locations) - MAX_MESSAGE_ROWS} more"
    return body


def _added_occurrences(rows, baseline):
    if not baseline:
        return rows
    # Counts prove an increase, not which identical occurrence is new.
    return [row._replace(line=None, label=row.label + " (new duplicate, check diff)") for row in rows[baseline:]]


def _finding_location(path, row, workspace):
    location = _display_path(path, workspace)
    if row.line is not None:
        location += f":{row.line}"
    return f"{location} — {row.label}"


def _advisory(rows: list[tuple[Path, Occurrence]], workspace: Path) -> str:
    locations = [_finding_location(path, row, workspace) for path, row in rows]
    return "Code quality — fix and verify new findings:\n" + _bounded_locations(locations)


def _review_advisory(rows: list[tuple[Path, Occurrence]], workspace: Path) -> str:
    locations = []
    grouped = {}
    groupable = {_GO_READ_CHANNEL, _GO_HOLD_CHANNEL, _DB_CHANNEL, _COST_CHANNEL, _ACCESS_CHANNEL, _FRONT_CHANNEL}
    for path, row in rows:
        if row.line is not None and row.channel in groupable:
            grouped.setdefault((path, row.label), set()).add(row.line)
        else:
            locations.append(_finding_location(path, row, workspace))
    for (path, label), lines in grouped.items():
        numbers = ",".join(map(str, sorted(lines)[:MAX_MESSAGE_ROWS]))
        if len(lines) > MAX_MESSAGE_ROWS:
            numbers += f" (+{len(lines) - MAX_MESSAGE_ROWS})"
        locations.append(f"{_display_path(path, workspace)}:{numbers} — {label}")
    body = _bounded_locations(locations)
    if any(row.channel != _SEMGREP_SECURITY_CHANNEL for _, row in rows):
        return (
            "Code review advice (non-blocking):\n"
            + body
            + "\nReview the affected line or configuration."
        )
    return (
        "Security review advice (non-blocking):\n"
        + body
        + "\nReview the affected trust boundary in context."
    )


def _test_source(path: Path, workspace: Path) -> bool:
    relative = Path(_display_path(path, workspace))
    stem = relative.stem
    return (any(part.lower() in {"test", "tests", "__tests__", "spec", "specs"}
                for part in relative.parts[:-1])
            or stem.lower().startswith(("test_", "test-"))
            or stem.lower().endswith(("_test", "_spec", ".test", ".spec", "-test"))
            or stem.endswith(("Test", "Tests", "Spec")))


def _structure_hint(path, workspace, revision, deadline, transport, binary, lang):
    # Only the first reported path, after unlocking. Never displace core checks.
    if time.monotonic() >= deadline:
        return ""
    token = _SCAN_DEADLINE.set(min(deadline, time.monotonic() + 0.2))
    try:
        source = _read_source(path, workspace, max_bytes=transport.MAX_SOURCE)
        if not source or source.revision != revision:
            return ""
        hints = transport.structure(binary, lang, source.text, run=_run_scanner)
        tips = {}
        for kind, a, b in hints or ():
            label = "compare matching bodies" if kind == "clone" else "check groups for shared state"
            tips.setdefault(kind, f"{label} at {a}/{b}")
        return " · ".join(tips.values())
    except Exception:  # Older transports and timeouts must preserve the size review.
        return ""
    finally:
        _SCAN_DEADLINE.reset(token)


def _growth_advisory(rows: list[GrowthFinding], workspace: Path, hint: str = "") -> str:
    locations: list[str] = []
    for i, row in enumerate(rows):
        # The context compactor may retain only one row. Put related deltas
        # on opposite sides of the path so middle elision preserves both.
        if row.kind == "file" and i + 1 < len(rows) and rows[i + 1].path == row.path:
            continue
        binding = "CSS rule" if row.kind == "CSS rule" else f"`{row.name}`"
        if row.name and i and rows[i - 1].kind == "file" and rows[i - 1].path == row.path:
            file = rows[i - 1]
            locations.append(f"file {file.before} -> {file.after} · {_display_path(row.path, workspace)}:"
                             f"{row.line} · {binding} {row.before} -> {row.after}")
            continue
        path = _display_path(row.path, workspace)
        limit = FILE_LENGTH_THRESHOLD if row.kind == "file" else FUNCTION_LIMITS[row.kind]
        if row.name:
            path += f":{row.line}"
            if row.kind != "CSS rule":
                path += f" {binding}"
        change = (f"crossed {limit} lines" if row.before <= limit
                  else f"grew by {row.after - row.before} lines")
        locations.append(f"{row.kind}: {path} {change} ({row.before} -> {row.after})")
    if hint:
        locations.insert(1, hint)
    types = {row.path.suffix.lower() for row in rows}
    special = _SHELL_EXTENSIONS | {".css"}
    tests = {row.path for row in rows if _test_source(row.path, workspace)}
    advice = []
    if any(row.path not in tests and row.path.suffix.lower() not in special for row in rows):
        advice.append("Trace callers. Reuse an existing owner or separate independent responsibilities.")
    heading = "Code structure review (no forced split)"
    if tests:
        heading += " · keep assertions visible"
        advice.append("Group tests by behavior and isolate fixtures.")
    if ".css" in types:
        advice.append("Reuse styles. Preserve cascade, scope and specificity.")
    if types & _SHELL_EXTENSIONS:
        advice.append("Separate shell steps carefully. Preserve quoting, exit status and traps.")
    return heading + ":\n" + _bounded_locations(locations) + "\n" + " ".join(advice)


def record_after(
    scope_id: str,
    workspace_root: str | os.PathLike[str],
    operation_id: str,
    *,
    succeeded: bool = True,
    verify_edit: Callable[[Path, str, SourceSnapshot], bool] | None = None,
    state_namespace: str = "mainframe",
    state_root: str | os.PathLike[str] | None = None,
) -> QualityResult:
    """Consume one pre-edit snapshot and record only newly introduced findings."""
    try:
        scope = _require_identity(scope_id, "scope_id")
        operation = _require_identity(operation_id, "operation_id")
        namespace = _require_identity(state_namespace, "state_namespace")
        workspace = _workspace(workspace_root)
        path = _state_path(scope, workspace, namespace, state_root)

        _ensure_private_directory(path.parent)
        operation_key = _state_key(operation)
        with _try_claim(Path(f"{path}.{operation_key}.lock")) as acquired:
            if not acquired:
                return QualityResult()
            return _finish_edit(path, workspace, operation_key, succeeded, verify_edit)
    except Exception:
        return _unavailable("after-edit verification")


@_python_parses()
def _finish_edit(path, workspace, operation_key, succeeded, verify_edit):
    with _locked(path):
        state, recovered_before = _load(path)
        expired_before = _prune_pending(state)
        pending = state["pending"]
        assert isinstance(pending, dict)
        notice_key = "operation:" + operation_key
        if notice_key in state["notices"]:
            return QualityResult()
        snapshot = pending.get(operation_key)
        if not succeeded or not isinstance(snapshot, dict) or not isinstance(snapshot.get("paths"), dict):
            _claim_issues(state, [ScanIssue(notice_key, "")])
            pending.pop(operation_key, None)
        if not succeeded:
            _save(path, state)
            if recovered_before or expired_before:
                return _unavailable("after-edit verification")
            return QualityResult()
        if not isinstance(snapshot, dict) or not isinstance(snapshot.get("paths"), dict):
            claimed = _claim_issues(state, [ScanIssue(
                "boundary:missing-snapshot",
                "An edit could not be paired with its before snapshot.",
            )])
            _save(path, state)
            return QualityResult(advisory=_issue_advisory(claimed))

    before_records: dict[Path, dict[str, object]] = {}
    issues: list[ScanIssue] = []
    deadline = time.monotonic() + SCAN_BUDGET_SECONDS
    for raw_path, before_record in snapshot["paths"].items():
        if not isinstance(raw_path, str) or not isinstance(before_record, dict):
            issues.append(
                ScanIssue(
                    "boundary:snapshot",
                    "At least one before-edit snapshot had an invalid shape.",
                )
            )
            continue
        file_path = Path(raw_path)
        if not _inside_workspace(file_path, workspace):
            issues.append(
                ScanIssue(
                    "boundary:workspace",
                    "At least one changed path was outside the active workspace.",
                )
            )
            continue
        if verify_edit is not None:
            source = _read_source(file_path, workspace)
            try:
                verified = source and verify_edit(file_path, before_record.get("revision"), source)
            except (OSError, ValueError, TypeError, UnicodeError):
                verified = False
            if not verified:
                issues.append(ScanIssue("boundary:edit-attribution",
                                        "Cannot isolate this edit. Review the affected diff directly."))
                continue
            before_record = {**before_record, "verified": source.revision}
        before_records[file_path] = before_record
    scanned = _read_edit_scans(before_records, workspace, deadline, path.parent, after_edit=True)
    issues.extend(issue for scan in scanned.values() for issue in scan.issues)

    new_rows: list[tuple[Path, Occurrence]] = []
    growth_rows: list[GrowthFinding] = []
    unavailable = False
    with _locked(path):
        state, recovered_after = _load(path)
        expired_after = _prune_pending(state)
        # Finish only the snapshot we scanned. A timeout before this save leaves
        # it retryable. Concurrent duplicate deliveries cannot publish twice.
        if notice_key in state["notices"] or state["pending"].get(operation_key) != snapshot:
            return QualityResult()
        state["pending"].pop(operation_key)
        _claim_issues(state, [ScanIssue(notice_key, "")])
        active = _active_records(state)
        growth = _growth_history(state)
        for file_path, scan in scanned.items():
            before_record = before_records[file_path]
            if (scan.revision is None or before_record.get("verified", scan.revision) != scan.revision
                    or not _revision_matches(file_path, workspace, scan.revision)):
                issues.append(
                    ScanIssue(
                        "boundary:file-revision",
                        "A changed file moved again before its scan result could be attributed.",
                    )
                )
                unavailable = True
                continue

            growth_rows.extend(_growth_findings(file_path, before_record, scan, growth, snapshot["created"]))
            unavailable = _revalidate_path(active, file_path, scan) or unavailable
            raw_channels = before_record.get("channels", ["markers"])
            if not isinstance(raw_channels, list) or any(
                not isinstance(channel, str) for channel in raw_channels
            ):
                issues.append(
                    ScanIssue(
                        "boundary:snapshot-channels",
                        "At least one before-edit snapshot had invalid scanner metadata.",
                    )
                )
                unavailable = True
                continue
            before_channels = set(raw_channels)
            common_channels = before_channels.intersection(scan.channels)
            if scan.review_key and scan.review_key == before_record.get("review_key"):
                common_channels.difference_update((_COST_CHANNEL, _OBJECT_CHANNEL, _ACCESS_CHANNEL, _FRONT_CHANNEL))
            if before_record.get("available") is not True:
                common_channels.clear()

            before = _deserialize_counts(before_record.get("counts", {}))
            current_rows = [
                row for row in scan.rows if row.channel in common_channels
            ]
            after_counts = Counter(row.fingerprint for row in current_rows)
            rows_by_fingerprint: dict[str, list[Occurrence]] = {}
            for row in current_rows:
                rows_by_fingerprint.setdefault(row.fingerprint, []).append(row)
            records = active.setdefault(str(file_path), {})
            # Carry attribution only through a continuous chain of this scope's edits.
            for record in records.values():
                if record.get("revision") and record["revision"] == before_record.get("revision"):
                    record["revision"] = scan.revision
            for fingerprint, current_count in after_counts.items():
                representative = rows_by_fingerprint[fingerprint][0]
                before_data = before.get(
                    fingerprint,
                    (
                        representative.label,
                        0,
                        representative.channel,
                        representative.blocking,
                    ),
                )
                label, before_count, before_channel, before_blocking = before_data
                if before_channel != representative.channel:
                    before_count = 0
                if current_count <= before_count or records.get(fingerprint, {}).get("revision") == scan.revision:
                    continue
                added_rows = _added_occurrences(rows_by_fingerprint[fingerprint], before_count)
                new_rows.extend((file_path, row) for row in added_rows)
                if representative.blocking and before_blocking:
                    records[fingerprint] = {
                        "label": label,
                        "baseline": before_count,
                        "revision": scan.revision,
                        "channel": representative.channel,
                    }
            if not records:
                active.pop(str(file_path), None)

        if growth:
            newest = sorted(growth.items(), key=lambda item: item[1]["updated"])
            state["growth"] = dict(newest[-MAX_GROWTH_PATHS:])
        else:
            state.pop("growth", None)
        claimed = _claim_issues(state, issues)
        _save(path, state)

    _cleanup_stale(path.parent)
    blocking_rows = [item for item in new_rows if item[1].blocking]
    review_rows = [item for item in new_rows if not item[1].blocking]
    inspect = scanned[growth_rows[0].path].inspect if growth_rows else None
    note = _join_notes(
        _advisory(blocking_rows, workspace) if blocking_rows else None,
        _review_advisory(review_rows, workspace) if review_rows else None,
        _growth_advisory(growth_rows, workspace, inspect() if inspect else "") if growth_rows else None,
        _issue_advisory(claimed),
        _unavailable("after-edit verification").advisory
        if recovered_before or recovered_after or expired_before or expired_after or unavailable else None,
    )
    return QualityResult(advisory=note)


def _current_unresolved(
    active: dict[str, dict[str, dict[str, object]]],
    workspace: Path,
    scans: dict[str, ScanResult],
) -> tuple[list[tuple[Path, Occurrence]], list[ScanIssue]]:
    unresolved: list[tuple[Path, Occurrence]] = []
    issues: list[ScanIssue] = []
    for raw_path in list(active):
        path = Path(raw_path)
        if not _inside_workspace(path, workspace):
            active.pop(raw_path, None)
            issues.append(
                ScanIssue(
                    "boundary:stored-workspace",
                    "Stored finding state referenced a path outside the active workspace.",
                )
            )
            continue
        scan = scans.get(raw_path)
        if scan is None:
            issues.append(
                ScanIssue(
                    "boundary:late-finding",
                    "Finding state changed while completion verification was running.",
                )
            )
            continue
        if not _revision_matches(path, workspace, scan.revision):
            issues.append(
                ScanIssue(
                    "boundary:completion-revision",
                    "A tracked file changed while completion verification was running.",
                )
            )
            continue
        if _revalidate_path(active, path, scan):
            issues.append(
                ScanIssue(
                    "boundary:revalidation-channel",
                    "At least one attributed finding could not be revalidated by its scanner.",
                )
            )
        records = active.get(raw_path, {})
        revalidation_channels = scan.revalidation_channels
        by_fingerprint: dict[str, list[Occurrence]] = {}
        for row in scan.rows:
            by_fingerprint.setdefault(row.fingerprint, []).append(row)
        for fingerprint, record in records.items():
            baseline = record.get("baseline") if isinstance(record, dict) else None
            channel = record.get("channel", "markers") if isinstance(record, dict) else None
            if not isinstance(channel, str) or channel not in revalidation_channels:
                continue
            if not isinstance(baseline, int) or baseline < 0:
                issues.append(
                    ScanIssue(
                        "boundary:finding-state",
                        "At least one attributed finding had invalid temporary state.",
                    )
                )
                continue
            if record.get("revision") != scan.revision:
                issues.append(ScanIssue("boundary:changed-owner",
                                        "File changed outside this edit chain. Check finding attribution."))
                continue
            unresolved.extend(
                (path, row)
                for row in _added_occurrences(by_fingerprint.get(fingerprint, []), baseline)
            )
    return unresolved, issues


def _block(rows: list[tuple[Path, Occurrence]], workspace: Path) -> str:
    count = len(rows)
    heading = (
        f"Completion blocked: {count} unfinished, suppressed, or security-sensitive code finding"
        f"{'s' if count != 1 else ''} introduced in this execution scope.\n"
        "Complete or secure the underlying implementation and run verification. "
        "Do not remove a marker or suppress a diagnostic to hide required work.\n"
    )
    shown = rows[:MAX_MESSAGE_ROWS]
    more = f"\n  - … {count - len(shown)} more" if count > len(shown) else ""
    row_limit = min(
        MAX_ROW_CHARS,
        (MAX_COMPLETION_CHARS - len(heading) - len(more)) // max(1, len(shown)) - 5,
    )
    body = "\n".join(
        "  - " + _bounded_row(_finding_location(path, row, workspace), row_limit)
        for path, row in shown
    )
    return heading + body + more


def check_completion(
    scope_id: str,
    workspace_root: str | os.PathLike[str],
    *,
    state_namespace: str = "mainframe",
    state_root: str | os.PathLike[str] | None = None,
) -> QualityResult:
    """Revalidate attributed findings and return a positive completion block."""
    try:
        scope = _require_identity(scope_id, "scope_id")
        namespace = _require_identity(state_namespace, "state_namespace")
        workspace = _workspace(workspace_root)
        path = _state_path(scope, workspace, namespace, state_root)
        with _locked(path):
            state, recovered_before = _load(path)
            notice_count = len(state["notices"])
            expired_before = _prune_pending(state)
            pending = state.get("pending")
            incomplete_edits = bool(pending)
            # A completion callback can overlap another operation in the same
            # scope. Only its matching post event or expiry owns that snapshot.
            active = _active_records(state)
            paths = list(active)
            unchanged = (not recovered_before and not expired_before and not paths and not incomplete_edits
                         and len(state["notices"]) == notice_count)
            _save(path, state, unchanged=unchanged)

        if not paths and not incomplete_edits:
            # Nothing needs out-of-lock revalidation. Keep receipt expiry,
            # recovery and stale cleanup, without re-locking and fsyncing twice.
            _cleanup_stale(path.parent)
            return _unavailable("completion verification") if recovered_before or expired_before else QualityResult()

        scans: dict[str, ScanResult] = {}
        issues: list[ScanIssue] = []
        deadline = time.monotonic() + SCAN_BUDGET_SECONDS
        if incomplete_edits:
            issues.append(
                ScanIssue(
                    "boundary:incomplete-edit",
                    "An edit has no matching post event yet; its snapshot remains available for attribution.",
                )
            )
        for raw_path in paths:
            candidate = Path(raw_path)
            scan = _read_scan(candidate, workspace, include_advisory=False, deadline=deadline)
            scans[raw_path] = scan
            issues.extend(scan.issues)

        with _locked(path):
            state, recovered_after = _load(path)
            expired_after = _prune_pending(state)
            active = _active_records(state)
            rows, state_issues = _current_unresolved(active, workspace, scans)
            issues.extend(state_issues)
            claimed = _claim_issues(state, issues)
            _save(path, state)
        _cleanup_stale(path.parent)
        if rows:
            reason = _block(rows, workspace)
            issue_note = _issue_advisory(claimed)
            if issue_note:
                reason += "\n" + issue_note
            return QualityResult(block_reason=reason)
        note = _join_notes(_issue_advisory(claimed))
        if recovered_before or recovered_after or expired_before or expired_after:
            note = _join_notes(note, _unavailable("completion verification").advisory)
        return QualityResult(advisory=note)
    except Exception:
        return _unavailable("completion verification")


__all__ = [
    "CODE_EXTENSIONS",
    "Occurrence",
    "QualityResult",
    "capture_before",
    "check_completion",
    "record_after",
    "scan_text",
]
