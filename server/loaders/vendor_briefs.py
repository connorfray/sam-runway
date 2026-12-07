"""Renewal and standalone vendor briefs (markdown files in the vendor folders): one record per brief.

Source config example:
    {"id": "briefs", "type": "vendor_briefs", "label": "Vendor renewal briefs",
     "path": "demo/vendors", "stale_after_days": 45,
     "options": {"confirm_with": ["the owner", "Priya"]}}

Discovery
    Every folder directly under "path" is a vendor folder (the folder name is the record's vendor). A file at
    the top of it named <Vendor>_Brief_<YYYY-MM-DD>.md (not ..._appendix.md) is a brief; the latest date per
    folder wins. Companions beside it, all optional: <same stem>_appendix.md, <same stem>.docx and
    Log_<YYYY-MM-DD>_<Vendor>-Brief.md. "path_fallback_glob" works as for vendor_folders.

Brief format (markdown)
    # <Vendor> / <Title>: Renewal Brief                 (or "Standalone Brief")
    Header lines before the first "## " heading, written as bold keys, several per line allowed:
        **Vendor / Title:** Brightwell Analytics / Brightwell Insight. **Mode:** Renewal, tracker.
        **As of:** Mar 3, 2027. **ServiceNow Contract #:** CNTR0012345.
        **Current term:** Jul 1, 2026 to Jun 30, 2027.   (two "Mon D, YYYY" dates; the key may be "Term")
        **Sources:** free text
    Ten numbered sections, each "## <n>. <Title>". The loader reads:
        ## 1.   five "- " bullets (the bottom line). A bullet that starts with "Next action", "On the table",
                "Posture", "Paying" or "Term" is keyed by that word. A trailing "[citation]" is split off.
        ## 5.   bullets; the one starting "Auto-renew: Yes" / "Auto-renew: No" sets auto_renew (else Unclear)
        ## 8.   a pipe table with the columns  # | Ask | Argument and evidence | Fallback | Owner
        ## 9.   a numbered list of open gaps: "1. <what is missing>. Look in: <where>." The place after
                "Look in:" is bucketed (procurement file, servicenow contract record, folder, service owner,
                legal, vendor, other). A gap that says "confirm with <one of options.confirm_with>" gets
                confirm_with_owner = "Yes".
        ## 10.  a pipe table  Field | Value  with these Field rows: Contract #, Title, Reseller, Start, End,
                Service Owner, Notice Required for Non-renewal?, Non-renewal Notice By, Previous $, FY $,
                Procurement Assignee, Notes / Next Steps. Start, End and Notice By are YYYY-MM-DD; the two
                dollar rows are "$12,345.00"; Notice Required is Yes, No or Unknown; a Reseller starting
                "Direct" means no reseller. The literal "[gap]" marks an unknown value anywhere in the brief.
    The other sections are free text and are kept in the record's full text.

Datasets
    ""      one record per brief (header, bottom line, tracker feed, gaps, asks, full text, files in the folder
            dated after the brief)
    "gaps"  one record per section 9 open gap across briefs (vendor, brief_as_of, n, gap, look_in,
            look_in_bucket, confirm_with_owner)
    "asks"  one record per section 8 recommended ask across briefs

Options (all optional)
    confirm_with          names or phrases that follow "confirm with" in a gap when the contract owner must
                          settle it (default ["the owner"]), for example ["the owner", "Priya"]
    upload_stamp_windows, original_dates_file   as for vendor_folders (real file dates after a bulk upload)
"""
from __future__ import annotations

import datetime as _dt
import glob as _glob
import os
import re

from . import LoadResult
from . import _common as C
from .. import filedates, util

TYPE = "vendor_briefs"

BRIEF_RE = re.compile(r"^(?P<vendor>.+?)_Brief_(?P<date>\d{4}-\d{2}-\d{2})\.md$", re.I)
SECTION_RE = re.compile(r"^##\s+(?:(\d+)\.\s+)?(.*?)\s*$")
HEADER_KV_RE = re.compile(r"\*\*(.+?):\*\*\s*(.*?)(?=(?:\.\s+\*\*)|(?:\s+\*\*)|$)")
LONGDATE_RE = re.compile(r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s+(\d{1,2}),\s*(\d{4})\b")
ISODATE_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
MONEY_RE = re.compile(r"\$\s?([\d,]+(?:\.\d+)?)")
CNTR_RE = re.compile(r"\bCNTR\d{7}\b")
CITE_RE = re.compile(r"\s*\[([^\[\]]+)\]\s*\.?\s*$")
BULLET_RE = re.compile(r"^\s*[-*]\s+(.*)$")
NUMBERED_RE = re.compile(r"^\s*(\d+)\.\s+(.*)$")
LOOK_IN_RE = re.compile(r"Look in:\s*(.+?)\.?\s*$")
GAP = "[gap]"

TRACKER_FIELDS = ["Contract #", "Title", "Reseller", "Start", "End", "Service Owner",
                  "Notice Required for Non-renewal?", "Non-renewal Notice By", "Previous $", "FY $",
                  "Procurement Assignee", "Notes / Next Steps"]
BOTTOM_LINE_KEYS = [("next action", "next_action"), ("on the table", "on_the_table"),
                    ("posture", "posture"), ("paying", "paying"), ("term", "term")]
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


# ---------------------------------------------------------------- small parsers
def _parse_longdate(s: str | None) -> str | None:
    """'Mar 3, 2027' (also 'Sept', 'September') to ISO."""
    m = LONGDATE_RE.search(s or "")
    if not m:
        return None
    try:
        return _dt.date(int(m.group(3)), MONTHS[m.group(1)[:3].lower()], int(m.group(2))).isoformat()
    except (ValueError, KeyError):
        return None


def _parse_isodate(s: str | None) -> str | None:
    m = ISODATE_RE.search(s or "")
    if not m:
        return None
    try:
        return _dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
    except ValueError:
        return None


def _parse_money(s: str | None) -> float | None:
    m = MONEY_RE.search(s or "")
    if not m:
        return None
    try:
        return float(m.group(1).replace(",", ""))
    except ValueError:
        return None


def _is_gap(s: str | None) -> bool:
    return (s or "").strip().lower() in ("[gap]", "gap", "")


def _none_if_gap(s: str | None) -> str | None:
    return None if _is_gap(s) else (s or "").strip()


def _split_row(line: str) -> list[str]:
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    return [c.strip() for c in line.split("|")]


def _parse_table(lines: list[str], warnings: list[str], label: str) -> tuple[list[str], list[dict]]:
    """First pipe line is the header, second the separator, the rest are rows."""
    tl = [l for l in lines if l.strip().startswith("|")]
    if len(tl) < 2:
        return [], []
    headers = _split_row(tl[0])
    sep = _split_row(tl[1])
    if not all(re.fullmatch(r":?-{3,}:?", c) for c in sep):
        warnings.append(f"{label}: second table line is not a separator: {tl[1][:60]}")
    rows = []
    for l in tl[2:]:
        cells = _split_row(l)
        if len(cells) != len(headers):
            warnings.append(f"{label}: row has {len(cells)} cells, header has {len(headers)}: {l[:80]}")
            cells = (cells + [""] * len(headers))[:len(headers)]
        rows.append(dict(zip(headers, cells)))
    return headers, rows


def _strip_citations(text: str) -> tuple[str, list[str]]:
    """Remove every trailing '[...]' group; return (text, [citations in reading order])."""
    cites: list[str] = []
    t = text.strip()
    while True:
        m = CITE_RE.search(t)
        if not m:
            break
        cites.insert(0, m.group(1).strip())
        t = t[:m.start()].rstrip()
    return t.rstrip(" ."), cites


def _bullets(lines: list[str]) -> list[str]:
    out = []
    for l in lines:
        m = BULLET_RE.match(l)
        if m:
            out.append(m.group(1).strip())
    return out


def _look_in_bucket(look_in: str | None) -> str:
    t = re.sub(r"\(.*?\)", " ", (look_in or "").lower())
    t = re.sub(r"\s+", " ", t).strip()
    if not t:
        return "other"
    if "procurement" in t:
        return "procurement file"
    if "servicenow" in t or "service now" in t or "contract record" in t:
        return "servicenow contract record"
    if t.startswith("folder") or " folder" in t:
        return "folder"
    if "service owner" in t:
        return "service owner"
    if "legal" in t or "counsel" in t:
        return "legal"
    if "vendor" in t or "reseller" in t:
        return "vendor"
    return "other"


DEFAULT_CONFIRM_WITH = ["the owner"]


def confirm_rx(opts: dict | None) -> re.Pattern:
    """'confirm with <name>' for every name in options.confirm_with (default: "the owner")."""
    names = C.str_list((opts or {}).get("confirm_with")) or DEFAULT_CONFIRM_WITH
    return re.compile(r"confirm with\s+(?:" + "|".join(re.escape(n) for n in names) + r")(?!\w)", re.I)


def _parse_gaps(lines: list[str], confirm: re.Pattern | None = None) -> list[dict]:
    confirm = confirm or confirm_rx(None)
    out = []
    for l in lines:
        m = NUMBERED_RE.match(l)
        if not m:
            continue
        body = m.group(2).strip()
        lm = LOOK_IN_RE.search(body)
        look_in = lm.group(1).strip() if lm else None
        desc = body[:lm.start()].strip().rstrip(".") if lm else body.rstrip(".")
        out.append({"n": int(m.group(1)), "gap": desc, "look_in": look_in,
                    "look_in_bucket": _look_in_bucket(look_in),
                    "confirm_with_owner": "Yes" if confirm.search(body) else "No"})
    return out


def _auto_renew(section5: list[str]) -> str | None:
    bullets = _bullets(section5)
    if not bullets:
        return None
    text, _ = _strip_citations(bullets[0])
    t = text.lower()
    if not t.startswith("auto-renew") and not t.startswith("auto renew") and not t.startswith("autorenew"):
        # look for an auto-renew bullet anywhere in the section before giving up
        for b in bullets[1:]:
            bt, _ = _strip_citations(b)
            if bt.lower().startswith("auto-renew"):
                t = bt.lower()
                break
        else:
            return None
    if re.match(r"auto[- ]?renew(al)?:?\s*(is\s+)?(yes|on\b)", t):
        return "Yes"
    if re.match(r"auto[- ]?renew(al)?:?\s*(is\s+)?(no\b|none)", t):
        return "No"
    return "Unclear"


def _service_owner_primary(so: str | None) -> str | None:
    if _is_gap(so):
        return None
    first = re.split(r"[;(]", so, maxsplit=1)[0]
    first = re.sub(r"\[.*?\]", "", first).strip()
    nm = re.match(r"^([A-Z][a-zA-Z'.-]+(?:\s+[A-Z][a-zA-Z'.-]+)+)", first)
    if nm:
        return nm.group(1)
    return first.split(",")[0].strip() or None


def _fy_quarter(iso: str | None, start_month: int = util.FISCAL_YEAR_START_MONTH) -> str | None:
    try:
        return util.fiscal_quarter(iso, start_month)
    except (ValueError, TypeError):
        return None


# ---------------------------------------------------------------- header
def _parse_header(lines: list[str], warnings: list[str], label: str) -> dict:
    hdr: dict = {"fields": {}}
    h1 = lines[0].strip() if lines else ""
    m = re.match(r"^#\s+(.+?)\s*/\s*(.+?):\s*(Renewal|Standalone|.+?) Brief\s*$", h1)
    if m:
        hdr["h1_vendor"], hdr["h1_title"], hdr["h1_mode"] = m.group(1).strip(), m.group(2).strip(), m.group(3).strip()
    else:
        warnings.append(f"{label}: H1 did not match '<Vendor> / <Title>: <Mode> Brief': {h1[:80]}")
    fields: dict[str, str] = {}
    for l in lines[1:]:
        if not l.strip():
            continue
        if l.startswith("## "):
            break
        for mm in HEADER_KV_RE.finditer(l):
            k, v = mm.group(1).strip(), mm.group(2).strip()
            if k not in fields:
                fields[k] = v.rstrip(".") if k != "Sources" else v
    hdr["fields"] = fields
    vt = fields.get("Vendor / Title", "")
    if " / " in vt:
        v, t = vt.split(" / ", 1)
        hdr["vendor"], hdr["title"] = v.strip(), t.strip()
    else:
        hdr["vendor"], hdr["title"] = (vt.strip() or None), None
        if vt:
            warnings.append(f"{label}: Vendor / Title lacks ' / ' separator: {vt[:60]}")
    mode = fields.get("Mode", "")
    mm = re.match(r"^(\w+)\s*,\s*(\w+)", mode)
    hdr["mode"] = (mm.group(1) if mm else mode.strip()) or hdr.get("h1_mode")
    hdr["mode_source"] = mm.group(2).lower() if mm else None
    hdr["as_of"] = _parse_longdate(fields.get("As of", ""))
    sn = fields.get("ServiceNow Contract #", "")
    c = CNTR_RE.search(sn)
    hdr["sn_contract"] = c.group(0) if c else None
    ct = fields.get("Current term") or ""
    if not ct and fields.get("Term"):
        ct = fields["Term"]
    hdr["current_term_raw"] = ct
    dates = [f"{a} {b}, {c}" for a, b, c in LONGDATE_RE.findall(ct)]
    hdr["current_term_start"] = _parse_longdate(dates[0]) if dates else None
    hdr["current_term_end"] = _parse_longdate(dates[1]) if len(dates) > 1 else None
    if ct and len(dates) != 2:
        warnings.append(f"{label}: term line did not yield 2 dates: {ct[:60]}")
    hdr["sources_line"] = fields.get("Sources") or None
    return hdr


# ---------------------------------------------------------------- one brief
def _read_text(path: str) -> str:
    with open(path, "r", encoding="utf-8-sig", errors="replace") as fh:
        return fh.read()


def _files_newer(folder: str, brief_mtime: float, exclude: set[str], dates=None) -> tuple[int, list[str]]:
    """Files in the folder dated after the brief. dates (server/filedates.py) gives each file its real date; a
    file that carries only the library upload stamp is undated and is not counted."""
    count, newer = 0, []
    for root, dirs, files in os.walk(folder):
        for fn in files:
            full = os.path.join(root, fn)
            if os.path.normcase(full) in exclude:
                continue
            try:
                mt = os.path.getmtime(full)
            except OSError:
                continue
            if dates is not None:
                mt = dates.real(full, mt)
                if mt is None:
                    continue
            if mt > brief_mtime:
                count += 1
                newer.append((mt, os.path.relpath(full, folder).replace("\\", "/")))
    newer.sort(reverse=True)
    return count, [p for _, p in newer[:10]]


def _parse_brief(path: str, folder: str, today: str, warnings: list[str], dates=None,
                 confirm: re.Pattern | None = None, fy_month: int = util.FISCAL_YEAR_START_MONTH) -> dict:
    vendor = os.path.basename(folder)
    label = vendor
    fm = BRIEF_RE.match(os.path.basename(path))
    vendor_token = fm.group("vendor").replace("_", " ") if fm else vendor
    file_date = fm.group("date") if fm else util.date_from_filename(path)
    text = _read_text(path)
    lines = text.splitlines()

    # sections
    sec_idx = [(i, l) for i, l in enumerate(lines) if l.startswith("## ")]
    sections: list[dict] = []
    for n, (i, l) in enumerate(sec_idx):
        end = sec_idx[n + 1][0] if n + 1 < len(sec_idx) else len(lines)
        m = SECTION_RE.match(l)
        num = int(m.group(1)) if m and m.group(1) else None
        title = m.group(2) if m else l[3:].strip()
        if num is None:
            warnings.append(f"{label}: section heading without number: {l[:60]}")
            num = n + 1
        sections.append({"num": num, "title": title, "lines": lines[i + 1:end]})
    by_num: dict[int, list[str]] = {}
    for s in sections:
        by_num.setdefault(s["num"], s["lines"])
    if len(sections) != 10:
        warnings.append(f"{label}: {len(sections)} sections (expected 10)")

    def sec(n: int) -> list[str]:
        return by_num.get(n, [])

    hdr_lines = lines[:sec_idx[0][0]] if sec_idx else lines
    hdr = _parse_header(hdr_lines, warnings, label)
    as_of = hdr.get("as_of") or file_date
    if not hdr.get("as_of"):
        warnings.append(f"{label}: As of not parseable, using file name date {file_date}")

    # section 1: bottom line
    raw_bullets = _bullets(sec(1))
    if len(raw_bullets) != 5:
        warnings.append(f"{label}: section 1 has {len(raw_bullets)} bullets (expected 5)")
    bottom_line, bottom_cites, keyed = [], [], {}
    for b in raw_bullets:
        t, cites = _strip_citations(b)
        bottom_line.append(t)
        bottom_cites.append(cites)
        tl = t.lower()
        for word, key in BOTTOM_LINE_KEYS:
            if tl.startswith(word) and key not in keyed:
                keyed[key] = t
                break

    # section 5: auto-renew
    auto_renew = _auto_renew(sec(5))

    # section 8: asks
    _, ask_rows = _parse_table(sec(8), warnings, f"{label}: section 8")
    asks = []
    for i, r in enumerate(ask_rows, 1):
        n_raw = (r.get("#") or "").strip()
        asks.append({"n": int(n_raw) if n_raw.isdigit() else i,
                     "ask": r.get("Ask") or None,
                     "argument": r.get("Argument and evidence") or r.get("Argument") or None,
                     "fallback": r.get("Fallback") or None,
                     "owner": r.get("Owner") or None})

    # section 9: gaps
    gaps = _parse_gaps(sec(9), confirm)
    if not gaps:
        warnings.append(f"{label}: section 9 has no numbered gaps")

    # section 10: tracker
    tr_hdr, tr_rows = _parse_table(sec(10), warnings, f"{label}: section 10")
    if tr_hdr and tr_hdr[:2] != ["Field", "Value"]:
        warnings.append(f"{label}: section 10 header is {tr_hdr}")
    tracker: dict[str, str] = {}
    for r in tr_rows:
        f = (r.get("Field") or "").strip()
        if f:
            tracker.setdefault(f, (r.get("Value") or "").strip())
    missing = [f for f in TRACKER_FIELDS if f not in tracker]
    if missing:
        warnings.append(f"{label}: tracker missing fields {missing}")

    def g(k: str) -> str:
        return tracker.get(k, "")

    reseller = _none_if_gap(g("Reseller"))
    notes = _none_if_gap(g("Notes / Next Steps"))
    nb = g("Non-renewal Notice By")
    # a cell counts as a date only when it starts with one; "None on paper; PO by <date>" is a note
    nb_is_date = bool(re.match(r"^\s*\d{4}-\d{2}-\d{2}\b", nb)) and not re.match(r"^\s*(none|n/a)", nb, re.I)
    notice_by = _parse_isodate(nb) if nb_is_date else None
    notice_note = None if (nb_is_date or _is_gap(nb)) else nb.strip()
    nr = g("Notice Required for Non-renewal?").strip()
    notice_required = nr if nr in ("Yes", "No", "Unknown") else ("Unknown" if nr and not _is_gap(nr) else None)
    if nr and nr not in ("Yes", "No", "Unknown"):
        warnings.append(f"{label}: Notice Required value not Yes/No/Unknown: {nr!r}")
    prev_amt = _parse_money(g("Previous $"))
    fy_amt = _parse_money(g("FY $"))
    if prev_amt is None and not _is_gap(g("Previous $")):
        warnings.append(f"{label}: Previous $ not numeric: {g('Previous $')[:40]}")
    if fy_amt is None and not _is_gap(g("FY $")):
        warnings.append(f"{label}: FY $ not numeric: {g('FY $')[:40]}")
    pct = round((fy_amt / prev_amt - 1) * 100, 2) if (fy_amt is not None and prev_amt) else None
    fy_candidate = "Yes" if re.search(r"candidate|non-binding|email price|not executed", notes or "", re.I) else "No"
    tr_start = _parse_isodate(g("Start"))
    tr_end = _parse_isodate(g("End"))
    if g("Start") and not _is_gap(g("Start")) and not tr_start:
        warnings.append(f"{label}: tracker Start not ISO: {g('Start')[:40]}")
    if g("End") and not _is_gap(g("End")) and not tr_end:
        warnings.append(f"{label}: tracker End not ISO: {g('End')[:40]}")
    sn_contract = hdr.get("sn_contract")
    if not sn_contract:
        c = CNTR_RE.search(g("Contract #"))
        sn_contract = c.group(0) if c else None

    # companion files
    base = os.path.basename(path)[:-3]
    appendix_path = os.path.join(folder, base + "_appendix.md")
    docx_path = os.path.join(folder, base + ".docx")
    # newest log first: by the date in its name, then by file time (file times alone can be the upload stamp)
    logs = sorted(_glob.glob(os.path.join(folder, "Log_*-Brief.md")),
                  key=lambda p: (os.path.basename(p)[4:14], os.path.getmtime(p)), reverse=True)
    log_path = logs[0] if logs else None
    appendix_text = None
    if os.path.isfile(appendix_path):
        try:
            appendix_text = _read_text(appendix_path)
        except OSError as exc:
            warnings.append(f"{label}: appendix unreadable: {exc}")
    else:
        appendix_path = None
    if not os.path.isfile(docx_path):
        docx_path = None

    # folder changes since the brief
    exclude = {os.path.normcase(p) for p in (path, appendix_path, docx_path, *logs) if p}
    for p in _glob.glob(os.path.join(folder, "*_Brief_*")):
        exclude.add(os.path.normcase(p))
    try:
        brief_mtime = os.path.getmtime(path)
        if dates is not None:
            brief_mtime = dates.real(path, brief_mtime)
        if brief_mtime is None:
            # only the upload stamp is known: the brief was written on the date in its name
            m = BRIEF_RE.match(os.path.basename(path))
            brief_mtime = (_dt.datetime.strptime(m.group("date"), "%Y-%m-%d") + _dt.timedelta(days=1, seconds=-1)).timestamp()
        newer_count, newer_list = _files_newer(folder, brief_mtime, exclude, dates)
    except OSError as exc:
        warnings.append(f"{label}: could not scan folder for newer files: {exc}")
        newer_count, newer_list = 0, []

    days_old = None
    try:
        if as_of and today:
            days_old = (_dt.date.fromisoformat(today) - _dt.date.fromisoformat(as_of)).days
    except ValueError:
        days_old = None

    gap_count = text.count(GAP)
    return {
        "vendor": vendor,
        "vendor_token": vendor_token,
        "folder": folder,
        "path": path,
        "docx_path": docx_path,
        "appendix_path": appendix_path,
        "log_path": log_path,
        "as_of": as_of,
        "file_date": file_date,
        "mode": hdr.get("mode") or None,
        "mode_source": hdr.get("mode_source"),
        "header_vendor": hdr.get("vendor"),
        "header_title": hdr.get("title"),
        "sn_contract": sn_contract,
        "current_term_start": hdr.get("current_term_start"),
        "current_term_end": hdr.get("current_term_end"),
        "sources_line": hdr.get("sources_line"),
        "bottom_line": bottom_line,
        "bottom_line_citations": bottom_cites,
        "bottom_line_keyed": keyed,
        "next_action": keyed.get("next_action"),
        "posture": keyed.get("posture"),
        "on_the_table": keyed.get("on_the_table"),
        "auto_renew": auto_renew,
        "tracker": tracker,
        "tracker_contract": _none_if_gap(g("Contract #")),
        "tracker_title": _none_if_gap(g("Title")),
        "tracker_reseller": reseller,
        "tracker_is_direct": "Yes" if (reseller or "").lower().startswith("direct") else "No",
        "tracker_start": tr_start,
        "tracker_end": tr_end,
        "tracker_service_owner": _none_if_gap(g("Service Owner")),
        "tracker_service_owner_primary": _service_owner_primary(g("Service Owner")),
        "tracker_notice_required": notice_required,
        "tracker_notice_by": notice_by,
        "tracker_notice_note": notice_note,
        "tracker_previous_dollars": prev_amt,
        "tracker_fy_dollars": fy_amt,
        "tracker_fy_is_candidate": fy_candidate,
        "tracker_procurement_assignee": _none_if_gap(g("Procurement Assignee")),
        "tracker_notes": notes,
        "tracker_end_fy_qtr": _fy_quarter(tr_end, fy_month),
        "pct_change_fy_vs_previous": pct,
        "section_titles": [s["title"] for s in sections],
        "ask_count": len(asks),
        "gap_count": gap_count,
        "open_gaps_in_brief": [{k: v for k, v in gp.items() if k != "confirm_with_owner"} for gp in gaps],
        "asks": asks,
        "text": text,
        "appendix_text": appendix_text,
        "files_newer_than_brief": newer_count,
        "files_newer_list": newer_list,
        "days_old_at_refresh": days_old,
        "_gaps": gaps,
    }


# ---------------------------------------------------------------- discovery and load
def _discover(root: str) -> list[tuple[str, str]]:
    """[(folder, latest brief path)] for every top-level folder holding a brief."""
    out = []
    for name in sorted(os.listdir(root), key=str.lower):
        folder = os.path.join(root, name)
        if not os.path.isdir(folder):
            continue
        best = None
        try:
            entries = os.listdir(folder)
        except OSError:
            continue
        for fn in entries:
            m = BRIEF_RE.match(fn)
            if not m or not os.path.isfile(os.path.join(folder, fn)):
                continue
            if best is None or m.group("date") > best[0]:
                best = (m.group("date"), os.path.join(folder, fn))
        if best:
            out.append((folder, best[1]))
    return out


def load(source: dict, ctx) -> LoadResult:
    root, moved = C.resolve_dir(source)
    warnings: list[str] = []
    if moved:
        warnings.append(moved)
    opts = source.get("options") or {}
    dates = filedates.FileDates(root, opts, warnings)
    today = getattr(ctx, "today", None) or util.today_iso()
    confirm = confirm_rx(opts)
    fy_month = C.fy_start_month(ctx)
    briefs: list[dict] = []
    gaps: list[dict] = []
    asks: list[dict] = []
    paths: list[str] = []
    for folder, path in _discover(root):
        try:
            rec = _parse_brief(path, folder, today, warnings, dates, confirm, fy_month)
        except Exception as exc:  # noqa: BLE001 - one bad brief must not sink the rest
            warnings.append(f"{os.path.basename(folder)}: brief failed to parse ({type(exc).__name__}: {exc})")
            continue
        paths.append(path)
        for gp in rec.pop("_gaps"):
            gaps.append({"vendor": rec["vendor"], "brief_as_of": rec["as_of"], **gp})
        for a in rec["asks"]:
            asks.append({"vendor": rec["vendor"], **a})
        briefs.append(rec)
    if not briefs:
        raise FileNotFoundError(f"no *_Brief_YYYY-MM-DD.md files found under {root}")
    as_of = max((b["as_of"] for b in briefs if b.get("as_of")), default=None)
    meta = {
        "as_of": as_of,
        "as_of_basis": "latest brief date",
        "paths": paths,
        "warnings": warnings,
        "extra": {"brief_count": len(briefs), "vendors": [b["vendor"] for b in briefs]},
    }
    return LoadResult({"": briefs, "gaps": gaps, "asks": asks}, meta)
