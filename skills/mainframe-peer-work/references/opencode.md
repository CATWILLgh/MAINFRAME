# OpenCode CLI

Check [OpenCode CLI documentation](https://opencode.ai/docs/cli/) and `opencode run --help` before use.

Start with `opencode run <prompt> --format json --dir <project-root>`. Resume the returned ID with `opencode run <correction> --format json --dir <project-root> --session <session-id>`.

Verify agent and permission controls for the assigned review or implementation. Do not use `--continue` for overlapping sessions, `--fork` for a correction to the same result, `--share` implicitly, or `--auto` as a routine peer-work option. A standalone run does not require exposing a persistent server.
