# GitHub Actions verification

Apply the [shared CI contract](ci.md) to actual workflows, scripts, supported
runners, toolchains and rulesets. Verify installation-specific features against
GitHub.com or GHES documentation.

## Event and gate behavior

Use PR validation and intended default-branch, tag and schedule routes. Add
`merge_group` for required merge-queue checks. Verify the exact head or merge
revision and event against server rules. A manual run cannot prove PR rules.

Workflow branch or path filters can leave required checks pending. A skipped
job can appear successful. Failed prerequisites can prevent dependents from
running. Inspect `needs` and conditions so the stable required gate runs despite
dependency failures, checks actual results and permits only evidenced
non-applicability. Keep required names unambiguous across workflows.

Sources: [Required-check behavior](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/troubleshooting-required-status-checks), [merge queues](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue).

## Trust and reproducibility

Minimize `permissions`, scope OIDC and environments to the job and identity,
and inspect fork and private-repository settings. Never run untrusted PR code
under privileged `pull_request_target` or `workflow_run` credentials. Preserve
artifact trust boundaries and isolate persistent self-hosted runners before
accepting untrusted jobs. Pass event data through quoted environment variables
or structured arguments. Resolve actions and reusable workflows upstream.
Where supported, pin verified full commit SHAs with readable versions and
an update process. Use short-lived identity where supported.

Source: [Secure use](https://docs.github.com/en/actions/reference/security/secure-use).

## Cost and failure diagnostics

Scope validation concurrency by workflow and branch or PR purpose. For
deployments share a target group across competing workflows in the repository.
Check pending-run replacement and avoid canceling an active rollout. Verify
ownership separately across repositories and external controllers.

Budget matrix setup, parallelism and fail-fast diagnostics.
Keep required combinations free of
`continue-on-error`. Follow shared cache and artifact rules, naming artifacts
and preserving bounded, redacted failure reports across retries. Validate
YAML, expressions, scripts and event graphs. Confirm runner behavior, artifacts
and result reporting through authorized hosted evidence.

Sources: [Concurrency](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency), [matrix strategy](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#jobsjob_idstrategy), [caching](https://docs.github.com/en/actions/concepts/workflows-and-actions/dependency-caching), [reruns](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/re-run-workflows-and-jobs).
