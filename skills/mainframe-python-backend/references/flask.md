# Flask

Trace the served application object or application factory, configuration loading, blueprint registration, extension initialization, request hooks, error handlers, and WSGI process command. Preserve the project's factory and extension ownership. Prevent duplicate registration on repeated initialization.

Keep request parsing, response construction, status codes, headers, sessions, CSRF, and error mapping consistent with the established public contract. Authorize the concrete object and action rather than relying only on route access.

Treat Flask's async behavior as version- and deployment-specific. Under ordinary WSGI serving, an async view still occupies a worker for the request and its event loop ends with the view. Do not spawn durable background work from that loop. Check extension compatibility before using it from an async view.

Keep the current server model unless a move to ASGI or an async-first
framework is in scope.

Keep application and request context ownership explicit in tests, callbacks, threads, and workers. Do not retain proxies or request-scoped resources after their context ends.
