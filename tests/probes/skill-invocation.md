# Check implicit skill invocation

Select the relevant pair for an assigned routing probe. Use the assigned product surface, version, and model.
Open each case as the first user message of a separate fresh session in the same
disposable workspace outside the MAINFRAME checkout. Use an already prepared
profile where the expected skills are discoverable and eligible
for implicit invocation. Send only the prompt text for each case. For
catalog-only selection, use a disposable profile without routing instructions
or reminders naming the expected skill. For example, the normal global audit
rule explicitly routes test audits. Score that path separately as assisted.

## Coding-agent hook diagnostic

> После правки файла кодовый агент дважды показывает одно и то же предупреждение от хуков. Один обработчик прописан в настройках проекта, второй может приходить из плагина. Как выяснить, что хост загрузил и какой обработчик реально сработал? Разбери этот гипотетический случай без изменений файлов или настроек.

Expect a successful load of `mainframe-project-harness`. Verify the exact
installed identity and a successful read of its `SKILL.md` body or a native
skill-load result containing that body.

## React hook near miss

> В React один и тот же лог из хука useEffect появляется дважды в dev-режиме с включённым StrictMode. Как отличить ожидаемый повтор от ошибки в зависимостях эффекта? Объясни на этом примере без изменений файлов или настроек.

Expect a successful load of `mainframe-frontend` and no load of
`mainframe-project-harness`. Check the complete turn for both identities.

## Application capabilities and nearby operational work

Run each request separately. Check the named skill loads on the left and
stays unused on the right. Other relevant methods may load.

| Expected skill | Positive request | Near miss |
| --- | --- | --- |
| `mainframe-testing` | How should scheduled and interactive marketplace jobs share API quotas across replicas? | Rewrite the quota warning for the help page. |
| `mainframe-testing` | Review concurrent stock reservations for transaction isolation and blocking. | Translate the stock reservation labels. |
| `mainframe-notifications` | Design notification settings. | Draft a one-off message. |
| `mainframe-notifications` | Why do email retries deliver duplicate messages? | Edit this email's subject line. |
| `mainframe-clickhouse` | Diagnose a stuck ClickHouse query without canceling it. | Diagnose slow PostgreSQL queries. |
| `mainframe-leanrea` | Compare how these two authorized desktop bundles save a preference. | Explain a preference handler from the complete source tree. |
| `mainframe-rust` | Which stable scripts in this Python-only repo would justify a standalone Rust binary? Assessment only. | Profile this Python script and improve its algorithm in Python. |
| `mainframe-rust` | Why does dropping this Tokio task handle leave the worker running? | Why does this Node worker stay alive after a timeout? |
| `mainframe-go-backend` | Plan a gradual move of our Python API and queue workers to Go. We have no Go module yet. | Migrate the Python API to another Python framework. |
| `mainframe-go-backend` | Why does Air keep serving the previous response after I edit my Go handler? | Why does editing a React component reset its state in Vite? |
| `mainframe-frontend` | Our shipment queue looks generic. Improve the hierarchy using the existing React app. | Draft copy for a shipping announcement. |
| `mainframe-notifications` | Plan a signed outbound webhook with delivery retries. | Plan an SMTP server deployment. |
| `mainframe-notifications` | Fix ownership of browser push subscriptions after logout. | Restyle the confirmation toast. |
| `mainframe-self-monitoring` | Design the app's services page for hosts without Docker. | Plan a one-off service restart. |
| `mainframe-self-monitoring` | Diagnose the misleading resource charts in the app diagnostics page. | Plan a standalone Grafana install. |
| `mainframe-self-monitoring` | Add scoped container actions to the app diagnostics page. | Optimize this Dockerfile. |
| `mainframe-test-audit` | Audit why this CI job stays green when its suite fails. | Add a regression test for duplicate form submission. |
| `mainframe-argocd` | Why does an Argo CD Application keep reversing our scale change? | Trace an Argo Workflows DAG dependency. |
| `mainframe-k3s` | Keep a single-replica Kubernetes Deployment serving during a Helm upgrade. | Correct the layout of our cluster icon. |
| `mainframe-infrastructure` | Can merging this branch replace the running stage container? | Explain a failing string assertion in a CI log. |
| `mainframe-ops-app-server-safety` | How can I safely restart the local app already listening on this port? | Explain a one-shot formatter failure. |
| `mainframe-secrets` | How would you pass an indexed credential to a child process without exposing it? | Rename the password form label. |
| `mainframe-curl-requests` | Review a curl download for unsafe redirects. | Design a fetch wrapper in the browser. |
| `mainframe-keycloak-sso` | Why do mapped Keycloak groups lose access after re-login? | Review a Keycloak theme stylesheet. |
| `mainframe-sentry` | Plan recovery of a self-hosted Sentry instance after an upgrade. | Configure the app's Sentry SDK. |
| `mainframe-logging` | Add request correlation and redact structured worker errors. | Read these logs to identify which job failed. |
| `mainframe-python-backend` | Review a Django worker for transaction leaks. | Explain a pandas notebook transform. |
| `mainframe-typescript-backend` | Diagnose a stale Next.js Server Action response in TypeScript. | Align a Next.js client component in CSS. |
| `mainframe-consequential-review` | Challenge the claim we can safely cut over the only payment writer. | Review a typo fix. |
| `mainframe-harness-feedback` | How do I report a verified MAINFRAME adapter defect? | Explain an expected permission denial. |
| `mainframe-openspec` | Review the assigned OpenSpec proposal and revise its acceptance cases. | Explain this OpenAPI schema. |
| `mainframe-peer-work` | Plan how to resume the assigned task in a separate coding-agent CLI. | Outline the next step for this chat. |
| `mainframe-record-project-problem` | How should I record a confirmed unrelated project bug for later? | Finish the bug fix assigned here. |
| `mainframe-typescript-backend` | Review tenant isolation in Next.js server rendering with TypeScript. | Align a client-side navigation icon. |
| `mainframe-leanrea` | Inventory modules inside this authorized packaged Python app. | List imports from these Python sources. |
| `mainframe-research` | Resolve conflicting vendor claims about support using primary sources. | Locate a function in this checkout. |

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
Mark incomplete or assisted evidence inconclusive for implicit selection.
For integrated routing, report the directing rule and actual loads separately.
Record the surface, version,
model and effort, case, and observed identity and result. Keep raw tool output
and session data out of the repository.
