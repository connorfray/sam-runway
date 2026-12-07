"""ServiceNow ast_contract CSV export: one record per contract row, with a clean title and recomputed status.

Source config example:
    {"id": "sn", "type": "sn_contracts", "label": "ServiceNow contract export (ast_contract.csv)",
     "path": "demo/servicenow", "glob": "ast_contract*.csv", "pick": "newest",
     "options": {"parents_only": true}}

Input
    One comma-separated UTF-8 file with a header line ("path" is a file, or a folder with "glob"; newest match
    wins). Columns, by exact lower-case name:
        number             required; ServiceNow contract number, "CNTR" plus 7 digits (others load with a warning)
        short_description  required; the contract title; a " - PARENT" marker is stripped from it
        ends               required; end date (any common date format)
        state              required; for example "In Effect", "Draft", "Expired"
        contract_model, vendor, starts, expiration   expected; a missing one is null on every row, with a warning
        yearly_cost        optional (used by the sn_child_contracts loader)
    Contract numbers are NOT unique (a number may carry two different contracts), so the record key is
    number + "|" + title. The "expiration" column is a label frozen at export time; the loader recomputes
    state_now and expiration_now from ``ends`` as of ctx.today. The file carries no date, so as_of is the file
    modification time. is_card_purchase is "Yes" when the vendor column holds a payment-method label from
    dashboard.json "payment_method_labels" (util.is_card_purchase). fy_qtr_end uses "fiscal_year_start_month".

Options
    parents_only  (default false) keep only rows whose short_description carries " - PARENT": use it when one
                  export holds the parent containers and their per-year children (the children feed spend
                  through the sn_child_contracts loader)
"""
from __future__ import annotations

import csv
import datetime as _dt
import os
import re
from collections import Counter

from . import LoadResult
from . import _common as C
from .. import util

TYPE = "sn_contracts"

EXPECTED_COLUMNS = ["number", "state", "contract_model", "vendor", "starts", "ends", "short_description", "expiration"]
# Without these the dataset is meaningless (no key, no title, no status); the loader raises so the
# registry falls back to the cached copy. The other columns only degrade with a warning.
CRITICAL_COLUMNS = ["number", "short_description", "ends", "state"]
# newer exports also carry yearly_cost (used by the sn_child_contracts loader for spend); not an error here
OPTIONAL_COLUMNS = ["yearly_cost"]

_PARENT_RX = re.compile(r"\s*-\s*PARENT\b", re.I)
_WS_RX = re.compile(r"\s+")
_PUNCT_RX = re.compile(r"[^a-z0-9]+")


def strip_parent(s: str | None) -> str:
    """'Brightwell Insight - PARENT (Facilities)' -> 'Brightwell Insight (Facilities)'."""
    if not s:
        return ""
    t = _PARENT_RX.sub("", str(s))
    return _WS_RX.sub(" ", t).strip()


def title_key(title: str | None) -> str:
    """Lowercase, punctuation to spaces, whitespace collapsed; parentheticals are kept."""
    if not title:
        return ""
    return _PUNCT_RX.sub(" ", str(title).lower()).strip()


def _parse_iso(iso: str | None) -> _dt.date | None:
    if not iso:
        return None
    try:
        return _dt.date.fromisoformat(iso[:10])
    except ValueError:
        return None


def expiration_label(ends_iso: str | None, today: _dt.date) -> str | None:
    """Expired / Within 30..180 days / Beyond 180 days, as of today. None when no end date."""
    end = _parse_iso(ends_iso)
    if end is None:
        return None
    if end < today:
        return "Expired"
    days = (end - today).days
    for n in (30, 60, 90, 120, 180):
        if days <= n:
            return f"Within {n} days"
    return "Beyond 180 days"


def state_now_label(state: str | None, ends_iso: str | None, today: _dt.date) -> str | None:
    """Recompute the SN state as of today. Draft and Expired are left alone."""
    s = (state or "").strip()
    if not s:
        return None
    if s.lower() == "in effect":
        end = _parse_iso(ends_iso)
        if end is not None and end < today:
            return "Ended (not yet updated in SN)"
        return "In Effect"
    return s


def _read_rows(path: str) -> tuple[list[dict], list[str]]:
    """Rows as dicts with every field stripped; header is validated against EXPECTED_COLUMNS."""
    with open(path, "r", encoding="utf-8-sig", errors="replace", newline="") as fh:
        reader = csv.DictReader(fh)
        header = [(h or "").strip() for h in (reader.fieldnames or [])]
        rows = []
        for i, row in enumerate(reader):
            rec = {}
            for k, v in row.items():
                if k is None:
                    continue
                if isinstance(v, list):  # extra unnamed columns land under key None, but be safe
                    v = " ".join(str(x) for x in v)
                rec[(k or "").strip()] = (v or "").strip() if isinstance(v, str) else ("" if v is None else str(v).strip())
            rec["_row"] = i + 2
            rows.append(rec)
    return rows, header


def load(source: dict, ctx) -> LoadResult:
    path, how = C.resolve_path(source)
    if not path:
        raise FileNotFoundError(how)
    warnings: list[str] = []

    today = _parse_iso(getattr(ctx, "today", None)) or _dt.date.today()
    fy_month = C.fy_start_month(ctx)
    card_labels = C.card_labels(ctx)

    rows, header = _read_rows(path)
    missing = [c for c in EXPECTED_COLUMNS if c not in header]
    missing_critical = [c for c in CRITICAL_COLUMNS if c not in header]
    if missing_critical:
        raise ValueError(f"ast_contract export unusable: missing columns {missing_critical}; header is {header}")
    if missing:
        warnings.append(f"missing expected columns {missing}; header is {header}; those fields are None on every row")
    extra_cols = [c for c in header if c and c not in EXPECTED_COLUMNS and c not in OPTIONAL_COLUMNS]
    if extra_cols:
        warnings.append(f"unexpected extra columns ignored for typing: {extra_cols}")
    present = set(header)

    # drop fully blank rows (keep everything else; row-level problems become warnings)
    rows = [r for r in rows if any(v for k, v in r.items() if k != "_row")]
    # options.parents_only: the export holds parents and their per-year children; the contract list keeps only the
    # PARENT containers (children feed spend through the sn_child_contracts loader)
    if (source.get("options") or {}).get("parents_only"):
        rows = [r for r in rows if _PARENT_RX.search(r.get("short_description") or "")]
    if not rows:
        raise ValueError(f"ast_contract export has no data rows: {path}")

    number_counts = Counter(r.get("number", "") for r in rows if r.get("number"))
    duplicates = sorted(n for n, c in number_counts.items() if c > 1)

    records: list[dict] = []
    titles_seen: Counter = Counter()
    blank_vendor: list[str] = []
    for r in rows:
        number = r.get("number") or None
        state = r.get("state") or None
        vendor = r.get("vendor") or None
        sd = r.get("short_description") or None
        starts_raw = r.get("starts") or None
        ends_raw = r.get("ends") or None

        if not number:
            warnings.append(f"row {r['_row']}: blank contract number")
        elif not re.fullmatch(r"CNTR\d{7}", number):
            warnings.append(f"row {r['_row']}: unusual contract number {number!r}")
        if not sd:
            warnings.append(f"row {r['_row']} ({number}): blank short_description")

        starts = util.to_iso_date(starts_raw) if starts_raw else None
        ends = util.to_iso_date(ends_raw) if ends_raw else None
        # per-row column checks only when the column exists (a missing column is reported once above)
        if "starts" in present and starts_raw and not starts:
            warnings.append(f"row {r['_row']} ({number}): unreadable starts {starts_raw!r}")
        if ends_raw and not ends:
            warnings.append(f"row {r['_row']} ({number}): unreadable ends {ends_raw!r}")
        if not ends_raw:
            warnings.append(f"row {r['_row']} ({number}): blank ends")
        if starts and ends and starts > ends:
            warnings.append(f"row {r['_row']} ({number}): starts {starts} after ends {ends}")

        title = strip_parent(sd)
        titles_seen[title] += 1
        if vendor is None:
            blank_vendor.append(f"{number} ({title})")

        rec = {
            "number": number,
            "state": state,
            "contract_model": r.get("contract_model") or None,
            "vendor": vendor,
            "vendor_blank": "No" if vendor else "Yes",
            "is_card_purchase": "Yes" if util.is_card_purchase(vendor, card_labels) else "No",
            "starts": starts,
            "ends": ends,
            "short_description": sd,
            "title": title or None,
            "title_key": title_key(title) or None,
            "expiration": r.get("expiration") or None,
            "state_now": state_now_label(state, ends, today),
            "expiration_now": expiration_label(ends, today),
            "fy_qtr_end": util.fiscal_quarter(ends, fy_month),
            "key": f"{number or ''}|{title}",
            "duplicate_number": "Yes" if number in number_counts and number_counts[number] > 1 else "No",
            "_row": r["_row"],
        }
        records.append(rec)

    dup_titles = sorted(t for t, c in titles_seen.items() if t and c > 1)
    if dup_titles:
        warnings.append(f"{len(dup_titles)} titles appear on more than one row: {dup_titles}")
    if duplicates:
        warnings.append(f"{len(duplicates)} contract numbers appear on more than one row (key on number|title): {duplicates}")
    if blank_vendor:
        warnings.append(f"{len(blank_vendor)} rows have a blank vendor: {blank_vendor}")

    state_counts = dict(sorted(Counter(r["state"] or "" for r in records).items()))
    state_now_counts = dict(sorted(Counter(r["state_now"] or "" for r in records).items()))
    expiration_now_counts = dict(sorted(Counter(r["expiration_now"] or "" for r in records).items()))

    as_of = util.file_mtime_iso(path)
    meta = {
        "as_of": as_of,
        "as_of_basis": "file modified date (export snapshot)",
        "paths": [path],
        "warnings": warnings,
        "extra": {
            "state_counts": state_counts,
            "state_now_counts": state_now_counts,
            "expiration_now_counts": expiration_now_counts,
            "duplicates": duplicates,
            "blank_vendor_count": len(blank_vendor),
            "card_purchase_count": sum(1 for r in records if r["is_card_purchase"] == "Yes"),
            "columns": header,
            "today": today.isoformat(),
        },
    }
    return LoadResult({"": records}, meta)
