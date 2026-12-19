# FastAPI

Start from the served ASGI app and mounts. Trace router inclusion, prefixes,
dependencies, middleware, exception handlers, response models and lifespan.

Keep transport parsing at the edge and business rules in the established service or domain layer. Use request and response models deliberately. Response filtering, aliases, status codes, headers, and documented error bodies are public contract behavior.

Choose `def` or `async def` from the libraries actually called. Await native asynchronous I/O. Keep blocking I/O out of the event loop using the project's established boundary. Do not assume ordinary utility functions are automatically moved to a thread pool.

Own long-lived clients, pools, and shared resources through the application's established lifespan. Construct and close event-loop-bound objects in the correct loop. Check mounted applications and tests because their lifespan behavior may differ.

Use in-process background tasks for local completion work. Route durable,
cross-instance, long-lived or reliably retried work to the established worker.

Verify security dependencies against the concrete resource and action. Do not treat a valid token, a populated user object, or router-level authentication as sufficient authorization.
