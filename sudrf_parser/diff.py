"""Field-level diffing of two snapshots.

Produces a list of structured changes. Paths use dot/bracket notation, e.g.
``events[3].result`` or ``appeals[0].timeline[1].date``. Only ``meta.fetched_at``
is ignored (it changes every run by definition).
"""

from __future__ import annotations

import re
from typing import TypedDict, cast


class Change(TypedDict):
    path: str
    old: object
    new: object
    kind: str  # "added" | "removed" | "changed"


# Paths whose changes are not meaningful diff signals.
_IGNORE_PATHS = {"meta.fetched_at"}


def _format(value: object) -> str:
    if value is None:
        return "∅"
    if isinstance(value, str):
        v = value if len(value) <= 60 else value[:57] + "…"
        return f'"{v}"'
    return repr(value)


def _diff(old: object, new: object, path: str, out: list[Change]) -> None:
    if path in _IGNORE_PATHS:
        return

    if isinstance(old, dict) and isinstance(new, dict):
        old_d = cast(dict[str, object], old)
        new_d = cast(dict[str, object], new)
        for key in old_d.keys() | new_d.keys():
            child = f"{path}.{key}" if path else key
            if key not in old_d:
                out.append({"path": child, "old": None, "new": new_d[key], "kind": "added"})
            elif key not in new_d:
                out.append({"path": child, "old": old_d[key], "new": None, "kind": "removed"})
            else:
                _diff(old_d[key], new_d[key], child, out)
        return

    if isinstance(old, list) and isinstance(new, list):
        old_l = cast(list[object], old)
        new_l = cast(list[object], new)
        for i in range(max(len(old_l), len(new_l))):
            child = f"{path}[{i}]"
            if i >= len(old_l):
                out.append({"path": child, "old": None, "new": new_l[i], "kind": "added"})
            elif i >= len(new_l):
                out.append({"path": child, "old": old_l[i], "new": None, "kind": "removed"})
            else:
                _diff(old_l[i], new_l[i], child, out)
        return

    if old != new:
        out.append({"path": path, "old": old, "new": new, "kind": "changed"})


def diff_snapshots(old: dict[str, object], new: dict[str, object]) -> list[Change]:
    """Return a list of field-level changes from ``old`` to ``new``."""
    out: list[Change] = []
    _diff(old, new, "", out)
    return out


def _top_section(path: str) -> str:
    """First path segment, e.g. ``events[3].result`` -> ``events``."""
    m = re.match(r"^([^\.\[]+)", path)
    return m.group(1) if m else path


def summarize(changes: list[Change]) -> str:
    """One-line summary like ``events: 2, main: 1`` from a change list."""
    counts: dict[str, int] = {}
    for change in changes:
        top = _top_section(change["path"])
        counts[top] = counts.get(top, 0) + 1
    return ", ".join(f"{section}: {n}" for section, n in counts.items()) or "no details"


def render(change: Change) -> str:
    path = change["path"]
    kind = change["kind"]
    if kind == "added":
        return f"+ {path} = {_format(change['new'])}"
    if kind == "removed":
        return f"- {path} (was {_format(change['old'])})"
    return f"~ {path}: {_format(change['old'])} -> {_format(change['new'])}"
