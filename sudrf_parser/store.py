"""Persistence: URL list, per-URL JSON snapshots and an append-only change log."""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import cast

log = logging.getLogger(__name__)

DATA_DIR = "data"
SNAPSHOTS_DIR = "data"  # snapshots live directly under data/
CHANGELOG = "changes.log"
RAW_HTML_DIR = "html"  # dumps of pages that failed, under data/
RAW_HTML_KEEP_PER_URL = 5  # prune older dumps, keep the newest N per URL


def read_urls(path: Path) -> list[str]:
    """Read a urls.txt file: one URL per line, ``#`` comments and blanks skipped."""
    urls: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        urls.append(line)
    return urls


def url_id(url: str) -> str:
    """Stable short id for a URL (used as the snapshot filename)."""
    return hashlib.sha1(url.encode("utf-8")).hexdigest()[:16]


def _ensure_dirs(base: Path) -> Path:
    data = base / DATA_DIR
    data.mkdir(parents=True, exist_ok=True)
    return data


def snapshot_path(base: Path, uid: str) -> Path:
    return _ensure_dirs(base) / f"{uid}.json"


def load_snapshot(base: Path, uid: str) -> dict[str, object] | None:
    path = snapshot_path(base, uid)
    if not path.exists():
        return None
    try:
        return cast(dict[str, object], json.loads(path.read_text(encoding="utf-8")))
    except json.JSONDecodeError:
        log.warning("corrupt snapshot at %s, treating as missing", path)
        return None


def save_snapshot(base: Path, uid: str, data: dict[str, object]) -> None:
    path = snapshot_path(base, uid)
    _ = path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, sort_keys=False),
        encoding="utf-8",
    )


def append_changelog(base: Path, entry: dict[str, object]) -> None:
    """Append one JSONL line to changes.log (only call when something changed)."""
    path = base / CHANGELOG
    with path.open("a", encoding="utf-8") as fh:
        _ = fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


def save_raw_html(base: Path, uid: str, html: str) -> str:
    """Dump the raw HTML of a page that failed, for later diagnosis.

    Returns the dump path relative to *base* (e.g.
    ``data/html/<utc-ts>_<uid>.html``) so it can be referenced from a
    changelog entry. Only the newest ``RAW_HTML_KEEP_PER_URL`` dumps per
    URL are kept.
    """
    raw_dir = _ensure_dirs(base) / RAW_HTML_DIR
    raw_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
    name = f"{ts}_{uid}.html"
    _ = (raw_dir / name).write_text(html, encoding="utf-8")
    dumps = sorted(raw_dir.glob(f"*_{uid}.html"), key=lambda p: p.name)
    for stale in dumps[:-RAW_HTML_KEEP_PER_URL]:
        try:
            stale.unlink()
        except OSError:
            log.warning("could not prune old html dump %s", stale)
    return f"{DATA_DIR}/{RAW_HTML_DIR}/{name}"
