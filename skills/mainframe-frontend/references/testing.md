# Frontend testing

Use `mainframe-testing` for TDD and local/CI decisions. Reuse the project's
runner, fixtures, setup and browser harness. Inspect new or changed commands
for service startup, migrations, browser launches or file rewrites.

- Test transformations and state transitions directly when rendering adds
  no evidence. For component interaction, accessibility, focus, forms and
  data presentation, assert reachable outcomes with accessible queries.
  Keep fast owned collaborators real. Replace external systems at their edges.
- Use [browser verification](browser-verification.md) for layout, navigation,
  actual focus, motion, browser APIs, downloads and complete journeys. Run
  focused checks and nearest fast regressions. Report the environment,
  observed behavior and untested boundaries.

For [modern web changes](modern-web.md), exercise the affected contract in the
supported browser engines and relevant mobile/embedded environment. Cover
composition-aware text input, pristine/touched validation, focus and dismissal,
reduced motion, and the supported enhancement/fallback path as applicable.

For frontend performance, use the shared
[workload and budget method](../../mainframe-testing/references/performance.md).
Compare the same route, data, device, browser, cache, and network conditions.
Choose LCP, INP, CLS, long-task, transfer, or memory evidence for the changed
risk. Assert a meaningful budget or causal work bound in the owning test.
Separate synthetic measurements from field evidence and use a sample that
supports the reported percentile. Keep expensive browser/load work on the
project's established CI or specifically authorized route.
