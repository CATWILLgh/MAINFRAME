# Pi CLI

Check [Pi CLI documentation](https://pi.dev/docs/latest/) and `pi --help` before use. Use [Pi session documentation](https://pi.dev/docs/latest/sessions) when exact continuation behavior matters.

Start with `pi -p --mode json <prompt>` in the exact project root. Use the returned session ID or select an explicit project session through the documented option. Continue the same result with `pi -p --mode json --session <session-id-or-path> <correction>`.

For review, verify installed tool names and allow only read tools such as `read`, `grep`, `find`, and `ls`. Do not use `--continue` for overlapping sessions, `--no-session` when continuation is required, or enable write and shell tools for a read-only assignment.
