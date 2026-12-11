# Local Go service reload

Preserve an established development command and working reloader. Prefer
one local command that starts and stops the processes it owns. Configure
Air through the project's tool management with a compatible version.
Keep watchers out of production. Air automates building and replacing the Go
process. In-memory state and connections can be lost on each change.

## Make each save predictable

- In `.air.toml`, match the working directory, build package, tags, output, executable,
  arguments and local environment to the actual service. Check the selected
  version's [Air configuration](https://github.com/air-verse/air).
- Watch required inputs, including shared packages and embedded assets.
  Exclude temporary binaries, logs, caches and unrelated frontend output.
  Avoid generator loops. Keep build steps safe to interrupt and startup safe
  to repeat. Check migrations, seeds, schedulers and outbound work before
  running a watcher. Verify the actual local targets and isolate effects.
- Match the stop signal and grace period to [service shutdown](background-and-lifecycle.md).
  Check active requests, workers and long-lived connections. Handle upgraded
  WebSockets separately from HTTP shutdown.

## When React runs alongside Go

Let the existing frontend dev server own browser updates. With Vite, use
React Fast Refresh for eligible edits and route API traffic to the actual
local Go port. Preserve authentication, cookies, origin checks and WebSocket
upgrades. Keep the HMR connection distinct from application sockets. Avoid
competing full-page reloads and rebuilding Go for UI-only edits unless Go
embeds those files in development. Verify production asset packaging separately.

## Verify the loop when in scope

Through the normal dev command, observe a Go edit in the served response
without manual restart. Check a failed build, whether the old process still
answers, and recovery after correction. Verify cleanup without duplicate
listeners or consumers. For a split UI, verify a component edit in the browser
without restarting Go, then an API request after Go reloads. Report which
transitions were actually observed.
