---
name: mainframe-frontend
description: React web UI design, implementation, review, or debugging, including visual plans, screenshots, layout, accessibility, browser APIs, compatibility, and performance.
---

# React frontend design and engineering

For discussion or review, give specific observations or a proposal. Check
feedback against available screenshots, the rendered UI and product constraints.
For authorized changes, trace the affected journey through its package,
components, data and tests. If ownership is unclear, use
[reconnaissance](references/recon.md) or the [recon script](scripts/recon.mjs)
and confirm imports, providers and registration.

- **Visual decisions.** Start with [Unslop](references/visual-direction.md).
  Match small edits to the existing product. For new screens or redesigns,
  choose a hierarchy that serves the audience and task. Compare the rendered
  result with the baseline or intended direction.
- **New UI and demos.** Build in React with project primitives, tokens
  and local assets. Use [Stageshow](references/product-demos.md) for product
  illustrations and demo scenes. Use Unslop for the surrounding page and
  real UI. Fill gaps with local CSS, SVG or product previews. Keep creation
  and verification independent of subscriptions, external services, APIs,
  CDNs and new tool installs.
- **Behavior changes.** Go directly to the affected interaction. Reuse
  existing primitives or native semantics. Keep permissions and durable
  business state on the server. Use `mainframe-testing` with
  [frontend testing](references/testing.md) for reachable outcomes and recovery.
- **Rendered changes.** Use [browser verification](references/browser-verification.md)
  to check appearance, exercise interactions and watch changed motion.

## Read for the decision at hand

| Changed concern | Read |
| --- | --- |
| Browser support, native platform features, web performance, or legacy web patterns | [Modern web guidance](references/modern-web.md) |
| Responsive layout, density, overflow, typography, or motion | [Layout, type, and motion](references/layout-type-and-motion.md) |
| Accessibility, keyboard, focus, feedback, or reachable states | [Flows and accessibility](references/flows-and-accessibility.md) |
| Shared controls, component variants, or overlays | [Components and interaction](references/components-and-interaction.md) |
| Package, framework, routing, hydration, or server/client rendering | [Architecture and rendering](references/architecture-and-rendering.md) |
| Remote or browser state, mutations, forms, or validation | [Data, state, and forms](references/data-state-and-forms.md) |
| Editors, tables, charts, files, PWA, realtime, or device APIs | [Complex UI and browser capabilities](references/complex-ui-and-browser-capabilities.md) |
| Client trust, secrets, storage, untrusted HTML, URLs, or scripts | [Browser safety](references/browser-safety.md) |
