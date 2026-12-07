# Bundles, captures, and runtime artifacts

## First inspection for Electron

```sh
A=./app.asar
X=$(mktemp -d "${TMPDIR:-/tmp}/leanrea-asar.XXXXXX") || exit 1
asar extract "$A" "$X" || exit 1
jq '{name,version,main}' "$X/package.json"
find "$X" -path '*/node_modules' -prune -o -type f \( -name '*.js' -o -name '*.node' \) -print | head -60
ls "${A}.unpacked/node_modules" 2>/dev/null | head -60
rg -uu -l --glob '!node_modules' 'exposeInMainWorld' "$X" | head -60
```
Then slice the needle across the bundle: `rg -uu -o --glob '!node_modules' '.{0,250}NEEDLE.{0,250}' "$X" | head -20`.

Go build metadata: `GOTOOLCHAIN=local go version -m T` avoids automatic
toolchain downloads during inspection.

| Target | Fastest path |
| --- | --- |
| Web bundle / minified JS | Find `sourceMappingURL`. List the map's source paths with `jq -r '.sources[]' MAP`. Read the corresponding entry with `jq -r '.sourcesContent[INDEX] // empty' MAP` when embedded source is available. For webpack, grep the module ids, then slice around the hit. For pretty-print: `prettier --parser babel F > F.pretty.js`, then read with line ranges. |
| Hermes / bytenode / V8 snapshot | Hermes magic is `c6 1f bc 03` (`index.android.bundle`): use `hermes-dec` / `hbc-decompiler`. `.jsc` (bytenode) cannot be decompiled: use strings and runtime hooks. |
| Android APK | `jadx -d X --show-bad-code a.apk` then `rg`. Resources/manifest only: `apktool d --no-src -o X a.apk`. Quick look: `unzip -l a.apk`. `lib/*/libflutter.so` means Flutter (Dart AOT: `blutter`); `libhermes.so` means React Native (Hermes row). |
| SQLite | Inspect an authorized consistent snapshot. Raw-copy only with no concurrent transactions, preserving required `-wal` or hot `-journal` files; independent live file copies can be inconsistent. Use SQLite's backup API for an authorized live snapshot. Open the copy read-only. Inspect the relevant table and column metadata, then select only necessary, non-sensitive columns with a row limit. |
| plist / nib / car | `plutil -p F`. Info.plist holds the bundle id, URL schemes and privacy strings. Asset catalogs: `assetutil --info Assets.car`. |
| pcap / HAR | Start with packet counts or bounded transport fields such as protocol and ports. For HAR, `jq '.log.entries \| length' C` counts entries. When destination identity matters, project only authorized scheme, host and port before emitting evidence. Keep request URLs, headers and payloads out of ordinary tool output. |
| Firmware | `binwalk -e F` or `unblob -e X F`. Then route each extracted binary through this table. |
| Website | Use the [bounded HTTP method](../../mainframe-curl-requests/SKILL.md) for HTML/script fetches and redirect checks, then slice the JS. For authorized runtime observation, use a headless browser with a network log (Playwright `page.on('request')`) or an isolated Chrome profile with `--remote-debugging-port` bound to loopback. |
| Running app / runtime | macOS: `lldb -p PID`, `dtrace`/`fs_usage`/`log stream --predicate 'process=="X"'`. Electron main: `--inspect` (only if the RunAsNode/inspect fuses allow it). Android: `adb logcat`, `frida -U -f pkg -l hook.js`. |

For JavaScript, trace the native/JS boundary to its caller, IPC registration,
then renderer or preload. Cap output and inspect a slice of a minified file.
Before recommending a configuration edit from a shipped UI, trace the field's
displayed hint, saved override and effective value at its consumer. Check what
an empty override does before suggesting a replacement for a generated default.

SQLite's [snapshot and journal requirements](https://www.sqlite.org/howtocorrupt.html#_backup_or_restore_while_a_transaction_is_active)
apply before inspecting database copies; artifact access does not authorize
stopping or modifying the source application.

For authorized tooling installation, select tools for the actual format.
Examples include `brew install jadx binwalk wireshark`
and `npm i -g @electron/asar @electron/fuses prettier`.
