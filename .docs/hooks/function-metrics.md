# Function growth measurement

Keep the [growth policy](../../hooks/README.md#adapt-mainframe-code-quality)
in the shared hook. The native boundary supplies named spans. Ship one
grammar at a time with its identity rules, failure cases and cost.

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
  JS/TS analysis. Keep that coverage and check overlap before adding grammars.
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
