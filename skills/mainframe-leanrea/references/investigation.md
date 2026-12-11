# Explain a feature

Define the user action, conditions and observable result. Start at the most
specific known anchor, such as a setting key, event name or output field.
Follow the relevant caller and consumer in both directions. Check packaged
configuration, defaults and resources that select the path. Separate a
registered capability from a reachable call and an observed execution.

For Electron, follow the renderer action through any preload bridge, IPC
handler and main-process work to the result the user sees. A shared channel
name can have several callers. Check argument mapping and the response path.
For settings, distinguish the displayed hint, saved value and value actually
used. Check absent, empty and explicit values where they differ. Verify a
reload or restart only when persistence matters and the action is authorized.

## Test the explanation

Choose a case where plausible explanations predict different results. State
the prediction before checking. Vary one input with the rest held constant.
For example, if an export may use either visible rows or all rows, hide one
synthetic row and predict the exported row count. Compare the output, not
just the success message. Check the original and any requested replacement
with the same fixture, including a relevant boundary or failure case.

Use authorized existing traces or a controlled run when execution matters.
Match artifact, inputs and environment. If results disagree, check alternate
paths and stale state. Preserve unresolved contradictions. Without the right
runtime evidence, state the prediction and the missing observation.

## Keep large investigations bounded

Start with counts and paths. Include hidden entries (`rg -uu`) only within
the authorized tree. Inspect small slices. Batch independent reads with
attributable output. Reuse disassembly and inventories only when artifact,
scope and analysis settings match. An available REA integration is optional.
Check the exposed tools and supported formats before relying on them.

For multiple questions, track each claim, evidence location and type, scope
searched and remaining gap in working notes. Mark each answer complete,
partial or unresolved. Identify skipped files, unsupported formats and
truncation that could change a conclusion. No separate report file is needed.
