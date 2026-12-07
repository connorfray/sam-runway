"""Seat-license holders from a Microsoft Entra group export (one tab per license type), without identities.

Source config example:
    {"id": "ai_seats", "type": "entra_groups", "label": "AI assistant license holders (Entra groups)",
     "path": "demo/seats", "glob": "*Entra Group Members*.xlsx", "pick": "newest",
     "options": {"attributes": ["Department", "UserType", "AccountEnabled"],
                 "regulated_keywords": ["regulated"], "stale_snapshot_days": 2}}

Input
    One .xlsx workbook ("path" is a file, or a folder with "glob"; newest match wins), typically written by a
    Power Automate flow that lists the members of each license group. One tab per license group; only tabs whose
    name contains "Seat" are read. The tab name gives:
        license  "Premium" when the text before "Seat" starts with "Premium", else "Standard"
        tenant   "Regulated" when the name contains one of options.regulated_keywords (case-insensitive),
                 else "Primary"
    so the four expected tabs are, for example, "Standard Seat - Primary", "Premium Seat - Primary",
    "Standard Seat - Regulated" and "Premium Seat - Regulated" (a missing or empty one is a warning).
    Row 1 of each tab is the header; every later non-blank row is one member. Headers are matched ignoring case
    and spaces:
        SnapshotDate                             date the flow ran; the newest one is the as-of date
        SAMAccountName | UserPrincipalName | Email | Mail
                                                 the user id (for example jdoe7); the first one present is used
                                                 only to find people who hold two licenses, never output
        Department                               text; a leading upper-case code followed by a space gives
                                                 department_code ("FIN Accounting" gives "FIN")
        AccountEnabled                           true / false (output as account: Active | Disabled | Unknown)
        UserType, CompanyName, OfficeLocation, EmployeeType   text, output under the lower-case header name

Privacy
    Only the columns in options.attributes (an allowlist) are kept, plus the tenant, license and derived flags.
    Names, user principal names, email, job title, user id (SAMAccountName), employee ID, phone and manager
    never leave this loader, even when listed in options.attributes. Any other column the flow adds later is
    ignored and named in the warnings, so it can be added to the allowlist on purpose.

Record fields: id (opaque row number), tenant, license, the allowed attributes, also_other_license (Yes when the
same person holds the other license in the same tenant), in_both_tenants.

Options (all optional)
    attributes           allowlist of column headers to keep (default: Department, UserType, AccountEnabled,
                         CompanyName, OfficeLocation, EmployeeType)
    regulated_keywords   words that mark a tab as the Regulated tenant (default ["regulated"])
    stale_snapshot_days  warn when SnapshotDate is older than this many days (default 2)
"""
from __future__ import annotations

import datetime as _dt
from collections import Counter, defaultdict

from . import LoadResult
from . import _common as C
from .. import util

TYPE = "entra_groups"

DEFAULT_ATTRIBUTES = ["Department", "UserType", "AccountEnabled", "CompanyName", "OfficeLocation", "EmployeeType"]
IDENTITY = ("SAMAccountName", "UserPrincipalName", "Email", "Mail")  # used for matching only, never output
NEVER = {"displayname", "userprincipalname", "email", "mail", "jobtitle", "samaccountname", "employeeid", "givenname",
         "surname", "objectid", "id", "mobilephone", "businessphones", "manager"}
NO_DEPT = "(no department listed)"
DEFAULT_REGULATED_KEYWORDS = ["regulated"]


def _norm(h) -> str:
    return str(h or "").strip().replace(" ", "").lower()


def tab_kind(name: str, regulated_keywords=None) -> tuple[str, str] | None:
    """('Primary' | 'Regulated', 'Standard' | 'Premium') from a tab name, or None for a tab that is not a license list."""
    n = str(name or "").lower()
    if "seat" not in n:
        return None
    license_ = "Premium" if n.split("seat")[0].strip().startswith("premium") else "Standard"
    words = [str(k).strip().lower() for k in (regulated_keywords or DEFAULT_REGULATED_KEYWORDS) if str(k or "").strip()]
    tenant = "Regulated" if any(w in n for w in words) else "Primary"
    return tenant, license_


def _enabled(v) -> str:
    if isinstance(v, bool):
        return "Active" if v else "Disabled"
    s = str(v or "").strip().lower()
    if s in ("true", "yes", "1"):
        return "Active"
    if s in ("false", "no", "0"):
        return "Disabled"
    return "Unknown"


def _dept_prefix(dept: str) -> str | None:
    """'FINOPS Accounting' -> 'FIN' (the org code's first three letters), when the department starts with a code."""
    first = dept.split(" ", 1)[0]
    if " " in dept and len(first) >= 3 and first.isalnum() and first.upper() == first:   # "FIN Accounting" -> FIN
        return first[:3]
    return None


def load(source: dict, ctx) -> LoadResult:
    path, how = C.resolve_path(source)
    if not path:
        raise FileNotFoundError(how)
    opts = source.get("options") or {}
    allow = [a for a in (opts.get("attributes") or DEFAULT_ATTRIBUTES) if _norm(a) not in NEVER]
    allow_n = {_norm(a): a for a in allow}
    regulated = C.str_list(opts.get("regulated_keywords")) or DEFAULT_REGULATED_KEYWORDS
    warnings: list[str] = []
    wb = util.open_workbook(path, data_only=True, read_only=True)
    records: list[dict] = []
    holders: dict[tuple, set] = defaultdict(set)   # person -> {(tenant, license)}; person keys never leave load()
    ignored: set[str] = set()
    snapshot = None
    tabs = []
    try:
        for ws in wb.worksheets:
            kind = tab_kind(ws.title, regulated)
            if kind is None:
                continue
            rows = util.sheet_rows(ws)
            if not rows:
                continue
            hdr = [str(h).strip() if h is not None else "" for h in rows[0]]
            idx = {_norm(h): i for i, h in enumerate(hdr) if h}
            for h in hdr:
                if h and _norm(h) not in allow_n and _norm(h) != "snapshotdate" and _norm(h) not in NEVER:
                    ignored.add(h)
            n = 0
            for r in rows[1:]:
                if not any(v not in (None, "") for v in r):
                    continue
                n += 1
                get = lambda key: r[idx[key]] if key in idx and idx[key] < len(r) else None  # noqa: E731
                person = next((str(get(_norm(k))).strip().lower() for k in IDENTITY if get(_norm(k))), None)
                if person:
                    holders[person].add(kind)
                sd = util.to_iso_date(get("snapshotdate"))
                if sd and (snapshot is None or sd > snapshot):
                    snapshot = sd
                rec = {"tenant": kind[0], "license": kind[1], "_person": person}
                for k_n, label in allow_n.items():
                    if k_n not in idx:
                        continue  # an allowed attribute this export does not carry
                    if k_n == "accountenabled":
                        rec["account"] = _enabled(get(k_n))
                    elif k_n == "department":
                        dept = str(get(k_n) or "").strip() or NO_DEPT
                        rec["department"] = dept
                        rec["department_code"] = _dept_prefix(dept) if dept != NO_DEPT else None
                    else:
                        v = get(k_n)
                        rec[label.lower()] = (str(v).strip() if v not in (None, "") else None)
                records.append(rec)
            tabs.append({"tab": ws.title, "tenant": kind[0], "license": kind[1], "rows": n})
    finally:
        try:
            wb.close()
        except Exception:  # noqa: BLE001
            pass
    if not tabs:
        raise ValueError(f"no license tabs (names with 'Seat') found in {path}")
    kinds = {(t["tenant"], t["license"]) for t in tabs}
    for k in (("Primary", "Standard"), ("Primary", "Premium"), ("Regulated", "Standard"), ("Regulated", "Premium")):
        if k not in kinds:
            warnings.append(f"no tab for {k[0]} {k[1]}: its seats are missing from the counts")
    for t in tabs:
        if t["rows"] == 0:
            warnings.append(f"tab {t['tab']!r} ({t['tenant']} {t['license']}) is empty: its seats are missing from the counts")
    stale_days = int(opts.get("stale_snapshot_days") or 2)
    if snapshot and (_dt.date.today() - _dt.date.fromisoformat(snapshot)).days > stale_days:
        warnings.append(f"the export's SnapshotDate is {snapshot}; the scheduled export may have stopped")
    # who holds more than one license: flags on each row, then the person key is dropped
    for rec in records:
        kinds = holders.get(rec.pop("_person"), set())
        rec["also_other_license"] = "Yes" if (rec["tenant"], "Premium" if rec["license"] == "Standard" else "Standard") in kinds else "No"
        rec["in_both_tenants"] = "Yes" if {k[0] for k in kinds} >= {"Primary", "Regulated"} else "No"
    for i, rec in enumerate(records):
        rec["id"] = f"seat:{i + 1}"  # opaque row number, carries no identity
    if ignored:
        warnings.append("columns not shown (add to options.attributes only if they identify no one): " + ", ".join(sorted(ignored)))
    people = len(holders)
    meta = {
        "as_of": snapshot or util.file_mtime_iso(path),
        "as_of_basis": "SnapshotDate in the export" if snapshot else "file modified date",
        "paths": [path],
        "warnings": warnings,
        "extra": {
            "tabs": tabs,
            "rows": len(records),
            "people": people,
            "two_licenses_same_tenant": sum(1 for r in records if r["also_other_license"] == "Yes" and r["license"] == "Standard"),
            "by_kind": dict(Counter(f"{r['tenant']} {r['license']}" for r in records)),
            "attributes": list(allow_n.values()),
        },
    }
    return LoadResult({"": records}, meta)
