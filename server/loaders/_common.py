"""Helpers shared by loaders (underscore prefix keeps this out of the registry)."""
from __future__ import annotations

import csv
import io
import os
import re
from typing import Any

from .. import util


def resolve_path(source: dict) -> tuple[str | None, str]:
    """Return (path, how) for a source config.

    ``path`` may point at a file, or at a folder combined with ``glob`` (newest match wins
    unless ``pick`` is "oldest" or an exact file name).
    """
    path = util.expand(source.get("path") or "")
    pattern = source.get("glob")
    if not path:
        return None, "no path configured"
    if os.path.isfile(path):
        return path, "configured file"
    if os.path.isdir(path):
        if not pattern:
            return path, "configured folder"
        pick = source.get("pick", "newest")
        if pick and pick not in ("newest", "oldest"):
            cand = os.path.join(path, pick)
            return (cand, "configured file name") if os.path.isfile(cand) else (None, f"file {pick!r} not found in {path}")
        if pick == "oldest":
            import glob as _glob
            hits = sorted((p for p in _glob.glob(os.path.join(path, pattern)) if os.path.isfile(p)), key=os.path.getmtime)
            return (hits[0], "oldest match of " + pattern) if hits else (None, f"no file matches {pattern!r} in {path}")
        hit = util.newest_file(path, pattern)
        return (hit, "newest match of " + pattern) if hit else (None, f"no file matches {pattern!r} in {path}")
    return None, f"path not found: {path}"


def fy_start_month(ctx) -> int:
    """First month of the fiscal year (1 to 12) from dashboard.json "fiscal_year_start_month"."""
    try:
        m = int((getattr(ctx, "config", None) or {}).get("fiscal_year_start_month") or util.FISCAL_YEAR_START_MONTH)
    except (TypeError, ValueError):
        m = util.FISCAL_YEAR_START_MONTH
    return m if 1 <= m <= 12 else util.FISCAL_YEAR_START_MONTH


def fiscal_year_start(today_iso: str | None, start_month: int) -> str:
    """ISO date of the first day of the fiscal year that contains today_iso (today when blank)."""
    import datetime as _dt
    try:
        d = _dt.date.fromisoformat(str(today_iso)[:10])
    except (TypeError, ValueError):
        d = _dt.date.today()
    year = d.year if d.month >= start_month else d.year - 1
    return _dt.date(year, start_month, 1).isoformat()


def card_labels(ctx) -> list[str] | None:
    """dashboard.json "payment_method_labels" (None lets util.is_card_purchase use its defaults)."""
    labels = (getattr(ctx, "config", None) or {}).get("payment_method_labels")
    if isinstance(labels, str):
        labels = [labels]
    return [str(x) for x in labels if x] if labels else None


def str_list(value: Any) -> list[str]:
    """An option that may be one string or a list of strings, as a clean list."""
    if value in (None, ""):
        return []
    if isinstance(value, (str, int, float)):
        value = [value]
    return [str(v).strip() for v in value if v not in (None, "") and str(v).strip()]


def expand_list(value: Any) -> list[str]:
    """A path-like option (one path or a list), each entry through util.expand."""
    return [util.expand(p) for p in str_list(value)]


def resolve_dir(source: dict) -> tuple[str, str | None]:
    """(folder, note) for a source that reads a whole folder. When the configured folder is missing and the source
    names "path_fallback_glob" (for example "Vendor Files*"), the one folder beside it that matches is used
    and the note says so: a library renamed in SharePoint keeps loading and the rename is reported, not hidden."""
    import fnmatch
    path = util.expand(source.get("path") or "")
    if not path:
        raise FileNotFoundError("no path configured")
    if os.path.isdir(path):
        return path, None
    pattern = source.get("path_fallback_glob")
    parent = os.path.dirname(path.rstrip("/" + os.sep))
    if pattern and os.path.isdir(parent):
        hits = [n for n in os.listdir(parent)
                if fnmatch.fnmatch(n.lower(), str(pattern).lower()) and os.path.isdir(os.path.join(parent, n))]
        if len(hits) == 1:
            return os.path.join(parent, hits[0]), (f"the configured folder {os.path.basename(path)!r} was not found; using "
                                                   f"{hits[0]!r} beside it (renamed?). Update the path in sources.json")
        if len(hits) > 1:
            raise FileNotFoundError(f"folder not found: {path} ({len(hits)} folders beside it match {pattern!r})")
    raise FileNotFoundError(f"folder not found: {path}")


def as_of_for(path: str, mode: str | None = None, cell_value: Any = None) -> tuple[str | None, str]:
    """Pick an as-of date for a file: embedded cell, filename date, or modification time."""
    mode = (mode or "auto").lower()
    if mode.startswith("cell") and cell_value is not None:
        iso = util.to_iso_date(cell_value)
        if iso:
            return iso, "as-of cell in the file"
    if mode in ("auto", "filename"):
        iso = util.date_from_filename(path)
        if iso:
            return iso, "date in file name"
        if mode == "filename":
            return util.file_mtime_iso(path), "file modified date (no date in file name)"
    if mode in ("auto", "mtime"):
        return util.file_mtime_iso(path), "file modified date"
    return util.file_mtime_iso(path), "file modified date"


def read_csv_records(path: str) -> list[dict]:
    with open(path, "r", encoding="utf-8-sig", errors="replace", newline="") as fh:
        sample = fh.read(8192)
        fh.seek(0)
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        except csv.Error:
            dialect = csv.excel
        reader = csv.DictReader(fh, dialect=dialect)
        out = []
        for i, row in enumerate(reader):
            rec = {(k or "").strip(): util.clean(v) for k, v in row.items() if k is not None}
            rec.pop("", None)
            if any(v is not None for v in rec.values()):
                rec["_row"] = i + 2
                out.append(rec)
        return out


def detect_header_row(rows: list[tuple], min_text_cells: int = 3) -> int:
    """Index of the first row that looks like a header (several short text cells)."""
    for i, r in enumerate(rows[:30]):
        texts = [c for c in r if isinstance(c, str) and 0 < len(c.strip()) <= 60]
        if len(texts) >= min_text_cells and len(texts) >= 0.5 * len([c for c in r if c is not None]):
            return i
    return 0


def read_sheet_records(path: str, sheet: str | int | None = None, header_row: int | str | None = None) -> tuple[list[dict], dict]:
    """Records from one worksheet. header_row is 1-based (as in Excel) or "auto"."""
    wb = util.open_workbook(path)
    try:
        if sheet is None or sheet == "":
            ws = wb.worksheets[0]
        elif isinstance(sheet, int):
            ws = wb.worksheets[sheet]
        else:
            if sheet not in wb.sheetnames:
                raise ValueError(f"sheet {sheet!r} not in {wb.sheetnames}")
            ws = wb[sheet]
        rows = util.sheet_rows(ws)
        if header_row in (None, "auto"):
            hidx = detect_header_row(rows)
        else:
            hidx = max(0, int(header_row) - 1)
        records = util.rows_to_records(rows, hidx)
        for i, rec in enumerate(records):
            rec["_row"] = hidx + 2 + i
        info = {"sheet": ws.title, "header_row": hidx + 1, "sheets": wb.sheetnames, "rows": rows}
        return records, info
    finally:
        wb.close()


def coerce(records: list[dict], date_fields=(), number_fields=()) -> None:
    for rec in records:
        for f in date_fields or ():
            if f in rec and rec[f] is not None:
                rec[f] = util.to_iso_date(rec[f]) or rec[f]
        for f in number_fields or ():
            if f in rec and rec[f] is not None:
                n = util.to_number(rec[f])
                rec[f] = n if n is not None else rec[f]


def rename(records: list[dict], mapping: dict | None) -> None:
    if not mapping:
        return
    for rec in records:
        for old, new in mapping.items():
            if old in rec:
                rec[new] = rec.pop(old)


# ---------------------------------------------------------------- em dash normalization
EM_DASH = "\u2014"
_HSPACE = "[ \t\u00a0]"
_DASH_LINE_START_RX = re.compile(r"(?m)^" + _HSPACE + "*" + EM_DASH + "+" + _HSPACE + "*")
_DASH_LINE_END_RX = re.compile(r"(?m)" + _HSPACE + "*" + EM_DASH + "+" + _HSPACE + "*$")
_DASH_INNER_RX = re.compile(_HSPACE + "*" + EM_DASH + "+" + _HSPACE + "*")
_DOUBLE_PUNCT_RX = re.compile(r"([,;:(])" + _HSPACE + "*," + _HSPACE + "*")
_COMMA_CLOSE_RX = re.compile(r"," + _HSPACE + r"*\)")


def normalize_dash_text(value: Any) -> Any:
    """Replace em dashes in one string; other values are returned unchanged.

    A spaced em dash (U+2014) and any other em dash between words become ', '; a dash that opens or closes a
    line is dropped; a cell holding only dashes (a blank marker) becomes None.
    """
    if not isinstance(value, str) or EM_DASH not in value:
        return value
    if not value.replace(EM_DASH, "").strip():
        return None
    s = _DASH_LINE_START_RX.sub("", value)
    s = _DASH_LINE_END_RX.sub("", s)
    s = _DASH_INNER_RX.sub(", ", s)
    s = _DOUBLE_PUNCT_RX.sub(lambda m: m.group(1) + ("" if m.group(1) == "(" else " "), s)
    s = _COMMA_CLOSE_RX.sub(")", s)
    return s if s.strip() else None


def normalize_dash_value(value: Any) -> Any:
    """normalize_dash_text applied to a string, or to every string inside a list or dict (keys untouched)."""
    if isinstance(value, str):
        return normalize_dash_text(value)
    if isinstance(value, list):
        out = [normalize_dash_value(v) for v in value]
        # a list item that was only a dash is dropped rather than kept as None
        return [v for v, orig in zip(out, value) if not (v is None and isinstance(orig, str))]
    if isinstance(value, dict):
        return {k: normalize_dash_value(v) for k, v in value.items()}
    return value


def wants_dash_normalization(opts: dict | None) -> bool:
    """Source option "normalize_dashes" (default true)."""
    v = (opts or {}).get("normalize_dashes", True)
    if isinstance(v, str):
        return v.strip().lower() not in ("false", "no", "0", "off")
    return bool(v)


def normalize_dashes(records: list[dict], opts: dict | None = None) -> int:
    """Normalize em dashes in every string value of records, in place, when the source option
    "normalize_dashes" is on (default). Returns the number of values changed."""
    if not wants_dash_normalization(opts):
        return 0
    changed = 0
    for rec in records or []:
        if not isinstance(rec, dict):
            continue
        for k, v in list(rec.items()):
            if isinstance(v, (str, list, dict)):
                nv = normalize_dash_value(v)
                if nv != v:
                    rec[k] = nv
                    changed += 1
    return changed
