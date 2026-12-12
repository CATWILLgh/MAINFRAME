# Browser verification

Use the project's configured route or an authorized alternative that can
observe the affected behavior. If no route exists, prefer an available native
interactive browser. Check support for the required input, viewport, download
or API. Try another permitted route if blocked. Ask only for missing authority
or a material setup decision, including new installs or service startup when
needed. Record new routes where project configuration is in scope.

Use authorized local or test environments. Keep simulations distinct from
live observations. Visual checks alone never justify spending money, changing
production or credentials, or taking irreversible actions.

## Observe the changed behavior

- Inspect static appearance in the rendered UI. Exercise interactions directly.
  Source, builds and still images cannot prove interaction. Check relevant
  console and runtime failures.
- Select representative data, viewports, themes, focus, keyboard, recovery
  and draft states. Inspect wrapping for copy changes and viewport, focus
  and interaction for responsive modals. Wait for observable readiness.
- Watch changed motion at normal speed from trigger through completion.
  Check intermediate states, timing, interruption and reduced motion where
  relevant. For navigation flicker follow the reported transition on the
  affected build. Inspect playback or a frame sequence if the effect is brief.
  A settled screenshot cannot establish what appeared in between.
- When refresh or continuity is affected, trigger refresh in the open list
  or conversation. Check draft, recipient, focus and visible item as applicable.
  Exercise reading older items and following the newest when supported.
  Switch records where relevant. Check retention or discard and the actual
  submission recipient.

For visual work, compare the same content, state, theme, zoom and viewport
before and after. Wait for relevant fonts, images and data. Inspect the first
paint separately for flashes. Use authorized screenshots where useful. Check
the adjacent screen when changing a shared pattern. Verify the initial issues
were fixed and revise any new distractions, wrapping or lost hierarchy.

For suspected overflow or inconsistent sizing in an existing browser harness,
import `measureLayout` from [the layout helper](../scripts/measure-layout.mjs)
and use `await page.locator("main").evaluate(measureLayout)` on the affected
region. Compare page and region overflow, font sizes and control heights.
It samples up to 500 elements in the light DOM. Narrow the scope if partial.
Inspect outliers visually. Local scrolling or different control roles can
justify variation. Use equivalent browser inspection if the harness cannot
run the helper. Report any missing observations.
