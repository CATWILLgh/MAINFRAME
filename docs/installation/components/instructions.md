# Adapt the global instruction

Use this guide for `instructions.global`. Install it after component identities,
paths, and permissions are known so its references describe the effective
installation.

## Resolve the owner

During adapter development, use current native documentation and a fresh-session
probe to find the effective global instruction owner and precedence. Inspect
only the files that actually affect the installed product. A repository root
instruction such as MAINFRAME's own `AGENTS.md` or `CLAUDE.md` is project
control-plane support, not the global destination.

## Merge by semantics

Preserve every unrelated user-owned rule. Reconcile one identifiable
MAINFRAME-owned semantic section from
[instructions/global.md](../../../instructions/global.md):

- update an existing owned section in place;
- do not append a duplicate because formatting changed;
- do not install compatibility copies into several global instruction systems;
- add native wrapper syntax only to the installed owner;
- keep project facts and target-only paths out of canonical source.

If an existing user rule and the canonical instruction make incompatible
semantic demands, stop on the exact conflict. Do not silently choose, weaken
both into vague wording, or overwrite the user's rule.

## Update only an existing managed instruction

When only the global wording is requested, keep unrelated pending changes
out of the update. Use this route for an existing same-source Desktop
installation on a fully mapped version. Confirm the instruction still
refers to available methods. Use the normal product route for a fresh
install, a source move or coordinated changes to other components.

Run from the MAINFRAME root. Substitute `zcode` for `codex` for ZCode Desktop.

```sh
python3 -B install.py codex plan --surface desktop --instructions-only
python3 -B install.py codex apply --surface desktop --instructions-only
python3 -B install.py codex verify --surface desktop --instructions-only
```

Check the reported owner and plan. Only the managed block, its receipt and
its adaptation row may change. If review is requested, reconcile the user
text as above and add `--instructions-reviewed` to apply. This route cannot
adopt unmanaged text, provision tools or update hooks. A successful
`scoped_update_matches` confirms only this scope. Open a new session to
load the instruction. Other components retain their prior delivery state.

## Verify

Run this fresh-session behavior check during adapter development or explicitly
requested acceptance. An ordinary maintained installation delivers the owner
and may return one fresh-session handoff with verification still pending.

Validate native syntax and effective precedence. Start a new session when the
product reads instructions only at launch. Use a harmless question or diagnostic
that demonstrates the relevant MAINFRAME rule is active and the preserved user
instruction still applies.

Do not claim success from finding the text on disk. Record the effective owner,
reload boundary, preservation evidence, and any instruction-only limitation.
