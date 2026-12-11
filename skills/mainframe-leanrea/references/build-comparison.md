# Compare shipped builds

Identify each input independently by version, SHA-256, platform, architecture
and distribution channel where known. Hash relevant sidecars separately.
Two releases can share a version label. For a universal binary compare the
same architecture. Record unavoidable differences that limit attribution.

Compare inventories before code. Include entrypoints, resources, configuration,
unpacked companions and native modules. Separate added, removed, changed and
unchanged content. A renamed chunk with identical bytes can still be wired
differently. Check its callers and loading conditions.

Match functions using reliable symbols, call sites, constants and surrounding
logic. Names, offsets and generated IDs alone cannot prove equivalence.
Leave ambiguous matches open. Distinguish compiler, packaging and source-map
changes from changes to behavior.

Trace the affected path in both builds. For behavioral claims, compare the
same scenario, data, settings and environment through the same entrypoint.
Check the changed result and an adjacent case expected to stay stable.
If only one build ran, report the static difference and which comparison
remains unobserved. Bound claims of absence to comparable coverage.
