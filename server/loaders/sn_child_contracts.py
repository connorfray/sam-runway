"""ServiceNow child contracts (ast_contract export with yearly_cost): one record per child contract, for spend.

Source config example:
    {"id": "sn_children", "type": "sn_child_contracts", "label": "ServiceNow child contracts (spend)",
     "path": "demo/servicenow", "glob": "ast_contract*.csv", "pick": "newest"}

Input
    One comma-separated UTF-8 file with a header line ("path" is a file, or a folder with "glob"; newest match
    wins). Columns, by exact lower-case name:
        number, short_description, starts, ends, yearly_cost   required
        state, vendor                                          optional
    Exact duplicate rows are dropped. Rows without both dates, or with starts after ends, load with a warning
    and no monthly rate.

Each multi-year agreement is set up in ServiceNow as one child contract per year under a PARENT container. The
export may also carry the PARENT rows; they are kept with is_parent = "Yes" so the model can leave them out of spend
(a parent that carries a cost and has no children is still counted by the model, flagged).

The cost column is labelled yearly_cost in ServiceNow, but it holds the cost of the child contract for its whole
term (currency symbols and thousands separators are accepted). The monthly rate is that cost divided by the number
of months the child runs (whole months, at least 1); it is used as a rate only. The model splits the cost over
the fiscal years by days (util.fy_split).

Title conventions in short_description: year tags such as "(Year 2/4)", "(Yr 7/7)" or "Year 1 of 3" mean the
years were negotiated together; they are parsed into year_n and year_of. " - RETIRED" and " - PARENT" are
stripped from the title; anything else in parentheses (for example "(Facilities)") is kept as the qualifier, a
hint of a separate department's contract; so is a short capitalised tail such as " - EA". No options.
"""
from __future__ import annotations

import csv
import datetime as _dt
import re
from collections import Counter

from . import LoadResult
from . import _common as C
from .. import util

TYPE = "sn_child_contracts"

CRITICAL_COLUMNS = ["number", "short_description", "starts", "ends", "yearly_cost"]

PARENT_RX = re.compile(r"\s*-\s*PARENT\b", re.I)
RETIRED_RX = re.compile(r"\s*-\s*RETIRED\b", re.I)
YEAR_RX = re.compile(r"\(?\s*\by(?:ea|e)?r\.?\s*(\d{1,2})\s*(?:/|of)\s*(\d{1,2})\s*\)?", re.I)
PAREN_RX = re.compile(r"\(([^)]*)\)")
TAIL_RX = re.compile(r"^(.*\S)\s*[-:]\s*([A-Z]{2,5})$")
WS_RX = re.compile(r"\s+")


def money(v: str | None) -> float | None:
    s = re.sub(r"[^0-9.\-]", "", str(v or ""))
    if not s or s in ("-", "."):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def months_between(start: _dt.date, end: _dt.date) -> int:
    """Whole months a term runs, end date inclusive (July 1 to the next June 30 is 12). At least 1."""
    return max(1, round(((end - start).days + 1) / 30.4375))


def split_title(sd: str) -> tuple[str, str | None, int | None, int | None, bool, bool]:
    """-> (core title, qualifier, year_n, year_of, is_parent, retired)."""
    s = str(sd or "")
    is_parent = bool(PARENT_RX.search(s))
    retired = bool(RETIRED_RX.search(s))
    s = RETIRED_RX.sub("", PARENT_RX.sub("", s))
    year_n = year_of = None
    m = YEAR_RX.search(s)
    if m:
        year_n, year_of = int(m.group(1)), int(m.group(2))
        s = s[:m.start()] + " " + s[m.end():]
    quals = [q.strip() for q in PAREN_RX.findall(s) if q.strip()]
    core = PAREN_RX.sub(" ", s)
    core = WS_RX.sub(" ", core).strip(" -/,")
    m = TAIL_RX.match(core)  # "Halden Systems: Backup Suite - EA": a short capitalised tail is a qualifier too
    if m:
        core, quals = m.group(1).strip(" -:/,"), quals + [m.group(2)]
    return core, ("; ".join(quals) or None), year_n, year_of, is_parent, retired


def load(source: dict, ctx) -> LoadResult:
    path, how = C.resolve_path(source)
    if not path:
        raise FileNotFoundError(how)
    warnings: list[str] = []
    with open(path, "r", encoding="utf-8-sig", errors="replace", newline="") as fh:
        reader = csv.DictReader(fh)
        header = [(h or "").strip() for h in (reader.fieldnames or [])]
        raw = [{(k or "").strip(): (v or "").strip() for k, v in row.items() if k is not None and isinstance(v, str)}
               for row in reader]
    missing = [c for c in CRITICAL_COLUMNS if c not in header]
    if missing:
        raise ValueError(f"child contract export unusable: missing columns {missing}; header is {header}")

    records: list[dict] = []
    seen: set = set()
    dupes = 0
    for i, r in enumerate(raw):
        if not any(r.values()):
            continue
        number = r.get("number") or None
        sd = r.get("short_description") or ""
        starts, ends = util.to_iso_date(r.get("starts")), util.to_iso_date(r.get("ends"))
        cost = money(r.get("yearly_cost"))
        sig = (number, sd, starts, ends, cost)
        if sig in seen:
            dupes += 1
            continue
        seen.add(sig)
        core, qual, yn, yof, is_parent, retired = split_title(sd)
        months = monthly = None
        if starts and ends:
            a, b = _dt.date.fromisoformat(starts), _dt.date.fromisoformat(ends)
            if b >= a:
                months = months_between(a, b)
                monthly = round(cost / months, 2) if cost else None
            else:
                warnings.append(f"row {i + 2} ({number}): starts {starts} after ends {ends}; left out of spend")
        else:
            warnings.append(f"row {i + 2} ({number}): missing start or end date; left out of spend")
        records.append({
            "id": f"snc:{number}|{starts}|{core}",
            "number": number,
            "state": r.get("state") or None,
            "vendor": r.get("vendor") or None,
            "starts": starts,
            "ends": ends,
            "cost": cost,
            "months": months,
            "monthly": monthly,
            "short_description": sd or None,
            "title": core or None,
            "qualifier": qual,
            "year_n": yn,
            "year_of": yof,
            "package": f"Year {yn} of {yof}" if yn and yof else None,
            "is_parent": "Yes" if is_parent else "No",
            "retired": "Yes" if retired else "No",
            "_row": i + 2,
        })
    if dupes:
        warnings.append(f"{dupes} exact duplicate rows dropped")
    kids = [x for x in records if x["is_parent"] == "No"]
    meta = {
        "as_of": util.file_mtime_iso(path),
        "as_of_basis": "file modified date (export snapshot)",
        "paths": [path],
        "warnings": warnings,
        "extra": {
            "rows": len(records), "children": len(kids), "parents": len(records) - len(kids),
            "state_counts": dict(Counter(x["state"] or "" for x in kids)),
            "year_tagged": sum(1 for x in kids if x["year_n"]),
            "zero_cost_children": sum(1 for x in kids if not x["cost"]),
        },
    }
    return LoadResult({"": records}, meta)
