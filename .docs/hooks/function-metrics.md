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

## Rust

[Clippy](https://doc.rust-lang.org/clippy/lint_configuration.html#too-many-lines-threshold)
also defaults to 100 lines for `too_many_lines`. Keep project linting separate.
The hook compares physical spans before and after each edit, including
inactive `cfg` branches, without building the project. Use the
[Rust grammar](https://github.com/tree-sitter/tree-sitter-rust) with the
[shared growth rules](../../hooks/README.md#adapt-mainframe-code-quality).
Distinguish [inherent and trait implementations](https://doc.rust-lang.org/reference/items/implementations.html).
Never expand [macros](https://doc.rust-lang.org/reference/macros.html).

On macOS ARM64 with Rust 1.99, adding `tree-sitter-rust` 0.24.2 increased
the release binary from 4,625,808 bytes at `731657b` to 5,772,656 bytes.
A standalone [syn visitor](https://docs.rs/syn/latest/syn/visit/index.html)
3.0.10 used 2,508,432 bytes including its own runtime. On an async method
of 100 and 800 lines, warmed CLI medians were 2.11 and 3.07 ms for syn,
2.25 and 3.40 ms for the hook (20 runs each). Reuse the bounded parser
in the existing executable. Keep syn as an independent comparison.

Compare `functions-v1 rust` with `syn::parse_file` and `Visit` on repository
Rust files and `src/**/*.rs` in the locked registry sources. Use the first
visibility or signature token through the block's closing brace. Compare
qualified names after masking generic parameters, lifetimes, const values
and macro arguments and removing formatting spaces. All 13,934 spans
matched in 494 files before duplicate suppression. Two files exceeded
256 KiB. Four more parsed only with syn (proc-macro2's `fallback.rs` and
syn's `custom_punctuation.rs`, `error.rs`, `token.rs`). Skip partial trees.

Interleave two copies of the previous binary and the candidate with the same
adapter in disposable profiles. For nine warmed edits per cell, check one
review at 100 → 101 and silence at 800 → 801. Times include registered
pre-edit, write and post-edit callbacks with rustfmt. Values are local
observations, not latency guarantees.

| Median ms | Control A | Control B | With Rust |
| --- | ---: | ---: | ---: |
| Codex 100 | 187.9 | 188.2 | 200.3 |
| Codex 800 | 195.4 | 195.3 | 209.1 |
| ZCode 100 | 185.1 | 187.9 | 198.8 |
| ZCode 800 | 194.7 | 195.8 | 210.5 |

Across both adapters, 20 warmed transport pairs including digest checks
took median 11.0–11.5 ms at 100 lines and 13.3–16.3 ms at 800 (p90 up to
19.5 ms). Median increases for a silent shell callback were under 1 ms
and for two 100-line Go or TSX scans under 1.3 ms.

## PHP

[PHPMD](https://phpmd.org/rules/codesize.html#excessivemethodlength)
also uses a 100-line method threshold. Keep project linting independent.
For the [edit policy](../../hooks/README.md#adapt-mainframe-code-quality),
use [Tree-sitter PHP](https://github.com/tree-sitter/tree-sitter-php)
0.25.2 in mixed mode so a JavaScript function in HTML cannot become a
PHP finding. Follow PHP's [namespace forms](https://www.php.net/manual/en/language.namespaces.definitionmultiple.php)
and [function scope and case rules](https://www.php.net/manual/en/functions.user-defined.php).
Recognizing [short tags](https://www.php.net/manual/en/language.basic-syntax.phptags.php)
is a source convention for legacy templates. Never execute PHP or inspect
server settings to infer behavior.

Compare `functions-v1 php` against [php-parser](https://github.com/glayzzle/php-parser)
3.7.0 in PHP 8.4 mode with short tags and positions. Walk function and
method bodies with namespace and class-like owners. Use the first declaration
token after any attribute groups. All 988 qualified names, physical starts
and lengths matched across 125 PHP files in [Symfony Console v7.3.0](https://github.com/symfony/console/tree/v7.3.0)
and 48 in [Twenty Twenty-One](https://wordpress.org/themes/twentytwentyone/)
2.9. The sample includes 26 files with closing tags. Bitrix-style short
tags and inline HTML have separate synthetic tests.

On macOS ARM64 with Rust 1.99 the release binary grew from 5,772,656 bytes
at `97c5a32` to 6,833,088 bytes. The comparison package occupied 1,280 KiB
excluding Node. For a 100/800-line trait method with inline HTML, 20 warmed
single-process CLI runs including startup took median 3.34/4.82 ms in the
hook and 60.77/62.97 ms with the reference script on Node 25.9.0.

Interleave two copies of the previous binary and the candidate under the
current adapters. Check one review at 100 → 101 and silence at 800 → 801.

| Median ms over nine warmed pre-edit, write and post-edit cycles | Control A | Control B | With PHP |
| --- | ---: | ---: | ---: |
| Codex 100 | 165.9 | 163.8 | 175.8 |
| Codex 800 | 171.3 | 171.3 | 186.5 |
| ZCode 100 | 160.7 | 160.4 | 172.8 |
| ZCode 800 | 170.2 | 171.0 | 191.5 |

Across both adapters, 20 warmed PHP transport pairs with digest checks
took median 12.9 ms at 100 lines and 15.3–16.2 ms at 800 (p90 up to
17.1 ms). Median increases stayed below 0.7 ms per silent shell callback
and 1.5 ms per Go, TSX or Rust pair at 100 lines on this host.

## Java and Kotlin

[Checkstyle](https://checkstyle.org/checks/sizes/methodlength.html) and
[detekt](https://detekt.dev/docs/rules/complexity/) offer project-level
length checks. Keep [edit advice](../../hooks/README.md#adapt-mainframe-code-quality)
independent of project tooling. Compare each overload with its own history.
Use [Java parameter types](https://docs.oracle.com/javase/specs/jls/se25/html/jls-8.html#jls-8.4.2),
[Kotlin extension receivers](https://kotlinlang.org/docs/extensions.html)
and generic bounds, including `where`. Two `ReceiveChannel.filterNotNullTo`
extensions in kotlinx.coroutines differ only by a bound. Test renamed
parameters, nested owners, compact constructors and coroutine bodies separately.

`tree-sitter-java` 0.23.5 and `tree-sitter-kt` 0.1.0 share the existing
runtime. In a standalone Java/Kotlin probe the smaller `tree-sitter-kotlin-ng`
1.1.0 build (4,439,728 vs 7,626,368 bytes) failed on `Channel.kt`,
`Semaphore.kt` and a single-line class with a method. `tree-sitter-kotlin`
0.3.8 required an older runtime and the runtime rejected the grammar ABI
of `willbooster-tree-sitter-kotlin` 27.0.0.

Compare files up to 256 KiB without building the projects. Strip leading
annotations and compare multisets of simple name, first line and physical
length for named declarations with bodies. All 8,017 rows matched. Check
full signatures separately for duplicates within a file (none here).
This comparison does not establish type equivalence.

- Temurin 17.0.15 `src.zip`, direct Java files under `java.base/java/{io,time,util}`.
  `JavacTask.parse` with processing disabled and `SourcePositions` gave 6,278
  methods and constructors across 233 files.
- [kotlinx.coroutines 1.10.2](https://github.com/Kotlin/kotlinx.coroutines/tree/1.10.2),
  229 core source files and 41 Kotlin scripts. Kotlin 2.2.20 compiler
  PSI gave 1,739 named functions and secondary constructors.

On macOS ARM64 with Rust 1.99 the release grew from 6,833,088 bytes at
`b795312` to 13,940,352. The Kotlin grammar's dense `ts_parse_table`
alone occupies 5,879,522 bytes (7,223 × 407 × 2, confirmed by symbol
offsets), 83% of the increase. Java's table occupies 259,840 bytes.

Interleave two copies of that control and the
candidate under the same current adapters. After two warmups time seven
registered pre-edit, write and post-edit cycles per cell. Expect one
function review only for the candidate at 100 → 101, none at 800 → 801.

| Median ms | Control A | Control B | With JVM grammars | Candidate p90 |
| --- | ---: | ---: | ---: | ---: |
| Codex Java 100 | 412 | 395 | 470 | 524 |
| Codex Java 800 | 416 | 405 | 445 | 503 |
| Codex Kotlin 100 | 355 | 354 | 343 | 611 |
| Codex Kotlin 800 | 593 | 533 | 563 | 784 |
| ZCode Java 100 | 389 | 412 | 460 | 507 |
| ZCode Java 800 | 481 | 508 | 486 | 702 |
| ZCode Kotlin 100 | 445 | 497 | 447 | 678 |
| ZCode Kotlin 800 | 523 | 517 | 569 | 672 |

These short runs varied considerably. In 20 warmed transport pairs per
cell including digest checks, Java took median 45.6–48.4 ms at 100 lines
and 48.4–50.2 ms at 800 (p90 up to 53.8 ms). Kotlin took 48.9–51.4 and
52.5–58.9 ms respectively (p90 up to 67.4 ms). Relative to the two
controls, silent shell callbacks cost 6.5–8.7 ms more at the median and
100-line Go, TSX, Rust and PHP pairs cost 11.2–16.7 ms more. Compare
within this run only. Existing languages also pay for the larger build.

## Separate callback and parser executables

The [local bundle](../../docs/installation/native-hook-releases.md#local-desktop-acceleration)
uses [Cargo binary targets](https://doc.rust-lang.org/cargo/reference/cargo-targets.html#binaries)
sharing a library. Each parser entrypoint references only its group's grammars.
A [normal build](https://doc.rust-lang.org/cargo/commands/cargo-build.html#target-selection)
also produces the combined CLI for compatibility. The installer copies only
the selected layout. Group related grammars to limit duplicated runtime
bytes and keep the large Kotlin table independent. Adding a grammar affects
the cost of its group. Recheck mixed edits when changing the groups.

Run the [comparison](../../native/mainframe-hooks/tests/benchmark_bundle.py)
with a trusted combined baseline and a release directory on the same host.
It interleaves disposable installations under the current adapters. Each
transport pair resolves the requested dialects twice, including fresh SHA-256
checks and CLI startup. Require the exact row for each language. Mixed pairs
include one file each for Go, TSX and Kotlin per phase. Edit cycles use the
registered pre-edit command, a write and the post-edit command. Require one
100 → 101 review and no unavailable or permission response. Use gofmt on PATH.

```sh
python3 -B native/mainframe-hooks/tests/benchmark_bundle.py \
  /absolute/path/to/previous/mainframe-hooks native/mainframe-hooks/target/release
```

On macOS ARM64 with Rust 1.99 the combined baseline at `fc52ce0` occupied
13,940,352 bytes. The split installation occupied 15,585,808 bytes across
dispatch (987,888), systems (3,453,376), web (3,886,608) and Kotlin
(7,257,936). These are executable bytes, excluding build outputs and shared
Python support. Two warmups preceded 20 shell or transport samples and nine
edit cycles per cell. Values are median / p90 milliseconds, rounded.

| Workload | Codex single | Codex split | ZCode single | ZCode split |
| --- | ---: | ---: | ---: | ---: |
| Silent shell | 13.2 / 13.8 | 7.9 / 8.4 | 13.7 / 14.5 | 8.4 / 8.9 |
| Go 100 | 17.2 / 18.0 | 8.8 / 9.3 | 17.9 / 18.6 | 9.2 / 10.9 |
| TSX 100 | 16.7 / 17.2 | 8.9 / 9.2 | 17.8 / 18.5 | 9.6 / 10.1 |
| Kotlin 100 | 17.4 / 18.5 | 11.9 / 12.5 | 18.9 / 19.1 | 13.1 / 13.9 |
| Mixed 100 | 28.8 / 32.2 | 28.9 / 34.4 | 30.2 / 30.9 | 30.1 / 30.6 |
| Mixed 800 | 36.6 / 37.5 | 36.0 / 37.2 | 38.9 / 43.0 | 38.7 / 44.9 |
| Go edit | 187.3 / 193.2 | 177.9 / 182.0 | 186.3 / 189.3 | 178.1 / 181.0 |
| Kotlin edit | 178.6 / 181.5 | 173.1 / 175.2 | 180.9 / 192.3 | 176.5 / 180.6 |

To isolate the cost, alternate 30 warmed runs per build. A single
`/usr/bin/openssl dgst -sha256 -r` with the dispatcher on stdin fell from
7.87 to 2.56 ms median. [Python file hashing](https://docs.python.org/3/library/hashlib.html#file-hashing)
of the Go parser fell from 4.92 to 1.25 ms. A direct 100-line Go CLI parse
including startup changed from 2.29 to 2.12 ms. Most of the gain comes
from hashing fewer bytes with the same checks.

All cases completed. Mixed medians were within 0.6 ms and some tails
increased. Expect less benefit when every group is needed, or when ZCode
routes Bash directly to Python for an active session database. These are
local fixture measurements. Compare within one run.

## Structural review

[ESLint](https://eslint.org/docs/latest/rules/max-lines) treats length as a
configurable signal. MAINFRAME shortens the reminder interval as the baseline
grows. The [steps](../../hooks/README.md#adapt-mainframe-code-quality) are
local choices. For tests, prefer [readable expectations](https://testing.googleblog.com/2019/12/testing-on-toilet-tests-too-dry-make.html)
and [table-driven cases](https://go.dev/wiki/TableDrivenTests) when the check
stays the same. A repeated expectation can be worth keeping.

Before creation, inspect neighboring paths only. [TypeScript resolution](https://www.typescriptlang.org/docs/handbook/modules/reference.html#file-extension-substitution)
motivates checking JS/TS file pairs and directory entrypoints. Resolution
depends on the project. Find other owners with targeted searches such as
`git grep -n -F -e calculateDiscount -- src tests` and check new files
separately. [Git grep](https://git-scm.com/docs/git-grep) defaults to tracked
files. Trace the contract before sharing code.

The [Rust review](../../native/mainframe-hooks/src/functions/structure.rs)
compares disjoint named declarations within a single file. Like
[PMD CPD](https://pmd.github.io/pmd/pmd_userdocs_cpd.html) it uses a token
minimum. Require a whole matching body with at least 40 leaves, preserving
parse shape, identifiers, operators and literals. Comments and layout alone
need not match. Parameters, surrounding state and effect contracts may differ.
Keep the broader Fallow comparison independent. Rust, PHP, Java and Kotlin
reuse the validated span collector and match a unique declaration to its block
in the same tree. Skip ambiguous spans. Preserve PHP inline HTML even though
the grammar treats it as an extra node.

[Python matching](../../hooks/quality/python_structure.py) runs after the state
writer closes and only for a growth notice. Recheck the revision and skip lossy
text, ambiguous function metrics, test paths and files over 128,000 characters
or 8,192 AST nodes. Within one module or plain class, require distinct names,
40–1,024 body nodes and at least three different substantive statements.
Compare [AST dumps](https://docs.python.org/3/library/ast.html#ast.dump)
without source positions. Single-file edits reuse the operation's parse.
Multi-file edits release each tree and may reparse one verified source.

The [reference graph](../../native/mainframe-hooks/src/functions/structure/groups.rs)
uses connected components, an idea shared with [LCOM4](https://www.aivosto.com/project/help/pm-oo-cohesion.html).
Here edges come from direct in-file references, including callbacks,
JSX components and same-receiver methods. Report two components of at
least two declarations each. Ignore isolated nodes. Ambiguous names,
shadowing and some dynamic calls suppress grouping. Initializers, shared
state and external wiring can still connect groups. Cap inspection at
100,000 syntax nodes, depth 96 and 1,024 definitions.

[CSS and shell collectors](../../native/mainframe-hooks/src/functions/styles_shell.rs)
use the published [CSS](https://github.com/tree-sitter/tree-sitter-css/blob/v0.25.0/grammar.js)
and [Bash](https://github.com/tree-sitter/tree-sitter-bash/blob/v0.25.1/grammar.js)
grammars. As in [Stylelint](https://stylelint.io/user-guide/rules/no-duplicate-selectors/),
parent context matters. A 64-bit key includes selector and ancestor spelling.
A collision can conflate rules. Bash supports simple named functions in
scripts with no shebang or a recognized sh/bash interpreter, including
`env` and `env -S`. Neither parser executes the source.

### Measured cost on macOS ARM64

Compare release builds at `821c761` and this change using
`python3 -B native/mainframe-hooks/tests/benchmark_bundle.py OLD_DIR NEW_DIR`.
Both profiles use the current detector. Each cell below shows median / p90
milliseconds from interleaved samples after two warmups. Use 20 pairs for
transport and nine complete edit cycles including pre and post callbacks.

| Workload | Codex previous | Codex current | ZCode previous | ZCode current |
| --- | ---: | ---: | ---: | ---: |
| Silent shell | 8.76 / 10.77 | 8.93 / 10.52 | 8.74 / 10.24 | 8.66 / 10.59 |
| Paired Go spans, 100 lines | 9.39 / 10.99 | 10.98 / 12.64 | 8.45 / 9.05 | 9.66 / 10.01 |
| Paired Go, TSX, Kotlin spans, 800 lines each | 34.45 / 37.73 | 36.01 / 39.62 | 36.03 / 36.99 | 37.09 / 38.76 |
| Go edit, one function | 179.14 / 200.56 | 188.25 / 226.31 | 177.22 / 181.89 | 178.91 / 187.77 |
| Go edit, two reference groups | 177.96 / 225.83 | 182.41 / 208.14 | 183.79 / 228.20 | 183.99 / 197.82 |

The split executables grew from 15,585,808 to 17,200,032 bytes. The combined
build grew from 13,943,472 to 15,478,800. The larger systems executable
increases hashing work even for Go. All measured callbacks completed.
Small samples and variable tails limit comparisons.

For 30 direct warmed launches including stdin and JSON decoding, 1,000
three-line CSS rules in media queries took 6.49 / 7.23 ms and 1,000
three-line Bash functions took 4.72 / 4.91 ms. Five hundred disconnected
pairs of functions took 7.39 / 7.75 ms in Go and 7.08 / 7.94 ms in TSX.
These exclude receipt verification and the other edit checks.
