# Flows and accessibility

Map entry and prerequisites to reachable states. Include loading, useful empty
states, validation, recoverable failure, unavailability, denial, offline use,
success, cancellation, retry, undo and destructive confirmation as applicable.

Place feedback near its action. Preserve input and context after recoverable
failure. Show the authoritative result on the surface whenever possible.

Say what happened and what the user can do in the product's own terms. Keep provider errors,
stack traces and internal workflow diagnostics in redacted developer telemetry.
Give the user a choice only when each offered action is available and changes
the outcome. Recover automatically when the system can do so safely. While
delivery is uncertain, show the known state, preserve the user's work and offer
retry only after the system establishes that it is safe. Exercise a representative
failure through the rendered UI and assert the message and available actions.

Use semantic HTML first. Preserve meaningful landmarks and headings, visible labels, DOM and reading order, keyboard operation, target size, visible focus, focus restoration, error association, non-color state cues, text alternatives, zoom and reflow, and reduced-motion behavior.

Measure contrast on the rendered foreground/background and essential component-state pairs. A component library does not prove that the assembled interface is accessible.

Exercise the changed path with keyboard-only interaction and the supported narrow layout. Automated accessibility checks add evidence but do not establish full conformance or usability.
