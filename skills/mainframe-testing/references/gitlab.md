# GitLab CI verification

Apply the [shared CI contract](ci.md) to the installed GitLab version and
edition. Inspect runner executor, merged includes, workflow and job rules,
protected resources and merge checks. Verify feature and syntax availability
on self-managed installations.

## Choose the pipeline that proves the claim

Coordinate `workflow: rules` and job rules to cover merge requests without
duplicate branch pipelines. Check required MR rules at the documented root
boundary even with conditional includes. Ordinary MR pipelines check source
content. Verify settings for merged-results or merge-train claims.

Identify which pipeline controls merge acceptance. A newer branch failure
may coexist with an older successful MR. Inspect `Pipelines must succeed`,
skipped-pipeline handling, manual jobs and context-dependent `allow_failure`
defaults inside and outside `rules`. Keep required checks mandatory.

Sources: [MR pipelines and fork behavior](https://docs.gitlab.com/ci/pipelines/merge_request_pipelines/), [merge trains](https://docs.gitlab.com/ci/pipelines/merge_trains/), [merge checks](https://docs.gitlab.com/user/project/merge_requests/auto_merge/#require-a-successful-pipeline-for-merge), [allow_failure](https://docs.gitlab.com/ci/yaml/#allow_failure).

## Graph, artifacts and resource use

Use `needs` for real dependencies with explicit artifact transfer. Mark
`optional: true` only if a conditional producer can safely be absent. Track
shard membership and isolate job data and services. Keep protected caches
separate unless explicitly agreed. Avoid overlapping cache and artifact paths.

Apply `interruptible` only to cancelable jobs. Verify `workflow:auto_cancel`
semantics. A [resource group](https://docs.gitlab.com/ci/resource_groups/)
serializes participating jobs within a project. Check process mode and
whether a trigger waits for downstream completion. Ensure the deployment
owner still protects the target after a job hands off asynchronous work.
Check [outdated deployment protection](https://docs.gitlab.com/ci/environments/deployment_safety/)
and manual retries. Job start order can differ from commit order.
Limit `retry` to identified transient infrastructure failures.

Sources: [needs](https://docs.gitlab.com/ci/yaml/needs/), [caching](https://docs.gitlab.com/ci/caching/), [interruptible](https://docs.gitlab.com/ci/yaml/#interruptible), [retry](https://docs.gitlab.com/ci/yaml/#retry), [resource_group](https://docs.gitlab.com/ci/yaml/#resource_group), [pipeline efficiency](https://docs.gitlab.com/ci/pipelines/pipeline_efficiency/).

## Trust and validation

A parent-project fork MR pipeline can combine contributor-controlled code with
parent runners and variables. Verify actual protected resource access before
triggering it, including paths without UI warnings. Use disposable test
credentials, scoped job tokens, separate release authority and required
protected environments. Maintain verified immutable includes and images where
supported. Preserve resource protections.

CI Lint can check includes and simulate pipeline creation. Its default UI
push simulation for the default branch leaves MR, fork, scheduled and train
behavior unproved. Check those routes through rules and authorized matching
runs. Verify service readiness, runner behavior, test collection and artifacts.

Sources: [Fork MR resources](https://docs.gitlab.com/ci/pipelines/merge_request_pipelines/#use-with-forked-projects), [CI Lint](https://docs.gitlab.com/ci/yaml/lint/), [YAML reference](https://docs.gitlab.com/ci/yaml/).
