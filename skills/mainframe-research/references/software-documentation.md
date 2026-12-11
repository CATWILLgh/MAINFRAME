# Software documentation research

## Identify the exact surface

Identify product, provider, package, API or protocol, version range, platform,
channel and date. Separate CLI, desktop, hosted service, API, SDK, extension,
plugin and admin surfaces. Verify installed versions from authorized local
evidence. Avoid extending current, preview, beta, candidate, canary, deprecated
or moving-channel behavior to another release.

## Prefer owning sources

Use documentation indexes and secondary material to locate evidence or
conflicts. Cite the applicable source directly.

1. Prefer the official versioned reference or specification for that surface.
2. Date changes from release notes, migration guides, changelogs, incident
   reports or security advisories.
3. Check versions and channels against official registry metadata, releases,
   tags and support matrices.
4. Where prose leaves a gap, inspect upstream source, tests, types or
   maintainer issues. Label implementation evidence separately.

## Verify the claimed behavior

Check relevant symbols, keys, signatures, schemas, defaults, constraints,
return shapes, errors, side effects and version boundaries. Establish both
sides of a change and the first affected release. Distinguish tags, release
pages and registry versions from moving labels such as `latest`, `stable`,
`next` or `canary`. Version numbers alone cannot establish compatibility.

Inspect selected documentation version, archive or preview banners, update
date and support status. Report conflicts between published contracts and
observed implementation explicitly.

Also apply [news and current events](news.md) when the claim concerns a new announcement, public incident, vulnerability, acquisition, roadmap, or developing release story. Apply [quantitative data](quantitative-data.md) when it compares prices, usage, benchmarks, costs, or calculated performance.
