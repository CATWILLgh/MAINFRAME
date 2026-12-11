---
name: mainframe-curl-requests
description: Bounded HTTP(S) requests with curl when a narrower client cannot provide the evidence.
---

# Bounded curl requests

Prefer a purpose-built client with narrower access or safer authentication
when it supplies the required evidence. Before sending, verify the target,
environment, endpoint contract, actual effects and evidence needed. A method
name cannot establish safety. Diagnostic authority excludes deployment,
mutation and other external effects. For untrusted URLs, validate scheme,
host, port and redirect boundary.

## Safe request defaults

- Check `curl --version` and the installed manual before relying on a
  version-sensitive option.
- Put `--disable` first so an uninspected user-level curl configuration cannot
  add credentials, proxies, redirects, output paths, or weaker transport
  settings. Omit it only when the assigned operation explicitly depends on a
  known configuration.
- Use HTTPS and constrain allowed protocols. Plain HTTP is acceptable only for
  a verified local plaintext service.
- Set both `--connect-timeout` and `--max-time` according to the operation's
  expected latency.
- Use `--fail` for HTTP failure detection when error bodies are unnecessary.
  It does not suppress successful bodies and can miss authentication failures.
  Discard unneeded bodies with `--output /dev/null` (Windows: `NUL`), or use
  `--out-null` when supported. Review needed, potentially sensitive bodies
  through an authorized protected output boundary before exposing them.
  Use `--fail-with-body` only when the error body is needed and safe to inspect.
- Use `-sS` for machine-oriented output. Capture the HTTP status separately
  with `--write-out` when the result must prove both transport and application
  behavior.
- Let `--data`, `--form`, and other data options choose their normal request
  method. Use `--request` only when the endpoint contract requires an explicit
  override.
- Remember that `-I` changes an HTTP request to HEAD, while `-i` keeps the
  selected method and includes response headers in output.

This HTTPS read reports status and discards the body.

```bash
curl --disable -sS --fail \
  --connect-timeout 3 \
  --max-time 15 \
  --proto '=https' \
  --output /dev/null \
  --write-out '\nHTTP_CODE:%{http_code}\n' \
  'https://example.invalid/resource'
```

Check process exit, HTTP status and any required response structure separately.
For body checks, replace the discard destination with protected output.

The official [failure](https://curl.se/docs/manpage.html#--fail) and
[output](https://curl.se/docs/manpage.html#--output) contracts distinguish
HTTP error handling from response-body suppression.

## Authentication and output

Public requests need no credential lookup. For authenticated calls, use
`mainframe-secrets` and the service's exact scheme. Never assume Bearer.
Prefer native authentication or process-scoped `mainframe-secret run`. Never
read credential files such as `.netrc` yourself, even when curl consumes them.

Keep expanded commands, headers, cookies, environments, authenticated URLs,
traces and unreviewed bodies out of output. Use `--verbose`, `--trace` or
`--trace-ascii` only outside model context with redaction before inspection.
If delivery would expose credentials, report that interface limitation and
avoid improvised storage or transfer.

## Redirects

Do not follow redirects automatically when a request carries authentication or
another sensitive custom header. Inspect the redirect target first. Curl can
send headers supplied with `--header`, including custom API-key headers, on
redirected requests to another host.

When following verified trusted destinations, bound count and protocols.

```bash
--max-redirs 3 --proto-redir '=https'
```

Do not use `--location-trusted` unless forwarding authentication across the
redirect boundary is explicitly required and every destination has been
verified.

## Retries

Retry only repeat-safe operations or those with verified API idempotency.
Do not retry uploads or mutations after uncertain submission. Reconcile
server state first. Check the installed manual's transient errors. Bound
the retry window with `--retry-max-time` and each attempt with `--max-time`.
Avoid `--retry-all-errors` by default.

## TLS and local files

Do not use `--insecure` to make a remote request succeed. For an assigned local
self-signed service, prefer its CA certificate. If an explicitly authorized
insecure probe is the only available diagnostic, label its result as limited
evidence rather than proof of valid production TLS.

For uploads and downloads, resolve the exact local path before execution. Do
not overwrite an existing file without authority. Keep credentials out of URLs,
query strings, filenames, and generated metadata. When the response content or
size is unknown, save it to a bounded temporary location and inspect it before
assigning a final user-owned path. Do not trust a server-provided filename
without validation.
