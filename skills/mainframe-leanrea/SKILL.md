---
name: mainframe-leanrea
description: Inspect authorized shipped apps, binaries, bundles, APKs, SQLite or captures to trace behavior, versions, dependencies and build differences.
---

# Inspect shipped software

Adapted from [AICodeKing's LeanREA](https://github.com/aicodeking/leanrea/blob/09ba4aa0217f82cd880f855a60b877f59f39b22b/leanrea/SKILL.md). The [MIT license](LICENSE) accompanies this copy. Upstream credits the REA team for informing its tool guidance.

Use an authorized copy in fresh scratch space or reuse a matching extraction.
On APFS, `cp -c` can avoid duplicating data. Keep evidence local and redact
sensitive output before display. Start with installed tools and documented
fallbacks. Installation and network access require authority.

Inspect statically first. Check `file -b` and magic bytes. Inventory before
decompiling. Compare inventories before diffing code. Include hidden paths with
`rg -uu`, bound file slices, reuse disassembly and batch independent probes
with attributable output. Trace execution only on authorized processes or
devices.

| Target | Read |
| --- | --- |
| Mach-O, ELF, PE, Go, Rust, .NET, Flutter snapshots, or WASM | [Native binaries](references/native.md) |
| Electron, web or Hermes bundles, APKs, SQLite, plist, pcap/HAR, firmware, or runtime tracing | [Bundles and data](references/bundles-and-data.md) |

Cite files, offsets, symbols or strings. Distinguish inferences and unknowns.
Require runtime evidence for execution claims. Check any minimal
reimplementation against original outputs for identical inputs.
