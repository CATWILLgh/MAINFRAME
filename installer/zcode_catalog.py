"""Reconcile a missing retained ZCode catalog with the current source checkout."""
import json
from pathlib import Path

from .core import Change, Conflict, digest, encode_json, observed, regular_bytes
from .shared import inventory
from .state import set_component
from .zcode import REFRESH_SKILLS_ACTION


def plan_catalog_rebind(adapter):
    if regular_bytes(adapter.journal) is not None:
        raise Conflict("Recover the interrupted ZCode transaction first.")
    inventory(adapter.root, "zcode")  # Includes Git ignore checks for local catalog metadata.
    snapshot = observed(adapter.receipt_path)
    receipt = adapter.receipt(snapshot)
    if receipt.get("source") != str(adapter.root):
        raise Conflict("Catalog repair requires an existing same-source ZCode installation.")
    relative = Path("shared/credentials/credentials-index.md")
    old = Path(receipt.get("credential_source", receipt["source"])) / relative
    target = adapter.root / relative
    files = receipt["files"]
    record = files.get(str(old), {})
    if adapter.index != old or record.get("component") != "shared.credentials index" or record.get("retain") is not True:
        raise Conflict("ZCode has no matching retained credential index in its ownership receipt.")
    if old != target and (old.exists() or old.resolve() != old or str(target) in files):
        raise Conflict("The prior catalog still exists or its ownership is ambiguous. Reconcile both catalogs first.")
    catalog, mode = observed(target)
    if catalog is None:
        raise Conflict("Catalog repair requires an existing catalog in this checkout.")
    skill = adapter.skills / "mainframe-secrets/SKILL.md"
    skill_snapshot = observed(skill)
    data, skill_mode = skill_snapshot
    skill_record = files.get(str(skill), {})
    if (skill_record.get("component") != "skills.mainframe-secrets" or skill_record.get("owned") is not True
            or skill_record.get("retain") or data is None or digest(data) != skill_record.get("sha256")
            or skill_mode != skill_record.get("mode")):
        raise Conflict("The installed secrets skill is unowned, edited or missing; preserve it for review.")
    reference = f"`{old}`".encode()
    if data.count(reference) != 1:
        raise Conflict("The installed skill has no unique reference to its receipted catalog.")
    updated = data.replace(reference, f"`{target}`".encode())
    changes = [Change.from_snapshot(skill, skill_snapshot, updated, skill_mode, skill_record["component"])]
    if old != target:
        del files[str(old)]
        files[str(target)] = {**record, "owned": False, "mode": mode, "sha256": digest(catalog)}
        skill_record["sha256"] = digest(updated)
        receipt["credential_source"] = str(adapter.root)
        changes.append(Change.from_snapshot(adapter.receipt_path, snapshot, encode_json(receipt),
                                            snapshot[1], "ownership receipt"))
        state_snapshot = observed(adapter.state_path)
        if state_snapshot[0] is not None:
            state = json.loads(state_snapshot[0])
            owner = state.get("target", {})
            if (state.get("schema_version") != 2 or owner.get("mainframe_root") != str(adapter.root)
                    or owner.get("config_home") != str(adapter.zcode) or owner.get("product") != "zcode"
                    or owner.get("surface") != "desktop"):
                raise Conflict("Catalog repair found adaptation state from another installation.")
            set_component(state, ("skills", "mainframe-secrets"), delivery="installed", verification="pending",
                          next_action=REFRESH_SKILLS_ACTION)
            actions = state.setdefault("next_actions", [])
            if REFRESH_SKILLS_ACTION not in actions:
                actions.append(REFRESH_SKILLS_ACTION)
            changes.append(Change.from_snapshot(adapter.state_path, state_snapshot, encode_json(state),
                                                state_snapshot[1], "adaptation state"))
    return changes, {"delivery_mode": "ZCode credential catalog reference only", "catalog": str(target),
                     "changes": [change.summary() for change in changes if change.needed],
                     "native_acceptance": REFRESH_SKILLS_ACTION}
