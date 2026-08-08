"""HTTP fetching with retries, ~60s timeouts and windows-1251 decoding.

sudrf.ru serves case pages as ``text/html; charset=windows-1251`` and is
notoriously slow / overloaded, so we retry on transient errors.
"""

from __future__ import annotations

import logging
import time

import requests

log = logging.getLogger(__name__)

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

# (connect, read) — both bounded so a single request can't hang past ~60s.
DEFAULT_TIMEOUT = (10, 60)
DEFAULT_RETRIES = 4


def fetch(
    url: str,
    *,
    timeout: tuple[float, float] = DEFAULT_TIMEOUT,
    retries: int = DEFAULT_RETRIES,
    backoff_base: float = 2.0,
    session: requests.Session | None = None,
) -> tuple[int, str]:
    """Fetch ``url`` and return ``(status_code, decoded_text)``.

    Retries on connection errors and 5xx (overloaded) responses with
    exponential backoff. Raises :class:`RuntimeError` if all attempts fail.
    """
    sess = session or requests.Session()
    last_exc: BaseException | None = None

    for attempt in range(1, retries + 1):
        try:
            resp = sess.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout)

            # Treat "site overloaded" as transient.
            if resp.status_code >= 500:
                raise requests.HTTPError(f"HTTP {resp.status_code}")

            # The site declares windows-1251. Trust the header when present,
            # otherwise fall back to detection then to windows-1251.
            ctype = resp.headers.get("Content-Type", "")
            if "1251" in ctype.lower():
                resp.encoding = "windows-1251"
            elif "charset=" in ctype.lower():
                resp.encoding = resp.encoding or "windows-1251"
            else:
                resp.encoding = resp.apparent_encoding or "windows-1251"

            return resp.status_code, resp.text

        except Exception as exc:  # noqa: BLE001 — retry anything transient
            last_exc = exc
            if attempt >= retries:
                break
            wait = backoff_base ** attempt
            log.warning(
                "fetch attempt %d/%d failed for %s: %s (retrying in %.1fs)",
                attempt,
                retries,
                url,
                exc,
                wait,
            )
            time.sleep(wait)

    raise RuntimeError(f"Failed to fetch {url} after {retries} attempts: {last_exc}")
