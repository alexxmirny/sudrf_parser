"""Daily entry point for the sudrf.ru case parser.

For every URL in ``urls.txt``:

1. fetch (with retries / 60s timeout, windows-1251 decoding)
2. parse to a structured snapshot
3. compare against the previous snapshot (field-level diff)
4. on change -> append a line to changes.log and flag for notification
5. after all URLs -> fire one Windows toast if anything changed

Run once a day via Windows Task Scheduler (see ``install_task.ps1``).
"""

from __future__ import annotations

import logging
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import cast

from sudrf_parser import diff, fetcher, notify, parsers, store

BASE_DIR = Path(__file__).resolve().parent


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _configure_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


def process_url(url: str) -> dict[str, object] | None:
    """Fetch, parse, diff and persist one URL. Returns a change record or None."""
    try:
        status, html = fetcher.fetch(url)
    except Exception as exc:  # noqa: BLE001
        logging.error("fetch failed for %s: %s", url, exc)
        error_entry: dict[str, object] = {
            "ts": _now(),
            "url": url,
            "kind": "fetch_error",
            "error": str(exc),
        }
        store.append_changelog(BASE_DIR, error_entry)
        return None

    # A non-2xx response (e.g. a leftover 4xx after retries are exhausted)
    # carries no real case data — parsing it would produce a snapshot full of
    # nulls and flood the changelog. Drop it instead of persisting it.
    if not (200 <= status < 300):
        logging.error("non-success status %d for %s; skipping", status, url)
        error_entry = {
            "ts": _now(),
            "url": url,
            "kind": "fetch_error",
            "error": f"HTTP {status}",
        }
        store.append_changelog(BASE_DIR, error_entry)
        return None

    try:
        snapshot: dict[str, object] = parsers.parse(html, url, http_status=status)
    except Exception as exc:  # noqa: BLE001
        logging.exception("parse failed for %s", url)
        error_entry = {
            "ts": _now(),
            "url": url,
            "kind": "parse_error",
            "error": str(exc),
        }
        store.append_changelog(BASE_DIR, error_entry)
        return None

    uid = store.url_id(url)
    previous = store.load_snapshot(BASE_DIR, uid)
    store.save_snapshot(BASE_DIR, uid, snapshot)

    if previous is None:
        logging.info("baseline saved for %s", url)
        return None

    changes = diff.diff_snapshots(previous, snapshot)
    if not changes:
        logging.info("no changes for %s", url)
        return None

    identity = cast(dict[str, object], snapshot.get("identity") or {})
    publish_info = cast(dict[str, object], snapshot.get("publish_info") or {})
    record: dict[str, object] = {
        "ts": _now(),
        "url": url,
        "kind": snapshot.get("kind"),
        "identity": identity,
        "case_number": identity.get("case_number"),
        "modified_at": publish_info.get("modified_at"),
        "summary": diff.summarize(changes),
        "changes": [diff.render(c) for c in changes],
    }
    store.append_changelog(BASE_DIR, record)
    logging.info("CHANGE detected for %s (%s)", url, record["summary"])
    return record


def main() -> int:
    _configure_logging()
    urls_path = BASE_DIR / "urls.txt"
    urls = store.read_urls(urls_path)
    logging.info("processing %d url(s)", len(urls))

    changed: list[dict[str, object]] = []
    for url in urls:
        record = process_url(url)
        if record is not None:
            changed.append(record)

    if changed:
        notify.notify_changes(changed)

    logging.info("done; %d url(s) changed", len(changed))
    return 0


if __name__ == "__main__":
    sys.exit(main())
