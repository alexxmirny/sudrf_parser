# AGENTS.md

Guidance for AI agents working in this repo.

## What this is

A Python parser that watches a list of [sudrf.ru](https://sudrf.ru) court case
URLs (`urls.txt`), scrapes the server-rendered HTML into structured JSON
snapshots, diffs them field-by-field against the previous run, and fires a
Windows toast when anything changed. Designed to run **once a day** via
Windows Task Scheduler.

There is **no browser / no JS execution** — everything is parsed from static
HTML with BeautifulSoup + lxml. The site serves `windows-1251`.

## Quick commands

The project uses a venv at `.venv` (configured in `pyproject.toml`).

```powershell
# Set up (first time)
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt

# Run one poll manually
.venv\Scripts\python run.py

# Register / refresh the daily scheduled task (22:00)
powershell -ExecutionPolicy Bypass -File .\install_task.ps1

# Type-check (pyright is the configured checker, Python 3.11 target)
.venv\Scripts\python -m pyright
```

There is **no test suite** in this repo. Verify changes by type-checking and,
where relevant, running `run.py` against `urls.txt`.

## Pipeline (run.py → modules)

`process_url(url)` in `run.py` is the spine. For each URL:

1. **fetch** (`sudrf_parser/fetcher.py`) — `requests` with ~60s timeouts and
   retries on transient errors (connection errors, `408`, `429`, any `5xx`),
   honoring `Retry-After`. Raises `RuntimeError` if all attempts fail.
2. **guard** — a non-2xx response is treated as a failure: a `fetch_error` line
   is appended to `changes.log` and the data is **dropped** (no snapshot
   written, no diff). A 2xx page whose parse carries `meta.warnings`
   (`main_section_missing`, `registry_table_not_found`, `tab_cont_mismatch`)
   is dropped the same way with a `parse_warning` line — sudrf sometimes
   serves half-rendered pages that would otherwise wipe good data. In every
   dropped-with-a-body case the raw HTML is dumped to
   `data/html/<utc-ts>_<uid>.html` (newest 5 per URL kept) and referenced
   from the log line via its `html` field, so failures can be diagnosed
   offline. Never persist a failed or broken response.
3. **parse** (`sudrf_parser/parsers.py`) — dispatches by URL to
   `parse_registry` (`name_op=r_juid`) or `parse_case` (`name_op=case`).
4. **diff** (`sudrf_parser/diff.py`) — field-level diff against the prior
   snapshot; `meta.fetched_at` is ignored.
5. **store** (`sudrf_parser/store.py`) — writes `data/<sha1-prefix>.json` and
   appends one JSONL line per changed URL to `changes.log`.
6. **notify** (`sudrf_parser/notify.py`) — one toast total, after all URLs.

A change record is only logged when something actually changed; the first run
for a URL just stores a baseline (no log line).

## Module map

| File | Responsibility |
| --- | --- |
| `run.py` | Daily entry point; fetch→parse→diff→store→notify. |
| `sudrf_parser/fetcher.py` | HTTP, retries, timeouts, windows-1251 decode. |
| `sudrf_parser/parsers.py` | Registry + first-instance + cassation parsers. |
| `sudrf_parser/diff.py` | Field-level diff, summary, human-readable render. |
| `sudrf_parser/store.py` | URL list, snapshots, changelog, raw-HTML dumps. |
| `sudrf_parser/notify.py` | Windows toast; degrades silently off-Windows. |

Smoke-test the toast with `python run.py --test-notify`.

## Page layouts

Two URL kinds, auto-detected:

- **Registry** (`name_op=r_juid`) — all cases sharing a УИД.
- **Case detail** (`name_op=case`) — one case. Two sub-layouts detected from
  the visible tab labels:
  - *first instance*: ДЕЛО, ДВИЖЕНИЕ ДЕЛА, ЛИЦА, СТОРОНЫ, ОБЖАЛОВАНИЕ
  - *cassation*: ПРОИЗВОДСТВО, РАССМОТРЕНИЕ В НИЖЕСТОЯЩЕМ СУДЕ, СЛУШАНИЯ,
    ЖАЛОБЫ, ЛИЦА, СТОРОНЫ

Layout detection keys off **tab label text**, not `delo_id` — keep it that way.

## Conventions

- **Snapshots are append-ish, never mutate history.** `data/*.json` holds the
  latest snapshot per URL; `changes.log` is append-only JSONL. Bump
  `schema_version` in the snapshot dict if you change the shape.
- **Adding a parsed field** is usually just a new row in one of the `_*_MAP` /
  `_*_LABELS` tables at the top of `parsers.py` (e.g. `_MAIN_LABELS`,
  `_EVENTS_MAP`). Each entry is `(predicate, field_name, transform?)`. The
  predicate is matched case-insensitively against Russian header text, exact
  match first then substring. Use a transform (e.g. `_lines`, `_bool_ru`) only
  when the raw string needs typing.
- **Russian text everywhere** in label predicates and many values. Don't
  "translate" predicates to English — they match the actual page headers.
- **`null` vs missing.** Sub-parsers return `None` for absent sections and
  `[]` for empty tables; `diff.py` treats both as changes, so only call a
  sub-parser when its section is actually present.
- **windows-1251.** Don't strip the charset handling in `fetcher.fetch`.
- **Personal data** on criminal cases is published masked (`Информация скрыта`).
  Articles, judges, dates and events are visible.

## Git / runtime files

`.gitignore` excludes `.venv/`, `__pycache__/`, **`data/`** (snapshots),
**`changes.log`**, and **`urls.txt`**. These are local runtime/user artifacts —
do not commit them. `urls.txt` is the user's watched-URL list.

## Gotchas

- **Don't persist failed fetches.** If the fetcher returns a non-2xx status or
  raises, `process_url` drops the data and logs `fetch_error`. A bad response
  parsed into a null-filled snapshot is the bug that introduced the
  drop-on-failure guard — keep it. The same applies to parses with
  `meta.warnings`: the page came back 2xx but broken (partial render), the
  result is dropped with a `parse_warning` line, and a stored snapshot that
  somehow still has warnings is re-baselined instead of diffed.
- **sudrf.ru is slow and rate-limits (HTTP 429).** Retries + `Retry-After`
  handling exist precisely because of this; don't tighten timeouts or remove
  retries.
- **Toasts** only render for the task owner in a real desktop session. If the
  scheduled task runs headless, the toast is skipped but the log is still
  written — that's expected.
