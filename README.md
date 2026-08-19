# sudrf-parser

Watches a list of [sudrf.ru](https://sudrf.ru) court case URLs, parses the case
details into JSON, and notifies you (Windows toast) when anything changes.
Designed to run once a day via Windows Task Scheduler.

## What it does

For every URL in `urls.txt`:

1. **Fetches** the page (retries + ~60 s timeouts; `windows-1251` decoded).
2. **Parses** it into a structured JSON snapshot (see "Data model" below).
3. **Compares** field-by-field against the previous snapshot.
4. On change → appends a field-level line to `changes.log` and flags the URL.
5. After all URLs → fires **one Windows toast** listing what changed.

Pages are fully server-rendered HTML, so **no browser / JS is executed**. Two
layouts are supported and auto-detected from the visible tab labels:

- **First instance** (`name_op=case`, e.g. `delo_id=1540006`)
- **Cassation** (`name_op=case`, e.g. `delo_id=2450001`)

and two URL kinds:

- **Registry** (`name_op=r_juid`) — all cases sharing a УИД.
- **Case detail** (`name_op=case`) — one case.

## Install

A virtual environment is recommended (and is what the type checker is
configured to use via `pyproject.toml`):

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

> Personal data on criminal cases is published masked (`Информация скрыта`).
> Articles, judges, dates and events are visible.

## Run once

```powershell
.venv\Scripts\python run.py
```

Snapshots are written to `data/<url-hash>.json` (one per watched URL).
`changes.log` is JSONL and gets **one new line per URL per run only when
something changed**. The first run just records baselines (no log line).

## Test the notification

```powershell
.venv\Scripts\python run.py --test-notify
```

Fires one sample toast without fetching anything. Exit code 0 means the toast
was handed to Windows. If nothing appeared, check **Settings → System →
Notifications** (and Do Not Disturb) — toasts are attributed to Python. From
Task Scheduler, toasts only appear when the task's owner is logged in.

## Schedule it daily

```powershell
powershell -ExecutionPolicy Bypass -File .\install_task.ps1
```

This registers a daily task `SudRFParser` at 22:00. Pass a different time
with `-Time`, e.g. `-Time 09:00`. Run it on demand with
`Start-ScheduledTask -TaskName SudRFParser`. Notifications only appear for the
user who owns the task, logged in at run time.

> Task Scheduler needs a real desktop session to show toasts. If the task runs
> without one (e.g. "whether user is logged on or not"), the toast is skipped
> but the log is still written.

## Data model

### Case detail (`kind: case_detail`)

| Field | Notes |
|---|---|
| `identity` | `uid` (УИД), `case_number`, `case_id`, `case_uid`, `delo_id`, `instance_type` (`first_instance` / `cassation` / `unknown`), `court_code` (vnkod), `subdomain`. `court_name` is `null` on detail pages (enrich from the registry). |
| `category` | Page title, e.g. `Уголовные дела - первая инстанция`. |
| `main` | Дата поступления, Судья, Дата/Результат рассмотрения, … Unknown labels land in `main.extra`. |
| `lower_court` | Cassation only (Регион/Суд/Номер дела/Судья первой инстанции). |
| `events` | ДВИЖЕНИЕ ДЕЛА (1st inst) / СЛУШАНИЯ (cassation). |
| `persons` | ЛИЦА. `basis` (cassation) is an array split on `<br>`. |
| `parties` | СТОРОНЫ (role, name, ИНН, КПП, ОГРН, ОГРНИП). |
| `appeals` | **First-instance only** — `ОБЖАЛОВАНИЕ` `ЖАЛОБА №N` blocks, each with a `timeline`. |
| `complaints` | **Cassation only** — flat `ЖАЛОБЫ` rows (`with_case_request` is a bool). |
| `publish_info` | `published_at` / `modified_at` from the page footer. |
| `meta` | `fetched_at`, `http_status`, `warnings`. |

### Registry (`kind: registry`)

`identity.uid`, `total_found`, and `cases[]` (court, number, dates, judge,
decision, and a `case_url` into the detail page).

## Project layout

```
sudrf-parser/
├── urls.txt              # your watched URLs
├── run.py                # daily entry point
├── install_task.ps1      # registers the Windows Scheduled Task
├── requirements.txt
├── data/                 # per-URL JSON snapshots (created at runtime)
├── changes.log           # append-only, field-level changes (JSONL)
└── sudrf_parser/
    ├── fetcher.py        # retries, timeouts, windows-1251
    ├── parsers.py        # registry + first-instance + cassation parsers
    ├── diff.py           # field-level diff + summary
    ├── store.py          # snapshots + changelog + urls.txt
    └── notify.py         # Windows toast
```
