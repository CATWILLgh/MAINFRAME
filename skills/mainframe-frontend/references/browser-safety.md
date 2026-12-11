# Browser safety

Treat network responses, URL and history state, browser storage, `postMessage`, pasted or uploaded content, rendered HTML, redirects, downloads, and third-party scripts as trust boundaries. Validate, sanitize, or constrain them according to their contract and consequence.

Never ship secrets in public environment variables, client bundles, static assets, source maps, fixtures, logs, analytics, or browser traces. Keep refresh tokens and long-lived credentials out of script-readable browser storage unless the project's established threat model explicitly accepts that design.

Pair owned generated types with contract evidence. Validate external,
unstable, sensitive or high-impact data at runtime.

Render untrusted HTML only through an appropriate sanitizer and reviewed policy. Preserve the correct parsing, transformation, sanitization, and rendering order. Avoid incompatible repeat passes.

Keep the server authoritative for authorization, tenant isolation, protected mutations, and durable state. Browser visibility and disabled controls are not permission checks.

Check installed framework, CSS and component versions before applying
migration advice. Avoid incidental upgrades.
