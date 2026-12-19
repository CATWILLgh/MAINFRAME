# Components and interaction

Choose by semantics. Use a suitable native element or the project's
primitive where it adds behavior, accessibility or consistency. Check its
installed API and actual consumers.

Start with the closest working screen. Follow its imports through re-exports
to the actual component, variants, tokens and styles. Look for an existing
composition (filter bar, row actions, form field) before assembling primitives.
Check stories and tests against a live consumer.

- Use the existing API, slots and theme first. Compose a local arrangement
  for one screen. Add a shared variant only for a recurring distinction.
- Create a primitive only for a concrete missing role or behavior. A different
  gap, tint, radius or icon position rarely warrants a fork. Verify another
  consumer before changing shared defaults.
- For a restyle, preserve links, labels, refs, controlled state, form values,
  handlers and keyboard behavior. Remove superseded local styling and
  duplicate indicators. Check the first paint, theme and portal layers.

When adopting a shared primitive on an existing surface, verify its effective
styles there. Specificity and responsive overrides can change control size,
readability, or wrapping even when the primitive's own tests pass.

Maintain one interaction vocabulary for primary, secondary, quiet, selected, and destructive actions. Icon-only controls still need an accessible name and full hit area. Preserve visible hover, pressed, focus, open, disabled, loading, success, and error states where they apply.

Align mixed controls by rendered height and optical center using supported
sizes. Group related actions with tighter gaps. Keep choices and ambiguous
actions readable in words. Use a selection control for values, a menu for
commands, a popover for local detail and a modal only for a blocking task.
Keep actual disabled and focus behavior under the shared primitive.

For translucent controls, check contrast over the busiest and lightest
backdrops as content scrolls. Keep reading surfaces quiet. Provide a legible
solid base and keep controls usable without effects. If custom rendering is
necessary, share resources and stop drawing when idle.

Preserve the installed component system. Avoid initializing, replacing or
broadly updating it for a local change.

For overlays, menus, tabs, comboboxes, dialogs, drag-and-drop, and other composite widgets, preserve focus management, keyboard semantics, dismissal, layering, scroll ownership, and accessible names. Do not recreate complex behavior with clickable `div` elements.
