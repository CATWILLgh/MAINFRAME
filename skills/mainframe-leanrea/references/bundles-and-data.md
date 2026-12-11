# Bundles, captures, and runtime artifacts

## First inspection for Electron

Check the ASAR and its unpacked companions belong to the same build. Use a
fresh destination. Treat extracted scripts as data. For feature paths and
effective configuration, follow the [investigation method](investigation.md).

```sh
A=./app.asar
X=$(mktemp -d "${TMPDIR:-/tmp}/leanrea-asar.XXXXXX") || exit 1
asar extract "$A" "$X" || exit 1
jq '{name,version,main}' "$X/package.json"
find "$X" -path '*/node_modules' -prune -o -type f \( -name '*.js' -o -name '*.node' \) -print | head -60
ls "${A}.unpacked/node_modules" 2>/dev/null | head -60
rg -uu -l --glob '!node_modules' 'exposeInMainWorld' "$X" | head -60
```
Inspect bounded matches with
`rg -uu -o --glob '!node_modules' '.{0,250}NEEDLE.{0,250}' "$X" | head -20`
for a known non-sensitive identifier. For native modules and Go build
metadata, use [native binaries](native.md).

## Packaged applications and recorded evidence

| Target | What to establish |
| --- | --- |
| Node.js single executable (SEA) | Check for a recognized embedded application blob. Distinguish a main script from a snapshot or code cache. A missing script in a snapshot-only build does not rule out application logic. |
| Bun standalone or Deno compile | Use a parser compatible with the build to inventory bundled modules, assets and virtual files. Distinguish stored module references from observed network activity. Exclude embedded environment values and certificates from output. |
| Packaged Python | Identify the packager and interpreter version. Inventory bundled modules and resources separately from the launcher. Keep source, bytecode and native extensions distinct. Avoid importing the target or loading untrusted serialized objects. |
| Apple crash report (`.ips`) | Confirm the report type before interpreting crash fields. Match the process, build and image UUID. Relate the faulting thread's frames to loaded images and matching symbols. Keep the recorded termination separate from a proposed root cause. |
| Playwright trace | Inspect an authorized local copy offline. Match action IDs, times, snapshots and outcomes within the recorded context. Check trace version, missing resources and capture gaps. Never follow recorded URLs or expose page contents by default. |

Use a supported offline reader. If coverage is incomplete, report the exact
gap. Do not execute a packaged application to compensate for a missing parser.

## Other formats and runtime observation

| Target | Fastest path |
| --- | --- |
| Web bundle / minified JS | Find `sourceMappingURL`. List the map's source paths with `jq -r '.sources[]' MAP`. Read the corresponding entry with `jq -r '.sourcesContent[INDEX] // empty' MAP` when embedded source is available. For webpack, grep the module ids, then slice around the hit. For pretty-print: `prettier --parser babel F > F.pretty.js`, then read with line ranges. |
| Hermes / bytenode / V8 snapshot | Hermes magic is `c6 1f bc 03` (`index.android.bundle`): use `hermes-dec` / `hbc-decompiler`. `.jsc` (bytenode) may require strings or authorized runtime observation. |
| Android APK | `jadx -d X --show-bad-code a.apk` then `rg`. Resources/manifest only: `apktool d --no-src -o X a.apk`. Quick look: `unzip -l a.apk`. `lib/*/libflutter.so` means Flutter (Dart AOT: `blutter`). `libhermes.so` suggests React Native (Hermes row). |
| SQLite | Inspect an authorized consistent snapshot. Raw-copy only with no concurrent transactions, preserving required `-wal` or hot `-journal` files. Independent live file copies can be inconsistent. Use SQLite's backup API for an authorized live snapshot. Open the copy read-only. Inspect the relevant table and column metadata, then select only necessary, non-sensitive columns with a row limit. |
| plist / nib / car | `plutil -p F`. Info.plist holds the bundle id, URL schemes and privacy strings. Asset catalogs: `assetutil --info Assets.car`. |
| pcap / HAR | Start with packet counts or bounded transport fields such as protocol and ports. For HAR, `jq '.log.entries \| length' C` counts entries. When destination identity matters, project only authorized scheme, host and port before emitting evidence. Keep request URLs, headers and payloads out of ordinary tool output. |
| Firmware | `binwalk -e F` or `unblob -e X F`. Inspect extracted [native binaries](native.md) by format. |
| Website | Use the [bounded HTTP method](../../mainframe-curl-requests/SKILL.md) for HTML/script fetches and redirect checks, then slice the JS. For authorized runtime observation, use a headless browser with a network log (Playwright `page.on('request')`) or an isolated Chrome profile with `--remote-debugging-port` bound to loopback. |
| Running app / runtime | macOS: `lldb -p PID`, `dtrace`/`fs_usage`/`log stream --predicate 'process=="X"'`. Electron main: `--inspect` (only if the RunAsNode/inspect fuses allow it). Android: `adb logcat`, `frida -U -f pkg -l hook.js`. |

SQLite's [snapshot and journal requirements](https://www.sqlite.org/howtocorrupt.html#_backup_or_restore_while_a_transaction_is_active)
apply before inspecting database copies. Artifact access does not authorize
stopping or modifying the source application.

Authorized setup examples include `brew install jadx binwalk wireshark`
and `npm i -g @electron/asar @electron/fuses prettier`.
