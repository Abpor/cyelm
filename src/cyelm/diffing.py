from __future__ import annotations

import json
from typing import Any

from cyelm.text import escape_controls


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _data_diff(before: Any, after: Any) -> dict[str, Any]:
    if before == after:
        return {"added": [], "changed": [], "removed": []}
    if isinstance(before, list) and isinstance(after, list):
        old = {_canonical(item): item for item in before}
        new = {_canonical(item): item for item in after}
        return {
            "added": [new[key] for key in sorted(new.keys() - old.keys())],
            "changed": [],
            "removed": [old[key] for key in sorted(old.keys() - new.keys())],
        }
    if isinstance(before, dict) and isinstance(after, dict):
        added = [{"key": key, "value": after[key]} for key in sorted(after.keys() - before.keys())]
        removed = [{"key": key, "value": before[key]} for key in sorted(before.keys() - after.keys())]
        changed = []
        for key in sorted(before.keys() & after.keys()):
            if before[key] != after[key]:
                changed.append({"after": after[key], "before": before[key], "key": key})
        return {"added": added, "changed": changed, "removed": removed}
    return {"added": [], "changed": [{"after": after, "before": before}], "removed": []}


def diff_manifests(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    left = before["providers"]
    right = after["providers"]
    differences = {}
    for name in sorted(left.keys() | right.keys()):
        if name not in left:
            differences[name] = {"added": right[name], "changed": [], "removed": []}
        elif name not in right:
            differences[name] = {"added": [], "changed": [], "removed": left[name]}
        elif left[name] != right[name]:
            item = _data_diff(left[name].get("data"), right[name].get("data"))
            if left[name].get("status") != right[name].get("status"):
                item["status"] = {"after": right[name].get("status"), "before": left[name].get("status")}
            differences[name] = item
    return {"different": bool(differences), "providers": differences}


def diff_text(result: dict[str, Any]) -> str:
    if not result["different"]:
        return "No differences.\n"
    lines = []
    for provider, changes in result["providers"].items():
        lines.append(escape_controls(provider))
        if "status" in changes:
            lines.append(f"  status: {changes['status']['before']} -> {changes['status']['after']}")
        for kind in ("added", "removed", "changed"):
            values = changes.get(kind, [])
            if values:
                lines.append(f"  {kind}: {escape_controls(json.dumps(values, sort_keys=True, ensure_ascii=False))}")
    return "\n".join(lines) + "\n"
