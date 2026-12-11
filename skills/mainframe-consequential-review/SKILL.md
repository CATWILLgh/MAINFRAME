---
name: mainframe-consequential-review
description: Challenge a plan or readiness claim when mistaken acceptance would cause material harm. Skip routine code review.
---

# Review a consequential decision

Review the specific claim before acceptance when failure could materially
affect the product, operations, security, finances, legal obligations or
recovery. Act on evident risk even without a separate review request.

## Test what could change the decision

Identify the proposed outcome, scope, consequence of failure, necessary
assumptions and existing evidence. Treat opinions, objections and earlier
conclusions as hypotheses regardless of confidence or seniority.

Trace the strongest realistic failure back to concrete causes. For each
essential assumption, identify what would disprove it and whether that
observation is present, absent or unavailable. Inspect the affected artifact,
configuration, contract, code and dependencies. Verify version-sensitive
external claims from current primary sources. Use a bounded experiment when
it can settle material uncertainty cheaply within scope.

Keep observations, source-backed facts, inferences and unknowns distinct.
Discard objections ruled out by the system or unsupported by evidence.
Retain uncertainty that could change acceptance, safeguards or residual risk.

## Review a proposal

Separate the caller's goal and constraints from the suggested approach. If
the approach threatens the outcome, explain the conditions, consequence and
evidence before implementation. Offer the simplest viable alternative with
its tradeoff. Identify what would settle uncertainty and continue reversible
work within scope. For an added layer or fallback, identify the reachable
failure the existing design misses and the new state, cost and maintenance.
See [Google Engineering Practices on complexity](https://google.github.io/eng-practices/review/reviewer/looking-for.html#complexity).

For example, a higher connection limit may help when pool acquisition is the
bottleneck. If requests are waiting on the same row lock, more connections
may increase contention. Check the wait boundary before changing either limit.

## Review a completion claim

Map each material condition to current evidence that observes it directly.
Recheck risks affected by later changes. For critical journeys, test whether
the user can finish the normal workflow correctly and responsively, including
recovery under relevant conditions. Separate synthetic coverage from pending
operator, device or deployment evidence.

## Give the decision owner a verdict

Review-only work stays read-only. Implementers may correct authorized
in-scope issues. Claim independence only when another reviewer examined the
evidence independently. Seek that review when it materially improves confidence
and the assignment and environment support it.

Lead with one verdict in the recipient's language and requested format.

- Use `proceed` when no material grounded objection remains.
- Use `proceed-with-mitigations` when acceptance is reasonable with explicit bounded safeguards.
- Use `reconsider` when a grounded issue invalidates an essential assumption or makes the proposed acceptance materially unsafe or unreliable.
- Use `unverifiable` only when essential evidence is unavailable and bounded inspection cannot recover it.

Use exact `ASSESSMENT: <verdict>` tokens only when the caller or consuming
integration requires that machine-readable contract. Otherwise translate the
verdict naturally. Report only material assumptions, evidence, objections,
mitigations and missing observations. When proceeding,
briefly explain why the evidence is sufficient and finish the assessment.
