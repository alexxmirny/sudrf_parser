"""HTML parsers for sudrf.ru case pages.

Two page kinds are handled:

* ``name_op=r_juid`` — a *registry* listing every case tied to a УИД.
* ``name_op=case``  — a single *case detail* page.

Case detail pages come in (at least) two layouts which differ by instance
type. Rather than hardcoding ``delo_id`` values, the layout is detected from
the visible tab labels and each tab is routed to the right sub-parser:

* first-instance tabs: ДЕЛО, ДВИЖЕНИЕ ДЕЛА, ЛИЦА, СТОРОНЫ, ОБЖАЛОВАНИЕ
* cassation tabs:      ПРОИЗВОДСТВО, РАССМОТРЕНИЕ В НИЖЕСТОЯЩЕМ СУДЕ,
                       СЛУШАНИЯ, ЖАЛОБЫ, ЛИЦА, СТОРОНЫ
"""

from __future__ import annotations

import re
from collections.abc import Callable
from urllib.parse import parse_qs, urlparse

from bs4 import BeautifulSoup, Tag

# --------------------------------------------------------------------------- #
# Text helpers
# --------------------------------------------------------------------------- #


def _clean(node: Tag | str | None) -> str:
    """Convert a node to clean text.

    ``<br>`` becomes a newline (so multi-value fields can be split later),
    non-breaking spaces are normalised and whitespace is collapsed.
    Tooltip help spans (``.tooltipShow``) are dropped so header labels stay
    clean, e.g. ``Дата размещения`` instead of ``Дата размещения Информация…``.
    """
    if node is None:
        return ""
    if isinstance(node, str):
        return node.strip()

    for el in node.select(".tooltipShow"):
        el.decompose()
    for br in node.find_all("br"):
        _ = br.replace_with("\n")

    text = node.get_text("")
    text = text.replace("\xa0", " ")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n +", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _line(node: Tag | str | None) -> str:
    """Single-line text from ``node`` (newlines collapsed to spaces)."""
    text = _clean(node)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _lines(value: str) -> list[str]:
    """Split a multi-value string (newlines from ``<br>``) into a list."""
    return [s for s in (x.strip() for x in value.split("\n")) if s]


def _bool_ru(value: str) -> bool | None:
    v = value.strip().lower()
    if v in ("да", "yes", "1", "истина", "true"):
        return True
    if v in ("нет", "no", "0", "ложь", "false"):
        return False
    return None


# --------------------------------------------------------------------------- #
# Generic table parsing
# --------------------------------------------------------------------------- #


def _is_header_row(cells: list[Tag]) -> bool:
    """A header row has more than one cell, every one of which is bold."""
    return len(cells) > 1 and all(c.find("b") is not None for c in cells)


def _parse_flat_table(table: Tag | None) -> tuple[list[str], list[dict[str, str]]]:
    """Parse a header+rows table into ``(headers, rows)``.

    Each row becomes a dict keyed by the (cleaned) header text. Section-title
    rows (a single ``<th>`` spanning the table) are skipped.
    """
    headers: list[str] = []
    rows: list[dict[str, str]] = []
    if table is None:
        return headers, rows

    for tr in table.find_all("tr"):
        cells = tr.find_all(["th", "td"], recursive=False)
        if not cells:
            continue
        # Skip section-title rows, e.g. "<tr><th colspan=10>ДВИЖЕНИЕ ДЕЛА</th></tr>".
        if len(cells) == 1 and tr.find("th") is not None:
            continue
        if not headers and _is_header_row(cells):
            headers = [_line(c) for c in cells]
            continue
        if not headers:
            continue
        values = [_clean(c) for c in cells]
        row: dict[str, str] = {}
        for i, h in enumerate(headers):
            row[h] = values[i] if i < len(values) else ""
        rows.append(row)

    return headers, rows


def _parse_kv_table(table: Tag | None) -> dict[str, str]:
    """Parse a two-column label/value table into ``{label: value}``.

    Only rows with exactly two cells where the first is bold are considered;
    this naturally skips title rows (``<th colspan=2>``) and header rows.
    """
    out: dict[str, str] = {}
    if table is None:
        return out
    for tr in table.find_all("tr"):
        cells = tr.find_all(["th", "td"], recursive=False)
        if len(cells) != 2:
            continue
        if cells[0].find("b") is None:
            continue
        out[_line(cells[0])] = _clean(cells[1])
    return out


def _kv_get(kv: dict[str, str], predicate: str) -> str:
    """Look up a value by header label: exact match first, then substring."""
    p = predicate.strip().lower()
    for key, val in kv.items():
        if key.strip().lower() == p:
            return val
    for key, val in kv.items():
        if p in key.strip().lower():
            return val
    return ""


def _col_get(row: dict[str, str], predicate: str) -> str:
    """Look up a column value: exact header match first, then substring."""
    return _kv_get(row, predicate)


# A transform converts an extracted cell string into a typed value (or None to
# leave it as the raw string).
Transform = Callable[[str], object] | None

# A column mapping is a list of (predicate, field, transform) tuples.
ColMap = list[tuple[str, str, Transform]]


def _map_row(row: dict[str, str], mapping: ColMap) -> dict[str, object]:
    out: dict[str, object] = {}
    for predicate, field, transform in mapping:
        value = _col_get(row, predicate)
        out[field] = transform(value) if transform else value
    return out


# --------------------------------------------------------------------------- #
# Column / label mappings
# --------------------------------------------------------------------------- #

_EVENTS_MAP: ColMap = [
    ("наименование события", "name", None),
    ("дата размещения", "publish_date", None),
    ("дата", "date", None),
    ("время", "time", None),
    ("место проведения", "location", None),
    ("результат события", "result", None),
    ("основание", "reason", None),
    ("примечание", "note", None),
]

_PERSONS_MAP: ColMap = [
    ("фамилия", "name", None),
    ("перечень статей", "articles", None),
    ("рассмотрения дела в отношении", "date", None),
    ("материал", "material", None),
    ("результат в отношении лица", "result", None),
    ("основания отмены", "basis", _lines),
]

_PARTIES_MAP: ColMap = [
    ("вид лица", "role", None),
    ("лицо, участвующее", "name", None),
    ("инн", "inn", None),
    ("кпп", "kpp", None),
    ("огрнип", "ogrnip", None),
    ("огрн", "ogrn", None),
]

_COMPLAINTS_MAP: ColMap = [
    ("дата поступления", "receipt_date", None),
    ("процессуальный статус", "applicant_status", None),
    ("лицо, подавшее жалобу", "applicant_name", None),
    ("дата передачи", "transfer_to_study_date", None),
    ("с истребованием дела", "with_case_request", _bool_ru),
    ("дата вынесения определения", "ruling_date", None),
    ("результат изучения", "result", None),
]

_MAIN_LABELS: list[tuple[str, str]] = [
    ("дата поступления", "receipt_date"),
    ("судья", "judge"),
    ("дата рассмотрения", "hearing_date"),
    ("результат рассмотрения", "result"),
    ("признак рассмотрения", "consideration_sign"),
    ("вид обжалуемого", "appealed_act_type"),
    ("из верховного", "from_supreme_court"),
]

_LOWER_COURT_LABELS: list[tuple[str, str]] = [
    ("регион суда", "region"),
    ("судебный участок", "court"),
    ("номер дела в первой", "case_number"),
    ("мировой судья", "judge"),
]

_APPEAL_TIMELINE_MAP: ColMap = [
    ("событие", "event", None),
    ("дата размещения", "publish_date", None),
    ("дата", "date", None),
    ("результат", "result", None),
    ("основание", "reason", None),
    ("примечание", "note", None),
]


# --------------------------------------------------------------------------- #
# Section lookup & layout detection
# --------------------------------------------------------------------------- #


def _section_conts(content: Tag) -> tuple[list[str], list[Tag]]:
    """Return ``(tab_labels, cont_divs)`` paired by document order."""
    tabs = [_line(li) for li in content.select("ul.tabs li")]
    conts = [
        d
        for d in content.select("div[id^=cont]")
        if re.fullmatch(r"cont\d+", str(d.get("id", "")))
    ]
    conts.sort(key=lambda d: int(str(d.get("id"))[4:]))
    return tabs, conts


def _find_cont(pairs: list[tuple[str, Tag]], predicates: list[str]) -> Tag | None:
    for label, node in pairs:
        low = label.lower()
        if any(p in low for p in predicates):
            return node
    return None


def _derive_instance_type(tabs: list[str]) -> str:
    joined = " ".join(tabs).lower()
    if "нижестоящем суде" in joined or "нижестоящем" in joined:
        return "cassation"
    if "обжалование" in joined:
        return "first_instance"
    return "unknown"


def _extract_vnkod(content: Tag) -> str:
    a = content.select_one("a[href*='vnkod=']")
    if a is not None:
        m = re.search(r"vnkod=([A-Za-z0-9]+)", str(a.get("href", "")))
        if m:
            return m.group(1)
    return ""


def _parse_publish_info(content: Tag) -> dict[str, str | None] | None:
    node = content.select_one(".publishInfo")
    if node is None:
        return None
    text = _line(node)
    pub = re.search(
        r"опубликован[а-яё]*\s+(\d{2}\.\d{2}\.\d{4}\s+\d{2}:\d{2})", text, re.IGNORECASE
    )
    mod = re.search(
        r"изменен[а-яё]*\s+(\d{2}\.\d{2}\.\d{4}\s+\d{2}:\d{2})", text, re.IGNORECASE
    )
    if not pub and not mod:
        return None
    return {
        "published_at": pub.group(1) if pub else None,
        "modified_at": mod.group(1) if mod else None,
    }


# --------------------------------------------------------------------------- #
# Block parsers
# --------------------------------------------------------------------------- #


def _parse_events(cont: Tag | None) -> list[dict[str, object]]:
    if cont is None:
        return []
    _, rows = _parse_flat_table(cont.find("table"))
    return [_map_row(r, _EVENTS_MAP) for r in rows]


def _parse_persons(cont: Tag | None) -> list[dict[str, object]]:
    if cont is None:
        return []
    _, rows = _parse_flat_table(cont.find("table"))
    return [_map_row(r, _PERSONS_MAP) for r in rows]


def _parse_parties(cont: Tag | None) -> list[dict[str, object]]:
    if cont is None:
        return []
    _, rows = _parse_flat_table(cont.find("table"))
    return [_map_row(r, _PARTIES_MAP) for r in rows]


def _parse_complaints(cont: Tag | None) -> list[dict[str, object]]:
    """Cassation ``ЖАЛОБЫ`` — a flat table, one row per complaint."""
    if cont is None:
        return []
    _, rows = _parse_flat_table(cont.find("table"))
    return [_map_row(r, _COMPLAINTS_MAP) for r in rows]


def _parse_appeal_timeline(nested: Tag | None) -> list[dict[str, object]]:
    _, rows = _parse_flat_table(nested)
    return [_map_row(r, _APPEAL_TIMELINE_MAP) for r in rows]


def _parse_appeals(cont5: Tag | None) -> list[dict[str, object]]:
    """First-instance ``ОБЖАЛОВАНИЕ`` — several ``ЖАЛОБА №N`` blocks.

    Each block is a top-level ``<table>`` inside the cont div. Inside a block
    there are label/value rows plus one row whose single cell contains a
    nested ``<table>`` holding that complaint's event timeline.
    """
    appeals: list[dict[str, object]] = []
    if cont5 is None:
        return appeals

    for table in cont5.find_all("table", recursive=False):
        th = table.find("th")
        index: int | None = None
        if th is not None:
            m = re.search(r"№\s*(\d+)", _line(th))
            index = int(m.group(1)) if m else None

        kv: dict[str, str] = {}
        nested = table.find("table")
        for tr in table.find_all("tr", recursive=False):
            cells = tr.find_all(["th", "td"], recursive=False)
            # Skip the title row and the timeline-bearing row.
            if len(cells) == 1 and tr.find("th") is not None:
                continue
            if nested is not None and nested in tr.descendants:
                continue
            if len(cells) == 2 and cells[0].find("b") is not None:
                kv[_line(cells[0])] = _clean(cells[1])

        appeals.append(
            {
                "index": index,
                "type": _kv_get(kv, "вид жалобы"),
                "applicant": _kv_get(kv, "заявитель"),
                "higher_court": _kv_get(kv, "вышестоящий суд"),
                "review_date": _kv_get(kv, "дата рассмотрения жалобы"),
                "result": _kv_get(kv, "результат обжалования"),
                "timeline": _parse_appeal_timeline(nested),
            }
        )

    return appeals


def _parse_main(cont: Tag | None) -> tuple[dict[str, object], list[str]]:
    main: dict[str, object] = {}
    warnings: list[str] = []
    if cont is None:
        warnings.append("main_section_missing")
        return main, warnings

    kv = _parse_kv_table(cont.find("table"))
    extra: dict[str, str] = {}
    for label, value in kv.items():
        low = label.lower()
        if "уникальный идентификатор" in low:
            continue  # handled as identity.uid
        for predicate, field in _MAIN_LABELS:
            if predicate in low:
                main[field] = value
                break
        else:
            extra[label] = value
    if extra:
        main["extra"] = extra
    return main, warnings


def _parse_lower_court(cont: Tag | None) -> dict[str, object] | None:
    if cont is None:
        return None
    kv = _parse_kv_table(cont.find("table"))
    out: dict[str, object] = {}
    for predicate, field in _LOWER_COURT_LABELS:
        out[field] = _kv_get(kv, predicate)
    return out or None


# --------------------------------------------------------------------------- #
# Top-level parsers
# --------------------------------------------------------------------------- #


def _now_iso() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def parse_case(html: str, url: str, *, http_status: int = 200) -> dict[str, object]:
    soup = BeautifulSoup(html, "lxml")
    content = soup.select_one("#content") or soup
    warnings: list[str] = []

    category_node = content.select_one(".title")
    category = _line(category_node) or None

    cn_node = content.select_one(".casenumber")
    case_number: str | None = None
    if cn_node is not None:
        cn = _line(cn_node)
        m = re.search(r"№\s*(.+)", cn)
        case_number = (m.group(1).strip() if m else cn) or None

    tabs, conts = _section_conts(content)
    if len(tabs) != len(conts):
        warnings.append(f"tab_cont_mismatch tabs={len(tabs)} conts={len(conts)}")
    pairs = list(zip(tabs, conts))
    instance_type = _derive_instance_type(tabs)

    q = parse_qs(urlparse(url).query)
    court_code = _extract_vnkod(content) or (q.get("vnkod") or [""])[0]

    # uid from the main section, falling back to the URL.
    main_cont = _find_cont(pairs, ["дело", "производство"])
    uid_from_main = ""
    if main_cont is not None:
        uid_from_main = _kv_get(
            _parse_kv_table(main_cont.find("table")), "уникальный идентификатор"
        )

    identity: dict[str, object] = {
        "uid": uid_from_main or (q.get("judicial_uid") or [""])[0] or None,
        "case_number": case_number,
        "case_id": (q.get("case_id") or [""])[0] or None,
        "case_uid": (q.get("case_uid") or [""])[0] or None,
        "delo_id": (q.get("delo_id") or [""])[0] or None,
        "instance_type": instance_type,
        "court_code": court_code or None,
        "court_name": None,  # not exposed on detail pages; enrich from registry
        "subdomain": urlparse(url).hostname,
    }

    main, main_warnings = _parse_main(main_cont)
    warnings.extend(main_warnings)

    lower_court = _parse_lower_court(_find_cont(pairs, ["нижестоящем суде", "нижестоящем"]))

    events = _parse_events(_find_cont(pairs, ["движение дела", "слушания"]))
    persons = _parse_persons(_find_cont(pairs, ["лица"]))
    parties = _parse_parties(_find_cont(pairs, ["стороны"]))

    appeals: list[dict[str, object]] | None = None
    complaints: list[dict[str, object]] | None = None
    appeal_cont = _find_cont(pairs, ["обжалование"])
    if appeal_cont is not None:
        appeals = _parse_appeals(appeal_cont)
    complaint_cont = _find_cont(pairs, ["жалобы"])
    if complaint_cont is not None:
        complaints = _parse_complaints(complaint_cont)

    snapshot: dict[str, object] = {
        "schema_version": 1,
        "kind": "case_detail",
        "url": url,
        "identity": identity,
        "category": category,
        "main": main,
        "lower_court": lower_court,
        "events": events,
        "persons": persons,
        "parties": parties,
        "appeals": appeals,
        "complaints": complaints,
        "publish_info": _parse_publish_info(content),
        "meta": {
            "fetched_at": _now_iso(),
            "http_status": http_status,
            "warnings": warnings,
        },
    }
    return snapshot


def parse_registry(html: str, url: str, *, http_status: int = 200) -> dict[str, object]:
    soup = BeautifulSoup(html, "lxml")
    content = soup.select_one("#content") or soup
    warnings: list[str] = []

    q = parse_qs(urlparse(url).query)
    uid = (q.get("judicial_uid") or [""])[0] or None
    title_node = content.select_one(".title")
    if title_node is not None:
        m = re.search(r"УИД:\s*([A-Za-z0-9\-]+)", _line(title_node))
        if m:
            uid = m.group(1)

    total_found: int | None = None
    count_node = content.select_one(".lawcase-count")
    if count_node is not None:
        m = re.search(r"\d+", _line(count_node))
        total_found = int(m.group(0)) if m else None

    # Map header text -> column index so the parser is robust to column order.
    cases: list[dict[str, object]] = []
    table = content.select_one("table#tablcont")
    if table is not None:
        headers: list[str] = []
        thead = table.find("thead")
        if thead is not None:
            headers = [_line(td) for td in thead.find_all("td")]
        body = table.find("tbody") or table
        for tr in body.find_all("tr"):
            cells = tr.find_all("td", recursive=False)
            if len(cells) < 2:
                continue

            # Default arg binds this row's cells now, not at call time.
            def col(pred: str, cells: list[Tag] = cells) -> str:
                p = pred.strip().lower()
                idx = next(
                    (i for i, h in enumerate(headers) if h.strip().lower() == p),
                    None,
                )
                if idx is None:
                    idx = next(
                        (i for i, h in enumerate(headers) if p in h.strip().lower()),
                        None,
                    )
                if idx is None or idx >= len(cells):
                    return ""
                return _line(cells[idx])

            number_cell = None
            num_idx = next(
                (
                    i
                    for i, h in enumerate(headers)
                    if "номер дела" in h.strip().lower()
                ),
                None,
            )
            if num_idx is not None and num_idx < len(cells):
                number_cell = cells[num_idx]
            link = number_cell.find("a") if number_cell else None

            cases.append(
                {
                    "court_name": col("суд"),
                    "case_number": _line(number_cell) if number_cell else col("номер дела"),
                    "case_url": link.get("href") if link else None,
                    "receipt_date": col("дата поступления"),
                    "info": col("информация"),
                    "judge": col("судья"),
                    "decision_date": col("дата решения"),
                    "decision": col("решение"),
                }
            )
    elif total_found is None:
        warnings.append("registry_table_not_found")

    return {
        "schema_version": 1,
        "kind": "registry",
        "url": url,
        "identity": {
            "uid": uid,
            "court_code": (q.get("vnkod") or [""])[0] or None,
            "subdomain": urlparse(url).hostname,
        },
        "total_found": total_found,
        "cases": cases,
        "publish_info": _parse_publish_info(content),
        "meta": {
            "fetched_at": _now_iso(),
            "http_status": http_status,
            "warnings": warnings,
        },
    }


def parse(html: str, url: str, *, http_status: int = 200) -> dict[str, object]:
    """Dispatch to :func:`parse_registry` or :func:`parse_case` by URL."""
    if "name_op=r_juid" in url:
        return parse_registry(html, url, http_status=http_status)
    return parse_case(html, url, http_status=http_status)
