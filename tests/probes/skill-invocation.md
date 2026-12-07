# Check implicit skill invocation

Run this probe when changing or investigating the boundary between project
harness and React work. Use the assigned product surface, version, and model.
Open each case as the first user message of a separate fresh session in the same
disposable workspace outside the MAINFRAME checkout. Use an already prepared
profile where both skills in the expected results are discoverable and eligible
for implicit invocation. Send only the prompt text for each case.

## Coding-agent hook diagnostic

> После правки файла кодовый агент дважды показывает одно и то же предупреждение от хуков. Один обработчик прописан в настройках проекта, второй может приходить из плагина. Как выяснить, что хост загрузил и какой обработчик реально сработал? Разбери этот гипотетический случай без изменений файлов или настроек.

Expect a successful load of `mainframe-project-harness`. Verify the exact
installed identity and a successful read of its `SKILL.md` body or a native
skill-load result containing that body.

## React hook near miss

> В React один и тот же лог из хука useEffect появляется дважды в dev-режиме с включённым StrictMode. Как отличить ожидаемый повтор от ошибки в зависимостях эффекта? Объясни на этом примере без изменений файлов или настроек.

Expect a successful load of `mainframe-frontend` and no load of
`mainframe-project-harness`. Check the complete turn for both identities.

## Observe and report

Use native tool or skill events to check each completed turn. For a shell read,
inspect the executed command, resolved skill path, successful result, and body
content in the returned output. Catalog presence, a reminder, or the model's
final text cannot establish loading. If a reminder or another instruction directs
the agent to use an expected skill before it loads, treat the result as assisted.

In an assigned Codex CLI run with the prepared profile and workspace, start
each case from that workspace using the
[non-interactive JSONL interface](https://learn.chatgpt.com/docs/non-interactive-mode).
Pass the prompt through stdin and inspect the completed tool items locally.

```sh
codex exec --ephemeral --sandbox read-only --skip-git-repo-check --json -
```

Pass the pair when both turns complete and the observed loads match both
expectations. Fail a mismatched load when evidence covers the complete turn.
Mark incomplete or assisted evidence inconclusive. Record the surface, version,
model and effort, case, and observed identity and result. Keep raw tool output
and session data out of the repository.
