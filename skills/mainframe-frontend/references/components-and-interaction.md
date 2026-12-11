# Components and interaction

Choose by semantics. Use a suitable native element or the project's
primitive where it adds behavior, accessibility or consistency. Check its
installed API and actual consumers.

Before adding a component, search for the same semantic role, variants, styles, and consumers. Extend the canonical primitive or add a named variant when the role already exists. Do not create a near-duplicate that differs only by spacing, radius, color, icon placement, or a few props.

When adopting a shared primitive on an existing surface, verify its effective
styles there. Specificity and responsive overrides can change control size,
readability, or wrapping even when the primitive's own tests pass.

Keep one-off composition near the feature. Share the narrowest stable
contract and keep unrelated roles separate.

Maintain one interaction vocabulary for primary, secondary, quiet, selected, and destructive actions. Icon-only controls still need an accessible name and full hit area. Preserve visible hover, pressed, focus, open, disabled, loading, success, and error states where they apply.

Preserve the installed component system. Avoid initializing, replacing or
broadly updating it for a local change.

For overlays, menus, tabs, comboboxes, dialogs, drag-and-drop, and other composite widgets, preserve focus management, keyboard semantics, dismissal, layering, scroll ownership, and accessible names. Do not recreate complex behavior with clickable `div` elements.
