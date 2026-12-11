# Codex CLI

Check [Codex non-interactive documentation](https://learn.chatgpt.com/docs/non-interactive-mode) and `codex exec --help` before use.

Start with `codex exec --json -C <project-root> <prompt>`. For a read-only review, select the documented read-only sandbox before execution. Resume the exact ID from the JSONL stream with `codex exec resume --json <session-id> <correction>`.

Do not use `resume --last` for overlapping sessions. Do not use `--ephemeral` when continuation is required. Keep normal approval and sandbox controls. Avoid `--dangerously-bypass-approvals-and-sandbox`.
