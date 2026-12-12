# When a blocked ZCode Desktop goal keeps running

Use this route in the primary Desktop session when an unchanged external
blocker prevents all remaining work. First finish independent work, fix
repairable failures, use new inputs and follow jobs you agreed to monitor.

Compare the unmet condition and next possible action across rounds.
Another ticket or a new check can still advance the goal. Rewording
the same blocker cannot. On an unchanged blocker use the applicable pause
route below. Report progress, checks and resumption condition. Save progress
within write authority and leave verification pending.

**Pause on the goal card** preserves the goal for the caller. Resume on the
same card or with `/goal resume` after the prerequisite changes. A textual
blocker report and an unanswered question can both be followed by another
verification. A blocking `Stop` hook asks the agent to keep working.

**An agent-initiated stop has a wider scope.** On the inspected Desktop
4.0.0.10870 build, the primary agent can request one when the App session
controls are available and permitted. Use it only when the caller authorized
stopping this session's foreground work on the demonstrated blocker, including
interrupting a new direction in that execution and holding queued input.
For goal-only authority, use the goal-card handoff.

- Check for new user directions and ongoing work. If either can make progress,
  continue it. If interrupting other work would exceed the caller's authority,
  give the goal-card handoff.
- Use the host's identity for the current primary session. On this build the
  native Bash tool supplies `ZCODE_SESSION_ID`. Read only that value if needed.
  Use `ReadSession` with that ID and `view: summary`. Require the matching
  session, a current `executionId`, and `interruptSession` in `availableActions`.
- Request `InterruptSession` once for **that session and that execution**,
  passing the observed ID as `expectedExecutionId`. Honor native approvals.
  If the execution ID changes, leave the new execution running. Never rebind
  this stop to it. On rejection, uncertain outcome or missing capability,
  leave control with the caller.

Input can arrive between the summary and the stop. The execution check does
not compare the goal ID or queue revision, and the summary does not establish
an empty queue. An accepted stop can hold queued input, and cancellation
can prevent the agent from receiving its own receipt.
Confirm the card shows paused. An `applied` receipt alone cannot prove it.
On resume, recheck the prerequisite and pick up the remaining work.

[ZCode Desktop goal controls](https://zcode.z.ai/en/docs/goal)
