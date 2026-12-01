# MAINFRAME native hook releases

The [Rust CLI](../../native/mainframe-hooks/Cargo.toml) accelerates the Codex
Desktop subagent-selection hook. The Python bridge and detector remain the
reference for decisions and support older registrations. The native process
checks their installed source identity before taking a shortcut. A newer
checkout with a changed bridge can therefore use Python until its corresponding
binary is released. Runtime execution uses local files only.

## Build and verify

The [release workflow](../../.github/workflows/native-hooks-release.yml)
builds one binary on each corresponding architecture. Linux builds use musl.
Each runner tests the exact release executable against the Python bridge and
installs it through the Codex adapter in a disposable home. Local development
can exercise the same behavior on its host:

```sh
cd native/mainframe-hooks
cargo test --locked
cargo build --locked --release
python3 -B tests/parity.py target/release/mainframe-hooks
MAINFRAME_TEST_NATIVE_BINARY="$PWD/target/release/mainframe-hooks" \
  PYTHONPATH=../../tests:../.. python3 -B -m unittest \
  test_codex_current.CurrentCodexDeliveryTests.test_pinned_native_selection_through_installer
```

Use Python 3.11 or later for the differential runner. The crate pins the Rust
toolchain and dependency lockfile. A manual run of **Native hook release**
rehearses the four builds and produces a downloadable Actions artifact without
creating a GitHub Release. Normal pull requests run the host parity check in CI.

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
   installation from a clone. With no pin, installations use Python and make
   no release request. The workflow never writes pins to `main`.

## Installation and recovery

On a supported full Codex Desktop installation, the installer selects the
pinned file for macOS or Linux on ARM64 or x86-64. It checks the download
against the source pin and executes its version probe before registering the
binary. The adapter records the file in the profile's ownership receipt.
`plan` and `verify` perform no downloads. A cached registered command checks
its pinned local binary before use and can still dispatch through Python.
Disabled and removed hooks keep their usual behavior. This binary targets
the Codex Desktop mapping. ZCode and DSH retain their existing hook mappings.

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
