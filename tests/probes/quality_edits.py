"""Isolated edit fixtures for registered Desktop callbacks."""
from test_database_advice import JS, TLS


def batch_edit(root, index):
    # One real multi-path tool call. All eight functions need metrics on both passes.
    changes = {}
    blocks = []
    for i in range(8):
        path = root / f"part{index}-{i}.ts"
        old = f"  return {i};"
        new = ("  record();\n" if i == 7 else "") + f"  return {i + 1};"
        if i == 0:
            new = "  return new Promise(async resolve => resolve(1));"
        body = f"export function work{i}() {{\n" + "  tick();\n" * (98 if i < 7 else 97) + old + "\n}\n"
        path.write_text(body)
        changes[path] = body.replace(old, new)
        lines = "".join("+" + line + "\n" for line in new.splitlines())
        blocks.append(f"*** Update File: {path.name}\n@@\n-{old}\n{lines}")
    change = "*** Begin Patch\n" + "".join(blocks) + "*** End Patch\n"
    data = dict(session_id="shared", agent_id=f"{root.name}-agent{index}", tool_use_id=f"{root.name}-op{index}",
                cwd=str(root), tool_name="apply_patch", tool_input={"command": change})
    return changes, data, {"ok": True}


def edit(product, root, index, case):
    if case == "batch":
        return batch_edit(root, index)
    shared = case == "update-overlap"
    name = f"{root.name}-service{0 if shared else index}.ts"
    path = root / name
    data = dict(session_id="shared", tool_use_id=name, cwd=str(root))
    if case.startswith("update"):
        base = 0 if shared else index
        operation = f"{name}-{index}" if shared else name
        data["tool_use_id"] = operation
        old = f"  return {base};"
        new = f"  return new Promise(async resolve => resolve({index}));"
        before = f"export function work{base}() {{\n{old}\n}}\n"
        if case == "update-pair":
            old = "  const value = 0;\n" + old
            new = "  const value = 1;\n" + new
            before = f"export function work{index}() {{\n{old}\n}}\n"
        if case == "update-complexity":
            new = "  " + "".join(f"if (v === {i}) return {i}; " for i in range(35)) + "return -1;"
            before = (f"export function inherited{index}(v) {{\n{new.replace('===', '>')}\n}}\n"
                      f"export function work{index}(v) {{\n{old}\n}}\n")
        if case in ("update-threshold", "update-pair-threshold"):
            if case == "update-pair-threshold":
                old = "  const value = 0;\n" + old
            before = (f"export function work{index}(v) {{\n"
                      + "".join(f"  if (v === {i}) return {i};\n" for i in range(15))
                      + old + "\n}\n")
            new = f"  return v === 15 ? 15 : {index};"
            if case == "update-pair-threshold":
                new = "  const value = 1;\n" + new
        path.write_text(before)
        if product == "codex":
            removed = old.replace("\n", "\n-")
            added = new.replace("\n", "\n+")
            change = f"*** Begin Patch\n*** Update File: {name}\n@@\n-{removed}\n+{added}\n*** End Patch\n"
            data.update(agent_id=operation, tool_name="apply_patch", tool_input={"command": change})
            response = {"ok": True}
        else:
            data.update(tool_name="Edit", tool_input=dict(file_path=str(path), old_string=old, new_string=new))
            response = dict(filePath=str(path), originalFile=before, oldString=old, newString=new, replaceAll=False)
        return {path: before.replace(old, new)}, data, response
    if case == "complexity":
        source = (f"export function work{index}(value) {{\n"
                  + "".join(f"  if (value === {i}) return {i};\n" for i in range(35))
                  + "  return -1;\n}\n")
    elif case == "clean":
        source = TLS.replace("rejectUnauthorized: false", "rejectUnauthorized: true")
    elif case == "mixed":
        # All files reach the same scanners. Vary findings and exact lines independently.
        source = "\n" * index + ("" if index & 1 else "// ") + TLS
        source += "new Promise(" + ("async " if index & 2 else "") + "resolve => resolve(1));\n"
    elif case == "security":
        source = TLS
    else:
        source = JS + TLS + f"await Promise.all(urls{index}.map(url => fetch(url)));\n"
    if product == "codex":
        lines = "".join("+" + line for line in source.splitlines(True))
        change = f"*** Begin Patch\n*** Add File: {name}\n{lines}*** End Patch\n"
        data.update(agent_id=name, tool_name="apply_patch", tool_input={"command": change})
        response = {"ok": True}
    else:
        data.update(tool_name="Write", tool_input={"file_path": str(path), "content": source})
        response = dict(filePath=str(path), content=source, type="create", originalFile=None)
    return {path: source}, data, response


class Overlap:
    """Only the final write is still attributable at the common PostToolUse barrier."""

    quality = ("Code-quality protection unavailable (non-blocking), verify directly:\n"
               "  - Cannot isolate this edit. Review the affected diff directly.")

    def __init__(self, product, workers):
        from installer.codex_hook import FALLOW_ATTRIBUTION_UNAVAILABLE
        from installer.zcode_hook import FALLOW_UNAVAILABLE
        self.fallow = FALLOW_ATTRIBUTION_UNAVAILABLE if product == "codex" else FALLOW_UNAVAILABLE
        self.expected = workers - 1 if product == "codex" else int(workers > 1)
        self.received = [()] * (workers - 1)

    def accept(self, index, message):
        notices = message.split("\n\n") if message else []
        if len(set(notices)) != len(notices) or set(notices) - {self.quality, self.fallow}:
            return ["unexpected advice for superseded edit"]
        self.received[index] = notices
        return []

    def issues(self):
        return ["missing or duplicate attribution notice" for notice in (self.quality, self.fallow)
                if sum(notice in group for group in self.received) != self.expected]
