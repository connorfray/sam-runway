"""Writers for the tabular demo sources: the renewals tracker workbook, the ServiceNow contract export, the
contract matrix workbook, the notice sweep workbook and the seat-license group export.

Each writer takes the Portfolio (see _demo_portfolio.py) and writes into its output folder.
"""
from __future__ import annotations

import csv
import datetime as dt
import io as _stdio

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

import _demo_io as io

PINK = PatternFill(fill_type="solid", fgColor="FFFFC7CE")
BLUE = PatternFill(fill_type="solid", fgColor="FFDDEBF7")
BOLD = Font(bold=True)
DATE_FMT = "m/d/yyyy"
MONEY_FMT = "$#,##0.00"

# vendors read in depth for the contract matrix, with the tracker titles covered
MATRIX_TITLES = [
    ("Quillstream", "Quillstream Docs Enterprise"), ("Quillstream", "Quillstream Sign"),
    ("Brightwater Software", "Brightwater ERP Cloud"), ("Brightwater Software", "Brightwater Payroll"),
    ("Tessaly", "Tessaly CRM"), ("Halcyon Grid", "Halcyon Observability"),
    ("Ostrava AI", "Ostrava Assistant Enterprise"), ("Pennant Analytics", "Pennant BI Server"),
    ("Ironbark Security", "Ironbark Endpoint"), ("Ironbark Security", "Ironbark Identity Guard"),
    ("Kestrelware", "Kestrel Backup"), ("Sablepoint", "Sablepoint HRIS"),
    ("Marrowstone Data", "Marrowstone Warehouse"), ("Wrenfield Systems", "Wrenfield ITSM"),
    ("Tamarind Cloud", "Tamarind Compute"), ("Feldspar Legal", "Feldspar Contract Vault"),
    ("Mossgate", "Mossgate Code Hosting"),
]
# vendor -> (title the brief covers, days before today the brief was written)
BRIEFS = {
    "Quillstream": ("Quillstream Docs Enterprise", 18), "Brightwater Software": ("Brightwater ERP Cloud", 26),
    "Tessaly": ("Tessaly CRM", 33), "Halcyon Grid": ("Halcyon Observability", 22),
    "Ostrava AI": ("Ostrava Assistant Enterprise", 8), "Ironbark Security": ("Ironbark Endpoint", 14),
    "Kestrelware": ("Kestrel Backup", 60), "Sablepoint": ("Sablepoint HRIS", 12),
}
SECOND_RUNS = {"Halcyon Grid": 3, "Kestrelware": 13}   # the folder was read again after the brief (days before today)
RUN_DAYS = {"Pennant Analytics": 40, "Marrowstone Data": 52, "Wrenfield Systems": 36, "Tamarind Cloud": 15,
            "Feldspar Legal": 70, "Mossgate": 29}


def brief_date(P, vendor: str) -> dt.date:
    return P.day(-BRIEFS[vendor][1])


def brief_name(P, vendor: str) -> str:
    return f"{vendor.replace(' ', '_')}_Brief_{brief_date(P, vendor).isoformat()}.md"


def status_for(t, day: dt.date) -> str:
    """The tracker's own Renewal Status rule, as of a day (what the sheet's formula would show)."""
    if t.kind == "po":
        return "PO Issued"
    if t.kind == "nr":
        return "Not Renewing"
    if t.kind == "req":
        return "REQ in Progress"
    if t.end is None:
        return "No end date"
    days = (t.end - day).days
    if days < 0:
        return "Overdue / Lapsed"
    return next((f"Within {n} days" for n in (30, 60, 90, 120, 180) if days <= n), "Beyond 180 days")


def quarter(P, d: dt.date) -> str:
    fy = io.fy_of(d, P.fy_month)
    return f"{io.fy_label(fy)} Q{((d.month - P.fy_month) % 12) // 3 + 1}"


# ---------------------------------------------------------------- renewals tracker
def tracker_headers(fy_label: str) -> list[str]:
    return ["Renewal Status", "FY Qtr Due", "Service Owner", "Title", "Reseller", "PO", "PO Issued?", "Start Date",
            "End Date", "Notice Required for Non-renewal?", "Non-renewal Notice By", "Previous $", f"{fy_label} $",
            "Procurement Assignee", "SAM Owner", "Procurement Case #", "Notes / Next Steps", "Updated in SN?"]


def tracker_name(P, day: dt.date) -> str:
    """Renewals Tracker FY27_2026-12-07.xlsx: the same name for the current workbook and its archived versions."""
    fy = io.fy_label(io.fy_of(day, P.fy_month))
    return f"Renewals Tracker {fy}_{day.isoformat()}.xlsx"


def tracker_cells(P, t, day: dt.date) -> list:
    """One title as tracker cells, in tracker_headers order (portfolio_resolve.tracker_cells gives the same)."""
    return [status_for(t, day), quarter(P, t.end) if t.end else None, t.owner, t.title, t.reseller_cell, t.po or t.req,
            t.po_issued, t.start, t.end, t.notice_required, t.notice_by, t.previous, t.fy, t.assignee, t.sam_owner,
            t.case, t.notes, t.updated_in_sn]


def write_tracker(P, rows: list, day: dt.date, path: str) -> None:
    fy_lab = io.fy_label(io.fy_of(day, P.fy_month))
    prev_lab = io.fy_label(io.fy_of(day, P.fy_month) - 1)
    headers = tracker_headers(fy_lab)
    wb = Workbook()
    ws = wb.active
    ws.title = "Renewals"
    ws.append(headers)
    for c in ws[1]:
        c.font = BOLD
    counts: dict[str, int] = {}
    for t in rows:
        status = status_for(t, day)
        counts[status] = counts.get(status, 0) + 1
        ws.append(tracker_cells(P, t, day))
        r = ws.max_row
        for col in (8, 9, 11):
            ws.cell(r, col).number_format = DATE_FMT
        for col in (12, 13):
            ws.cell(r, col).number_format = MONEY_FMT
        if t.fill == "flag":
            for col in range(1, len(headers) + 1):
                ws.cell(r, col).fill = PINK
        elif t.fill == "carried":
            for col in (3, 4, 5):
                ws.cell(r, col).fill = BLUE
    for col, width in zip("ABCDEFGHIJKLMNOPQR", (18, 11, 22, 34, 24, 15, 16, 11, 11, 14, 13, 14, 14, 18, 16, 14, 70, 12)):
        ws.column_dimensions[col].width = width
    ws.freeze_panes = "E2"

    dash = wb.create_sheet("Dashboard")
    dash.append(["Renewals dashboard", None])
    dash.append(["As of", day])
    dash["B2"].number_format = DATE_FMT
    dash.append([None, None])
    dash.append(["Renewal status", "Titles"])
    for k in ("Overdue / Lapsed", "Within 30 days", "Within 60 days", "Within 90 days", "Within 120 days",
              "Within 180 days", "Beyond 180 days", "REQ in Progress", "PO Issued", "Not Renewing"):
        dash.append([k, counts.get(k, 0)])
    dash.append(["Total", len(rows)])
    dash["A1"].font = BOLD
    dash.column_dimensions["A"].width = 22

    hist = wb.create_sheet("PO History")
    hist.append(["Title", f"{prev_lab} PO", "Vendor"])
    for c in hist[1]:
        c.font = BOLD
    for t in rows:
        if t.po_prev:
            hist.append([t.title, t.po_prev, t.vendor])
    hist.column_dimensions["A"].width = 36
    io.save_workbook(wb, path, io.at(day, 11, 40))


# ---------------------------------------------------------------- ServiceNow export
SN_COLUMNS = ["number", "state", "contract_model", "vendor", "starts", "ends", "short_description", "expiration", "yearly_cost"]


def write_sn(rows: list[dict], path: str, day: dt.date) -> None:
    buf = _stdio.StringIO()
    w = csv.DictWriter(buf, fieldnames=SN_COLUMNS, lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: r.get(k, "") for k in SN_COLUMNS})
    io.write_text(path, buf.getvalue(), io.at(day, 9, 10))


# ---------------------------------------------------------------- contract matrix
AG_COLS = ["agreement_id", "vendor", "vendor_parent", "title", "instrument_type", "agreement_number", "quote_number",
           "reseller", "sn_contract_number", "effective_date", "term_start", "term_end", "term_months", "auto_renew",
           "nonrenewal_notice_required", "nonrenewal_notice_days", "nonrenewal_notice_by", "quote_expires",
           "billing_frequency", "payment_terms", "po_required", "governing_terms_location", "precedence_note",
           "signatory_customer", "signatory_vendor", "funding_tier", "status", "evidence_status", "source_file",
           "source_page", "first_seen_run", "last_updated_run", "printed_term_total"]
PL_COLS = ["agreement_id", "line_id", "sku", "description", "metric", "quantity", "unit_price", "annual_price",
           "term_year", "list_price", "discount_pct", "escalator_pct", "currency", "period_start", "period_end",
           "option_group", "evidence_status", "source_file", "source_page"]
CL_COLS = ["agreement_id", "clause_id", "clause_type", "direction", "summary", "trigger_or_window", "deadline_date",
           "section_ref", "evidence_status", "source_file", "source_page"]
DL_COLS = ["vendor", "agreement_id", "deadline_type", "date", "recurrence", "owner", "status", "source_file"]
CT_COLS = ["vendor", "name", "role", "side", "last_seen_date", "source_file"]
GP_COLS = ["vendor", "agreement_id", "gap", "where_to_look", "owner", "opened_run", "closed_run"]
RN_COLS = ["run_id", "date", "folder", "mode", "files_read", "files_unreadable", "rows_added", "rows_updated",
           "conflicts", "brief_path"]

METRIC = {"Productivity": ("named user", 1), "Finance": ("named user", 1), "Sales": ("named user", 1), "AI": ("seat", 1),
          "Engineering": ("flat", 0), "Data": ("core", 1), "Security": ("device", 1), "Infrastructure": ("storage", 0),
          "People": ("FTE", 1), "IT": ("named user", 1), "Legal": ("flat", 0)}


class Matrix:
    """Collects the rows of the seven sheets; ids of the instruments are kept for the other writers."""

    def __init__(self, P):
        self.P = P
        self.ag: list[dict] = []
        self.pl: list[dict] = []
        self.cl: list[dict] = []
        self.dl: list[dict] = []
        self.ct: list[dict] = []
        self.gp: list[dict] = []
        self.rn: list[dict] = []
        self.ids: dict[str, dict] = {}   # title -> {"msa": id, "current": id, "quote": id, ...}
        self.run: dict[str, str] = {}    # vendor -> run id
        self._n = 0

    # ---- helpers
    def code(self, vendor: str, title: str | None = None) -> str:
        c = vendor.split()[0][:4].upper()
        if title:
            c += "-" + title.split()[1][:4].upper()
        return c

    def run_id(self, vendor: str) -> str:
        if vendor not in self.run:
            P = self.P
            days = BRIEFS[vendor][1] if vendor in BRIEFS else RUN_DAYS[vendor]
            d = P.day(-days)
            slug = "_".join(vendor.split())
            self.run[vendor] = f"{d.isoformat()}_{9 + len(self.run) % 7:02d}{(len(self.run) * 7) % 60:02d}_{slug}"
            self.rn.append({"run_id": self.run[vendor], "date": d, "folder": P.ref("vendor_library", vendor),
                            "mode": "renewal", "files_read": str(4 + len(self.run) % 5), "files_unreadable": None,
                            "rows_added": 6 + (len(self.run) * 5) % 17, "rows_updated": len(self.run) % 4, "conflicts": 0,
                            "brief_path": P.ref("vendor_library", vendor, brief_name(P, vendor)) if vendor in BRIEFS else None})
        return self.run[vendor]

    def second_runs(self) -> None:
        P = self.P
        for vendor, days in SECOND_RUNS.items():
            d = P.day(-days)
            self.rn.append({"run_id": f"{d.isoformat()}_1{len(self.rn) % 6}15_{'_'.join(vendor.split())}", "date": d,
                            "folder": P.ref("vendor_library", vendor), "mode": "renewal", "files_read": "2",
                            "files_unreadable": None, "rows_added": 3, "rows_updated": 2, "conflicts": 0, "brief_path": None})

    def agreement(self, t, kind: str, itype: str, status: str, start, end, src: str, **kw) -> str:
        P = self.P
        yy = (start or P.today).year
        aid = f"{self.code(t.vendor, t.title)}-{kind}-{yy}"
        n = 2
        while any(a["agreement_id"] == aid for a in self.ag):
            aid, n = f"{self.code(t.vendor, t.title)}-{kind}-{yy}{'ABCDEFG'[n - 2]}", n + 1
        months = None
        if start and end:
            months = max(1, round(((end - start).days + 1) / 30.4375))
        run = self.run_id(t.vendor)
        row = {"agreement_id": aid, "vendor": t.vendor, "title": t.title, "instrument_type": itype,
               "reseller": t.reseller, "sn_contract_number": t.sn_number if kind in ("OF", "MSA") else None,
               "effective_date": start, "term_start": start, "term_end": end, "term_months": months,
               "auto_renew": "No", "nonrenewal_notice_required": "No", "billing_frequency": "Annual upfront",
               "payment_terms": "Net 30", "po_required": "Yes", "signatory_customer": "IT Procurement Lead",
               "signatory_vendor": "Authorized signatory", "funding_tier": "Central", "status": status,
               "evidence_status": "Validated", "source_file": src, "source_page": "1", "first_seen_run": run,
               "last_updated_run": run, "precedence_note": "Order form governs over the master agreement on price and term."}
        if itype in ("Quote",):
            row.update(signatory_customer=None, signatory_vendor=None, po_required=None,
                       precedence_note="Quote only, nothing signed.")
        if start and kind == "OF":
            row["effective_date"] = start - dt.timedelta(days=12)
        elif start and kind == "MSA":
            row["effective_date"] = start - dt.timedelta(days=20)
        row.update(kw)
        self.ag.append(row)
        return aid

    def lines(self, aid: str, t, annuals: list[float], src: str, start=None, option: str | None = None,
              escalator: float | None = None, split: bool = True) -> None:
        metric, counted = METRIC.get(t.category, ("flat", 0))
        for y, annual in enumerate(annuals, 1):
            parts = [("Subscription", round(annual * 0.86, 2)), ("Premium support", round(annual - round(annual * 0.86, 2), 2))] \
                if split and annual >= 50000 else [("Subscription", round(annual, 2))]
            for desc, amount in parts:
                self._n += 1
                qty = max(1, round(amount / (60 + (self._n * 37) % 240))) if counted and desc == "Subscription" else 1
                ps = io.add_months(start, 12 * (y - 1)) if start else None
                self.pl.append({
                    "agreement_id": aid, "line_id": f"{aid}-L{self._n:03d}", "sku": f"{self.code(t.vendor)}-{'SUB' if desc == 'Subscription' else 'SUP'}-{y}",
                    "description": f"{t.title} {desc.lower()}", "metric": metric if desc == "Subscription" else "flat",
                    "quantity": qty, "unit_price": round(amount / qty, 2), "annual_price": amount, "term_year": y,
                    "list_price": round(amount * 1.18, 2), "discount_pct": 15.25,
                    "escalator_pct": escalator if y > 1 else None, "currency": "USD",
                    "period_start": ps, "period_end": (io.add_months(ps, 12) - dt.timedelta(days=1)) if ps else None,
                    "option_group": option, "evidence_status": "Validated", "source_file": src, "source_page": "2"})

    def clause(self, aid: str, ctype: str, direction: str, summary: str, ref: str, src: str, window: str | None = None,
               deadline=None, evidence: str = "Validated") -> None:
        self.cl.append({"agreement_id": aid, "clause_id": f"{aid}-C{len(self.cl) + 1:03d}", "clause_type": ctype,
                        "direction": direction, "summary": summary, "trigger_or_window": window, "deadline_date": deadline,
                        "section_ref": ref, "evidence_status": evidence, "source_file": src, "source_page": "3"})

    def deadline(self, vendor: str, aid: str, dtype: str, date, src: str, status: str = "Open", owner: str = "SAM",
                 recurrence: str = "once") -> None:
        self.dl.append({"vendor": vendor, "agreement_id": aid, "deadline_type": dtype, "date": date,
                        "recurrence": recurrence, "owner": owner, "status": status, "source_file": src})

    def gap(self, vendor: str, aid: str | None, gap: str, where: str, owner: str = "SAM", closed: bool = False) -> None:
        self.gp.append({"vendor": vendor, "agreement_id": aid, "gap": gap, "where_to_look": where, "owner": owner,
                        "opened_run": self.run_id(vendor), "closed_run": self.run_id(vendor) if closed else None})


def order_form_name(start: dt.date) -> str:
    return f"Order Form - executed {io.day_mon_year(start - dt.timedelta(days=12))}.pdf"


def build_matrix(P) -> Matrix:
    M = Matrix(P)
    T, day = P.by_title, P.day
    one = dt.timedelta(days=1)

    def prior_cost(t, k: int = 1) -> float:
        """Cost of the term k years before the one ending on the tracker's End Date."""
        kids = sorted((c for c in t.children if c["end"] <= t.end), key=lambda c: c["end"], reverse=True)
        return kids[k]["cost"] if len(kids) > k else round(t.annual / (1.04 ** k) / 10) * 10.0

    def standard(title: str, msa: bool = True, prior: bool = True, years: int = 1, current_status: str = "Executed") -> dict:
        t = T[title]
        ids: dict[str, str] = {}
        src_msa = "MSA signed.pdf"
        if msa:
            ms = io.add_months(t.end, -12 * max(t.hist, 2)) + one
            ids["msa"] = M.agreement(t, "MSA", "MSA", "Executed", ms, None, src_msa, billing_frequency=None,
                                     precedence_note="Master terms; each order form sets price and term.")
            M.clause(ids["msa"], "termination for convenience", "Protection",
                     "Customer may end an order for convenience on 60 days written notice, with a pro rata refund of prepaid fees.",
                     "MSA 9.2", src_msa)
            M.clause(ids["msa"], "liability cap", "Risk",
                     "Vendor liability is capped at the fees paid in the 12 months before the claim.", "MSA 11.1", src_msa)
        cur_start = io.add_months(t.end, -12 * years) + one
        if prior:
            ps, pe = io.add_months(cur_start, -12), cur_start - one
            src = f"Archive/{order_form_name(ps)}"
            ids["prior"] = M.agreement(t, "OF", "Order Form", "Expired", ps, pe, src)
            M.lines(ids["prior"], t, [prior_cost(t, years)], src, ps)
        src = order_form_name(cur_start)
        annuals = [round(t.annual / (1.04 ** (years - 1 - y)) / 10) * 10.0 for y in range(years)]
        annuals[-1] = t.annual
        ids["current"] = M.agreement(
            t, "OF", "Order Form", current_status, cur_start, t.end, src,
            auto_renew="Yes" if t.auto_renew else "No",
            nonrenewal_notice_required="Yes" if t.notice_days else "No", nonrenewal_notice_days=t.notice_days,
            nonrenewal_notice_by=(t.end - dt.timedelta(days=t.notice_days)) if t.notice_days else None,
            printed_term_total=round(sum(annuals), 2))
        M.lines(ids["current"], t, annuals, src, cur_start, escalator=4.0 if years > 1 else None)
        if t.auto_renew:
            M.clause(ids["current"], "auto-renew", "Risk",
                     f"Renews for successive 12-month terms unless either party gives {t.notice_days} days written notice before the term ends.",
                     "Order form 3", src, window=f"{t.notice_days} days before term end",
                     deadline=t.end - dt.timedelta(days=t.notice_days))
        ids["src"] = src
        M.ids[title] = ids
        return ids

    def quote(title: str, annuals: list[float], expires: dt.date, number: str, issued: dt.date, status: str = "Quoted",
              option: str | None = None, aid: str | None = None, evidence: str = "Validated", start=None) -> str:
        t = T[title]
        src = f"Quote {number}.pdf"
        start = start or (t.end + one)
        if aid is None:
            aid = M.agreement(t, "Q", "Quote", status, start, io.add_months(start, 12 * len(annuals)) - one, src,
                              quote_number=number, quote_expires=expires, evidence_status=evidence, effective_date=issued,
                              printed_term_total=round(sum(annuals), 2), sn_contract_number=None)
        M.lines(aid, t, annuals, src, start, option=option, escalator=3.0 if len(annuals) > 1 else None, split=False)
        M.ids[title]["quote"] = aid
        return aid

    # --- Quillstream
    q = standard("Quillstream Docs Enterprise", years=3)
    t = T["Quillstream Docs Enterprise"]
    M.clause(q["current"], "price cap", "Protection", "Renewal price may rise by no more than 4 percent a year for the same seat count.",
             "Order form 5", q["src"])
    M.clause(q["current"], "growth event", "Risk", "Seats can be added at any time but cannot be reduced before the term ends.",
             "Order form 4", q["src"])
    M.deadline(t.vendor, q["current"], "term end", t.end, q["src"])
    M.deadline(t.vendor, q["current"], "PO cut", t.end - dt.timedelta(days=30), q["src"], owner="Procurement")
    M.gap(t.vendor, q["current"], "Seat count in use is not in the folder; the order form lists 1,450 licensed seats.",
          "Service owner (usage report from the admin console)", "Service owner")
    M.gap(t.vendor, q["msa"], "Data return terms at exit are referenced but the exhibit is missing.", "Legal (signed MSA exhibits)", "Legal")
    t = T["Quillstream Sign"]
    s = standard("Quillstream Sign", msa=False, prior=False)        # the old order form was never rolled to Expired
    ns = t.end + one
    src = order_form_name(ns)
    s["next"] = M.agreement(t, "OF", "Order Form", "Executed", ns, io.add_months(t.end, 12), src, printed_term_total=t.fy)
    M.lines(s["next"], t, [t.fy], src, ns)
    M.deadline(t.vendor, s["current"], "term end", t.end, s["src"], status="Done")
    M.deadline(t.vendor, s["next"], "term end", io.add_months(t.end, 12), src)

    # --- Brightwater Software
    b = standard("Brightwater ERP Cloud")
    t = T["Brightwater ERP Cloud"]
    M.clause(b["current"], "price cap", "Protection", "Annual increase at renewal is capped at 6 percent while the module set is unchanged.",
             "Order form 6.1", b["src"])
    M.clause(b["current"], "payment terms", "Risk", "Fees are due annually in advance and are non-refundable after the term starts.",
             "Order form 2", b["src"])
    M.clause(b["msa"], "data terms", "Protection", "Vendor returns all customer data in a standard format within 30 days of termination.",
             "MSA 7.4", "MSA signed.pdf")
    qa = M.agreement(t, "Q", "Quote", "Quoted", t.end + one, io.add_months(t.end, 36), "Quote Q-48213.pdf",
                     quote_number="Q-48213", quote_expires=day(12), sn_contract_number=None, effective_date=day(-30),
                     precedence_note="One quote with two options: one year, or three years with a fixed 3 percent step.")
    M.lines(qa, t, [436720.0], "Quote Q-48213.pdf", t.end + one, option="1-year", split=False)
    M.lines(qa, t, [424360.0, 437090.0, 450200.0], "Quote Q-48213.pdf", t.end + one, option="3-year", escalator=3.0, split=False)
    M.ids[t.title]["quote"] = qa
    M.deadline(t.vendor, qa, "quote expiry", day(12), "Quote Q-48213.pdf")
    M.deadline(t.vendor, b["current"], "non-renewal notice", t.notice_by, b["src"])
    M.deadline(t.vendor, b["current"], "term end", t.end, b["src"])
    M.gap(t.vendor, qa, "The three-year option does not say whether the 6 percent cap carries into the next term.",
          "Vendor (ask for it in writing)", "Procurement")
    M.gap(t.vendor, b["current"], "Module list on the order form does not match the invoice line for analytics.",
          "Procurement file (invoice and order form side by side)", "SAM")
    t = T["Brightwater Payroll"]
    p = standard("Brightwater Payroll", msa=False)
    M.clause(p["current"], "overage", "Risk", "Payslips above the annual band are billed at the list rate in arrears.", "Order form 4.2", p["src"])
    M.deadline(t.vendor, p["current"], "term end", t.end, p["src"])

    # --- Tessaly
    c = standard("Tessaly CRM")
    t = T["Tessaly CRM"]
    M.clause(c["current"], "growth event", "Risk", "Added seats are co-termed and priced at the then-current list rate, not the contracted rate.",
             "Order form 3.3", c["src"])
    M.clause(c["current"], "price cap", "Protection", "Contracted seat rate is held for the first renewal if the seat count does not fall.",
             "Order form 5", c["src"])
    old_q = M.agreement(t, "Q", "Quote", "Quoted", t.start, t.end, "Archive/Quote Q-39120.pdf", quote_number="Q-39120",
                        quote_expires=t.start - dt.timedelta(days=20), sn_contract_number=None,
                        effective_date=t.start - dt.timedelta(days=50),
                        printed_term_total=round(t.annual * 1.06, 2))
    M.lines(old_q, t, [round(t.annual * 1.06, 2)], "Archive/Quote Q-39120.pdf", t.start, split=False)
    M.deadline(t.vendor, c["current"], "term end", t.end, c["src"])
    M.deadline(t.vendor, c["current"], "true-up report", t.end - dt.timedelta(days=60), c["src"], owner="Service owner", recurrence="annual")
    M.gap(t.vendor, c["current"], "No written confirmation that the contracted seat rate applies to the 40 seats sales wants to add.",
          "Reseller (quote request)", "Procurement")

    # --- Halcyon Grid
    h = standard("Halcyon Observability")
    t = T["Halcyon Observability"]
    M.clause(h["current"], "overage", "Risk", "Log volume above the monthly plan is billed at 1.5 times the plan rate.", "Order form 4", h["src"])
    M.clause(h["current"], "other", "Protection", "Unused volume rolls over within the same contract year.", "Order form 4.3", h["src"])
    hq = quote("Halcyon Observability", [189175.0], day(9), "Q-51877", day(-4))
    M.deadline(t.vendor, hq, "quote expiry", day(9), "Quote Q-51877.pdf")
    M.deadline(t.vendor, h["current"], "term end", t.end, h["src"])
    M.gap(t.vendor, h["current"], "Overage invoices for the two months over plan are not in the folder.", "Procurement file (invoices)", "SAM")

    # --- Ostrava AI
    t = T["Ostrava Assistant Enterprise"]
    o: dict[str, str] = {}
    o["msa"] = M.agreement(t, "MSA", "MSA", "Executed", io.add_months(P.fy_start, -14), None, "MSA signed.pdf",
                           billing_frequency=None, precedence_note="Master terms; each order form sets price and term.")
    ps = io.add_months(P.fy_start, -12)
    src_p = f"Archive/{order_form_name(ps)}"
    o["prior"] = M.agreement(t, "OF", "Order Form", "Expired", ps, P.fy_start - one, src_p, printed_term_total=86400.0)
    M.lines(o["prior"], t, [86400.0], src_p, ps, split=False)
    src_o = order_form_name(P.fy_start)
    o["current"] = M.agreement(t, "OF", "Order Form", "Executed", P.fy_start, P.fy_end, src_o, printed_term_total=403200.0,
                               billing_frequency="Annual upfront", payment_terms="Net 30")
    for tier, seats, rate in (("Standard", 1100, 24), ("Premium", 120, 60)):
        M._n += 1
        M.pl.append({"agreement_id": o["current"], "line_id": f"{o['current']}-L{M._n:03d}", "sku": f"OSTR-{tier[:3].upper()}",
                     "description": f"Ostrava Assistant Enterprise {tier} seat", "metric": "seat", "quantity": seats,
                     "unit_price": rate * 12, "annual_price": float(seats * rate * 12), "term_year": 1,
                     "list_price": float(seats * rate * 12), "discount_pct": 0, "escalator_pct": None, "currency": "USD",
                     "period_start": P.fy_start, "period_end": P.fy_end, "option_group": None,
                     "evidence_status": "Validated", "source_file": src_o, "source_page": "2"})
    o["src"] = src_o
    M.ids[t.title] = o
    cap, trig = P.seat["spending_cap"], P.seat["spending_cap"] * P.seat["change_order_trigger_pct"] // 100
    M.clause(o["current"], "growth event", "Risk",
             "Seats added during the term are invoiced upfront to the term end, prorated from the day they are added.", "Order form 3.2", src_o)
    M.clause(o["current"], "other", "Protection",
             f"Total spend under the purchase order may not exceed {io.money0(cap)}; a change order is required at {io.money0(trig)}.",
             "Order form 7", src_o)
    M.clause(o["current"], "price cap", "Protection", "Seat rates are fixed for the term: 24 per Standard seat and 60 per Premium seat a month.",
             "Order form 2", src_o)
    M.clause(o["msa"], "data terms", "Protection", "Customer content is not used to train models.", "MSA 6.1", "MSA signed.pdf")
    M.deadline(t.vendor, o["current"], "true-up report", day(20), src_o, owner="SAM", recurrence="quarterly")
    M.deadline(t.vendor, o["current"], "term end", P.fy_end, src_o)
    M.gap(t.vendor, o["current"], "The order form does not say whether seats can be removed at the quarterly true-up.",
          "Vendor (account director)", "SAM")

    # --- Pennant Analytics
    pn = standard("Pennant BI Server")
    t = T["Pennant BI Server"]
    M.clause(pn["current"], "other", "Risk", "Core counts are audited once a year; shortfalls are billed at list price.", "Order form 8", pn["src"])
    M.deadline(t.vendor, pn["current"], "term end", t.end, pn["src"])
    M.gap(t.vendor, pn["current"], "The finance team's separate server licence is not on this order form.",
          "ServiceNow contract record (separate child contract)", "SAM")

    # --- Ironbark Security
    ib = standard("Ironbark Endpoint")
    t = T["Ironbark Endpoint"]
    M.clause(ib["current"], "price cap", "Protection", "Renewal uplift is capped at 5 percent for the same device count.", "Order form 6", ib["src"])
    M.clause(ib["current"], "security attestation", "Protection", "Vendor provides its annual independent security report on request.",
             "Order form 9", ib["src"])
    iq = quote("Ironbark Endpoint", [149940.0], day(25), "Q-50412", day(-20))
    M.deadline(t.vendor, iq, "quote expiry", day(25), "Quote Q-50412.pdf")
    M.deadline(t.vendor, ib["current"], "non-renewal notice", t.notice_by, ib["src"])
    M.deadline(t.vendor, ib["current"], "term end", t.end, ib["src"])
    t = T["Ironbark Identity Guard"]
    ig = standard("Ironbark Identity Guard", msa=False)
    gq = quote("Ironbark Identity Guard", [t.fy], day(20), "Q-50413", day(-25))
    M.deadline(t.vendor, gq, "quote expiry", day(20), "Quote Q-50413.pdf")
    M.deadline(t.vendor, ig["current"], "PO cut", t.end - dt.timedelta(days=10), ig["src"], owner="Procurement")

    # --- Kestrelware
    k = standard("Kestrel Backup")
    t = T["Kestrel Backup"]
    M.clause(k["current"], "notice", "Risk", "Non-renewal needs 120 days written notice, longer than the usual 30 to 90.", "Order form 3", k["src"])
    kq = M.agreement(t, "P", "Quote", "Proposed", t.end + one, io.add_months(t.end, 12), "Renewal pricing email.txt",
                     quote_number=None, quote_expires=None, evidence_status="Candidate", sn_contract_number=None,
                     effective_date=day(-20),
                     precedence_note="Price given by email, not a signed quote.")
    M.lines(kq, t, [91000.0], "Renewal pricing email.txt", t.end + one, split=False)
    M.deadline(t.vendor, k["current"], "non-renewal notice", t.notice_by, k["src"])
    M.deadline(t.vendor, k["current"], "term end", t.end, k["src"])
    M.gap(t.vendor, k["current"], "The facilities team's own backup contract is not in this folder.",
          "Service owner (facilities)", "Service owner")

    # --- Sablepoint
    sp = standard("Sablepoint HRIS")
    t = T["Sablepoint HRIS"]
    M.clause(sp["current"], "price cap", "Protection", "Renewal uplift is limited to 5 percent.", "Order form 5.2", sp["src"])
    M.clause(sp["current"], "data terms", "Risk", "Data export after termination is available for 30 days only.", "Order form 10", sp["src"])
    M.deadline(t.vendor, sp["current"], "non-renewal notice", t.notice_by, sp["src"])
    M.deadline(t.vendor, sp["current"], "term end", t.end, sp["src"])
    M.gap(t.vendor, sp["current"], "Employee band used for pricing (4,001 to 4,500) should be checked against headcount.",
          "Service owner (current headcount)", "Service owner")

    # --- Marrowstone Data
    mw = standard("Marrowstone Warehouse")
    t = T["Marrowstone Warehouse"]
    M.clause(mw["current"], "overage", "Risk", "Compute credits above the annual commitment are billed monthly at the on-demand rate.",
             "Order form 4", mw["src"])
    M.deadline(t.vendor, mw["current"], "term end", t.end, mw["src"])
    M.gap(t.vendor, mw["current"], "Credit consumption report for the current year is missing.", "Service owner (usage dashboard)",
          "Service owner", closed=True)

    # --- Wrenfield Systems (term ended, renewal stalled)
    w = standard("Wrenfield ITSM", msa=False)
    t = T["Wrenfield ITSM"]
    M.clause(w["current"], "other", "Risk", "Access may be suspended 30 days after the term ends without a renewal order.", "Order form 3.4", w["src"])
    M.deadline(t.vendor, w["current"], "PO cut", t.end - dt.timedelta(days=9), w["src"], owner="Procurement")
    M.deadline(t.vendor, w["current"], "term end", t.end, w["src"], status="Done")
    M.gap(t.vendor, w["current"], "Signed security addendum is not in the folder.", "Legal (addendum under review)", "Legal")

    # --- Tamarind Cloud
    tc = standard("Tamarind Compute")
    t = T["Tamarind Compute"]
    M.clause(tc["current"], "payment terms", "Risk", "Committed spend is billed quarterly in advance; unused commitment is forfeited.",
             "Order form 2.2", tc["src"])
    tq = quote("Tamarind Compute", [166300.0], day(11), "Q-49955", day(-19))
    M.deadline(t.vendor, tq, "quote expiry", day(11), "Quote Q-49955.pdf")
    M.deadline(t.vendor, tc["current"], "payment due", day(-2), tc["src"], owner="Procurement", recurrence="quarterly")
    M.deadline(t.vendor, tc["current"], "term end", t.end, tc["src"])

    # --- Feldspar Legal
    t = T["Feldspar Contract Vault"]
    f = standard("Feldspar Contract Vault", msa=False, current_status="Expired")
    ns = t.end + one
    src = order_form_name(ns)
    f["next"] = M.agreement(t, "OF", "Order Form", "Executed", ns, io.add_months(t.end, 12), src, printed_term_total=t.fy,
                            evidence_status="Conflicting",
                            precedence_note="The order form and the invoice show different user counts.")
    M.lines(f["next"], t, [t.fy], src, ns)
    M.deadline(t.vendor, f["next"], "PO cut", t.end - dt.timedelta(days=14), src, status="Done", owner="Procurement")
    M.deadline(t.vendor, f["next"], "term end", io.add_months(t.end, 12), src)
    M.gap(t.vendor, f["next"], "User count differs between the order form (120) and the first invoice (135).",
          "Procurement file (invoice)", "Procurement")

    # --- Mossgate
    mg = standard("Mossgate Code Hosting")
    t = T["Mossgate Code Hosting"]
    M.clause(mg["current"], "other", "Protection", "Seats can be reduced by up to 10 percent at each renewal without penalty.", "Order form 5", mg["src"])
    quote("Mossgate Code Hosting", [77800.0], day(-5), "Q-47208", day(-65))
    M.deadline(t.vendor, mg["current"], "term end", t.end, mg["src"])
    M.gap(t.vendor, mg["current"], "The renewal quote lapsed; a fresh one has not been requested.", "Vendor (renewals desk)", "SAM")

    # a printed total line on one quote (left out of the sums by the loader)
    M.pl.append({"agreement_id": hq, "line_id": f"{hq}-TOTAL", "sku": "TOTAL", "description": "Total", "metric": "flat",
                 "quantity": 1, "unit_price": 189175.0, "annual_price": 189175.0, "term_year": 1, "currency": "USD",
                 "evidence_status": "Validated", "source_file": "Quote Q-51877.pdf", "source_page": "2"})

    # contacts: the vendor people of the demo company, on the vendor they work for (or sell)
    sold_by = {"Corvane Licensing": "Tessaly"}
    for p in P.people:
        if p["side"] != "vendor":
            continue
        vendor = sold_by.get(p["org"], p["org"])
        M.ct.append({"vendor": vendor, "name": p["name"], "role": f"{p['role']}, {p['org']}", "side": "vendor",
                     "last_seen_date": P.day(-10 - 7 * len(M.ct)), "source_file": "Renewal correspondence.txt"})
    M.second_runs()
    for i, p in enumerate(P.people[:4]):
        M.ct.append({"vendor": ("Quillstream", "Brightwater Software", "Ostrava AI", "Brightwater Software")[i], "name": p["name"],
                     "role": p["role"], "side": "customer", "last_seen_date": P.day(-20 - 5 * i), "source_file": "MSA signed.pdf"})
    return M


def write_matrix(P, M: Matrix, path: str) -> None:
    wb = Workbook()
    wb.remove(wb.active)
    for name, cols, rows in (("Agreements", AG_COLS, M.ag), ("Pricing_Lines", PL_COLS, M.pl), ("Clauses", CL_COLS, M.cl),
                             ("Deadlines", DL_COLS, M.dl), ("Contacts", CT_COLS, M.ct), ("Open_Gaps", GP_COLS, M.gp),
                             ("Runs", RN_COLS, M.rn)):
        ws = wb.create_sheet(name)
        ws.append(cols)
        for c in ws[1]:
            c.font = BOLD
        for r in rows:
            ws.append([r.get(c) for c in cols])
        for row in ws.iter_rows(min_row=2):
            for cell in row:
                if isinstance(cell.value, dt.date):
                    cell.number_format = "yyyy-mm-dd"
    newest = max(r["date"] for r in M.rn)
    io.save_workbook(wb, path, io.at(newest, 17, 5))


# ---------------------------------------------------------------- notice sweep evidence
def write_sweep(P, M: Matrix, path: str, day: dt.date) -> None:
    T = P.by_title
    wb = Workbook()
    ws = wb.active
    ws.title = "Updated rows"
    ws.append(["Row", "Title", "End Date (tracker)", "J before", "K before", "J after", "K after", "Basis (paper)",
               "Source file", "Evidence", "Flag"])
    n = 0
    for t in P.titles:
        if not t.notice_days:
            continue
        n += 1
        src = M.ids[t.title]["src"] if t.title in M.ids else order_form_name(t.start)
        basis = f"Auto-renews for 12 months unless notice is given {t.notice_days} days before the term ends."
        ws.append([t.row, t.title, t.end, None, None, "Yes", t.notice_by, basis, f"{t.vendor}/{src}",
                   "Order form, renewal section, read in full", "Check the date before sending notice" if n % 4 == 0 else None])
    for t in [x for x in P.titles if x.is_open and x.notice_required == "No"][:6]:
        ws.append([t.row, t.title, t.end, None, None, "No", None, "Fixed term, ends without notice; renewal needs a new order.",
                   f"{t.vendor}/{order_form_name(t.start)}", "Order form, term section", None])
    gaps = wb.create_sheet("Open gaps")
    gaps.append(["Row", "Title", "End Date (tracker)", "J/K in tracker", "What the folder shows", "Source", "Why left as is"])
    reasons = [
        ("Only a quote and an invoice are in the folder, no signed order form.", "Quote and invoice", "Notice terms cannot be read from a quote."),
        ("The order form points to online terms that are not saved in the folder.", "Order form", "The online terms may have changed since signing."),
        ("Two order forms with different renewal wording.", "Both order forms", "Which one governs is a question for counsel."),
        ("The master agreement is signed, the order form copy is unsigned.", "Order form (unsigned copy)", "An unsigned copy is not evidence."),
        ("Folder holds requisition papers only.", "REQ subfolder", "No contract document to read."),
    ]
    left = [t for t in P.titles if t.is_open and t.notice_by is None and t.title not in M.ids][:7]
    for i, t in enumerate(left):
        what, source, why = reasons[i % len(reasons)]
        jk = "Yes / blank" if t.notice_required == "Yes" else "blank / blank"
        gaps.append([t.row, t.title, t.end, jk, what, source, why])
    for sheet in (ws, gaps):
        for c in sheet[1]:
            c.font = BOLD
        for row in sheet.iter_rows(min_row=2):
            for cell in row:
                if isinstance(cell.value, dt.date):
                    cell.number_format = DATE_FMT
    io.save_workbook(wb, path, io.at(day, 15, 20))


# ---------------------------------------------------------------- AI assistant seats (Entra group export)
DEPT_CODES = {"Finance": "FIN", "People Operations": "POP", "Engineering": "ENG", "Field Operations": "FLD",
              "Marketing": "MKT", "Legal": "LGL", "Customer Care": "CUS", "Data and Analytics": "DAT",
              "Facilities": "FAC", "Security": "SEC", "Sales": "SAL", "Research": "RES"}
DEPT_WEIGHTS = {"Finance": 9, "People Operations": 6, "Engineering": 20, "Field Operations": 14, "Marketing": 8,
                "Legal": 4, "Customer Care": 12, "Data and Analytics": 10, "Facilities": 3, "Security": 4, "Sales": 12,
                "Research": 6}


def write_seats(P, path: str) -> dict:
    """One row per seat on four tabs; totals follow company.json. Returns the counts written."""
    rng = P.rng
    seats = P.seat["seats"]
    regulated = {"Standard": 170, "Premium": 28}
    plan = [("Standard Seat - Primary", "Standard", seats["Standard"] - regulated["Standard"]),
            ("Premium Seat - Primary", "Premium", seats["Premium"] - regulated["Premium"]),
            ("Standard Seat - Regulated", "Standard", regulated["Standard"]),
            ("Premium Seat - Regulated", "Premium", regulated["Premium"])]
    depts = list(DEPT_WEIGHTS)
    weights = [DEPT_WEIGHTS[d] for d in depts]
    ids = rng.sample(range(10000, 99999), sum(n for _t, _l, n in plan))
    wb = Workbook()
    wb.remove(wb.active)
    cursor, counts, disabled = 0, {}, 0
    holders: dict[str, list[int]] = {}
    for tab, lic, n in plan:
        ws = wb.create_sheet(tab)
        ws.append(["SnapshotDate", "SAMAccountName", "DisplayName", "Mail", "Department", "UserType", "AccountEnabled", "EmployeeType"])
        tenant = "Regulated" if "Regulated" in tab else "Primary"
        mine = ids[cursor:cursor + n]
        cursor += n
        if lic == "Premium":
            # a dozen people hold both licenses in one tenant: 10 in Primary, 2 in Regulated
            both = 10 if tenant == "Primary" else 2
            mine = holders[tenant][:both] + mine[both:]
        else:
            holders[tenant] = mine
        for uid in mine:
            dept = rng.choices(depts, weights)[0]
            if tenant == "Regulated":
                dept = rng.choice(("People Operations", "Legal", "Finance", "Research"))
            r = rng.random()
            enabled = r > 0.028
            disabled += 0 if enabled else 1
            utype = "Guest" if rng.random() < 0.015 else "Member"
            etype = "Contractor" if utype == "Guest" or rng.random() < 0.08 else ("Intern" if rng.random() < 0.02 else "Employee")
            ws.append([P.today, f"u{uid}", f"User {uid}", f"u{uid}@{P.domain}", f"{DEPT_CODES[dept]} {dept}", utype, enabled, etype])
        for cell in ws["A"][1:]:
            cell.number_format = "yyyy-mm-dd"
        counts[tab] = n
    io.save_workbook(wb, path, io.at(P.today, 6, 30))
    return {"tabs": counts, "disabled": disabled}
