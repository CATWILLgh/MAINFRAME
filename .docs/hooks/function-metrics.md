# Function growth measurement

Keep the [growth policy](../../hooks/README.md#adapt-mainframe-code-quality)
in the shared hook. The native boundary supplies named spans. Evaluate each
added dialect for identity rules, failure cases and cost.

## Choice for Go

- [Tree-sitter](https://tree-sitter.github.io/tree-sitter/) lets the existing
  Rust CLI link selected grammars. The [Go grammar](https://github.com/tree-sitter/tree-sitter-go/blob/master/grammar.js)
  accepts top-level snippets. Require file structure and respect syntax
  diagnostics. Each new grammar needs its own review and fixtures.
- [go/parser](https://pkg.go.dev/go/parser) provides an independent reference.
  It was faster on the larger files below. Shipping a separate Go program
  adds a second executable, build and verification path for one language.
- The [published rust-code-analysis language list](https://docs.rs/rust-code-analysis/latest/rust_code_analysis/enum.LANG.html)
  omits Go. [Fallow](https://github.com/fallow-rs/fallow) already handles
  JS/TS analysis. See the [JS/TS comparison](#javascript-and-typescript).
- [ast-grep](https://ast-grep.github.io/guide/introduction.html) uses Tree-sitter.
  Its [built-in languages](https://ast-grep.github.io/reference/languages.html)
  include Go but omit Dart, Vue and Svelte. A general search tool still needs
  rules for qualified identity and ambiguous matches. These alternatives were
  screened for fit, without a speed comparison.

## Local evidence, macOS ARM64

Rust 1.99 release builds measured 984,688 bytes at `0340f7c` and 1,318,768
bytes with Tree-sitter 0.27.2 and Go 0.25.0. A stripped standalone Go 1.26.5
reference took 2,286,818 bytes.

Compare `functions-v1 go` against `parser.ParseFile` with `SkipObjectResolution`.
Use `FuncDecl` bodies, strip receiver pointers, parentheses and type arguments,
and count inclusive physical positions with `PositionFor(pos, false)`.
Across the direct `*.go` files up to 256 KiB in Go's net/http, encoding/json,
go/parser, go/ast, go/types, sync, database/sql, context, io, fmt and slices
directories, all 5,583 qualified names, start lines and lengths matched
across 317 files. This comparison covers valid inputs in that corpus.

| Input | Rust CLI median | Go reference median |
| --- | ---: | ---: |
| sync/once.go | 1.88 ms | 2.26 ms |
| go/parser/parser.go | 8.66 ms | 3.46 ms |
| net/http/server.go | 8.93 ms | 3.87 ms |

Each measurement includes launch, stdin and JSON decoding over 30 warmed runs.
First launch of a fresh local copy reached 287 ms in a separate check.

For the installed optional pass alone, two scans of a synthetic Go function
took median 9.5 ms at 100 lines and 13.6 ms at 800 lines (30 warmed pairs,
including receipt and digest checks). The first pair took 405 ms.

For the registered callbacks, interleave two baseline controls and one
opted-in profile per product. Time pre-edit, a one-line addition and post-edit
with fresh operation identities. Check the 100 → 101 review and silence at
800 → 801. All expected responses matched. The controls varied enough that
these results do not establish a precise end-to-end overhead.

| Median over 15 warmed pairs | Baseline A | Baseline B | With Go spans |
| --- | ---: | ---: | ---: |
| Codex 100 | 350 ms | 382 ms | 378 ms |
| Codex 800 | 224 ms | 207 ms | 230 ms |
| ZCode 100 | 207 ms | 220 ms | 219 ms |
| ZCode 800 | 290 ms | 222 ms | 253 ms |

Repeat the [behavior checks](../../CONTRIBUTING.md#validate-the-change) on
parser upgrades. Reassess the tradeoff if a grammar adds material launch cost,
misses real declarations or requires new packaging.

## JavaScript and TypeScript

[Fallow](https://github.com/fallow-rs/fallow) 2.92.1 analyzed two straight-line
functions over 100 lines without a complexity finding. Oxlint 1.67.0's
[line rule](https://oxc.rs/docs/guide/usage/linter/rules/eslint/max-lines-per-function.html)
gave a span but no stable component binding for a `memo` callback. Keep
both existing checks. Use [JS/JSX](https://github.com/tree-sitter/tree-sitter-javascript)
and [separate TS and TSX grammars](https://github.com/tree-sitter/tree-sitter-typescript)
for function identity. [React memo](https://react.dev/reference/react/memo),
[forwardRef](https://react.dev/reference/react/forwardRef) and
[useCallback](https://react.dev/reference/react/useCallback) take the relevant
function first. See the [limits of syntactic matching](../../hooks/README.md#adapt-mainframe-code-quality).

On macOS ARM64, the release binary grew from 1,318,768 bytes at `45d5114` to
4,625,808 bytes with two added crates. A separate [Oxc](https://docs.rs/oxc_parser/)
0.162.0 parser-only trial produced a 1,731,904-byte executable with 80 locked
dependencies, including the visitor library. That trial excluded the hook,
identity logic and output protocol. Reuse the current parser and release path.

Compare qualified names, physical starts and inclusive lengths against
[TypeScript](https://github.com/microsoft/TypeScript/wiki/Using-the-Compiler-API)
6.0.3 `createSourceFile` with the same binding policy. The sample comprised
80 tracked JS-family files in MAINFRAME and the direct TS/TSX sources of
[TanStack](https://github.com/TanStack/query) query-core and react-query
5.108.7. All 1,028 selected spans matched across 142 files, including eight
spans in five TSX files. This is a sample of the supported forms.

For the optional scan alone, two warmed snapshots including digest checks
took median 13–15 ms at 100 lines and 14–20 ms at 800 across JS, TS and TSX
(20 pairs per case). In both registered Desktop fixtures a 100 → 101 edit
with 30 branches delivered one size review and one Fallow cyclomatic finding.
With nine warmed pairs per cell including Fallow, the candidate medians
were 817–858 ms at 100 lines and 818–1,068 ms at 800. The two controls
varied by up to 90 ms. Avoid inferring precise overhead from these totals.

To isolate the cost on existing paths, interleave two `45d5114` controls
and the larger binary in fresh profiles without prior edits. Time a silent
registered Bash pre-hook and two direct Go transport calls (digest checks
and identical 100-line spans). Medians over 15 warmed samples in ms show
about 1–1.5 ms extra per shell call and 3 ms per Go pair on this machine.

| Case | Control A | Control B | With JS/TS |
| --- | ---: | ---: | ---: |
| Codex shell | 8.41 | 8.39 | 9.86 |
| ZCode shell | 9.29 | 9.08 | 10.39 |
| Codex Go pair | 7.21 | 7.27 | 10.20 |
| ZCode Go pair | 7.66 | 7.63 | 10.75 |
