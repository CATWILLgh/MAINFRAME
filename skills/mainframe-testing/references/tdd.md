# Behavior-driven red, green, refactor

- **Red.** Derive observable behavior from accepted requirements, contracts
  and relevant authoritative sources. Resolve missing product decisions.
  Before changing behavior, reproduce the defect or express the new capability
  at the smallest faithful boundary. Run or reuse a focused failure. Trace the
  request, job or transition to the first incorrect state or decision. Compare
  a working path or test competing explanations directly. Name uncertainties.
  Discard probes broken by setup or fixtures.
- **Green.** Make the smallest complete correction across affected owners.
  Preserve real validation, authorization, serialization, transaction and
  side-effect boundaries under test. Exercise the original entrypoint and
  nearby working paths. Assert the result and protected effects.
- **Refactor.** Once green, simplify where useful and rerun affected checks.

## Faithful tests

- Use deterministic time, seeded randomness, controlled scheduling and isolated data. Synchronize concurrent work with barriers/events or observable conditions, not arbitrary sleeps.
- For a stateful regression, seed the smallest reachable prior state. When timing can change the outcome, exercise the event order or resumption boundary that separates the inputs and check what the consumer sees.
- If faulty writes already produced visible records, exercise a new input, an affected existing record and a similar legitimate record in a fixture. Check what the reader shows after normal processing. If recovery needs a separate repair, report its scope and distinguish fixture evidence from repair verified on the affected target under the caller's authority.
- For imports and backfills, check which records enter and stay out. Cover
  initial activation, both time boundaries, older history and resumed runs.
- Replace external collaborators at a stable boundary with explicit success, failure and ambiguous-outcome behavior. Do not mock the component whose semantics are being claimed.
- Assert observable outcomes, including rejected side effects and cleanup. A call count can support an idempotency claim but cannot by itself prove durable business state.
- When a retry consults external history, exercise a completion through another supported route and a separate intentional action with identical content. Check which intent the evidence confirms, what remains unknown, and how many external effects occur.
- Check that omitting or breaking the claimed behavior or protected effect
  fails the test. Strengthen or replace insensitive checks without dropping
  coverage. Use a cheap isolated baseline when needed. Neither mutation
  infrastructure nor reconstructed failure history is required for every test.
- Test actual database constraints, transactions and migrations on the correct engine. Test serialization and generated artifacts through what their consumers receive.
- Make test names and failures explain the contract.
  Group cases by behavior. Use tables for the same check with different
  inputs. Keep expected outcomes visible and mutable setup isolated per case.
  Share minimal fixture builders where they clarify intent. Avoid entire production dumps, credentials, universal helper abstractions and large unrelated setup.
- Preserve meaningful regression coverage during refactoring. Document requirement changes that justify revised tests. Never rewrite expectations to match a defect.

## Exceptions must preserve truth

Validate prose, static metadata and reversible low-impact edits with direct
semantic, schema, link or configuration checks. Avoid assertions that repeat
the text.

For existing implementations, use a cheap authorized disposable baseline to
check sensitivity or report the missing pre-change failure. Never claim
test-first history, revert unrelated work or break a shared checkout.

When only CI can exercise the dependency, select or write that test and obtain
baseline and changed-revision results where authorized. Mark unrun checks.
Local fakes cover orchestration only. Read-only investigators use existing
permitted evidence without editing tests or code.

See [Martin Fowler on TDD](https://martinfowler.com/bliki/TestDrivenDevelopment.html).
TDD alone cannot guarantee correctness.
