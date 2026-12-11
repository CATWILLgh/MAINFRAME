# Django

Trace the effective settings module, installed app, URL configuration, middleware order, view or viewset, serializer or form, permission path, model manager, and migration state. Keep Django REST Framework only where it already owns the contract.

Keep authorization close to the concrete queryset, object, and mutation. Validate forms, serializers, and request data at their actual boundary. Preserve response shape, pagination, exception mapping, content negotiation, CSRF, session, and host behavior when those are part of the existing contract.

Treat QuerySets as lazy and inspect evaluation points, relation loading, annotations, ordering, and database round trips. Avoid hidden N+1 behavior, accidental full-table materialization, and business decisions based on stale instances.

Match the installed Django version's async support. Do not call async-unsafe synchronous APIs from an async context. Keep transaction-dependent ORM work in a supported boundary rather than disabling async safety. Verify middleware and deployment mode because sync/async adaptation can change concurrency and performance.

Use the project's migration workflow for assigned schema changes. Check
historical models, forward and reverse operations, rolling compatibility,
locks and rewrites with [data and migrations](data-and-migrations.md).
Preserve applied history.
