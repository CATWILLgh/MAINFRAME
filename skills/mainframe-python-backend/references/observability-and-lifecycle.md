# Observability and lifecycle

For logging changes use the [logging baseline](../../mainframe-logging/SKILL.md) with the
project's existing logger and error reporting. Keep metric labels bounded and
propagate correlation across requests, jobs, outbound calls and realtime events.

Distinguish domain, dependency, programming and cancellation failures.
Propagate them with actionable context and record each once.

Keep liveness separate from readiness. Check only dependencies required to
accept work using bounded, nondestructive probes. Verify migrations, workers,
queues and integrations separately from HTTP availability.

Own long-lived resources at the process or application lifecycle that creates them. Initialize them once per intended process, close them during graceful shutdown, and avoid duplicate startup work under reloaders, prefork servers, tests, or repeated application-factory calls.

Verify WSGI or ASGI server behavior, worker count, preload or reload mode, signal handling, shutdown grace, and in-flight work where lifecycle is part of the risk. Do not infer production behavior from an in-process test client alone.
