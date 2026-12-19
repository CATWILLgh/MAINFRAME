# HTTP and security

Trace the served `http.Handler`, router mounting, middleware order, request
context, session/authentication middleware, error mapping, and response writer.
Preserve method, route, status, headers, media type, schema, pagination,
ordering, and error-envelope behavior unless changing that contract is assigned.

Bound request bodies and remote downloads. Validate path, query, header, and
decoded body values explicitly, including repeated parameters and the difference
between omitted, empty, zero, and invalid values. Decide unknown-field behavior
from the established API contract. Return after writing an error and avoid
partially written success responses.

Authenticate the presented credential and authorize the exact action on the
current resource using trusted server-side state. For cookies and sessions,
preserve Secure, HttpOnly, SameSite, expiry, rotation, revocation, origin and
CSRF behavior. Do not expose credential metadata, encrypted blobs, internal
audit details, raw provider payloads, or unnecessary personal data through a
convenient response projection.

Keep domain errors distinguishable with wrapping and `errors.Is`/`errors.As` so
the transport can map them without string matching. Preserve cancellation and
deadline causes. Follow the [logging baseline](../../mainframe-logging/SKILL.md)
for failure ownership, correlation and redaction, including signed URLs and
authorization headers.

Exercise the mounted router and middleware through [httptest](testing.md)
to check origin, authentication, serialization, headers and status mapping.
