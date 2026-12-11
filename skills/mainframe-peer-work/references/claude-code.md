# Claude Code CLI

Check [Claude Code CLI reference](https://code.claude.com/docs/en/cli-reference) and `claude --help` before use.

Start with `claude -p <prompt> --output-format json`. Resume the returned ID with `claude -p --resume <session-id> <correction> --output-format json`. For agreed `--background` work, attach, check completion or stop through native session commands.

Enforce read-only reviews through documented tool and permission restrictions. Do not use `--continue` for overlapping sessions, `--no-session-persistence` when continuation is required, or `--dangerously-skip-permissions` as a routine peer-work option.
