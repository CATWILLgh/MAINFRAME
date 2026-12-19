# TypeScript backend testing

Use `mainframe-testing` for TDD, authority, cost and local/CI decisions.
Check unknown or changed scripts, configuration and fixtures for side effects.
Reuse that evidence for the same check.

- Test calculations, validation and state transitions directly when they
  cover the contract. Exercise handlers, Server Actions, jobs and adapters
  in process with real validation, mapping, authorization and serialization.
- Check generated clients, OpenAPI, emitted files, serialized output and
  migrations through their consumers. Exercise actual engine semantics for
  queries, locks, isolation, constraints, indexes and concurrent writers.
  Require a broker, object store, browser or deployment only for the behavior
  unique to that boundary.
- Control time, retries and interleaving deterministically. Check reachable
  successes, rejections and failures through outcomes and protected side
  effects. Verify mock fidelity and snapshot changes, consolidate duplicate
  cases and preserve types and assertions.

Run the focused proof and nearest relevant fast package checks. Report
untested boundaries.

See [Node.js test runner](https://nodejs.org/api/test.html), [Next.js testing](https://nextjs.org/docs/app/guides/testing), and [NestJS testing](https://docs.nestjs.com/fundamentals/testing).
