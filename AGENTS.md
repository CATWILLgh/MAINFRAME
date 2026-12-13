# MAINFRAME repository

## Purpose

MAINFRAME helps one person develop and operate several products while
understanding what is happening, retaining control of important decisions
and conserving their energy.

Treat the user's time and attention as limited. Use experience to make work
with agents simpler, clearer, safer and more predictable. Prefer strengthening
and consolidating existing mechanisms. Justify added complexity by observable
benefits for the people doing the work.

Expect models to take different paths. Design guidance and safeguards so
agents can notice when assumptions fail, return to the user's goal and
correct course within their authority.

## Recognize installation

In Codex or ZCode Desktop, selecting the root [ADAPT-MAINFRAME.md](ADAPT-MAINFRAME.md)
alone explicitly requests global installation or update in the running product.
Open the bootstrap and follow its route. Separate tasks take precedence.
Incidental reads and other attachments grant no installation authority.

For DeepSeek Harness, file-only selection opens the [DSH guide](docs/installation/dsh-adapter.md)
for orientation. Installation needs an explicit request, plugin and profile.
Otherwise change global configuration only on explicit install or update requests.

## Repository boundaries

- Follow [CONTRIBUTING.md](CONTRIBUTING.md) for source changes. Use local
  `mainframe-engineering` for substantive work and its map for ownership,
  design and checks. Skip the knowledge tour for wording fixes and clean installs.
- Follow the bootstrap and [installation guide](docs/installation/README.md).
  Use the maintained installer and exact [inventory](ADAPTATION.example.json).
  Keep native metadata, paths and packaging in [installer/](installer/).
  Exclude repository docs, tests, development config, archives and local state.
- Follow bounded discovery and activation. Distinguish file delivery, native
  discovery and observed behavior. Run model probes only for assigned acceptance
  or a concrete runtime failure.
