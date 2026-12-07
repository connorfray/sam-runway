"""The fictional portfolio behind the demo: one record per software title, its ServiceNow contracts and the
tracker rows, all dated relative to one day ("today"). Everything comes from company.json plus a fixed plan.

Nothing here writes a file; the writers in _demo_core.py and _demo_docs.py turn the portfolio into source files.
"""
from __future__ import annotations

import copy
import datetime as dt
import json
import os
import random
import re

import _demo_io as io

HERE = os.path.dirname(os.path.abspath(__file__))
APP_DIR = os.path.dirname(os.path.dirname(HERE))

# Every title comes from company.json, which lists each vendor's products in tracker order.
# A department's own contract for a title the organization also buys centrally has its own tracker row, placed
# right after the central one. company.json lists it as "<product> (<department>)".
DEPARTMENT_ROWS = [("Kestrelware", "Kestrel Backup", "Facilities"), ("Bellwether Stats", "Bellwether Statistical Desktop", "Research"),
                   ("Lumenfold", "Lumenfold Design Suite", "Marketing")]
DEPARTMENT_TITLES = {f"{p} ({d})" for _v, p, d in DEPARTMENT_ROWS}
# products that are deliberately NOT on the tracker (found in ServiceNow or in the archived vendor folders instead)
OFF_TRACKER = {"Copperleaf Viewer", "Welkin Virtual Desktops", "Glasswing Forms", "Driftline Route Planner",
               "Tamarind Backup Vault"}
SEAT_TITLE = "Ostrava Assistant Enterprise"   # the seat license: its term is the fiscal year itself


def tracker_products(vendor: dict) -> list[str]:
    """A vendor's products that get a central tracker row, in company.json order."""
    return [p for p in vendor["products"] if p not in OFF_TRACKER and p not in DEPARTMENT_TITLES]

OWNER_BY_CATEGORY = {
    "Productivity": "Ingrid Solheim", "Collaboration": "Ingrid Solheim", "IT": "Ingrid Solheim",
    "Customer Care": "Ingrid Solheim", "People": "Ingrid Solheim",
    "Finance": "Tomas Reyes", "Sales": "Tomas Reyes", "Marketing": "Tomas Reyes",
    "Legal": "Elena Brandt", "Security": "Joon-ho Park",
    "Data": "Amara Diallo", "AI": "Amara Diallo", "Research": "Amara Diallo",
    "Engineering": "Marcus Oyelaran", "Infrastructure": "Marcus Oyelaran", "Operations": "Marcus Oyelaran",
    "Facilities": "Marcus Oyelaran", "Creative": "Tomas Reyes",
}
SAM_OWNER = "Dana Whitlock"
PROCUREMENT = "Priya Raman"

# The fixed part of the plan. kind: open | po | req | nr (not renewing); off: days from today to the term end.
# annual: cost of the term that ends on the tracker's End Date; fy: the tracker's current-year dollars (None = blank).
FIXED = {
    "Quillstream Docs Enterprise": dict(kind="open", off=80, annual=186400, fy=None, reseller="Corvane Licensing", package=(3, 3), hist=5),
    "Quillstream Sign": dict(kind="po", off=-70, annual=27500, fy=28900, hist=4, updated=True),
    "Brightwater ERP Cloud": dict(kind="open", off=50, annual=412000, fy=436720, notice_days=30, hist=6),
    "Brightwater Payroll": dict(kind="open", off=250, annual=96300, fy=96300, hist=5),
    "Tessaly CRM": dict(kind="open", off=110, annual=228000, fy=251000, reseller="Corvane Licensing", hist=5),
    "Halcyon Observability": dict(kind="open", off=24, annual=164500, fy=None, hist=4),
    "Halcyon Log Vault": dict(kind="nr", off=70, annual=31800, fy=None, hist=3),
    "Ostrava Assistant Enterprise": dict(kind="po", off=None, annual=403200, fy=403200, hist=2, updated=True),
    "Pennant BI Server": dict(kind="open", off=140, annual=99800, fy=118000, hist=5, separate="Finance"),
    "Ironbark Endpoint": dict(kind="open", off=68, annual=142800, fy=149940, notice_days=60, hist=5),
    "Ironbark Identity Guard": dict(kind="req", off=35, annual=64000, fy=67200, hist=3),
    "Kestrel Backup": dict(kind="open", off=135, annual=88400, fy=91000, notice_days=120, hist=6, reseller="Meridian Stack Partners"),
    "Kestrel Backup (Facilities)": dict(kind="open", off=44, annual=12600, fy=None, hist=3),
    "Sablepoint HRIS": dict(kind="open", off=104, annual=264000, fy=26400, notice_days=90, hist=6),
    "Marrowstone Warehouse": dict(kind="open", off=210, annual=138000, fy=143500, hist=4),
    "Marrowstone Pipelines": dict(kind="open", off=95, annual=18600, fy=61200, hist=2),
    "Wrenfield ITSM": dict(kind="open", off=-21, annual=118500, fy=None, hist=5),
    "Tamarind Compute": dict(kind="open", off=16, annual=154000, fy=166300, hist=4),
    "Feldspar Contract Vault": dict(kind="po", off=-40, annual=46800, fy=48700, hist=4, updated=True, twin=True),
    "Mossgate Code Hosting": dict(kind="open", off=58, annual=73400, fy=None, hist=5),
    "Northgate Expense": dict(kind="open", off=74, annual=58200, fy=60500, hist=5),
    "Lowmoor Whiteboard": dict(kind="open", off=128, annual=2340, fy=2340, hist=0, card=True),
    "Halcyon Synthetics": dict(kind="open", off=190, annual=24000, fy=24000, hist=0),
    "Mossgate Package Registry": dict(kind="open", off=300, annual=None, fy=None, hist=0),
    "Voxmere Meetings": dict(separate="Sales"),
    "Glasswing Survey": dict(separate=""),
    "Brindle Digital Signage": dict(parent_cost=True),
    "Elmhurst Translation Memory": dict(blank_vendor=True),
}
# slots for every other title: (kind, days from today to the term end)
POOL = ([("open", o) for o in (-47, -9, -3, 5, 12, 27, 34, 41, 53, 63, 85, 89, 93, 114, 119, 124, 150, 163, 176,
                               188, 205, 232, 262, 291, 330)]
        + [("po", o) for o in (-155, -140, -128, -117, -105, -96, -88, -75, -62, -55, -46, -33, -26, -18, -11, -5, 21)]
        + [("req", o) for o in (-12, 8, 20, 50, 75)]
        + [("nr", o) for o in (25, -40, 130)])


class Title:
    """One tracker row and what stands behind it."""

    def __init__(self, title: str, vendor: str, category: str, department: str | None = None):
        self.title, self.vendor, self.category, self.department = title, vendor, category, department
        self.kind = "open"          # open | po | req | nr
        self.end: dt.date | None = None
        self.start: dt.date | None = None
        self.annual: float | None = None   # the ending term's cost
        self.fy: float | None = None       # tracker current-year dollars
        self.previous: float | None = None  # tracker Previous $
        self.sn_previous: float | None = None  # what ServiceNow gives for last fiscal year
        self.reseller: str | None = None   # a reseller, when bought through one
        self.reseller_cell: str | None = None
        self.owner: str | None = None
        self.sam_owner: str | None = SAM_OWNER
        self.assignee: str | None = None
        self.notice_required: str | None = None
        self.notice_by: dt.date | None = None
        self.notice_days: int | None = None
        self.auto_renew = False
        self.po: str | None = None
        self.po_prev: str | None = None
        self.req: str | None = None
        self.case: str | None = None
        self.notes: str | None = None
        self.updated_in_sn: str | None = None
        self.package: tuple[int, int] | None = None
        self.hist = 3
        self.card = False
        self.fill: str | None = None       # "flag" | "carried"
        self.sn_number: str | None = None
        self.children: list[dict] = []     # central yearly contracts in ServiceNow
        self.flags: dict = {}
        self.row = 0
        # how the dated and prorated cells follow from the run day (Portfolio.facts, portfolio.json)
        self.offset: int | None = None            # days from the run day to the term end, as planned
        self.fy_floor: int | None = None          # a PO row never ends before the fiscal year: see _plan
        self.term_years = 1
        self.notice_shift_months = 0              # 12 on the one row whose notice date was typed a year late
        self.rel_terms: list[tuple[int, int, float]] = []   # ServiceNow yearly contracts, months from the term end
        self.previous_basis = "servicenow"        # servicenow | edited | blank | fixed
        self.previous_factor: float | None = None
        self.story: list[tuple[int, str]] = []    # fixed dated notes: (days ago, text)

    @property
    def key(self) -> str:
        return " ".join(re.sub(r"[^a-z0-9]+", " ", self.title.lower()).split())

    @property
    def entity_id(self) -> str:
        """The id the model gives a tracker title: "r:" plus the title key with underscores."""
        return "r:" + re.sub(r"[^A-Za-z0-9_-]+", "_", self.key).strip("_")

    @property
    def is_open(self) -> bool:
        return self.kind in ("open", "req")

    @property
    def po_issued(self) -> str | None:
        return {"po": "Yes", "req": "REQ in Progress", "nr": "Not Renewing"}.get(self.kind)


class Portfolio:
    def __init__(self, today: dt.date, seed: int, out_dir: str):
        with open(os.path.join(HERE, "company.json"), encoding="utf-8") as fh:
            self.company_doc = json.load(fh)
        co = self.company_doc["company"]
        self.today, self.seed, self.out = today, seed, os.path.abspath(out_dir)
        self.rng = random.Random(seed)
        self.name = co["name"]
        self.domain = co["domain"]
        self.departments = list(co["departments"])
        self.fy_month = int(co["fiscal_year_start_month"])
        self.fy = io.fy_of(today, self.fy_month)
        self.fy_start, self.fy_end = io.fy_bounds(self.fy, self.fy_month)
        self.people = list(self.company_doc["people"])
        self.resellers = list(self.company_doc["resellers"])
        self.vendors = list(self.company_doc["vendors"])
        self.vendor_names = [v["vendor"] for v in self.vendors]
        self.seat = self.company_doc["ai_seat_license"]
        self._n = {"cntr": 41200, "po": 1048200, "req": 2071300, "case": 30410}
        self.titles: list[Title] = []
        self.sn_rows: list[dict] = []
        self._build_titles()
        self._plan()
        self._contracts()
        self._tracker_fields()
        self.by_title = {t.title: t for t in self.titles}

    # ------------------------------------------------------------ small helpers
    def label(self, fy: int | None = None) -> str:
        return io.fy_label(self.fy if fy is None else fy)

    def day(self, offset: int) -> dt.date:
        return self.today + dt.timedelta(days=offset)

    def ref(self, *parts: str) -> str:
        """How a generated document names another one: a path relative to the app folder when the demo sits inside
        it (so the shipped files carry no machine path), else the absolute path."""
        full = os.path.join(self.out, *parts)
        try:
            rel = os.path.relpath(full, APP_DIR)
        except ValueError:
            return full
        return full if rel.startswith("..") else rel.replace("\\", "/")

    def number(self, kind: str) -> str:
        self._n[kind] += self.rng.randint(1, 9)
        n = self._n[kind]
        return {"cntr": f"CNTR{n:07d}", "po": f"PO-{n:07d}", "req": f"REQ-{n:07d}", "case": f"PRC{n:07d}"}[kind]

    # ------------------------------------------------------------ titles
    def _build_titles(self) -> None:
        dept_rows = {(v, p): d for v, p, d in DEPARTMENT_ROWS}
        self._lead_products = {v["products"][0] for v in self.vendors}
        for v in self.vendors:
            for p in tracker_products(v):
                self.titles.append(Title(p, v["vendor"], v["category"]))
                d = dept_rows.get((v["vendor"], p))
                if d:
                    self.titles.append(Title(f"{p} ({d})", v["vendor"], v["category"], d))

    def _plan(self) -> None:
        rng = self.rng
        free = [t for t in self.titles if "kind" not in FIXED.get(t.title, {})]
        pool = list(POOL)
        rng.shuffle(pool)
        if len(pool) < len(free):
            pool += [("open", 200 + 9 * i) for i in range(len(free) - len(pool))]
        resellers = self.resellers
        for i, t in enumerate(self.titles):
            spec = dict(FIXED.get(t.title, {}))
            if "kind" not in spec:
                kind, off = pool.pop()
                annual = float(round(3600 * (48 ** (rng.random() ** 1.25)) / 100.0) * 100)
                if t.title not in self._lead_products:      # add-on products and department rows cost less
                    annual = float(max(1800, round(annual * 0.35 / 100.0) * 100))
                spec.update(kind=kind, off=off, annual=annual, hist=rng.choice((2, 3, 3, 4, 4, 5, 6)))
                if kind in ("po", "req"):
                    spec["fy"] = float(round(annual * (1 + rng.choice((0, 0.03, 0.04, 0.05, 0.07))) / 10.0) * 10)
                elif kind == "open":
                    spec["fy"] = float(round(annual * (1 + rng.choice((0.03, 0.05, 0.06))) / 10.0) * 10) if rng.random() < 0.72 else None
                else:
                    spec["fy"] = None
                if kind == "po":
                    spec["updated"] = rng.random() < 0.7
                r = rng.random()
                if r < 0.3:
                    spec["reseller"] = resellers[i % len(resellers)]
                elif r > 0.88:
                    spec["blank_reseller"] = True
                if kind == "open" and off >= 60 and rng.random() < 0.3:
                    nd = rng.choice((30, 60, 90))
                    if off - nd >= 25:
                        spec["notice_days"] = nd
            t.kind = spec["kind"]
            t.flags = spec
            t.annual = float(spec["annual"]) if spec.get("annual") is not None else None
            t.fy = float(spec["fy"]) if spec.get("fy") is not None else None
            t.hist = int(spec.get("hist", 3))
            t.package = spec.get("package")
            t.card = bool(spec.get("card"))
            t.reseller = spec.get("reseller")
            t.reseller_cell = ("Purchasing card" if t.card else t.reseller if t.reseller
                               else None if spec.get("blank_reseller") else t.vendor)
            if t.title == SEAT_TITLE:
                t.end, t.start = self.fy_end, self.fy_start
            else:
                t.offset = int(spec["off"])
                end = self.day(spec["off"])
                if t.kind == "po" and spec["off"] < 0:
                    # a PO row whose term would have ended before this fiscal year began sits early in the year
                    # instead. The days come from the title, not from the shared random stream, so the rest of
                    # the plan is the same on every run day.
                    t.fy_floor = random.Random(f"{self.seed}:{t.title}:fy_floor").randint(0, 20)
                    if end < self.fy_start:
                        end = min(self.fy_start + dt.timedelta(days=t.fy_floor), self.day(-2))
                t.end = end
                years = t.package[1] if t.package and t.package[0] == t.package[1] else 1
                t.term_years = years
                t.start = io.add_months(end, -12 * years) + dt.timedelta(days=1)
            t.owner = OWNER_BY_CATEGORY.get(t.category, "Marcus Oyelaran")
            if spec.get("notice_days"):
                t.notice_days = int(spec["notice_days"])
                t.notice_required, t.notice_by = "Yes", t.end - dt.timedelta(days=t.notice_days)
                t.auto_renew = True
        # a second business owner on one row, and no owner on two open rows
        self._title("Ironbark Endpoint").owner = "Marcus Oyelaran / Joon-ho Park"
        opens = [t for t in self.titles if t.kind == "open" and t.title not in FIXED]
        for t in opens[3:5]:
            t.owner = None
        # notice columns that need attention
        for t in opens[5:7]:
            t.notice_required, t.notice_by, t.notice_days = "Yes", None, None      # required, no date
        closed = [t for t in self.titles if t.kind == "po" and t.title not in FIXED]
        closed[0].notice_required = "Yes"
        typo = next(t for t in opens[7:] if (t.end - self.today).days > 40 and not t.notice_required)
        typo.notice_required, typo.notice_by = "Yes", io.add_months(typo.end, 12) - dt.timedelta(days=60)
        typo.flags["notice_typo"] = True
        typo.notice_shift_months = 12
        for t in opens[9:16:2]:
            if t.notice_required is None:
                t.notice_required = "No"
        for i, t in enumerate(self.titles):
            t.assignee = PROCUREMENT if (t.kind != "open" or i % 3) else None
            if i % 11 == 7:
                t.sam_owner = None

    def _title(self, name: str) -> Title:
        return next(t for t in self.titles if t.title == name)

    # ------------------------------------------------------------ ServiceNow contracts
    def _state(self, start: dt.date, end: dt.date) -> str:
        return "Expired" if end < self.today else ("Draft" if start > self.today else "In Effect")

    def _expiration(self, end: dt.date) -> str:
        days = (end - self.today).days
        if days < 0:
            return "Expired"
        return next((f"Within {n} days" for n in (30, 60, 90, 120, 180) if days <= n), "Beyond 180 days")

    def _sn(self, number: str, desc: str, vendor: str | None, start: dt.date, end: dt.date, cost: float | None,
            state: str | None = None, model: str = "Subscription") -> dict:
        row = {"number": number, "state": state or self._state(start, end), "contract_model": model, "vendor": vendor or "",
               "starts": start.isoformat(), "ends": end.isoformat(), "short_description": desc,
               "expiration": self._expiration(end), "yearly_cost": "" if cost is None else f"{cost:.2f}"}
        self.sn_rows.append(row)
        return row

    def _contracts(self) -> None:
        rng = self.rng
        stale_left = 2   # parents still "In Effect" after their end date
        for t in self.titles:
            f = t.flags
            if t.hist <= 0 or t.annual is None:
                continue  # not in ServiceNow yet
            vendor = "" if f.get("blank_vendor") else (t.reseller or t.vendor)
            model = "Maintenance" if t.category in ("Infrastructure", "Engineering") and rng.random() < 0.3 else "Subscription"
            terms: list[tuple[dt.date, dt.date, float, str]] = []
            rel: list[tuple[int, int, float]] = []   # the same terms as months from the term end (start is a day later)
            growth = [rng.choice((1.0, 1.03, 1.04, 1.05, 1.07)) for _ in range(t.hist)]
            cost = t.annual
            pkg_n, pkg_of = t.package or (0, 0)
            for k in range(t.hist):
                end = io.add_months(t.end, -12 * k)
                start = io.add_months(t.end, -12 * (k + 1)) + dt.timedelta(days=1)
                tag = f" (Year {pkg_n - k}/{pkg_of})" if pkg_n - k >= 1 else ""
                terms.append((start, end, round(cost, 2), tag))
                rel.append((-12 * (k + 1), -12 * k, round(cost, 2)))
                cost = round(cost / growth[k] / 10.0) * 10.0
            if t.title == "Marrowstone Pipelines":
                terms = [terms[0], (terms[1][0], terms[1][1], 17900.0, "")]
                rel = [rel[0], (rel[1][0], rel[1][1], 17900.0)]
            if t.title == SEAT_TITLE:
                terms = [(self.fy_start, self.fy_end, 403200.0, ""),
                         (io.add_months(self.fy_start, -12), self.fy_start - dt.timedelta(days=1), 86400.0, "")]
                rel = [(-12, 0, 403200.0), (-24, -12, 86400.0)]
            last_end = t.end
            if t.kind == "po" and f.get("updated") and t.title != SEAT_TITLE:
                ns, ne = t.end + dt.timedelta(days=1), io.add_months(t.end, 12)
                terms.insert(0, (ns, ne, float(t.fy or t.annual), ""))
                rel.insert(0, (0, 12, float(t.fy or t.annual)))
                last_end = ne
            first_start = min(s for s, _e, _c, _g in terms)
            if t.package:
                first_start = t.start
            pstate = None
            if last_end < self.today:
                pstate = "Expired"
                if stale_left and t.title not in FIXED and (t.kind == "open" or not f.get("updated")):
                    pstate, stale_left = "In Effect", stale_left - 1
            t.sn_number = self.number("cntr")
            if f.get("parent_cost"):
                # the cost sits on the parent itself and there are no yearly contracts under it
                self._sn(t.sn_number, f"{t.title} - PARENT", vendor, t.start, t.end, t.annual, None, model)
                t.sn_previous = self._prev_fy([(t.start, t.end, t.annual)])
                t.rel_terms = [(-12 * t.term_years, 0, t.annual)]
                continue
            t.rel_terms = sorted(rel)
            self._sn(t.sn_number, f"{t.title} - PARENT", vendor, first_start, last_end, None, pstate, model)
            for start, end, c, tag in sorted(terms):
                num = self.number("cntr")
                self._sn(num, f"{t.title}{tag}", vendor, start, end, c, None, model)
                t.children.append({"number": num, "start": start, "end": end, "cost": c, "tag": tag})
            t.sn_previous = self._prev_fy([(c["start"], c["end"], c["cost"]) for c in t.children])
            # a department's own purchase alongside the central agreement, and an entry made twice
            if "separate" in f:
                dept = f["separate"]
                s = io.add_months(next(c["start"] for c in t.children if c["end"] == t.end), 5)
                desc = f"{t.title} ({dept})" if dept else t.title
                self._sn(self.number("cntr"), desc, vendor if dept else self.resellers[2], s, io.add_months(s, 12) - dt.timedelta(days=1),
                         round(t.annual * 0.14 / 10.0) * 10.0, None, model)
            if f.get("twin"):
                c = next(ch for ch in t.children if ch["end"] == io.add_months(t.end, -12))
                self._sn(self.number("cntr"), t.title, vendor, c["start"], c["end"], c["cost"], None, model)
        # contracts in ServiceNow with no tracker row
        for name, vendor, cost in (("Copperleaf Viewer", "Copperleaf Works", 6400.0), ("Tamarind Backup Vault", "Tamarind Cloud", 21800.0)):
            end = self.day(160 if "Viewer" in name else 222)
            start = io.add_months(end, -24) + dt.timedelta(days=1)
            self._sn(self.number("cntr"), f"{name} - PARENT", vendor, start, end, None)
            mid = io.add_months(end, -12)
            self._sn(self.number("cntr"), name, vendor, start, mid, round(cost / 1.04 / 10) * 10.0)
            self._sn(self.number("cntr"), name, vendor, mid + dt.timedelta(days=1), end, cost)
        # one contract number used for two different contracts
        a, b = self._title("Runehall Password Manager"), self._title("Thornbury Reference Manager")
        for row in self.sn_rows:
            if row["number"] == b.sn_number:
                row["number"] = a.sn_number
        b.sn_number = a.sn_number

    def _prev_fy(self, terms: list[tuple]) -> float | None:
        total = sum(io.fy_split(s, e, c, self.fy_month).get(self.fy - 1, 0.0) for s, e, c in terms)
        return round(total, 2) or None

    # ------------------------------------------------------------ tracker cells
    def _note_date(self, days_ago: int) -> str:
        return io.mdy(self.today - dt.timedelta(days=days_ago))

    def _tracker_fields(self) -> None:
        rng = self.rng
        nd = self._note_date
        open_notes = [
            "{a}: Renewal quote requested from the vendor. {b}: Reminder sent, quote promised this week.",
            "{a}: Service owner confirmed the renewal, same scope. {b}: Waiting on the quote.",
            "{a}: Usage report pulled, licences in line with the last order. {b}: Quote received, under review.",
            "{a}: Vendor proposed a price increase, asked for the basis in writing. {b}: Counter sent.",
            "{a}: Intake raised with procurement. {b}: Security review still open.",
            "{a}: Owner wants to compare a multi-year option before deciding.",
        ]
        mism, blanks = 0, 0
        for i, t in enumerate(self.titles):
            f = t.flags
            t.row = i + 2
            a, b = nd(rng.randint(16, 40)), nd(rng.randint(1, 12))
            if t.kind == "po":
                t.po, t.po_prev = self.number("po"), self.number("po")
                t.case = self.number("case")
                t.updated_in_sn = "Yes" if f.get("updated") else "No"
                t.notes = f"{a}: PO issued and sent to the vendor." + ("" if f.get("updated") else f" {b}: ServiceNow contract still to update.")
            elif t.kind == "req":
                t.req, t.po_prev = self.number("req"), self.number("po")
                t.case = self.number("case")
                t.notes = f"{a}: Quote accepted by the service owner. {b}: Requisition raised, in approvals."
                if (t.end - self.today).days < 0:
                    t.notes += " Vendor asked to keep service running until the PO arrives."
            elif t.kind == "nr":
                t.po_prev = self.number("po")
                t.notes = f"{a}: Owner confirmed the service is being retired, do not renew. {b}: Non-renewal notice sent to the vendor."
            else:
                if t.hist:
                    t.po_prev = self.number("po")
                if i % 4 != 1:
                    t.notes = open_notes[i % len(open_notes)].format(a=a, b=b)
                if (t.end - self.today).days < 0:
                    t.notes = f"{a}: Term ended, vendor extended access while the renewal is decided. {b}: Decision still open with the owner."
                if i % 5 == 0:
                    t.case = self.number("case")
            if t.card:
                t.po, t.po_prev, t.notes = "Purchasing card", None, f"{a}: Paid by purchasing card, receipt filed."
            # Previous $: ServiceNow's spend for last fiscal year, with a few edited or blank cells
            t.previous = t.sn_previous
            if t.title not in FIXED and t.sn_previous:
                if i % 13 == 4 and mism < 5:
                    t.previous_basis, t.previous_factor = "edited", rng.choice((0.82, 0.9, 1.12, 1.25))
                    t.previous, mism = float(round(t.sn_previous * t.previous_factor / 100.0) * 100), mism + 1
                    t.flags["previous_edited"] = True
                elif i % 9 == 2 and blanks < 6:
                    t.previous, blanks = None, blanks + 1
                    t.previous_basis = "blank"
            if t.title == "Lowmoor Whiteboard":
                t.previous, t.previous_basis = 2160.0, "fixed"
        # fixed notes for the titles the shipped annotations and the story lean on
        fx = {
            "Quillstream Docs Enterprise": [(21, "Seat usage review started with the service desk."),
                (6, "212 seats unused for 90 days, hold the quote request until the count is agreed.")],
            "Brightwater ERP Cloud": [(30, "Vendor sent one-year and three-year options (Q-48213)."),
                (8, "Finance asked to compare both."),
                (1, "Three-year price cap to be confirmed in writing before the notice date.")],
            "Tessaly CRM": [(25, "Sales asked for 40 more seats at renewal."),
                (9, "Estimate entered, candidate figure until the budget owner confirms.")],
            "Halcyon Observability": [(19, "Log volume ran over the plan in two months."),
                (4, "Quote Q-51877 received with a higher volume tier, overage terms under review.")],
            "Ostrava Assistant Enterprise": [(60, "PO issued for the year, 1,100 Standard and 120 Premium seats invoiced upfront."),
                (10, "Seats added since are billed pro rata, watch the change order trigger.")],
            "Sablepoint HRIS": [(27, "Renewal estimate entered from the vendor call."),
                (11, "Notice window closes soon, decision needed from People Operations.")],
            "Marrowstone Pipelines": [(22, "Data team is moving from 10 to 40 connectors."),
                (7, "Quote for the larger tier entered as this year's figure.")],
            "Wrenfield ITSM": [(35, "Renewal paperwork stalled on the security addendum."),
                (15, "Term ended, vendor extended access for 45 days."),
                (3, "Addendum with counsel.")],
            "Kestrel Backup": [(18, "Contract read again, non-renewal needs 120 days notice."),
                (0, "Notice date entered from the order form.")],
            "Halcyon Synthetics": [(0, "New this year, added after the order form was signed. ServiceNow contract to be created.")],
            "Mossgate Package Registry": [(12, "Pilot agreed by engineering, pricing not received yet.")],
        }
        for name, story in fx.items():
            t = self._title(name)
            t.story = list(story)
            t.notes = " ".join(f"{nd(n)}: {text}" for n, text in story)
        fills = [t for t in self.titles if t.title not in FIXED]
        for t in fills[2:22:9]:
            t.fill = "flag"
        for t in fills[5:30:8]:
            t.fill = "carried"

    # ------------------------------------------------------------ earlier versions of the tracker ("what changed")
    def tracker_versions(self) -> list[tuple[dt.date, list[Title]]]:
        """[(day, rows)] oldest first, ending with today's rows. Each earlier version undoes a few edits."""
        cur = self.titles
        free = [t for t in cur if t.title not in FIXED]

        def pick(kind: str, pred=lambda t: True) -> str:
            return next(t.title for t in free if t.kind == kind and pred(t))

        days = lambda t: (t.end - self.today).days  # noqa: E731
        recent = sorted((t for t in free if t.kind == "po" and days(t) < 0 and not t.flags.get("parent_cost")),
                        key=lambda t: (not t.flags.get("updated"), days(t)), reverse=True)
        k, a = recent[0].title, recent[1].title                                                   # PO issued today, last week
        by_now = {t.title: t for t in cur}
        by_now[k].notes = f"{self._note_date(14)}: Requisition raised, in approvals. {self._note_date(0)}: PO issued and sent to the vendor."
        by_now[a].notes = f"{self._note_date(24)}: Requisition raised, in approvals. {self._note_date(6)}: PO issued and sent to the vendor."
        b = pick("open", lambda t: 90 < days(t) < 125)                                            # end date moved
        f_ = pick("req", lambda t: days(t) > 0)                                                   # REQ raised
        i_ = pick("open", lambda t: t.reseller_cell == t.vendor and days(t) > 150 and t.title != b)   # reseller filled in
        self.change_titles = {"po_today": k, "po_last_week": a, "end_moved": b, "req_raised": f_, "reseller_filled": i_}

        def version(base: list[Title], edits) -> list[Title]:
            rows = [copy.copy(t) for t in base]
            by = {t.title: t for t in rows}
            edits(by, rows)
            return rows

        def undo_today(by, rows):
            rows[:] = [t for t in rows if t.title != "Halcyon Synthetics"]
            kb = by["Kestrel Backup"]
            kb.notice_required, kb.notice_by = None, None
            kb.notes = kb.notes.split(f" {self._note_date(0)}:")[0]
            by[i_].reseller_cell = None
            br = by["Brightwater ERP Cloud"]
            br.notes = br.notes.split(f" {self._note_date(1)}:")[0]
            t = by[k]
            t.kind, t.req, t.po, t.fy = "req", "REQ-" + t.po[3:], None, None
            t.notes = f"{self._note_date(14)}: Requisition raised, in approvals."

        def undo_recent(by, rows):
            by["Northgate Expense"].fy = None
            by["Tamarind Compute"].fy = None
            t = by[f_]
            t.kind, t.req = "open", None

        def undo_last_week(by, rows):
            t = by[a]
            t.kind, t.req, t.po = "req", "REQ-" + t.po[3:], None
            t.notes = f"{self._note_date(24)}: Requisition raised, in approvals."
            by[b].end = by[b].end - dt.timedelta(days=31)

        v2 = version(cur, undo_today)
        v1 = version(v2, undo_recent)
        v0 = version(v1, undo_last_week)
        return [(self.day(-9), v0), (self.day(-5), v1), (self.day(-2), v2), (self.today, cur)]

    def sn_earlier(self) -> tuple[dt.date, list[dict]]:
        """An earlier ServiceNow export: one contract not created yet, one parent still in Draft."""
        rows = [dict(r) for r in self.sn_rows if not r["short_description"].startswith("Tamarind Backup Vault")]
        moved = next(r for r in rows if r["short_description"].endswith("- PARENT") and r["state"] == "In Effect"
                     and r["short_description"].startswith("Quillstream Sign"))
        moved["state"] = "Draft"
        return self.day(-6), rows


# ---------------------------------------------------------------- the shared portfolio (portfolio.json)
FACTS_ABOUT = (
    "Per-title facts of the SAM family demo portfolio, written by SAM Runway's tools/demo/make_demo.py and copied "
    "unchanged to the other demos. Nothing here is a date: every date and every prorated amount follows from the day "
    "a demo is built, and portfolio_resolve.py (shipped beside this file) turns these facts into that day's tracker "
    "rows. Do not edit by hand; run make_demo.py. Everything is invented."
)
FACTS_FIELDS = {
    "title": "the tracker title; a department's own contract carries the department in parentheses",
    "vendor": "the vendor in company.json", "product": "the product in company.json without a department",
    "department": "the department that holds its own contract, else null",
    "category": "the vendor's category in company.json",
    "kind": "open | req (requisition raised, no PO yet) | po (PO issued) | nr (not renewing)",
    "po_issued": "the tracker's PO Issued? cell: Yes, REQ in Progress, Not Renewing or null",
    "term": "offset: the term ends days_to_end days from the build day. fiscal_year: the term is the fiscal year "
            "the build day falls in",
    "days_to_end": "days from the build day to the term end (negative: already ended); null for a fiscal_year term",
    "fy_floor_days": "PO rows only: when the term end would fall before the fiscal year of the build day began, "
                     "it is the earlier of (fiscal year start + this many days) and (build day - 2 days)",
    "term_years": "length of the term that is ending, in years; the term starts that long before its end, plus a day",
    "notice_required": "the tracker's Notice Required for Non-renewal? cell: Yes, No or null",
    "notice_days": "the notice date is this many days before the term end; null: no notice date on the tracker",
    "notice_shift_months": "0, or 12 on the one row whose notice date was typed a year late (a planted finding): "
                           "the notice date counts back from the term end moved this many months",
    "annual": "cost of the term that ends on the term end (the contract in force); null when not priced yet",
    "fy_dollars": "the tracker's dollars for the current fiscal year (the renewal figure or estimate); null when "
                  "not entered. One row carries a dropped digit on purpose",
    "previous": "how the tracker's Previous $ cell is filled. servicenow: last fiscal year's share of sn_terms, "
                "by days. edited: that figure times factor, rounded to 100. blank: empty. fixed: amount",
    "sn_terms": "the yearly ServiceNow contracts as [start_months, end_months, cost]: a contract runs from the day "
                "after (term end moved start_months months) to (term end moved end_months months)",
    "reseller": "the reseller it is bought through, else null",
    "reseller_cell": "the tracker's Reseller cell (the vendor when bought direct, a payment label, or null: blank)",
    "card": "true when paid by purchasing card",
    "owner": "service owner (the tracker's Service Owner cell)", "sam_owner": "the tracker's SAM Owner cell",
    "procurement_assignee": "the tracker's Procurement Assignee cell",
    "po": "the current PO number, or the payment label on a card purchase", "req": "the requisition number",
    "po_previous": "last year's PO (the tracker's PO History tab)", "case": "the procurement case number",
    "updated_in_sn": "the tracker's Updated in SN? cell",
    "notes": "the fixed dated notes of the titles the story leans on, as [days ago, text]; other rows carry "
             "generated notes that are not shared",
}


def facts(P: Portfolio) -> dict:
    """The portfolio as facts relative to the build day (what portfolio.json holds). The same for every build
    day of one seed: tests/test_portfolio.py asserts it, and that portfolio_resolve.py turns it back into this
    portfolio's tracker cells on any day."""
    dept_product = {f"{p} ({d})": p for _v, p, d in DEPARTMENT_ROWS}
    rows = []
    for t in P.titles:
        previous: dict = {"basis": t.previous_basis}
        if t.previous_basis == "edited":
            previous["factor"] = t.previous_factor
        elif t.previous_basis == "fixed":
            previous["amount"] = t.previous
        notice_days = t.notice_days
        if t.notice_shift_months:
            notice_days = (io.add_months(t.end, t.notice_shift_months) - t.notice_by).days
        rows.append({
            "title": t.title, "vendor": t.vendor, "product": dept_product.get(t.title, t.title),
            "department": t.department, "category": t.category,
            "kind": t.kind, "po_issued": t.po_issued,
            "term": "fiscal_year" if t.offset is None else "offset", "days_to_end": t.offset,
            "fy_floor_days": t.fy_floor, "term_years": t.term_years,
            "notice_required": t.notice_required, "notice_days": notice_days,
            "notice_shift_months": t.notice_shift_months,
            "annual": t.annual, "fy_dollars": t.fy, "previous": previous,
            "sn_terms": [[a, b, c] for a, b, c in t.rel_terms],
            "reseller": t.reseller, "reseller_cell": t.reseller_cell, "card": t.card,
            "owner": t.owner, "sam_owner": t.sam_owner, "procurement_assignee": t.assignee,
            "po": t.po, "req": t.req, "po_previous": t.po_prev, "case": t.case, "updated_in_sn": t.updated_in_sn,
            "notes": [[n, text] for n, text in t.story],
        })
    return {"_about": FACTS_ABOUT, "company": P.name, "seed": P.seed, "fiscal_year_start_month": P.fy_month,
            "fields": dict(FACTS_FIELDS), "titles": rows}


def facts_text(doc: dict) -> str:
    """portfolio.json as text: one title per line, plain ASCII, LF line ends."""
    head = {k: v for k, v in doc.items() if k != "titles"}
    lines = json.dumps(head, indent=2, ensure_ascii=True).rstrip("}").rstrip().rstrip(",")
    rows = ",\n".join("    " + json.dumps(t, ensure_ascii=True) for t in doc["titles"])
    return f"{lines},\n  \"titles\": [\n{rows}\n  ]\n}}\n"
