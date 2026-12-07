"""Contract matrix workbook (deep reads of vendor paper): seven raw sheets plus paid history and title rollups.

Source config example (config/sources.json):
    {"id": "matrix", "type": "contract_matrix", "label": "Contract matrix",
     "path": "demo/matrix/Contract_Matrix.xlsx",
     "options": {"backup_dir": "demo/matrix/_backups",
                 "third_party_title_markers": ["(competing bid", "(misfiled)"]}}

Input
    One .xlsx workbook at "path" with seven sheets. Row 1 of each sheet is the header (lower-case snake_case
    names, used as the field names as they are; a header shifted down within the first 10 rows is found and
    reported). Every non-blank row below is one record. Columns marked * are the ones the derived datasets need;
    any other column is carried through unchanged.
        Agreements     agreement_id*, vendor*, vendor_parent, title*, instrument_type (for example Order Form,
                       MSA, Amendment, Quote), agreement_number, quote_number, reseller, sn_contract_number,
                       effective_date, term_start*, term_end*, term_months, auto_renew,
                       nonrenewal_notice_required, nonrenewal_notice_days, nonrenewal_notice_by, quote_expires,
                       billing_frequency, payment_terms, po_required, governing_terms_location,
                       precedence_note, signatory_customer, signatory_vendor, funding_tier,
                       status* (Executed | Expired | Superseded | Quoted | Proposed),
                       evidence_status (Validated | Candidate | Conflicting), source_file, source_page,
                       first_seen_run, last_updated_run, printed_term_total
        Pricing_Lines  agreement_id*, line_id, sku, description, metric, quantity, unit_price, annual_price*,
                       term_year* (1, 2, ...), list_price, discount_pct, escalator_pct, currency,
                       period_start, period_end, option_group (names mutually exclusive alternatives),
                       evidence_status, source_file, source_page
        Clauses        agreement_id*, clause_id, clause_type, direction* (Protection | Risk), summary,
                       trigger_or_window, deadline_date, section_ref, evidence_status, source_file, source_page
        Deadlines      vendor, agreement_id*, deadline_type, date*, recurrence, owner, status* (Open | ...),
                       source_file
        Contacts       vendor*, last_seen_date, and any contact columns
        Open_Gaps      vendor*, agreement_id, gap, where_to_look, owner, opened_run, closed_run* (blank = open)
        Runs           run_id* ("YYYY-MM-DD_HHMM_<Vendor_Slug>"), date*, folder, mode, files_read,
                       files_unreadable, rows_added, rows_updated, conflicts, brief_path
    Dates may be Excel dates or text; they are normalised to ISO. A missing sheet loads empty with a warning.
    When the live file is missing, locked or not a valid workbook, the newest backup named
    "<anything>_YYYYMMDD_HHMMSS.xlsx" in options.backup_dir is read instead and the status says so.

Datasets (named "<id>.<suffix>")
    agreements, pricing_lines, clauses, deadlines, contacts, open_gaps, runs
        the sheets as-is, dates ISO, blanks None, plus "vendor" and "title" copied onto child rows via
        agreement_id.
    paid_history
        one record per (agreement_id, term_year) for Executed, Expired, Superseded instruments; mutually
        exclusive option groups become one record per option.
    titles
        one record per (vendor, title): the instrument that covers today, its annual, notice terms, last paid,
        next committed, live quotes, deadlines, gaps, clauses.

Pricing arithmetic: printed total rows (sku or description reading total, subtotal, NTE cap, not to exceed) are
excluded from sums, option groups are never summed together, and term-year windows come from printed period
dates or 12-month steps from term_start.

Options (all optional)
    backup_dir                 folder of timestamped backups (default: "_backups" beside the workbook)
    third_party_title_markers  lower-case fragments of a title that mark paper filed under the vendor but
                               issued by someone else (a competing bid, a misfiled document); such titles are
                               left out of the run rate (default ["(competing bid", "(misfiled)"]). A
                               precedence_note starting "Third-party paper" does the same for one agreement.
"""
from __future__ import annotations

import calendar
import datetime as _dt
import math
import os
import re
import zipfile
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

from . import LoadResult
from . import _common as C
from .. import util

TYPE = "contract_matrix"

SHEETS = ["Agreements", "Pricing_Lines", "Clauses", "Deadlines", "Contacts", "Open_Gaps", "Runs"]
SHEET_SUFFIX = {
    "Agreements": "agreements",
    "Pricing_Lines": "pricing_lines",
    "Clauses": "clauses",
    "Deadlines": "deadlines",
    "Contacts": "contacts",
    "Open_Gaps": "open_gaps",
    "Runs": "runs",
}

# columns the derived datasets depend on; a renamed or shifted header is reported once per sheet
EXPECTED_COLUMNS = {
    "Agreements": ("agreement_id", "vendor", "title", "status", "term_start", "term_end"),
    "Pricing_Lines": ("agreement_id", "annual_price", "term_year"),
    "Clauses": ("agreement_id", "direction"),
    "Deadlines": ("agreement_id", "date", "status"),
    "Contacts": ("vendor",),
    "Open_Gaps": ("vendor", "closed_run"),
    "Runs": ("run_id", "date"),
}
# columns normalised to ISO strings right after reading so later string comparisons are safe
DATE_COLUMNS = {
    "Agreements": ("effective_date", "term_start", "term_end", "nonrenewal_notice_by", "quote_expires"),
    "Pricing_Lines": ("period_start", "period_end"),
    "Clauses": ("deadline_date",),
    "Deadlines": ("date",),
    "Contacts": ("last_seen_date",),
    "Runs": ("date",),
}
NUMERIC_COLUMNS = {"Pricing_Lines": ("annual_price", "term_year")}

PAID_STATUSES = {"executed", "expired", "superseded"}
LIVE_STATUSES = {"quoted", "proposed"}
STATUS_RANK = {"executed": 3, "expired": 2, "superseded": 1}

BACKUP_RX = re.compile(r"^.+_(\d{8})_(\d{6})\.xlsx$", re.I)
TOTAL_ROW_PATTERN = re.compile(r"\b(total|subtotal|nte cap|not[- ]to[- ]exceed)\b", re.IGNORECASE)
TOTAL_ROW_PREFIXES = ("total", "subtotal", "estimate total", "nte cap", "not to exceed")
DEFAULT_THIRD_PARTY_TITLE_MARKERS = ("(competing bid", "(misfiled)")
THIRD_PARTY_NOTE_PREFIX = "third-party paper"

ZERO = Decimal("0")
MAX_TERM_YEAR = 50


# ---------------------------------------------------------------- small helpers
def _txt(row: dict, key: str) -> str:
    v = row.get(key)
    return "" if v is None else str(v).strip()


def _dec(value: Any) -> Decimal | None:
    """Cell to a finite Decimal; None for blanks, text, NaN and infinities (never leaks into sums)."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, Decimal):
        return value if value.is_finite() else None
    if isinstance(value, (int, float)):
        return Decimal(str(value)) if math.isfinite(value) else None
    s = str(value).strip().replace("$", "").replace(",", "").replace("%", "")
    if not s:
        return None
    if s.startswith("(") and s.endswith(")"):
        s = "-" + s[1:-1]
    try:
        d = Decimal(s)
    except InvalidOperation:
        return None
    return d if d.is_finite() else None


def _num(value: Decimal | None, places: int = 2) -> int | float | None:
    """Decimal to a JSON friendly number: int when whole, else float rounded to places."""
    if value is None:
        return None
    q = value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    if q == q.to_integral_value():
        return int(q)
    return float(q)


def _date(value: Any) -> _dt.date | None:
    iso = util.to_iso_date(value)
    if not iso:
        return None
    try:
        return _dt.date.fromisoformat(iso)
    except ValueError:
        return None


def _iso(d: _dt.date | None) -> str | None:
    return d.isoformat() if d else None


def _add_months(start: _dt.date, months: int) -> _dt.date | None:
    """Calendar month addition with day clamping (Jan 31 + 1 month = Feb 28/29).

    None when the result falls outside the calendar range (a junk term_year or a
    9999 placeholder date), so a bad cell can never loop or crash the source.
    """
    total = start.month - 1 + months
    year = start.year + total // 12
    month = total % 12 + 1
    if not _dt.MINYEAR <= year <= _dt.MAXYEAR:
        return None
    return _dt.date(year, month, min(start.day, calendar.monthrange(year, month)[1]))


def _year_window(term_start: _dt.date | None, term_year: int, term_end: _dt.date | None):
    """term_start + 12*(y-1) months to + 12*y months minus a day, final year clipped to term_end."""
    if term_start is None:
        return None, None
    start = _add_months(term_start, 12 * (term_year - 1))
    nxt = _add_months(term_start, 12 * term_year)
    if start is None or nxt is None or nxt <= _dt.date.min:
        return None, None
    end = nxt - _dt.timedelta(days=1)
    if term_end is not None and end > term_end >= start:
        end = term_end
    return start, end


def _window_for_rows(rows: list[dict], term_start, term_year: int, term_end):
    """Window for one term year of one instrument.

    Lines that print their own coverage (a prorated stub year, a co-termed add-on) win:
    the window is the min/max of those printed periods across the group. A printed period
    longer than about 13 months alongside shorter ones is a multi-year one-time charge, not
    the term year, so it is left out of the window. Undated lines in the same group sit in
    the 12-month step window, which is folded into the min/max. With no printed periods the
    window is term_start plus 12-month steps, final year clipped to term_end.
    """
    periods = []
    undated = 0
    for r in rows:
        ps, pe = _date(r.get("period_start")), _date(r.get("period_end"))
        if ps and pe:
            periods.append((ps, pe))
        else:
            undated += 1
    if not periods:
        return _year_window(term_start, term_year, term_end)
    short = [(s, e) for s, e in periods if (e - s).days <= 400]
    if short and len(short) < len(periods):
        periods = short
    starts = [s for s, _e in periods]
    ends = [e for _s, e in periods]
    if undated:
        ws, we = _year_window(term_start, term_year, term_end)
        if ws and we:
            starts.append(ws)
            ends.append(we)
    return min(starts), max(ends)


def _label(term_year: int, start: _dt.date | None, end: _dt.date | None) -> str:
    if start and end:
        return f"Y{term_year} {start.isoformat()} to {end.isoformat()}"
    return f"Y{term_year}"


def _fold(text: str) -> str:
    return re.sub(r"[^0-9a-z]+", " ", (text or "").casefold()).strip()


def _is_total_row(row: dict) -> bool:
    """A printed total, subtotal, or ceiling line (summing it double counts the instrument)."""
    if TOTAL_ROW_PATTERN.search(_txt(row, "sku")):
        return True
    folded = _fold(_txt(row, "description"))
    return any(folded == p or folded.startswith(p + " ") for p in TOTAL_ROW_PREFIXES)


def _term_year_of(row: dict) -> int:
    """Term year as an int; blank, text, non-finite, or out-of-range (outside 1..MAX) is year 1.

    Fractional values are truncated (2.5 is year 2). _read_sheet reports every value
    that was not a clean whole number in range.
    """
    d = _dec(row.get("term_year"))
    if d is None or d < 1 or d > MAX_TERM_YEAR:
        return 1
    return int(d)


def _option_groups(rows: list[dict]) -> list[str]:
    return sorted({_txt(r, "option_group") for r in rows} - {""})


def _rows_in_option(rows: list[dict], option: str | None) -> list[dict]:
    if not option:
        return list(rows)
    return [r for r in rows if _txt(r, "option_group") in ("", option)]


def _annual_total(rows: list[dict]) -> Decimal:
    total = ZERO
    for r in rows:
        v = _dec(r.get("annual_price"))
        if v is not None:
            total += v
    return total


def _rank(status: str) -> int:
    return STATUS_RANK.get((status or "").casefold(), 0)


def _is_third_party(agreement: dict, markers=DEFAULT_THIRD_PARTY_TITLE_MARKERS) -> bool:
    title = _txt(agreement, "title").casefold()
    if any(m in title for m in markers):
        return True
    return _txt(agreement, "precedence_note").casefold().startswith(THIRD_PARTY_NOTE_PREFIX)


def _vendor_slug(vendor: str) -> str:
    """`Halden Systems - Backup` becomes `Halden_Systems_Backup`, matching the run_id slugs."""
    return re.sub(r"[^A-Za-z0-9]+", "_", vendor or "").strip("_")


def _run_vendor(run: dict, vendors: list[str]) -> str | None:
    """Vendor string for a Runs row: run_id slug first, then the folder basename."""
    rid = _txt(run, "run_id")
    m = re.match(r"^\d{4}-\d{2}-\d{2}_\d{4}_(.+)$", rid)
    slug = (m.group(1) if m else rid).casefold()
    for v in vendors:
        if _vendor_slug(v).casefold() == slug:
            return v
    base = os.path.basename(_txt(run, "folder").rstrip("\\/"))
    base = re.sub(r"\s*\(.*?\)\s*$", "", base).strip().casefold()
    for v in vendors:
        if v.casefold() == base:
            return v
    return None


# ---------------------------------------------------------------- file discovery
def _newest_backup(backup_dir: str, stem: str = "") -> str | None:
    """Newest "<name>_YYYYMMDD_HHMMSS.xlsx" in backup_dir; backups named after the live file (stem) come first."""
    backup_dir = util.expand(backup_dir or "")
    if not backup_dir or not os.path.isdir(backup_dir):
        return None
    hits = []
    for name in os.listdir(backup_dir):
        m = BACKUP_RX.match(name)
        if m and not name.startswith("~$"):
            own = bool(stem) and name.casefold().startswith(stem.casefold() + "_")
            hits.append((own, m.group(1) + m.group(2), os.path.join(backup_dir, name)))
    if not hits:
        return None
    hits.sort(reverse=True)
    return hits[0][2]


def _open(source: dict, warnings: list[str]) -> tuple[Any, str, str | None, str | None]:
    """Open the live matrix (via a private copy); fall back to the newest backup.

    Returns (workbook, path actually read, note for as_of_basis or None, live file mtime
    when a backup was read instead of an existing live file, else None).
    """
    opts = source.get("options") or {}
    live = util.expand(source.get("path") or "")
    backup_dir = opts.get("backup_dir") or (os.path.join(os.path.dirname(live), "_backups") if live else "")
    live_dt = None
    if live and os.path.isfile(live):
        try:
            return util.open_workbook(live), live, None, None
        except (PermissionError, OSError, zipfile.BadZipFile) as exc:
            # locked even after copying, or a half-synced OneDrive file that is not a valid xlsx
            kind = "locked" if isinstance(exc, PermissionError) else "unreadable"
            note = f"live file {kind} ({exc.__class__.__name__}); read backup"
            try:
                live_dt = _dt.datetime.fromtimestamp(os.path.getmtime(live))
            except OSError:
                live_dt = None
            warnings.append(f"live matrix {kind} even after copying: {exc}; falling back to newest backup")
    else:
        note = "live file missing; read backup"
        warnings.append(f"live matrix not found at {live or '(no path)'}; falling back to newest backup")
    backup = _newest_backup(backup_dir, os.path.splitext(os.path.basename(live))[0] if live else "")
    if not backup:
        raise FileNotFoundError(f"matrix not readable at {live!r} and no backup named <name>_YYYYMMDD_HHMMSS.xlsx in {backup_dir!r}")
    m = BACKUP_RX.match(os.path.basename(backup))
    try:
        stamp_dt = _dt.datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S") if m else None
    except ValueError:
        stamp_dt = None
    stamp = stamp_dt.strftime("%Y-%m-%d") if stamp_dt else util.date_from_filename(backup)
    live_mtime = live_dt.strftime("%Y-%m-%d") if live_dt else None
    msg = f"using backup {os.path.basename(backup)}"
    if live_dt:
        msg += f": live file modified {live_mtime}, backup stamp {stamp}"
        if stamp_dt and live_dt > stamp_dt:
            lag = (live_dt.date() - stamp_dt.date()).days
            msg += (f"; the live file is newer, so the backup may be missing up to {lag} day{'s' if lag != 1 else ''} of edits"
                    if lag else "; the live file is newer (edited later the same day), so the backup may be missing recent edits")
        else:
            msg += "; the backup is at least as new as the live file"
    else:
        msg += f" (backup stamp {stamp})"
    warnings.append(msg)
    return util.open_workbook(backup), backup, note, live_mtime


def _read_sheet(ws, name: str, warnings: list[str]) -> list[dict]:
    """Records from one sheet with _row taken from the raw sheet position (blank rows skipped).

    Also reports missing expected columns once per sheet, normalises the sheet's date
    columns to ISO strings (unparseable text is blanked and reported), and counts
    non-numeric or non-finite cells in the numeric columns the sums depend on.
    """
    rows = util.sheet_rows(ws)
    if not rows:
        warnings.append(f"{name}: sheet is empty (no header row)")
        return []
    expected = EXPECTED_COLUMNS.get(name, ())

    def header_set(r: tuple) -> set[str]:
        return {str(h).strip() for h in r if h is not None and str(h).strip()}

    hidx = 0
    missing = [c for c in expected if c not in header_set(rows[0])]
    if missing:
        # headers belong on row 1; a pasted title or blank rows above shift them
        shifted = next((i for i, r in enumerate(rows[1:10], 1) if all(c in header_set(r) for c in expected)), None)
        if shifted is not None:
            hidx = shifted
            warnings.append(f"{name}: header row 1 lacks {', '.join(missing)}; using the header found on row {hidx + 1} (rows above it ignored)")
        else:
            have = sorted(header_set(rows[0]))
            warnings.append(f"{name}: expected columns missing from header row 1: {', '.join(missing)} (have {have[:12]}{' ...' if len(have) > 12 else ''}); derived fields that use them will be blank or zero")
    recs: list[dict] = []
    for i, rec in enumerate(util.rows_to_records(rows, hidx, keep_blank=True)):
        if any(v is not None for v in rec.values()):
            rec["_row"] = hidx + 2 + i  # raw sheet row number (blank rows keep their place)
            recs.append(rec)
    bad_dates: list[str] = []
    for rec in recs:
        for c in DATE_COLUMNS.get(name, ()):
            v = rec.get(c)
            if v is None:
                continue
            iso = util.to_iso_date(v)
            if iso is None:
                bad_dates.append(f"row {rec['_row']} {c}={str(v)[:40]!r}")
            rec[c] = iso
    if bad_dates:
        warnings.append(f"{name}: {len(bad_dates)} date values could not be parsed and were blanked: " + "; ".join(bad_dates[:5]))
    bad_nums: list[str] = []
    odd_years: list[str] = []
    for rec in recs:
        for c in NUMERIC_COLUMNS.get(name, ()):
            v = rec.get(c)
            if v is None:
                continue
            d = _dec(v)
            if d is None:
                bad_nums.append(f"row {rec['_row']} {c}={str(v)[:40]!r}")
            elif c == "term_year" and (d != d.to_integral_value() or not 1 <= d <= MAX_TERM_YEAR):
                odd_years.append(f"row {rec['_row']} term_year={str(v)[:40]!r}")
    if bad_nums:
        warnings.append(f"{name}: {len(bad_nums)} non-numeric or non-finite values ignored (blank annual_price adds nothing, blank term_year reads as year 1): " + "; ".join(bad_nums[:5]))
    if odd_years:
        warnings.append(f"{name}: {len(odd_years)} term_year values are fractional or outside 1..{MAX_TERM_YEAR} (fractions truncated, out of range read as year 1): " + "; ".join(odd_years[:5]))
    return recs


# ---------------------------------------------------------------- loader
def load(source: dict, ctx) -> LoadResult:
    warnings: list[str] = []
    today_iso = ctx.today or util.today_iso()
    today = _dt.date.fromisoformat(today_iso)
    live_path = util.expand(source.get("path") or "")
    markers = tuple(m.casefold() for m in C.str_list((source.get("options") or {}).get("third_party_title_markers"))) \
        or DEFAULT_THIRD_PARTY_TITLE_MARKERS

    wb, read_path, basis_note, live_mtime = _open(source, warnings)
    sheets: dict[str, list[dict]] = {}
    try:
        for name in SHEETS:
            if name not in wb.sheetnames:
                warnings.append(f"sheet {name!r} missing from workbook (have {wb.sheetnames})")
                sheets[name] = []
                continue
            sheets[name] = _read_sheet(wb[name], name, warnings)
    finally:
        wb.close()

    agreements = sheets["Agreements"]
    lines_all = sheets["Pricing_Lines"]
    clauses = sheets["Clauses"]
    deadlines = sheets["Deadlines"]
    contacts = sheets["Contacts"]
    gaps = sheets["Open_Gaps"]
    runs = sheets["Runs"]

    # agreement lookup and vendor/title propagation onto child rows
    by_id: dict[str, dict] = {}
    no_id_rows: list[int] = []
    for a in agreements:
        aid = _txt(a, "agreement_id")
        if not aid:
            no_id_rows.append(a.get("_row"))
            continue
        if aid in by_id:
            warnings.append(f"duplicate agreement_id {aid!r} on Agreements rows {by_id[aid].get('_row')} and {a.get('_row')}")
        by_id.setdefault(aid, a)
    if no_id_rows:
        shown = ", ".join(str(r) for r in no_id_rows[:8]) + (" ..." if len(no_id_rows) > 8 else "")
        warnings.append(f"Agreements: {len(no_id_rows)} rows have no agreement_id (rows {shown}); they join nothing")
    for sheet_name, recs in (("Pricing_Lines", lines_all), ("Clauses", clauses), ("Deadlines", deadlines), ("Open_Gaps", gaps)):
        orphans = 0
        for r in recs:
            aid = _txt(r, "agreement_id")
            parent = by_id.get(aid)
            if parent is None:
                if aid:
                    orphans += 1
                if "vendor" not in r:
                    r["vendor"] = None
                r.setdefault("title", None)
                continue
            if not r.get("vendor"):
                r["vendor"] = parent.get("vendor")
            r["title"] = parent.get("title")
        if orphans:
            warnings.append(f"{sheet_name}: {orphans} rows reference an agreement_id not in Agreements")

    # pricing line groups (total rows excluded) keyed by (agreement_id, term_year)
    groups: dict[tuple[str, int], list[dict]] = {}
    total_rows = 0
    for ln in lines_all:
        aid = _txt(ln, "agreement_id")
        if not aid:
            continue
        if _is_total_row(ln):
            total_rows += 1
            continue
        groups.setdefault((aid, _term_year_of(ln)), []).append(ln)
    if total_rows:
        warnings.append(f"excluded {total_rows} printed total/subtotal pricing rows from sums")
    years_by_id: dict[str, list[int]] = {}
    for (aid, y) in groups:
        years_by_id.setdefault(aid, []).append(y)
    for aid in years_by_id:
        years_by_id[aid].sort()

    def group_annual(aid: str, year: int) -> tuple[Decimal | None, dict[str, Decimal] | None]:
        """(single annual, None) or (None, {option: annual}) when the year prints alternatives."""
        rows = groups.get((aid, year)) or []
        if not rows:
            return None, None
        opts = _option_groups(rows)
        if len(opts) >= 2:
            return None, {o: _annual_total(_rows_in_option(rows, o)) for o in opts}
        return _annual_total(rows), None

    def annual_scalar(aid: str, year: int) -> Decimal | None:
        """Annual for one term year; with alternatives the lowest option (never overstates)."""
        single, per = group_annual(aid, year)
        if per:
            return min(per.values())
        return single

    def covering_year(a: dict) -> tuple[int | None, _dt.date | None, _dt.date | None, bool]:
        """(term_year whose window covers today, window start, window end, fallback_used)."""
        aid = _txt(a, "agreement_id")
        ts, te = _date(a.get("term_start")), _date(a.get("term_end"))
        years = years_by_id.get(aid) or []
        computable = False
        for y in reversed(years):
            ws, we = _window_for_rows(groups[(aid, y)], ts, y, te)
            if ws and we:
                computable = True
                if ws <= today <= we:
                    return y, ws, we, False
        if years and not computable:
            # no printed dates to build a window from, but the row's own term places today inside it
            return years[-1], None, None, True
        return None, None, None, False

    # ------------------------------------------------------------ paid_history
    paid_history: list[dict] = []
    for (aid, year), rows in groups.items():
        a = by_id.get(aid)
        if a is None or _txt(a, "status").casefold() not in PAID_STATUSES:
            continue
        ts, te = _date(a.get("term_start")), _date(a.get("term_end"))
        opts = _option_groups(rows)
        variants = [(o, _rows_in_option(rows, o)) for o in opts] if len(opts) >= 2 else [(None, rows)]
        for option, vrows in variants:
            ws, we = _window_for_rows(vrows, ts, year, te)
            paid_history.append({
                "vendor": a.get("vendor"),
                "title": a.get("title"),
                "agreement_id": aid,
                "instrument_type": a.get("instrument_type"),
                "status": a.get("status"),
                "term_year": year,
                "term_label": _label(year, ws, we),
                "period_start": _iso(ws),
                "period_end": _iso(we),
                "annual_total": _num(_annual_total(vrows)),
                "line_count": len(vrows),
                "option_group": option,
                "is_option": "Yes" if option else "No",
                "counts_as_paid_year": "Yes",
                "covers_today": "Yes" if (ws and we and ws <= today <= we) else "No",
                "third_party": "Yes" if _is_third_party(a, markers) else "No",
            })
    paid_history.sort(key=lambda e: (e["vendor"] or "", (e["title"] or "").casefold(), e["period_start"] or "9999", e["agreement_id"], e["term_year"], e["option_group"] or ""))
    # overlapping windows within one title collapse to one representative paid year.
    # Executed paper beats a printed alternative: an option record can only represent a
    # cluster when no non-option paid record overlaps it (the option an executed sibling's
    # figure confirms, else the cheapest, so an unchosen two-year price never becomes the
    # paid year).
    by_title: dict[tuple[str, str], list[dict]] = {}
    for e in paid_history:
        by_title.setdefault(((e["vendor"] or "").casefold(), (e["title"] or "").casefold()), []).append(e)
    for entries in by_title.values():
        executed_figures = {e["annual_total"] for e in entries if e["is_option"] == "No" and e["annual_total"] is not None}

        def rep_key(e: dict):
            annual = _dec(e["annual_total"]) or ZERO
            if e["is_option"] == "Yes":
                return (0, 1 if e["annual_total"] in executed_figures else 0, -annual, _rank(e["status"]))
            return (1, 0, annual, _rank(e["status"]))

        dated = sorted([e for e in entries if e["period_start"] and e["period_end"]], key=lambda e: (e["period_start"], e["period_end"]))
        clusters: list[dict] = []
        for e in dated:
            if clusters and e["period_start"] <= clusters[-1]["end"]:
                cl = clusters[-1]
                cl["end"] = max(cl["end"], e["period_end"])
                cl["members"].append(e)
            else:
                clusters.append({"end": e["period_end"], "members": [e]})
        for cl in clusters:
            rep = max(cl["members"], key=rep_key)
            for e in cl["members"]:
                e["counts_as_paid_year"] = "Yes" if e is rep else "No"
        # one option set (the alternatives printed for one agreement and term year) never
        # counts twice: this also covers undated options, which sit outside the clusters,
        # and options whose windows landed in different clusters
        option_sets: dict[tuple[str, int], list[dict]] = {}
        for e in entries:
            if e["is_option"] == "Yes":
                option_sets.setdefault((e["agreement_id"], e["term_year"]), []).append(e)
        for members in option_sets.values():
            counting = [e for e in members if e["counts_as_paid_year"] == "Yes"]
            if len(counting) > 1:
                keep = max(counting, key=rep_key)
                for e in counting:
                    if e is not keep:
                        e["counts_as_paid_year"] = "No"

    # ------------------------------------------------------------ titles
    vendors = sorted({_txt(a, "vendor") for a in agreements if _txt(a, "vendor")})
    runs_by_vendor: dict[str, list[dict]] = {}
    unmatched_runs = 0
    for r in runs:
        v = _run_vendor(r, vendors)
        if v is None:
            unmatched_runs += 1
            continue
        runs_by_vendor.setdefault(v, []).append(r)
    if unmatched_runs:
        warnings.append(f"Runs: {unmatched_runs} rows could not be matched to a vendor by run_id slug or folder")

    title_order: list[tuple[str, str]] = []
    title_rows: dict[tuple[str, str], list[dict]] = {}
    for a in agreements:
        key = (_txt(a, "vendor").casefold(), _txt(a, "title").casefold())
        if key not in title_rows:
            title_rows[key] = []
            title_order.append(key)
        title_rows[key].append(a)

    titles: list[dict] = []
    run_rate = ZERO
    for key in title_order:
        rows = title_rows[key]
        vendor = _txt(rows[0], "vendor")
        title = _txt(rows[0], "title")
        ids = {_txt(a, "agreement_id") for a in rows}
        third_party = any(_is_third_party(a, markers) for a in rows)
        statuses = [_txt(a, "status") for a in rows]
        status_counts = {s: statuses.count(s) for s in sorted(set(statuses))}
        executed = [a for a in rows if _txt(a, "status").casefold() == "executed"]

        # primary: Executed, in term today by its printed dates (blank term_end = evergreen;
        # blank term_start accepted only when a printed term_end places today inside the term)
        candidates = []
        for a in executed:
            ts, te = _date(a.get("term_start")), _date(a.get("term_end"))
            if ts is None and te is None:
                continue
            if ts is not None and ts > today:
                continue
            if te is not None and te < today:
                continue
            aid = _txt(a, "agreement_id")
            y, ws, we, fallback = covering_year(a)
            annual = annual_scalar(aid, y) if y is not None else None
            candidates.append({"a": a, "aid": aid, "year": y, "ws": ws, "we": we, "annual": annual, "has_lines": aid in years_by_id, "fallback": fallback})
        primary = None
        if candidates:
            primary = max(candidates, key=lambda c: (c["annual"] is not None, c["annual"] or ZERO, c["has_lines"], _txt(c["a"], "term_start")))
        pa = primary["a"] if primary else None
        primary_annual = primary["annual"] if primary else None
        if primary and primary["fallback"] and primary_annual is not None:
            warnings.append(f"{vendor} / {title}: {primary['aid']} has no term_start or period dates; annual taken from its last term year")

        # governing paper: an Executed instrument with no pricing lines in force today (dated
        # start on or before today, blank term_end = evergreen, or term_end on or after today).
        # Master terms (MSA, PSA, master/subscription agreement) beat addenda and amendments,
        # which beat other paper; then evergreen first, then the latest start. Undated rows
        # are skipped. When the primary itself is such paper, primary_has_pricing says "No" so
        # it does not read as the current priced contract (its annual is already None, so the
        # run rate does not change)
        governing = []
        for a in executed:
            aid = _txt(a, "agreement_id")
            if not aid or aid in years_by_id:
                continue
            ts, te = _date(a.get("term_start")), _date(a.get("term_end"))
            if ts is None or ts > today or (te is not None and te < today):
                continue
            itype = _txt(a, "instrument_type").casefold()
            type_rank = 2 if re.search(r"\b(msa|psa|master|agreement|terms)\b", itype) else 1 if re.search(r"addend|amend", itype) else 0
            governing.append((type_rank, te is None, ts.isoformat(), aid))
        governing_id = max(governing)[3] if governing else None

        # notice terms: primary, else most recent executed instrument
        notice_src = pa
        if notice_src is None and executed:
            notice_src = max(executed, key=lambda a: (_txt(a, "term_start"), _txt(a, "term_end")))

        # last paid (when nothing priced covers today): the latest paid_history record that
        # counts as a paid year, so an unchosen option or a figure an executed sibling
        # overlaps can never surface here (same rule as counts_as_paid_year)
        last_paid = None
        if primary_annual is None:
            counted = [e for e in paid_history if e["agreement_id"] in ids and e["counts_as_paid_year"] == "Yes"]
            if counted:
                def last_key(e: dict):
                    end = e["period_end"] or _txt(by_id.get(e["agreement_id"]) or {}, "term_end")
                    return (end or "", _rank(e["status"]), e["term_year"])
                e = max(counted, key=last_key)
                end = _txt(by_id.get(e["agreement_id"]) or {}, "term_end") or e["period_end"]
                last_paid = {"agreement_id": e["agreement_id"], "annual": e["annual_total"], "term_end": end or None}

        # next committed: Executed with term_start after today
        future = [a for a in executed if _txt(a, "term_start") > today_iso]
        next_committed = None
        if future:
            a = min(future, key=lambda a: _txt(a, "term_start"))
            aid = _txt(a, "agreement_id")
            first_year = years_by_id.get(aid, [1])[0]
            next_committed = {"agreement_id": aid, "annual": _num(annual_scalar(aid, first_year)), "start": _txt(a, "term_start")}

        status_drift = any(_txt(a, "term_end") and _txt(a, "term_end") < today_iso for a in executed)

        # live and expired quotes
        live_quotes: list[dict] = []
        expired_quotes = 0
        for a in rows:
            if _txt(a, "status").casefold() not in LIVE_STATUSES:
                continue
            aid = _txt(a, "agreement_id")
            years = years_by_id.get(aid)
            if not years:
                continue
            qexp = _txt(a, "quote_expires")
            if qexp and qexp < today_iso:
                expired_quotes += 1
                continue
            ts, te = _date(a.get("term_start")), _date(a.get("term_end"))
            months = _dec(a.get("term_months"))
            all_rows = [r for y in years for r in groups[(aid, y)]]
            opts = sorted({_txt(r, "option_group") for r in all_rows} - {""})
            variants = opts if len(opts) >= 2 else [None]
            for option in variants:
                per_year = []
                for y in years:
                    vrows = _rows_in_option(groups[(aid, y)], option)
                    if vrows:
                        per_year.append(_annual_total(vrows))
                if not per_year:
                    continue
                if option:
                    term_years = len(per_year)
                    term_months = term_years * 12
                else:
                    if months and months > 0:
                        term_years = max(1, int((months / Decimal(12)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)))
                    elif ts and te:
                        term_years = max(1, int(round(((te - ts).days + 1) / 365.25)))
                    else:
                        term_years = len(per_year)
                    term_months = _num(months, 0) if months is not None else term_years * 12
                padded = list(per_year) + [per_year[-1]] * max(0, term_years - len(per_year))
                term_total = sum(padded, ZERO)
                annual1 = per_year[0]
                stale = None
                if te is not None and te < today:
                    stale = "own term already ended"
                elif _txt(a, "evidence_status").casefold() == "candidate":
                    stale = "Candidate (email price)"
                uplift = None
                if primary_annual not in (None, ZERO) and annual1 is not None:
                    uplift = _num((annual1 / primary_annual - 1) * 100)
                live_quotes.append({
                    "agreement_id": aid,
                    "option_group": option,
                    "instrument_type": a.get("instrument_type"),
                    "status": a.get("status"),
                    "term_months": term_months,
                    "term_start": _txt(a, "term_start") or None,
                    "quote_expires": qexp or None,
                    "annual_year1": _num(annual1),
                    "term_total": _num(term_total),
                    "uplift_pct": uplift,
                    "stale_reason": stale,
                })
        live_quotes.sort(key=lambda q: (q["term_months"] or 0, q["agreement_id"], q["option_group"] or ""))
        fresh = [q for q in live_quotes if not q["stale_reason"] and q["annual_year1"] is not None]
        best = min(fresh, key=lambda q: (q["annual_year1"], q["term_months"] or 0)) if fresh else None

        # deadlines, gaps, clauses, evidence
        title_deadlines = [d for d in deadlines if _txt(d, "agreement_id") in ids]
        open_dl = [d for d in title_deadlines if _txt(d, "status").casefold() == "open"]
        overdue = [d for d in open_dl if _txt(d, "date") and _txt(d, "date") < today_iso]
        upcoming = sorted([d for d in open_dl if _txt(d, "date") and _txt(d, "date") >= today_iso], key=lambda d: _txt(d, "date"))
        nxt = upcoming[0] if upcoming else None
        open_gaps = [g for g in gaps if _txt(g, "vendor").casefold() == vendor.casefold() and not _txt(g, "closed_run")
                     and (not _txt(g, "agreement_id") or _txt(g, "agreement_id") in ids)]
        title_clauses = [c for c in clauses if _txt(c, "agreement_id") in ids]
        protections = sum(1 for c in title_clauses if _txt(c, "direction").casefold() == "protection")
        risks = sum(1 for c in title_clauses if _txt(c, "direction").casefold() == "risk")
        ev = {_txt(a, "evidence_status").casefold() for a in rows}
        if ev <= {"validated"}:
            evidence = "Validated"
        elif "conflicting" in ev:
            evidence = "Conflicting"
        else:
            evidence = "Candidate"

        vruns = sorted(runs_by_vendor.get(vendor, []), key=lambda r: (_txt(r, "date"), _txt(r, "run_id")))
        latest_run = vruns[-1] if vruns else None
        brief_runs = [r for r in vruns if _txt(r, "brief_path")]
        sn = next((_txt(a, "sn_contract_number") for a in rows if _txt(a, "sn_contract_number")), None)

        included = primary_annual is not None and not third_party
        if included:
            run_rate += primary_annual

        titles.append({
            "vendor": vendor,
            "vendor_parent": next((_txt(a, "vendor_parent") for a in rows if _txt(a, "vendor_parent")), None),
            "title": title,
            "agreement_count": len(rows),
            "status_counts": status_counts,
            "instrument_ids": [_txt(a, "agreement_id") for a in rows],
            "third_party": "Yes" if third_party else "No",
            "primary_agreement_id": primary["aid"] if primary else None,
            "primary_instrument_type": pa.get("instrument_type") if pa else None,
            # "No" means the primary is governing paper (MSA, addendum) with no pricing lines:
            # it is not the live subscription; see governing_paper_id and last_paid_*
            "primary_has_pricing": ("Yes" if primary["has_lines"] else "No") if primary else None,
            "governing_paper_id": governing_id,
            "primary_annual": _num(primary_annual),
            "primary_term_label": _label(primary["year"], primary["ws"], primary["we"]) if primary and primary["year"] is not None else None,
            "primary_period_start": _iso(primary["ws"]) if primary else None,
            "primary_period_end": _iso(primary["we"]) if primary else None,
            "term_end": (_txt(pa, "term_end") or None) if pa else None,
            "auto_renew": notice_src.get("auto_renew") if notice_src else None,
            "notice_required": notice_src.get("nonrenewal_notice_required") if notice_src else None,
            "notice_days": notice_src.get("nonrenewal_notice_days") if notice_src else None,
            "notice_by": (_txt(notice_src, "nonrenewal_notice_by") or None) if notice_src else None,
            "sn_contract_number": sn,
            "last_paid_agreement_id": last_paid["agreement_id"] if last_paid else None,
            "last_paid_annual": last_paid["annual"] if last_paid else None,
            "last_paid_term_end": last_paid["term_end"] if last_paid else None,
            "next_committed_agreement_id": next_committed["agreement_id"] if next_committed else None,
            "next_committed_annual": next_committed["annual"] if next_committed else None,
            "next_committed_start": next_committed["start"] if next_committed else None,
            "status_drift": "Yes" if status_drift else "No",
            "live_quotes": live_quotes,
            "best_live_quote_id": best["agreement_id"] if best else None,
            "best_live_quote_annual": best["annual_year1"] if best else None,
            "expired_quote_count": expired_quotes,
            "open_deadline_count": len(open_dl),
            "overdue_deadline_count": len(overdue),
            "next_deadline_date": _txt(nxt, "date") if nxt else None,
            "next_deadline_type": nxt.get("deadline_type") if nxt else None,
            "open_gap_count": len(open_gaps),
            "protection_count": protections,
            "risk_count": risks,
            "evidence": evidence,
            "run_as_of": (_txt(latest_run, "date") or None) if latest_run else None,
            "folder": (_txt(latest_run, "folder") or None) if latest_run else None,
            "brief_path": _txt(brief_runs[-1], "brief_path") if brief_runs else None,
            "annual_run_rate_included": "Yes" if included else "No",
        })

    # ------------------------------------------------------------ warnings and meta
    drift = [f"{_txt(a, 'agreement_id')} (ended {_txt(a, 'term_end')})" for a in agreements
             if _txt(a, "status").casefold() == "executed" and _txt(a, "term_end") and _txt(a, "term_end") < today_iso]
    if drift:
        warnings.append(f"{len(drift)} Executed rows have term_end before {today_iso}, status not rolled to Expired: " + ", ".join(drift))
    past_open = [d for d in deadlines if _txt(d, "status").casefold() == "open" and _txt(d, "date") and _txt(d, "date") < today_iso]
    if past_open:
        warnings.append(f"{len(past_open)} Open deadlines are in the past (overdue), e.g. " + "; ".join(
            f"{_txt(d, 'vendor')} {_txt(d, 'deadline_type')} {_txt(d, 'date')}" for d in sorted(past_open, key=lambda d: _txt(d, 'date'))[:5]))
    no_expiry = [_txt(a, "agreement_id") for a in agreements if _txt(a, "status").casefold() in LIVE_STATUSES and not _txt(a, "quote_expires")]
    if no_expiry:
        warnings.append(f"{len(no_expiry)} Quoted/Proposed rows have no quote_expires and never age out: " + ", ".join(no_expiry))

    run_dates = [_txt(r, "date") for r in runs if _txt(r, "date")]
    as_of = max(run_dates) if run_dates else None
    mtime = util.file_mtime_iso(read_path)
    basis = f"latest matrix run date; file modified {mtime}"
    if not as_of:
        as_of, basis = mtime, f"file modified date (Runs sheet empty); file modified {mtime}"
    if basis_note:
        basis += f" ({basis_note}: {os.path.basename(read_path)})"

    row_counts = {SHEET_SUFFIX[n]: len(sheets[n]) for n in SHEETS}
    row_counts["paid_history"] = len(paid_history)
    row_counts["titles"] = len(titles)
    try:
        mtime_full = _dt.datetime.fromtimestamp(os.path.getmtime(read_path)).strftime("%Y-%m-%d %H:%M:%S")
    except OSError:
        mtime_full = None
    # paths is the configured live file (the spec's contract); a backup actually read is named
    # in as_of_basis, the warnings, and extra.file_read
    paths = [live_path] if live_path else [read_path]
    meta = {
        "as_of": as_of,
        "as_of_basis": basis,
        "paths": paths,
        "warnings": warnings,
        "extra": {
            "file_mtime": mtime_full,
            "file_read": read_path,
            "backup_used": read_path != live_path,
            "live_mtime": live_mtime,
            "row_counts": row_counts,
            "portfolio_run_rate": _num(run_rate),
            "titles_in_run_rate": sum(1 for t in titles if t["annual_run_rate_included"] == "Yes"),
            "today": today_iso,
        },
    }
    datasets = {SHEET_SUFFIX[n]: sheets[n] for n in SHEETS}
    datasets["paid_history"] = paid_history
    datasets["titles"] = titles
    return LoadResult(datasets, meta)
