"""Working renewals tracker workbook (FYxx Renewals Tracker*.xlsx): one record per title.

Source config example:
    {"id": "renewals", "type": "renewals_sheet", "label": "Renewals tracker",
     "path": "demo/tracker", "glob": "CURRENT*Renewals*Tracker*.xlsx", "pick": "newest",
     "also_paths": ["demo/inbox"],
     "options": {"sheet": "Renewals", "owner_fixes": {"Whitlok": "Whitlock"}}}

File discovery
    "path" is a folder (searched with "glob", default "*.xlsx") or one explicit file (which pins the source).
    "also_paths" (optional, one path or a list) are further folders or files searched the same way. Every match
    whose name parses as
        FY<yy> Renewals Tracker[_<m>.<d>.<yy> | _v<n> | (<n>)][ (<n>)][_<tag>].xlsx
    (for example "FY27 Renewals Tracker_3.14.27.xlsx"; spaces and underscores are interchangeable)
    is ranked by fiscal year, then by the later of the date in the name and the workbook's last-saved date, then
    by file modified time. The first candidate that has the wanted sheet with "Title" and "End Date" in row 1
    wins. Files starting "~$" are ignored. When no name parses, the newest match is used with a warning.

Workbook layout
    Sheet options.sheet (default "Renewals"). Row 1 is the header (a header up to row 10 is found by its "Title"
    cell). Columns are matched by header name, ignoring case and extra spaces, in any order:
        Title (required)                     text; rows with a blank Title are skipped
        End Date (required)                  date
        Start Date                           date
        Renewal Status                       cached formula text (kept as raw_renewal_status only)
        FY Qtr Due                           cached text such as "FY27 Q2" (kept as raw_fy_qtr_due only)
        Service Owner                        one or more names separated by "/" or line breaks
        Reseller                             text; a payment-method label here marks a card purchase
        PO                                   text holding PO-1234567 and/or REQ-1234567 numbers (7 digits)
        Previous PO                          optional; earlier PO numbers
        PO Issued?                           Yes | No (or blank) | REQ in Progress | Not Renewing (check-mark
                                             glyphs also read as Yes / blank)
        Notice Required for Non-renewal?     Yes | No
        Non-renewal Notice By                date
        Previous $                           number (last fiscal year's annual cost)
        FY<yy> $                             number (this fiscal year's cost; the header carries the year,
                                             for example "FY27 $"; "Renewal $" is read when no such header
                                             is there)
        Procurement Assignee, SAM Owner      text
        Procurement Case #                   text or number (also "Intake Ticket", "Ticket #")
        Notes / Next Steps                   free text; m/d/yy dates in it date the latest note
        Updated in SN?                       Yes | No
        Contract #                           optional
    Alternative header spellings are listed in COLUMNS below, among them SAM Daybook's own names (Quarter Due,
    Business Owner, Buyer, Contract Owner, Ticket Updated?, Renewal $), so a tracker kept in that format loads
    as is. Missing optional columns load as null with a warning.
    Optional sheet "Dashboard": cell B2 (a date) is a fallback as-of date.
    Optional PO history sheets: any other sheet with a "Title" column and one or more "FY<yy> PO" columns; the
    newest year's PO numbers become each title's previous POs.
    Row fills: a whole row filled solid pink (FFFFC7CE) is "manually flagged"; a row with light-blue cells
    (FFDDEBF7) is "carried from last year, verify" (row_fill_flag).

Derived fields
    Renewal Status is RECOMPUTED as of ctx.today with the sheet's own rule (status); the cached column is kept as
    raw_renewal_status for comparison only. PO Issued? "REQ in Progress" means the requisition is raised and
    moving through approvals with no PO yet: status shows "REQ in Progress" (after PO Issued and Not Renewing,
    ahead of the date windows) and the row stays open until the PO is issued.
    is_card_purchase is "Yes" when Reseller or PO names a payment-method label from dashboard.json
    "payment_method_labels" (util.is_card_purchase). sam_owner_bucket is the first name in SAM Owner, or
    "Unassigned". fy_qtr_due uses dashboard.json "fiscal_year_start_month".

Options (all optional)
    sheet        name of the tracker sheet (default "Renewals")
    owner_fixes  {"spelling in the sheet": "correct spelling"}: whole-word, case-insensitive corrections applied
                 to Service Owner names before they are listed (default: none), for example
                 {"Whitlok": "Whitlock", "Marc Hale": "Marcus Hale"}
"""
from __future__ import annotations

import datetime as _dt
import glob as _glob
import os
import re
import time
from collections import Counter
from typing import Any

from . import LoadResult
from . import _common as C
from .. import util

TYPE = "renewals_sheet"

# "FY27 Renewals Tracker_3.14.27.xlsx" and its variants: the CURRENT prefix is optional, a browser
# copy suffix " (1)" may follow the date, and a tag such as "_edited" marks a derived copy (an edited export).
NAME_RX = re.compile(
    r"^(?:CURRENT[ _]-[ _])?FY(?P<fy>\d{2})[ _]Renewals[ _]Tracker"
    r"(?:[ _]*(?:(?P<m>\d{1,2})\.(?P<d>\d{1,2})\.(?P<y>\d{2})|v(?P<v>\d+)|\((?P<n>\d+)\)))?"
    r"(?:[ _]*\((?P<copy>\d+)\))?(?:[ _](?P<tag>[A-Za-z][A-Za-z0-9 _-]*?))?\.xlsx$",
    re.I,
)
PO_RX = re.compile(r"PO-\d{7}", re.I)
HIST_PO_RX = re.compile(r"^fy\s*(\d{2})\s*po$")   # a history tab's "FY26 PO" column header (after _hkey)
REQ_RX = re.compile(r"REQ-\d{7}", re.I)
FY_DOLLAR_RX = re.compile(r"^FY\s*(\d{2})\s*\$$", re.I)
NOTE_DATE_RX = re.compile(r"(?<!\d)(\d{1,2})/(\d{1,2})/(\d+)(?!\d)")
CHECKED_GLYPHS = ("\u2611", "\u2612", "\u2713", "\u2714", "\u2705")  # ballot box with check, x, check marks
UNCHECKED_GLYPHS = ("\u2610",)

FILL_CARRIED = "FFDDEBF7"   # light blue: carried over from last year's sheet by approximate title match
FILL_FLAGGED = "FFFFC7CE"   # pink (Excel "Bad" style): manually flagged row
FILL_TIME_BUDGET = 2.0      # seconds; skip the fill pass when the full load is slower

PO_REQ = "REQ in Progress"          # PO Issued? value and Renewal Status: requisition in approvals, no PO yet
CLOSED_PO = ("Yes", "Not Renewing")  # PO Issued? values that close a row (open = No); REQ in Progress stays open
PO_ISSUED_VALUES = ("Yes", "No", PO_REQ, "Not Renewing")  # every value PO Issued? (and the dashboard update) can take
REQ_SPELLINGS = ("req in progress", "req", "req raised", "req pending", "req in approval", "req in approvals",
                 "requisition in progress", "in approval", "in approvals")

STATUS_ORDER = ["Overdue / Lapsed", "Within 30 days", "Within 60 days", "Within 90 days",
                "Within 120 days", "Within 180 days", "Beyond 180 days", "No end date",
                PO_REQ, "PO Issued", "Not Renewing"]

# output key -> list of acceptable header names (compared case- and space-insensitively). The first name is this
# app's own; SAM Daybook's tracker names six columns differently (Quarter Due, Business Owner, Buyer, Contract
# Owner, Ticket Updated?, and Renewal $ for the year's dollars: see FY_DOLLAR_ALIASES), and those are read too.
COLUMNS: dict[str, list[str]] = {
    "raw_renewal_status": ["Renewal Status", "Renewal Window", "Status"],
    "raw_fy_qtr_due": ["FY Qtr Due", "Quarter Due"],
    "service_owner": ["Service Owner", "SERVICE OWNER", "Business Owner"],
    "title": ["Title", "TITLE"],
    "reseller": ["Reseller", "RESELLER (IF APPLICABLE)"],
    "po": ["PO"],
    "po_prev": ["Previous PO", "Previous PO(s)"],
    "po_issued": ["PO Issued?", "PO Issued"],
    "start_date": ["Start Date", "START DATE"],
    "end_date": ["End Date", "END DATE"],
    "notice_required": ["Notice Required for Non-renewal?", "Notice Required for Non-renewal",
                        "Non-renewal Notice Required?"],
    "notice_by": ["Non-renewal Notice By", "Notice By"],
    "previous_dollars": ["Previous $", "Previous Annual", "Previous"],
    "procurement_assignee": ["Procurement Assignee", "Procurement Asignee", "Procurement", "Buyer"],
    "sam_owner": ["SAM Owner", "Contract Owner"],
    "intake_ticket": ["Procurement Case #", "Procurement Case", "Intake Ticket", "Intake Ticket?", "Ticket #"],
    "notes": ["Notes / Next Steps", "Notes", "NOTES"],
    "updated_in_sn": ["Updated in SN?", "Updated in SN", "Ticket Updated?"],
    "contract_number": ["Contract #", "Contract Number"],
}
# the year's dollars when no "FY<yy> $" header is there (SAM Daybook's name for the column); it carries no year
FY_DOLLAR_ALIASES = ["Renewal $"]


def owner_fixes(opts: dict | None) -> list[tuple[re.Pattern, str]]:
    """options.owner_fixes ({"wrong": "right"}) as whole-word, case-insensitive substitutions."""
    fixes = (opts or {}).get("owner_fixes") or {}
    if not isinstance(fixes, dict):
        return []
    return [(re.compile(r"(?<!\w)" + re.escape(str(a).strip()) + r"(?!\w)", re.I), str(b))
            for a, b in fixes.items() if str(a or "").strip() and b]


# ---------------------------------------------------------------- discovery
def _hkey(h: Any) -> str:
    return re.sub(r"\s+", " ", str(h or "")).strip().lower()


def _parse_name(path: str) -> dict | None:
    m = NAME_RX.match(os.path.basename(path))
    if not m:
        return None
    info: dict[str, Any] = {"path": path, "fy": int(m.group("fy")), "date": None, "v": None, "n": None}
    if m.group("m"):
        try:
            info["date"] = _dt.date(2000 + int(m.group("y")), int(m.group("m")), int(m.group("d"))).isoformat()
        except ValueError:
            info["date"] = None
    info["tag"] = m.group("tag")
    if m.group("v"):
        info["v"] = int(m.group("v"))
    if m.group("n"):
        info["n"] = int(m.group("n"))
    return info


def _local_saved(mod: Any) -> str | None:
    """Excel stores 'last saved' in UTC; return local 'YYYY-MM-DDTHH:MM:SS' (sorts as text)."""
    if isinstance(mod, _dt.datetime):
        if mod.tzinfo is None:
            mod = mod.replace(tzinfo=_dt.timezone.utc)
        return mod.astimezone().replace(tzinfo=None, microsecond=0).isoformat()
    return util.to_iso_date(mod)


def _wb_modified(path: str) -> str | None:
    """Workbook 'last saved' property in local time, or None."""
    try:
        wb = util.open_workbook(path)
        try:
            mod = wb.properties.modified
        finally:
            wb.close()
        return _local_saved(mod)
    except Exception:  # noqa: BLE001
        return None


def _search_folders(source: dict) -> list[str]:
    """source.path plus any source.also_paths (folders or files), expanded, existing ones only."""
    out: list[str] = []
    extra = source.get("also_paths") or []
    if isinstance(extra, str):
        extra = [extra]
    for p in [source.get("path")] + list(extra):
        p = util.expand(p or "")
        if p and os.path.exists(p) and p not in out:
            out.append(p)
    return out


def _sheet_ok(path: str, sheet: str) -> tuple[bool, str]:
    """Does the workbook have the wanted sheet with Title and End Date in row 1?"""
    try:
        wb = util.open_workbook(path)
    except Exception as exc:  # noqa: BLE001
        return False, f"cannot open: {exc}"
    try:
        if sheet not in wb.sheetnames:
            return False, f"no sheet {sheet!r} (has {wb.sheetnames})"
        ws = wb[sheet]
        header = next(iter(ws.iter_rows(min_row=1, max_row=1, values_only=True)), ())
        keys = {_hkey(h) for h in header if h is not None}
        if "title" in keys and "end date" in keys:
            return True, "ok"
        return False, f"row 1 of {sheet!r} lacks Title / End Date"
    finally:
        wb.close()


def discover_file(source: dict, sheet: str, warnings: list[str]) -> tuple[str, dict | None, list[dict]]:
    """Return (chosen path, parsed name info or None, ranked candidate summaries).

    Looks in source.path and every folder in source.also_paths (for example a downloads folder, where a
    sheet saved from SharePoint lands). A sheet edited after the date in its name is ranked by
    its last-saved date, so a dated copy that was edited and saved later beats the original.
    """
    pinned = util.expand(source.get("path") or "")
    if pinned and os.path.isfile(pinned):
        # an explicit file pins the source (also_paths are ignored), e.g. when a snapshot is reseeded
        return pinned, _parse_name(pinned), [{"file": os.path.basename(pinned), "folder": os.path.dirname(pinned),
                                              "picked": True, "check": "pinned file"}]
    places = _search_folders(source)
    if not places:
        raise FileNotFoundError(f"path not found: {source.get('path') or '(none configured)'}")
    pattern = source.get("glob") or "*.xlsx"
    hits: list[str] = []
    for place in places:
        if os.path.isfile(place):
            hits.append(place)
            continue
        hits.extend(p for p in _glob.glob(os.path.join(place, pattern))
                    if os.path.isfile(p) and not os.path.basename(p).startswith("~$"))
    if not hits:
        raise FileNotFoundError(f"no file matches {pattern!r} in {'; '.join(places)}")

    parsed = [i for i in (_parse_name(p) for p in hits) if i]
    if not parsed:
        warnings.append("no file name matched the FYxx Renewals Tracker pattern; using newest match")
        hits.sort(key=os.path.getmtime, reverse=True)
        return hits[0], None, [{"file": os.path.basename(p), "folder": os.path.dirname(p), "picked": p == hits[0]}
                               for p in hits]

    top_fy = max(i["fy"] for i in parsed)
    for i in parsed:
        i["mtime"] = os.path.getmtime(i["path"])
        i["modified"] = _wb_modified(i["path"]) if i["fy"] == top_fy else None
        # effective date: the later of the name date and the day the workbook was last saved
        i["effective"] = max(d for d in (i["date"], (i["modified"] or "")[:10]) if d) if (i["date"] or i["modified"]) else ""

    def key(i: dict):
        return (i["fy"], i["effective"], 1 if i["date"] else 0, i["modified"] or "", i["mtime"])

    parsed.sort(key=key, reverse=True)
    summary = []
    chosen = None
    for i in parsed:
        ok, why = (True, "not checked") if chosen else _sheet_ok(i["path"], sheet)
        if ok and not chosen:
            chosen = i
            why = "ok"
        elif not ok:
            warnings.append(f"skipped {os.path.basename(i['path'])}: {why}")
        summary.append({"file": os.path.basename(i["path"]), "folder": os.path.dirname(i["path"]), "fy": i["fy"],
                        "date": i["date"], "saved": i["modified"], "v": i["v"], "picked": chosen is i, "check": why})
    if chosen is None:
        raise FileNotFoundError(f"no candidate in {'; '.join(places)} has a {sheet!r} sheet with Title and End Date in row 1")
    if chosen.get("tag"):
        warnings.append(f"using {os.path.basename(chosen['path'])}, a tagged copy ('{chosen['tag']}') saved "
                        f"{(chosen['modified'] or '?')[:16]}; pin another file with an explicit path if that is wrong")
    if len(parsed) > 1:
        runner = next((i for i in parsed if i is not chosen), None)
        if runner is not None and os.path.basename(runner["path"]) == os.path.basename(chosen["path"]):
            warnings.append(f"two copies named {os.path.basename(chosen['path'])}: using the one saved "
                            f"{(chosen['modified'] or '?')[:16]} in {os.path.dirname(chosen['path'])}, "
                            f"not the one saved {(runner['modified'] or '?')[:16]} in {os.path.dirname(runner['path'])}")
    return chosen["path"], chosen, summary


# ---------------------------------------------------------------- field helpers
def _text(v: Any) -> str | None:
    v = util.clean(v)
    if v is None:
        return None
    return str(v).strip() or None


def _po_issued(v: Any) -> str | None:
    s = _text(v)
    if s is None:
        return None
    if s.startswith(CHECKED_GLYPHS):
        return "Yes"
    if s.startswith(UNCHECKED_GLYPHS):
        return None
    low = re.sub(r"[\s_-]+", " ", s.lower()).strip()
    if low in ("yes", "y", "true", "issued", "po issued"):
        return "Yes"
    if low in ("not renewing", "not renew", "nr"):
        return "Not Renewing"
    if low in REQ_SPELLINGS:
        return PO_REQ
    if low in ("no", "n", "false"):
        return "No"
    return None  # unrecognized text: treated as open; load() warns with the raw value


def _po_issued_unrecognized(v: Any) -> str | None:
    """The raw PO Issued? text when it is non-blank but maps to no enum value."""
    s = _text(v)
    if s is None or s.startswith(UNCHECKED_GLYPHS):
        return None
    return s if _po_issued(s) is None else None


def _yes_no(v: Any) -> str | None:
    s = _text(v)
    if s is None:
        return None
    if s.startswith(CHECKED_GLYPHS):
        return "Yes"
    if s.startswith(UNCHECKED_GLYPHS):
        return None
    low = s.lower()
    if low in ("yes", "y", "true", "required"):
        return "Yes"
    if low in ("no", "n", "false", "not required"):
        return "No"
    return s


def _intake(v: Any) -> str | None:
    v = util.clean(v)
    if v is None:
        return None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip() or None


def _ordered_counts(c: Counter) -> dict:
    """Counts in pipeline order; any status not in STATUS_ORDER (a new or misspelled cached value) is kept at the end."""
    out = {k: c[k] for k in STATUS_ORDER if k in c}
    out.update({k: v for k, v in c.items() if k not in out})
    return out


def status_for(po_issued: str | None, end_iso: str | None, today: _dt.date) -> str:
    """The sheet's own Renewal Status rule, evaluated as of today."""
    if po_issued == "Yes":
        return "PO Issued"
    if po_issued == "Not Renewing":
        return "Not Renewing"
    if po_issued == PO_REQ:
        return PO_REQ
    if not end_iso:
        return "No end date"
    end = _dt.date.fromisoformat(end_iso)
    if end < today:
        return "Overdue / Lapsed"
    for days in (30, 60, 90, 120, 180):
        if end <= today + _dt.timedelta(days=days):
            return f"Within {days} days"
    return "Beyond 180 days"


def title_key(title: str | None) -> str:
    """Lower-case, punctuation to spaces, whitespace collapsed; parentheticals KEPT.

    Must stay identical to sn_contracts.title_key so the two sources join on this key
    (no "&" to "and" expansion: "A & B" -> "a b" in both).
    """
    if not title:
        return ""
    t = re.sub(r"[^a-z0-9]+", " ", str(title).lower())
    return " ".join(t.split())


def owner_list(s: str | None, fixes: list[tuple[re.Pattern, str]] | None = None) -> list[str]:
    """Service Owner cell -> names (split on "/" and line breaks, spelling fixes applied, duplicates dropped)."""
    if not s:
        return []
    out = []
    for part in re.split(r"[/\n\r]+", str(s)):
        p = " ".join(part.split())
        if not p:
            continue
        for rx, repl in fixes or ():
            p = rx.sub(repl, p)
        if p not in out:
            out.append(p)
    return out


def sam_bucket(s: str | None) -> str:
    """The first name in the SAM Owner cell ("Priya Raman" -> "Priya"), or "Unassigned" when it is blank."""
    m = re.search(r"[^\W\d_][\w'-]*", s or "")
    if not m:
        return "Unassigned"
    first = m.group(0)
    return first[:1].upper() + first[1:]


def _is_card_purchase(reseller: str | None, po: str | None, labels: list[str] | None = None) -> str:
    """Yes when the Reseller or the PO cell names a payment-method label (dashboard.json payment_method_labels)."""
    return "Yes" if util.is_card_purchase(reseller, labels) or util.is_card_purchase(po, labels, contains=True) else "No"


def _bad_note_dates(notes: str | None) -> list[str]:
    bad = []
    for m in NOTE_DATE_RX.finditer(notes or ""):
        mo, d, y = int(m.group(1)), int(m.group(2)), m.group(3)
        if len(y) not in (2, 4) or not (1 <= mo <= 12) or not (1 <= d <= 31):
            bad.append(m.group(0))
    return bad


# ---------------------------------------------------------------- fills
def _row_fills(path: str, sheet: str, header_len: int, first_row: int, last_row: int,
               warnings: list[str]) -> tuple[dict[int, str], dict]:
    """Row number -> flag, read from a non-read_only load (fills are not available read_only)."""
    info: dict[str, Any] = {"done": False, "seconds": None}
    try:
        size_mb = os.path.getsize(path) / 1_000_000
    except OSError:
        size_mb = 0
    if size_mb > 8:
        warnings.append(f"fill pass skipped: workbook is {size_mb:.1f} MB")
        info["reason"] = "too large"
        return {}, info
    t0 = time.time()
    try:
        wb = util.open_workbook(path, data_only=True, read_only=False)
    except Exception as exc:  # noqa: BLE001
        warnings.append(f"fill pass skipped: {exc}")
        info["reason"] = str(exc)
        return {}, info
    try:
        elapsed = time.time() - t0
        info["seconds"] = round(elapsed, 2)
        if elapsed > FILL_TIME_BUDGET:
            warnings.append(f"fill pass skipped: full workbook load took {elapsed:.1f}s (budget {FILL_TIME_BUDGET:.0f}s); "
                            "row_fill_flag left empty")
            info["reason"] = "over time budget"
            return {}, info
        ws = wb[sheet]
        flags: dict[int, str] = {}
        counts: Counter = Counter()
        stray_pink: list[int] = []
        for row in ws.iter_rows(min_row=first_row, max_row=last_row, min_col=1, max_col=max(1, header_len)):
            colors = []
            for cell in row:
                f = cell.fill
                if f is None or f.patternType != "solid":
                    continue
                rgb = f.fgColor.rgb if f.fgColor is not None else None
                if isinstance(rgb, str):
                    colors.append(rgb.upper())
            if not colors:
                continue
            pink = sum(1 for c in colors if c == FILL_FLAGGED)
            blue = sum(1 for c in colors if c == FILL_CARRIED)
            rnum = row[0].row
            if pink >= max(1, header_len // 2):
                flags[rnum] = "manually flagged"      # whole-row pink fill
            elif blue:
                flags[rnum] = "carried from last year, verify"
            elif pink:
                stray_pink.append(rnum)               # a lone pink cell is not a row flag
            if rnum in flags:
                counts[flags[rnum]] += 1
        if stray_pink:
            warnings.append(f"{len(stray_pink)} rows have a stray pink cell but not a pink row fill "
                            f"(not flagged): rows {stray_pink[:10]}")
        info["done"] = True
        info["counts"] = dict(counts)
        info["stray_pink_rows"] = stray_pink
        return flags, info
    except Exception as exc:  # noqa: BLE001
        warnings.append(f"fill pass failed: {exc}")
        info["reason"] = str(exc)
        return {}, info
    finally:
        wb.close()


# ---------------------------------------------------------------- loader
def load(source: dict, ctx) -> LoadResult:
    opts = source.get("options") or {}
    sheet = str(opts.get("sheet") or "Renewals")
    warnings: list[str] = []
    today = _dt.date.fromisoformat(ctx.today) if getattr(ctx, "today", None) else _dt.date.today()
    fy_month = C.fy_start_month(ctx)
    card_labels = C.card_labels(ctx)
    fixes = owner_fixes(opts)

    path, name_info, candidates = discover_file(source, sheet, warnings)
    fname = os.path.basename(path)

    wb = util.open_workbook(path)  # data_only, read_only: cached formula values
    try:
        if sheet not in wb.sheetnames:
            raise ValueError(f"sheet {sheet!r} not in {wb.sheetnames}")
        ws = wb[sheet]
        rows = util.sheet_rows(ws)
        sheets = list(wb.sheetnames)
        saved = _local_saved(wb.properties.modified) if wb.properties is not None else None
        wb_modified = saved[:10] if saved else None
        # earlier POs kept on another tab: a sheet with Title and "FYnn PO" columns (the newest FY wins per title)
        po_hist: dict[str, tuple[str, str]] = {}
        for other in wb.sheetnames:
            if other in (sheet, "Dashboard"):
                continue
            try:
                orows = util.sheet_rows(wb[other])
                ohead = [_hkey(h) for h in (orows[0] if orows else ())]
                t_i = ohead.index("title") if "title" in ohead else None
                hist_cols = [(int(m.group(1)), i) for i, h in enumerate(ohead) if h and (m := HIST_PO_RX.match(h))]
                if t_i is None or not hist_cols:
                    continue
                fy_h, p_i = max(hist_cols)
                for orow in orows[1:]:
                    t = _text(orow[t_i]) if t_i < len(orow) else None
                    v = _text(orow[p_i]) if p_i < len(orow) else None
                    if t and v and PO_RX.search(v):
                        po_hist.setdefault(title_key(t), (f"FY{fy_h:02d}", v))
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"PO history tab {other!r} unreadable: {exc}")
        dashboard_b2 = None
        if "Dashboard" in wb.sheetnames:
            try:
                dashboard_b2 = next(iter(wb["Dashboard"].iter_rows(min_row=2, max_row=2, min_col=2, max_col=2,
                                                                   values_only=True)), (None,))[0]
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"Dashboard!B2 unreadable: {exc}")
    finally:
        wb.close()

    if not rows:
        raise ValueError(f"sheet {sheet!r} in {fname} is empty")

    # header row: row 1 unless Title is found lower down (defensive)
    hidx = 0
    for i, r in enumerate(rows[:10]):
        if "title" in {_hkey(h) for h in r if h is not None}:
            hidx = i
            break
    header = rows[hidx]
    by_key: dict[str, int] = {}
    for i, h in enumerate(header):
        k = _hkey(h)
        if k and k not in by_key:
            by_key[k] = i
    col: dict[str, int | None] = {}
    for out_key, names in COLUMNS.items():
        col[out_key] = next((by_key[_hkey(n)] for n in names if _hkey(n) in by_key), None)
    fy_col, fy_from_header = None, None
    for k, i in by_key.items():
        m = FY_DOLLAR_RX.match(k)
        if m:
            fy_col, fy_from_header = i, int(m.group(1))
            break
    if fy_col is None:
        fy_col = next((by_key[_hkey(n)] for n in FY_DOLLAR_ALIASES if _hkey(n) in by_key), None)
    col["fy_dollars"] = fy_col
    if col["title"] is None or col["end_date"] is None:
        raise ValueError(f"{fname}: sheet {sheet!r} lacks Title / End Date headers: {list(header)}")
    missing = [k for k, v in col.items() if v is None and k not in ("contract_number", "po_prev")]
    if missing:
        warnings.append(f"columns not found in {fname} (left null): {missing}")

    fy = (name_info or {}).get("fy") or fy_from_header
    fy_label = f"FY{fy:02d}" if fy else None

    def cell(r: tuple, key: str) -> Any:
        i = col.get(key)
        return r[i] if i is not None and i < len(r) else None

    records: list[dict] = []
    cached_status: Counter = Counter()
    status_counts: Counter = Counter()
    junk_assignee: list[str] = []
    bad_dates: list[str] = []
    qtr_mismatch: list[str] = []
    blank_title_rows = 0
    for offset, r in enumerate(rows[hidx + 1:]):
        rnum = hidx + 2 + offset
        title = _text(cell(r, "title"))
        if not title:
            if any(v not in (None, "") for v in r):
                blank_title_rows += 1
            continue
        po = _text(cell(r, "po"))
        po_issued = _po_issued(cell(r, "po_issued"))
        end_iso = util.to_iso_date(cell(r, "end_date"))
        start_iso = util.to_iso_date(cell(r, "start_date"))
        notice_by_iso = util.to_iso_date(cell(r, "notice_by"))
        for label, key, iso in (("Start Date", "start_date", start_iso), ("End Date", "end_date", end_iso),
                                ("Non-renewal Notice By", "notice_by", notice_by_iso)):
            if cell(r, key) not in (None, "") and iso is None:
                warnings.append(f"row {rnum} {title!r}: {label} {cell(r, key)!r} unreadable")
        reseller = _text(cell(r, "reseller"))
        service_owner = _text(cell(r, "service_owner"))
        sam_owner = _text(cell(r, "sam_owner"))
        assignee = _text(cell(r, "procurement_assignee"))
        notes = _text(cell(r, "notes"))
        fyd = util.to_number(cell(r, "fy_dollars"))
        raw_status = _text(cell(r, "raw_renewal_status"))
        raw_qtr = _text(cell(r, "raw_fy_qtr_due"))
        status = status_for(po_issued, end_iso, today)
        qtr = util.fiscal_quarter(end_iso, fy_month)
        pos = [m.group(0).upper() for m in PO_RX.finditer(po or "")]
        hist = po_hist.get(title_key(title))
        hist_pos = [m.group(0).upper() for m in PO_RX.finditer(hist[1])] if hist else []
        # current PO: the first in the PO column; a second one written with "&" or "and" belongs to it too
        current = [pos[0]] if pos else []
        for p in pos[1:]:
            if re.search(r"(&|\band\b)\s*" + re.escape(p), (po or "").upper().split("(")[0]):
                current.append(p)
        po_previous: list[str] = []
        prev_cell = _text(cell(r, "po_prev"))
        prev_pos = [m.group(0).upper() for m in PO_RX.finditer(prev_cell or "")]
        for p in pos + prev_pos + hist_pos:
            if p not in current and p not in po_previous:
                po_previous.append(p)
        req_m = REQ_RX.search(po or "")

        rec = {
            "title": title,
            "service_owner": service_owner,
            "reseller": reseller,
            "po": po,
            "po_issued": po_issued,
            "start_date": start_iso,
            "end_date": end_iso,
            "notice_required": _yes_no(cell(r, "notice_required")),
            "notice_by": notice_by_iso,
            # previous_dollars is set by the model: the Previous $ column (tracker_previous), else ServiceNow's
            # last-fiscal-year spend
            "fy_dollars": fyd,
            # Previous $ as it stands: kept equal to ServiceNow's last-fiscal-year spend by the tracker sync, or edited
            "tracker_previous": util.to_number(cell(r, "previous_dollars")),
            "fy_dollars_est": fyd,
            "fy_dollars_basis": ((f"{fy_label} $" if fy_label else _text(header[fy_col])) if fyd is not None else None),
            "procurement_assignee": assignee,
            "sam_owner": sam_owner,
            "intake_ticket": _intake(cell(r, "intake_ticket")),
            "notes": notes,
            "updated_in_sn": _yes_no(cell(r, "updated_in_sn")),
            "raw_renewal_status": raw_status,
            "raw_fy_qtr_due": raw_qtr,
            "fy_label": fy_label,
            "status": status,
            "open": "No" if po_issued in CLOSED_PO else "Yes",
            "fy_qtr_due": qtr,
            "po_current": pos[0] if pos else None,
            "po_current_text": " & ".join(current) if current else (po if po and not pos else None),
            "po_previous": po_previous,
            "po_previous_text": ", ".join(po_previous) if po_previous else (prev_cell or None),
            "po_previous_cell": prev_cell,
            # Yes when the PO column holds a PO that is not on the history tab (the new one for this fiscal year)
            "po_current_new": (None if not (hist and current) else "Yes" if not set(current) & set(hist_pos) else "No"),
            "po_history_fy": hist[0] if hist else None,
            "req": req_m.group(0).upper() if req_m else None,
            "is_card_purchase": _is_card_purchase(reseller, po, card_labels),
            "service_owner_list": owner_list(service_owner, fixes),
            "sam_owner_bucket": sam_bucket(sam_owner),
            "title_key": title_key(title),
            "row_fill_flag": None,
            "_row": rnum,
        }
        if col.get("contract_number") is not None:
            rec["contract_number"] = _text(cell(r, "contract_number"))
        records.append(rec)

        if raw_status:
            cached_status[raw_status] += 1
        status_counts[status] += 1
        if assignee and len(assignee.strip()) == 1:
            junk_assignee.append(f"{title!r} = {assignee!r}")
        for bd in _bad_note_dates(notes):
            bad_dates.append(f"{title!r}: {bd}")
        if raw_qtr and qtr and raw_qtr != qtr:
            qtr_mismatch.append(f"{title!r}: cached {raw_qtr} vs {qtr}")
        bad_po = _po_issued_unrecognized(cell(r, "po_issued"))
        if bad_po is not None:
            warnings.append(f"row {rnum} {title!r}: unexpected PO Issued? value {bad_po!r} (treated as open)")

    # row fills (second, non-read_only load)
    if records:
        flags, fill_info = _row_fills(path, sheet, len(header), hidx + 2, len(rows), warnings)
        for rec in records:
            rec["row_fill_flag"] = flags.get(rec["_row"])
    else:
        fill_info = {"done": False, "reason": "no records"}

    # warnings for data quality
    if blank_title_rows:
        warnings.append(f"skipped {blank_title_rows} rows with a blank Title")
    if junk_assignee:
        warnings.append("junk Procurement Assignee values (single letter): " + "; ".join(junk_assignee))
    if bad_dates:
        warnings.append("malformed dates in Notes: " + "; ".join(bad_dates))
    if qtr_mismatch:
        warnings.append(f"{len(qtr_mismatch)} rows where cached FY Qtr Due differs from the recomputed value: "
                        + "; ".join(qtr_mismatch[:5]))
    if cached_status and cached_status != status_counts:
        changed = sum(1 for rec in records if rec["raw_renewal_status"] and rec["raw_renewal_status"] != rec["status"])
        warnings.append(f"Renewal Status recomputed as of {today.isoformat()}: {changed} rows differ from the cached "
                        f"column (cached values date from the last Excel save)")

    # as-of: the later of the date in the name and the day the workbook was last saved, because a
    # dated sheet that was edited and saved later is current as of the save
    name_date = (name_info or {}).get("date") or util.date_from_filename(path)
    note_dates = []
    for rec in records:
        for m in NOTE_DATE_RX.finditer(rec.get("notes") or ""):
            try:
                y = int(m.group(3))
                y = 2000 + y if y < 100 else y
                d = _dt.date(y, int(m.group(1)), int(m.group(2)))
            except ValueError:
                continue
            if d <= today:
                note_dates.append(d.isoformat())
    latest_note = max(note_dates) if note_dates else None
    note_txt = f"; latest dated note {latest_note}" if latest_note else ""
    if name_date and wb_modified and wb_modified > name_date:
        as_of = wb_modified
        basis = f"workbook last saved {wb_modified} (file name says {name_date}){note_txt}"
    elif name_date:
        as_of, basis = name_date, f"date in file name{note_txt}"
    elif dashboard_b2 is not None and util.to_iso_date(dashboard_b2):
        as_of, basis = util.to_iso_date(dashboard_b2), "Dashboard!B2 cached value (=TODAY() at last save)"
    elif wb_modified:
        as_of, basis = wb_modified, "workbook modified property"
    else:
        as_of, basis = util.file_mtime_iso(path), "file modified date"

    open_count = sum(1 for rec in records if rec["open"] == "Yes")
    extra = {
        "file": fname,
        "fy": fy,
        "fy_label": fy_label,
        "sheet": sheet,
        "header_row": hidx + 1,
        "sheets": sheets,
        "columns_found": {k: (header[v] if v is not None else None) for k, v in col.items()},
        "open_count": open_count,
        "cached_status_counts": _ordered_counts(cached_status),
        "status_counts": _ordered_counts(status_counts),
        "dashboard_b2": util.to_iso_date(dashboard_b2) if dashboard_b2 is not None else None,
        "workbook_modified": wb_modified,
        "latest_note_date": latest_note,
        "fy_dollars_filled": sum(1 for rec in records if rec["fy_dollars"] is not None),
        "fy_dollars_estimated": sum(1 for rec in records if rec["fy_dollars_basis"] == "Previous $ (estimate)"),
        "fill_pass": fill_info,
        "candidates": candidates,
    }
    meta = {"as_of": as_of, "as_of_basis": basis, "paths": [path], "warnings": warnings, "extra": extra}
    return LoadResult({"": records}, meta)
