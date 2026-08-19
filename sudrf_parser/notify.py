"""Windows toast notifications on change.

Uses ``win11toast`` on Windows and degrades silently everywhere else.
"""

from __future__ import annotations

import logging
from typing import cast

log = logging.getLogger(__name__)


def notify_changes(change_groups: list[dict[str, object]]) -> bool:
    """Fire a single toast summarising every changed URL for this run.

    Each entry is a changelog record with at least ``url``, ``identity``/
    ``case_number`` and ``summary``. Returns True if a toast was sent.
    """
    try:
        from win11toast import toast
    except Exception as exc:  # noqa: BLE001 — not Windows or lib missing
        log.info("toast notification skipped (win11toast unavailable: %s)", exc)
        return False

    title = f"СудДело: изменения по {len(change_groups)} делу(ам)"

    lines: list[str] = []
    for group in change_groups:
        identity = cast(dict[str, object], group.get("identity") or {})
        label = (
            identity.get("case_number")
            or group.get("case_number")
            or identity.get("uid")
            or group.get("url")
            or "?"
        )
        lines.append(f"{label}: {group.get('summary', '')}")

    body = "\n".join(lines)[:600]
    try:
        _ = toast(title, body)
    except Exception as exc:  # noqa: BLE001
        log.warning("toast notification failed: %s", exc)
        return False
    log.info("toast sent (%d group(s))", len(change_groups))
    return True
