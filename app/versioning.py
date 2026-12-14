"""Text views and diffs of stored versions (test plans and generated code)."""

from __future__ import annotations

import difflib
import json

from app.schemas import ArtifactVersion


def code_files(version: ArtifactVersion) -> dict[str, str]:
    return json.loads(version.content)["files"]


def version_text(version: ArtifactVersion) -> str:
    """Plans as pretty JSON; code as all files one after another with a header each."""
    if version.kind == "plan":
        return json.dumps(json.loads(version.content), indent=2, ensure_ascii=False) + "\n"
    parts = []
    for path, source in sorted(code_files(version).items()):
        if not source.strip():
            continue
        parts.append(f"# ===== {path} =====\n{source}")
    return "\n".join(parts)


def diff_versions(old: ArtifactVersion, new: ArtifactVersion) -> str:
    """Unified diff, the same format git and code review tools use."""
    lines = difflib.unified_diff(
        version_text(old).splitlines(keepends=True),
        version_text(new).splitlines(keepends=True),
        fromfile=f"{old.kind} v{old.number}",
        tofile=f"{new.kind} v{new.number}",
    )
    return "".join(lines)
