# MAINFRAME native hook releases

The [Rust CLI](../../native/mainframe-hooks/Cargo.toml) includes
[Desktop callback acceleration](#local-desktop-acceleration), Codex
subagent selection and the [dev-server advisory](#dev-server-advisory).
For subagent selection, the Python bridge and detector remain the
reference for decisions and support older registrations. The native process
checks their installed source identity before taking a shortcut. A newer
checkout with a changed bridge can therefore use Python until its corresponding
binary is released. Runtime execution uses local files only.

## Build and verify

The [release workflow](../../.github/workflows/native-hooks-release.yml)
packages one combined binary per architecture. Linux builds use musl.
Each runner checks selection and dispatch parity with Python and exercises
registered callbacks for both products in disposable profiles.
Local development can exercise the same behavior on its host:

```sh
cd native/mainframe-hooks
cargo test --locked
cargo build --locked --release
python3 -B tests/parity.py target/release/mainframe-hooks
python3 -B tests/dispatch.py target/release/mainframe-hooks
python3 -B tests/dispatch.py target/release/mainframe-dispatch
python3 -B tests/dev_servers.py target/release/mainframe-hooks
MAINFRAME_TEST_NATIVE_BINARY="$PWD/target/release/mainframe-hooks" \
  MAINFRAME_TEST_NATIVE_BUNDLE="$PWD/target/release" \
  PYTHONPATH=../../tests:../.. python3 -B -m unittest test_native_dispatch test_optional_metrics test_native_bundle \
  test_codex_current.CurrentCodexDeliveryTests.test_pinned_native_selection_through_installer
```

Use Python 3.11 or later for the differential runner. The crate pins the Rust
toolchain and dependency lockfile. A manual run of **Native hook release**
rehearses the four builds and produces a downloadable Actions artifact without
creating a GitHub Release. Normal pull requests run the host parity check in CI.

## Local Desktop acceleration

Opt in with a reviewed local build. The default installation needs no Rust
toolchain. For frequent callbacks prefer the split build. From the repository
root, run the plan for the selected Desktop.

```sh
(cd native/mainframe-hooks && cargo build --locked --release)
bundle="$PWD/native/mainframe-hooks/target/release"
checksum=$(python3 -B -m installer.native_bundle "$bundle")
python3 -B install.py codex plan --surface desktop \
  --native-hooks-bundle "$bundle" --native-hooks-sha256 "$checksum"
python3 -B install.py zcode plan --surface desktop \
  --native-hooks-bundle "$bundle" --native-hooks-sha256 "$checksum"
```

The [bundle checksum](../../installer/native_bundle.py) binds four executables
in order. `mainframe-dispatch` runs callbacks, `mainframe-systems` handles
Go, Rust, PHP, Java and Bash, `mainframe-web` handles JS/TS and CSS, and `mainframe-kotlin`
handles Kotlin. The installer checks the set before executing any member.
All eight core dialect probes must pass. Check `native_bundle_sha256` for the
set and `dispatch_sha256` for the registered command. Parser-only updates
keep the same command when the dispatcher bytes are unchanged.

For the combined build, use `--native-hooks-binary "$bundle/mainframe-hooks"`
instead of the bundle option and pass that executable's own SHA-256.
Existing single-file installations stay single-file until explicitly switched.
The installer never infers a bundle from neighboring executables.

Establish trust in the build before computing its checksum.
Even `plan` and `verify` run the supplied executable's `--check-dispatch` in
a temporary layout with planned Python sources. They also probe `functions-v1`
using synthetic Go, JS, TS, TSX, Rust, mixed PHP/HTML, Java and Kotlin inputs.
The JVM probes check `X.f(int)` and `String::f(Int)`. Separate optional
probes cover CSS rules, Bash functions, `structure-v1` for Go, JS, TS,
TSX, Rust, PHP, Java and Kotlin, and `functions-batch-v1` for each dialect.
Older builds retain their proven subset. Probes download nothing.
[Each dialect](../../installer/function_metrics.py) requires its own successful
probe bound to the executable that parses it. Retained builds keep only previously
verified dialects. Dispatch-only builds keep file advice. Rollback removes the pins.
Review the plan scope before an authorized `apply`. Repeat with `verify`
using the same options. For rollback, replace both build options with
`--python-hooks` throughout. This returns the selected callbacks to Python.
The [dev-server advisory](#dev-server-advisory) remains independently configured.

- On extended full Desktop mappings except ZCode 4.2.0.11320 and later, these options run a full update.
  Later full updates retain the local digest. Codex uses the same binary for
  selection. Switch back to Python before selecting a pinned release with
  `--native-selection`.
- On [ZCode 4.2.0.11320](native/zcode-evidence.md#desktop-42011320-hook-transport) and later
  the options select a scoped update of an existing same-source Desktop
  installation. It requires owned hook files and the existing composite Bash
  and TODO registrations. It updates the bridge, detectors, selected executables,
  those two callbacks and their bookkeeping. It leaves the credential index
  alone. Since all detectors are updated, apply can provision shared
  [runtime dependencies](components/hooks.md#runtime-support), even on rollback.
  Keep the options on scoped verification. Run the full installation without
  these flags first. Later full updates preserve acceleration.

After applying, reload Desktop and review changed commands, including each
Codex callback in `dispatch_activation`. Preserve disabled entries. Confirm
ordinary operations and synthetic Bash and TODO denials in the intended
profile. For changed detectors also check Write/Edit attribution, failed edits,
Fallow advice, Stop blocking and repair, and the commit checkpoint through the
[native verification route](verification.md). Use the primary session in ZCode.

The registered wrapper checks the binary digest with `/usr/bin/openssl`.
Missing or mismatched bytes leave stdin for Python. Rust skips Python only
for recognized neutral Bash, TODO, Codex skill-reminder and Fallow events
with matching sources. For Bash, `tests/dispatch.py` compares literal
`git status`, `git diff` and `git log` path lists after `--` and plain
`rg --files` with Python, including fallback on risky flags and operands.
Ambiguity, source changes and possible stale detector
bytecode route through the original bridge. Rebuild and repeat the opt-in
after a policy change to restore matching shortcuts. ZCode Bash with an
existing session database goes directly to Python to refresh the root TTL.
Python retains checkpoint, quality decisions and completion checks.

For native spans the [transport](../../installer/function_metrics.py) checks the
installation receipt, ownership, mode and SHA-256 before invoking the optional
[parser](../../native/mainframe-hooks/src/functions.rs) on stdin. The
[Go](https://github.com/tree-sitter/tree-sitter-go),
[JS/JSX](https://github.com/tree-sitter/tree-sitter-javascript),
[TS and TSX](https://github.com/tree-sitter/tree-sitter-typescript),
[Rust](https://github.com/tree-sitter/tree-sitter-rust),
[PHP](https://github.com/tree-sitter/tree-sitter-php),
[Java](https://github.com/tree-sitter/tree-sitter-java),
[CSS](https://github.com/tree-sitter/tree-sitter-css),
[Bash](https://github.com/tree-sitter/tree-sitter-bash) and
[Kotlin](https://github.com/joowani/tree-sitter-kotlin) grammars
compile into the selected executables. No parser install, project build or SDK is needed
for spans. Syntax checks still use `gofmt`, Oxlint and `rustfmt`.
Within one phase, hash each requested parser once. Do not cache verification
across callbacks. A missing or edited parser leaves other verified groups
available. Content-only Desktop mappings preserve the existing receipted
transport and cannot opt into acceleration.

Run after existing edit checks, within their deadline. On mixed patches
process Go, JS/TS, Rust and PHP in that order, then Java and Kotlin at
equal priority, followed by CSS and Shell. Allow 850 ms per phase and
600 ms per child. On macOS allow 1,750 ms per phase and up to 1,500 ms
for its first parser launch to accommodate a cold executable. Keep the
shared five-second scan deadline. Limit each snapshot to 256 KiB UTF-8, 1,024
functions, 256 bytes per qualified name and 64 KiB of JSON output.
For a verified batch parser, pass 2–8 same-dialect strings as a JSON
array on stdin. The 256 KiB input and 64 KiB output limits apply to the
whole envelope. Preserve input order and use null for an individual
parse failure. On an invalid envelope, fall back to individual calls
within the phase deadline. Reserve 150 ms for that recovery.
Exit 0 returns complete `[name, startLine, lineCount]` rows. Exit 2 skips
incomplete or out-of-bounds inputs. Operational failures get a bounded
advisory once per scope. Preserve [file growth and blockers](../../hooks/README.md#adapt-mainframe-code-quality)
independently. After activation verify a Go method, a TSX component, an
async Rust method, a PHP trait method, a `.phtml` function, a Java overload,
a Kotlin `suspend` extension, a `.kts` function, a CSS rule and a Bash function each produce
one post-edit review at 100 → 101 lines and no completion block.

For a growth notice on the first reported file with two or more measured
bindings, allow one optional inspection after unlocking. Recheck the revision,
reuse the verified parser within the phase and spend at most 200 ms of its
remaining scanner budget. Failures leave size and quality advice intact.
For direct inspection use `mainframe-hooks structure-v1 tsx < View.tsx` with
a trusted build. Up to four JSON triples give `clone` or `groups` and two
1-based lines. Only Go and JS/TS supply `groups`. The hook shows at most
one pair per kind. See the
[limits and cost comparison](../../.docs/hooks/function-metrics.md#structural-review).

Measure local launch cost with `python3 -B native/mainframe-hooks/tests/benchmark.py "$bundle/mainframe-dispatch"`.
The fixture interleaves two Python controls with the accelerated registration
and checks output equality. Include the extra launch on fallback when
evaluating a workload.

## Publish and pin a version

1. After release approval, select the reviewed commit on `main` and the crate's
   version. Restrict creation, modification and deletion of release tags to
   trusted release owners. A tag selects the workflow code that will run.
2. A push of `mainframe-hooks-vX.Y.Z` starts the tagged build. The workflow
   verifies the crate version and commit ancestry. The read-only jobs test and
   assemble all four binaries, their SHA-256 manifest and a license archive.
   Only the final tag job in the MAINFRAME repository can publish. If publishing
   is interrupted, inspect the tag, draft and uploaded files before retrying.
   Preserve published bytes and issue a new version for any replacement.
3. Review the successful run for that commit and verify the four **published**
   binary hashes against its manifest. For example, from the checkout, using
   an empty temporary directory and the approved tag in `tag`:

   ```sh
   release_dir=$(mktemp -d)
   gh release download "$tag" --repo CATWILLgh/MAINFRAME --pattern 'mainframe-hooks-*' --dir "$release_dir/bin"
   gh release download "$tag" --repo CATWILLgh/MAINFRAME --pattern native-hooks-release.json --dir "$release_dir"
   python3 native/release_manifest.py "$release_dir/bin" "${tag#mainframe-hooks-v}" > "$release_dir/recomputed.json"
   cmp "$release_dir/recomputed.json" "$release_dir/native-hooks-release.json"
   ```

4. Add the verified manifest as `installer/native-hooks-release.json` in a
   reviewed source change. This subsequent commit makes a release eligible for
   installation from a clone. With no pin or local opt-in, installations use Python and make
   no release request. The workflow never writes pins to `main`.

## Subagent-selection installation and recovery

On a supported full Codex Desktop installation, the installer selects the
pinned file for macOS or Linux on ARM64 or x86-64. It checks the download
against the source pin and executes its version probe before registering the
binary. The adapter records the file in the profile's ownership receipt.
`plan` and `verify` perform no downloads. A cached registered command checks
its pinned local binary before use and can still dispatch through Python.
Disabled and removed hooks keep their usual behavior. This automatic
selection-accelerator route targets Codex Desktop.

A fresh offline installation keeps the Python selection check. An existing
verified native installation keeps its working binary and registration if a
newer release cannot be downloaded. An incomplete manifest or a checksum or
version conflict stops the update before activation. Restoring a reviewed
earlier manifest selects that release. Removing the manifest from the checkout
returns the selection registration to Python on the next full update.

An ordinary update preserves the command and trust decision for an existing
Python registration. To migrate an owned binding, use the native-selection
option in the [Codex adapter guide](native/codex.md#explicit-subagent-selection).
The native command includes its binary digest and Python interpreter path.
A new digest or interpreter changes that command's identity. After applying
the update, review the new command in Codex Desktop, confirm its trust and
disable settings, and verify an allowed and a denied selection there.

## Dev-server advisory

The [current Desktop ranges](README.md#desktop-version-policy), Codex Desktop
`0.173.0-alpha.4.1` and ZCode Desktop `4.1.2.11125` support a scoped update to an existing installation from this
checkout. A single synchronous `SessionStart` registration matches `compact`
and `resume`. Ordinary prompts, shell commands and new chats incur no callback.
The [canonical hook](../../hooks/mainframe-dev-servers.rs) observes current
OS state on demand, with no daemon, session history or project setup.

The observer resolves the actual hook directory's Git worktree. On macOS
it uses libproc and on Linux it uses procfs. A candidate needs a recognized
development launch, the same user and worktree, and an owned listening TCP
socket bound to a loopback or wildcard address. The process identity is checked
again after reading the socket. Multiple distinct candidate ports on one
process are ambiguous. Node development entry points and Next.js worker
parents must also belong to the worktree. A submodule or linked worktree has its own scope.
Unrecognized launch arguments, opaque supervisors, and container port
forwarders can be absent from the result.

One line of at most 224 UTF-8 bytes names the observed process types and
ports. Up to four candidates can contribute. Check the execution target,
service profile and application readiness before reusing one. A socket can
belong to a debugger or another facility of the same process. Observation is
passive. The hook neither changes processes nor participates in permissions.

Codex runs user hooks on its **app-server host**. Its notice explicitly names
that host even when an agent can select a different execution environment.
For SSH or container work, verify the service inside that target. ZCode runs
the hook through its runtime execution port. These bindings address the
primary chat. Each genuine compaction can restore the hint to the new context.
[Codex continuation test](https://github.com/openai/codex/blob/rust-v0.173.0-alpha.4.1/codex-rs/core/tests/suite/hooks.rs#L2431-L2462)
· [ZCode bundled runtime checks](native/zcode-evidence.md#desktop-42011320-hook-transport)

### Prepare and apply the scoped update

Build once on the target OS and architecture from the reviewed checkout. Use
the same file for both products on that machine. From the repository root:

```sh
(cd native/mainframe-hooks && cargo build --locked --release)
binary="$PWD/native/mainframe-hooks/target/release/mainframe-hooks"
checksum=$(shasum -a 256 "$binary" | cut -d ' ' -f 1)
python3 -B install.py codex plan --surface desktop --dev-servers \
  --runtime-version 0.177.1 --dev-servers-binary "$binary" --dev-servers-sha256 "$checksum"
python3 -B install.py zcode plan --surface desktop --dev-servers \
  --dev-servers-binary "$binary" --dev-servers-sha256 "$checksum"
```

Confirm the Codex engine from the running Desktop app before supplying the
version. ZCode checks the selected app's build. For an authorized update,
replace `plan` with `apply` on the selected product's line. The installer
copies the verified build into the profile under a digest-specific name.
Later `verify --surface desktop --dev-servers` uses that receipt without the
binary options. Use the same observed Codex version option as for the plan.
A scoped `uninstall --surface desktop --dev-servers` removes the owned binding.
Full updates on supported advisory builds preserve the installed binary,
its registration and its disable setting. A full plan outside those mappings
reports retirement of this version-specific hook.
Scoped delivery checks that existing adaptation state names this checkout and
Desktop profile. Both scoped and full removal preserve manual callback edits
for reconciliation and accept ZCode's native per-callback enable switch.
The disposable profile tests cover these paths with
`PYTHONPATH=tests python3 -B -m unittest test_dev_servers_delivery`.
To temporarily silence the hint, use `disable --hook mainframe-dev-servers`
for the selected product. Use `enable --hook mainframe-dev-servers` to restore it.
This procedure can be rehearsed before a GitHub Release exists.

### Desktop acceptance after delivery

Reload the selected client, review the new command in its native hook settings
and activate it under the intended profile. In a disposable worktree, start a
known frontend and backend on different ports. In a sibling worktree at the
same commit, start a third server. Resume or compact the primary chat and
inspect the context delivered before its next decision. The line should name
only the matching listeners. Stop one fixture and compact again to confirm its
port disappears. A routine shell command should add no advice, and an explicitly
requested second instance should follow the product's usual permission path.
Use scoped removal to roll back the pilot.
