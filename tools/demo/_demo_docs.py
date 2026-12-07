"""Writers for the document-shaped demo sources: the vendor folder library with its briefs, the knowledge notes,
and the review registers (vendor folder review, price review, archived prices).

Every document is a small placeholder with invented content. File times are set so the library looks lived in.
"""
from __future__ import annotations

import datetime as dt
import json
import os

import _demo_io as io
from _demo_core import BRIEFS, MATRIX_TITLES, Matrix, brief_date, brief_name, order_form_name
from _demo_portfolio import FIXED

ONE = dt.timedelta(days=1)


class Library:
    """Creates each placeholder document once and remembers what exists."""

    def __init__(self, P, root: str):
        self.P, self.root = P, root
        self.made: dict[str, dt.datetime] = {}
        self.n = 0
        self.cap: dict[str, dt.date] = {}   # folder -> latest date for routine documents
        self.no_paper: set[str] = set()     # vendor folders that hold nothing signed

    def doc(self, folder: str, rel: str, day: dt.date, lines: list[str], late: bool = False) -> str:
        """Write <root>/<folder>/<rel> (once). Returns the path as other documents should name it.
        late=True marks a document that really did arrive after the folder's brief."""
        key = f"{folder}/{rel}"
        if key not in self.made:
            if not late and folder in self.cap:
                day = min(day, self.cap[folder])
            self.n += 1
            when = io.at(day, 8 + (self.n * 7) % 10, (self.n * 13) % 60)
            io.placeholder(os.path.join(self.root, folder, *rel.split("/")), lines, when)
            self.made[key] = when
        return self.P.ref(os.path.basename(self.root), folder, *rel.split("/"))


def _doc_lines(t, what: str, start=None, end=None, amount=None, extra: list[str] | None = None) -> list[str]:
    out = [what, f"Vendor: {t.vendor}", f"Product: {t.title}"]
    if start and end:
        out.append(f"Term: {io.long_date(start)} to {io.long_date(end)}")
    if amount:
        out.append(f"Annual fee: {io.money(amount)}")
    return out + list(extra or [])


# ---------------------------------------------------------------- vendor library
def write_library(P, M: Matrix, root: str) -> Library:
    L = Library(P, root)
    T = P.by_title
    rng = P.rng
    for vendor in BRIEFS:
        L.cap[vendor] = brief_date(P, vendor) - dt.timedelta(days=2)
    by_vendor: dict[str, list] = {}
    for t in P.titles:
        by_vendor.setdefault(t.vendor, []).append(t)

    # documents the contract matrix cites
    for a in M.ag:
        t = T[a["title"]]
        day = a.get("effective_date") or a.get("term_start") or P.day(-200)
        amount = sum(ln["annual_price"] for ln in M.pl if ln["agreement_id"] == a["agreement_id"] and ln["term_year"] == 1
                     and ln.get("sku") != "TOTAL" and (ln.get("option_group") in (None, "1-year")))
        extra = [f"Reference: {a['agreement_id']}"]
        for c in M.cl:
            if c["agreement_id"] == a["agreement_id"]:
                extra.append(f"{c['section_ref']}: {c['summary']}")
        late = a["source_file"] in ("Quote Q-51877.pdf", "Renewal pricing email.txt")
        L.doc(t.vendor, a["source_file"], day, _doc_lines(t, a["instrument_type"], a.get("term_start"), a.get("term_end"), amount or None, extra), late=late)
    for vendor in sorted({v for v, _t in MATRIX_TITLES}):
        L.doc(vendor, "Renewal correspondence.txt", P.day(-50 - 3 * len(vendor)), [f"{vendor} renewal thread", "Thread about dates and pricing for the coming term."])

    # the other vendors: a signed order form for most, a quote, an invoice, requisition papers
    no_paper = set()
    lean = [t for t in P.titles if t.kind == "open" and t.title not in FIXED and 0 <= (t.end - P.today).days <= 180
            and len(by_vendor[t.vendor]) == 1]
    for t in lean[:4]:
        no_paper.add(t.vendor)       # nothing signed in these folders
    L.no_paper = no_paper
    matrix_vendors = {v for v, _t in MATRIX_TITLES}
    for vendor in P.vendor_names:
        titles = by_vendor.get(vendor, [])
        for n, t in enumerate(titles):
            if t.title in M.ids:
                continue
            if t.card:
                L.doc(vendor, "Card receipt.pdf", P.day(-rng.randint(20, 60)), _doc_lines(t, "Receipt", None, None, t.fy))
                continue
            if t.hist <= 0:
                if t.fy:
                    L.doc(vendor, f"{t.title} {order_form_name(P.day(-2))}", P.day(-14), _doc_lines(t, "Order form", None, None, t.fy))
                continue
            tag = "" if n == 0 else t.title.replace(vendor.split()[0], "").strip().replace("(", "").replace(")", "") + " "
            if vendor in no_paper:
                L.doc(vendor, "Order Form draft.docx", t.start - dt.timedelta(days=30), _doc_lines(t, "Order form (draft, not final)", t.start, t.end, t.annual))
            else:
                L.doc(vendor, tag + order_form_name(t.start), t.start - dt.timedelta(days=12),
                      _doc_lines(t, "Order form", t.start, t.end, t.annual, ["Fees are due annually in advance."]))
            L.doc(vendor, f"{tag}Invoice INV-{20400 + t.row * 37}.pdf", t.start + dt.timedelta(days=15), _doc_lines(t, "Invoice", t.start, t.end, t.annual))
            if t.is_open and t.fy and (t.end - P.today).days <= 150:
                L.doc(vendor, f"{tag}Quote Q-{46000 + t.row * 61}.pdf", P.day(-rng.randint(6, 44)), _doc_lines(t, "Renewal quote", t.end + ONE, io.add_months(t.end, 12), t.fy))
            if t.kind == "po" and t.po:
                L.doc(vendor, f"{tag}{t.po} purchase order.pdf", min(P.day(-1), t.end - dt.timedelta(days=rng.randint(3, 20))),
                      _doc_lines(t, "Purchase order", t.end + ONE, io.add_months(t.end, 12), t.fy))
        if vendor not in matrix_vendors and vendor not in no_paper and titles and rng.random() < 0.6:
            first = min(t.start for t in titles)
            L.doc(vendor, "MSA signed.pdf", io.add_months(first, -24) - dt.timedelta(days=20), [f"Master agreement between {P.name} and {vendor}."])
    # requisition papers
    for t in P.titles:
        if t.req:
            day = P.day(-2) if t.title == getattr(P, "change_titles", {}).get("req_raised") else P.day(-rng.randint(5, 20))
            day = P.day(-17) if t.title in FIXED else day
            L.doc(t.vendor, f"REQ/{t.req} requisition.pdf", day, _doc_lines(t, "Requisition", t.end + ONE, io.add_months(t.end, 12), t.fy))
            L.doc(t.vendor, "REQ/Approval chain.txt", day, ["Requisition approvals", "Approval steps for the requisition."])
    # the AI assistant folder: order form, requisition and change order papers (shown on the seats view)
    o = T["Ostrava Assistant Enterprise"]
    L.doc("Ostrava AI", f"REQ/{o.po.replace('PO', 'REQ')} requisition.pdf", P.fy_start - dt.timedelta(days=25),
          _doc_lines(o, "Requisition", P.fy_start, P.fy_end, 403200.0, ["1,100 Standard seats and 120 Premium seats for the fiscal year."]))
    L.doc("Ostrava AI", f"REQ/{o.po} purchase order.pdf", P.fy_start - dt.timedelta(days=6),
          _doc_lines(o, "Purchase order", P.fy_start, P.fy_end, 403200.0, [f"Not to exceed {io.money0(P.seat['spending_cap'])}."]))
    L.doc("Ostrava AI", "REQ/Change order request draft.docx", P.day(-9),
          ["Change order request (draft)", "Raises the purchase order if added seats take spend past the trigger."])
    L.doc("Ostrava AI", "Seat additions invoice INV-31877.pdf", P.day(-24), _doc_lines(o, "Invoice", None, None, None, ["Seats added since the first invoice, prorated to the term end."]))
    # files that arrived after two of the briefs were written
    h = T["Halcyon Observability"]
    L.doc("Halcyon Grid", "Overage invoice INV-30955.pdf", P.day(-6), _doc_lines(h, "Invoice", None, None, None, ["Log volume above the monthly plan, two months."]), late=True)
    k = T["Kestrel Backup"]
    L.doc("Kestrelware", "Order form notice clause extract.pdf", P.day(-18), _doc_lines(k, "Extract", k.start, k.end, None, ["Non-renewal needs 120 days written notice."]), late=True)
    L.doc("Kestrelware", "Facilities quote Q-50731.pdf", P.day(-9), _doc_lines(T["Kestrel Backup (Facilities)"], "Renewal quote", None, None, 13100.0), late=True)
    # reference folders, a reseller folder, a second folder for one vendor, an empty folder and a leftover
    L.doc("Templates", "Order form checklist.md", P.day(-420), ["Checklist used before an order form is signed."])
    L.doc("Templates", "Non-renewal notice template.docx", P.day(-388), ["Template letter for a non-renewal notice."])
    L.doc("RFPs", "Service desk platform RFP summary.md", P.day(-610), ["Summary of the last service desk platform tender."])
    L.doc("RFPs", "Scoring sheet.txt", P.day(-602), ["Scores by criterion."])
    L.doc(P.resellers[0], "Reseller price list.pdf", P.day(-75), [f"{P.resellers[0]} price list for the titles bought through it."])
    L.doc(P.resellers[0], "Reseller agreement signed.pdf", P.day(-840), [f"Reseller agreement between {P.name} and {P.resellers[0]}."])
    L.doc("Halcyon Grid (old quotes)", "Quote Q-33105.pdf", P.day(-700), _doc_lines(h, "Quote (superseded)"))
    L.doc("Halcyon Grid (old quotes)", "Quote Q-35410.pdf", P.day(-512), _doc_lines(h, "Quote (superseded)"))
    for empty in ("To be filed", "New folder"):
        os.makedirs(os.path.join(root, empty), exist_ok=True)
    for vendor in P.vendor_names:
        os.makedirs(os.path.join(root, vendor), exist_ok=True)
    w = "Welkin Sky"
    L.doc(w, "Order Form - executed " + io.day_mon_year(P.day(-410)) + ".pdf", P.day(-410), ["Order form", "Product: Welkin Virtual Desktops", "Two-year term."])
    return L


# ---------------------------------------------------------------- vendor briefs
BRIEF_STORY = {
    "Quillstream Docs Enterprise": dict(
        table="No renewal quote yet; the seat usage review comes first",
        posture="Hold the quote request until the licensed seat count is agreed, then ask for a like-for-like renewal under the 4 percent cap",
        action="Finish the seat usage review and send the agreed count to the reseller",
        asks=[("Right-size the seat count", "212 seats show no sign-in for 90 days; the order form allows a lower count at renewal", "Keep the count and ask for a lower rate", "SAM"),
              ("Hold the uplift under the cap", "Order form section 5 caps the increase at 4 percent a year", "Accept 4 percent with a two-year price hold", "Procurement"),
              ("Get the data return exhibit", "The master agreement refers to an exhibit that is not on file", "Ask counsel for a short addendum", "Legal")],
        gaps=["Seat count in use is not in the folder. Look in: service owner (admin console usage report).",
              "Data return exhibit to the master agreement is missing. Look in: legal (signed exhibits).",
              "Whether the reseller margin is in the quoted price; confirm with the owner. Look in: procurement file."]),
    "Brightwater ERP Cloud": dict(
        table="Quote Q-48213 offers one year at $436,720.00 or three years starting at $424,360.00 with a 3 percent step",
        posture="Compare the two options over three years and get the price cap for the following term in writing before the notice date",
        action="Ask the vendor to confirm in writing that the 6 percent cap carries into the next term",
        asks=[("Take the three-year option only with the cap carried forward", "Three years cost $1,311,650.00 against about $1,390,000.00 for three one-year renewals at the cap", "One year at the capped price", "Procurement"),
              ("Remove the unused analytics module", "The module is on the order form but not on the invoice", "Keep it at no charge", "SAM"),
              ("Keep annual billing", "The order form bills annually in advance; the three-year option should not move to upfront billing", "Accept upfront billing for a further discount", "Finance")],
        gaps=["Whether the 6 percent cap applies after a three-year term. Look in: vendor (written confirmation).",
              "Module list differs between order form and invoice. Look in: procurement file (invoice and order form).",
              "Budget owner's view of a three-year commitment; confirm with the owner. Look in: service owner."]),
    "Tessaly CRM": dict(
        table="No quote yet; sales has asked for 40 more seats and the estimate is a candidate figure",
        posture="Confirm the seat count with the budget owner, then ask the reseller to price the added seats at the contracted rate",
        action="Confirm the seat count with the budget owner",
        asks=[("Price added seats at the contracted rate", "Order form 3.3 prices added seats at list unless agreed otherwise", "Blend the rate across all seats", "Procurement"),
              ("Hold the seat rate for the renewal", "Order form 5 holds the rate when the count does not fall", "Accept a rise under 3 percent", "Procurement")],
        gaps=["Budget approval for 40 more seats. Look in: service owner (sales operations).",
              "Reseller quote for the renewal. Look in: reseller (quote request)."]),
    "Halcyon Observability": dict(
        table="A quote for a higher volume tier is expected this month",
        posture="Check the overage terms and the last two months of volume before agreeing to a higher tier",
        action="Compare the overage invoices with the higher tier before the quote expires",
        asks=[("Size the tier on a 12-month average, not the two peak months", "Volume ran over plan in two months only; unused volume rolls over within the year", "Take the higher tier with a step-down right", "Service owner"),
              ("Credit the overage against the new tier", "Overage is billed at 1.5 times the plan rate", "Split the overage", "Procurement")],
        gaps=["Overage invoices for the two months over plan. Look in: procurement file (invoices).",
              "Log volume forecast for next year. Look in: service owner (engineering).",
              "The renewal quote itself. Look in: folder (expected from the vendor)."]),
    "Ostrava Assistant Enterprise": dict(
        table="Seats added since the first invoice are billed pro rata; spend must stay under the purchase order cap",
        posture="Track seats monthly against the change order trigger and reclaim seats held by disabled accounts before adding more",
        action="Review seats on disabled accounts and people holding two licenses before the next true-up",
        asks=[("Allow seat removals at the quarterly true-up", "The order form is silent on reductions", "Swap seats between tiers at no charge", "SAM"),
              ("Hold both seat rates for a second year", "Rates are fixed for the term only", "Cap the increase at 5 percent", "Procurement"),
              ("Raise the purchase order before the trigger", "A change order is needed at 90 percent of the cap", "Pause new seats until the change order is approved", "Procurement")],
        gaps=["Whether seats can be removed at the true-up. Look in: vendor (account director).",
              "Approved seat forecast to the term end; confirm with the owner. Look in: service owner."]),
    "Ironbark Endpoint": dict(
        table="Quote Q-50412 renews one year at $149,940.00, a 5 percent rise, the most the cap allows",
        posture="Decide before the notice date; the term renews by itself and the quote sits at the cap",
        action="Send the renewal decision to procurement before the notice date",
        asks=[("Bring the uplift under the cap", "Device count is unchanged and the cap is a ceiling, not a rate", "Accept 5 percent with the security report included", "Procurement"),
              ("Align the term with the identity product", "Both products are from one vendor and renew three weeks apart", "Keep separate terms", "SAM")],
        gaps=["Current device count. Look in: service owner (console export).",
              "Whether notice can be sent by email. Look in: legal (notice clause of the master agreement)."]),
    "Kestrel Backup": dict(
        table="No quote yet; the vendor gave a price by email only",
        posture="The 120 day notice period is the risk here: decide early or ask to shorten it at renewal",
        action="Enter the notice date on the tracker and ask the vendor for a formal quote",
        asks=[("Shorten the notice period to 60 days", "120 days is longer than any other contract in the portfolio", "90 days", "Legal"),
              ("Fold the facilities contract into this one", "A separate department contract runs alongside", "Co-term the two", "SAM")],
        gaps=["A signed quote for the coming term. Look in: vendor (renewals desk).",
              "The facilities team's own contract. Look in: service owner (facilities)."]),
    "Sablepoint HRIS": dict(
        table="Vendor estimate of $277,200.00 by phone, a 5 percent rise; nothing in writing yet",
        posture="Ask for the quote in writing and check the employee band before the notice window closes",
        action="Get the written quote and correct this year's figure on the tracker",
        asks=[("Price on actual headcount", "The band used is 4,001 to 4,500 and headcount is near the lower edge", "Hold the band for two years", "Service owner"),
              ("Extend the data export window", "Export after termination is limited to 30 days", "60 days", "Legal")],
        gaps=["Written renewal quote. Look in: vendor (renewals manager).",
              "Current headcount for the pricing band. Look in: service owner (people operations).",
              "The tracker shows $26,400.00 for this year, which looks like a typing slip; confirm with the owner. Look in: procurement file."]),
}


def brief_text(P, M: Matrix, vendor: str) -> str:
    title, _days = BRIEFS[vendor]
    t = P.by_title[title]
    story = BRIEF_STORY[title]
    d = brief_date(P, vendor)
    ids = M.ids[title]
    fy_brief = {"Quillstream Docs Enterprise": None, "Brightwater ERP Cloud": 436720.0, "Tessaly CRM": 251000.0,
                "Halcyon Observability": None, "Ostrava Assistant Enterprise": 403200.0, "Ironbark Endpoint": 149940.0,
                "Kestrel Backup": 91000.0, "Sablepoint HRIS": 277200.0}[title]
    gap = "[gap]"
    notes = {"Tessaly CRM": "Candidate figure with 40 added seats, not executed.", "Kestrel Backup": "Email price, non-binding.",
             "Sablepoint HRIS": "Vendor estimate by phone; written quote requested."}.get(title, story["action"] + ".")
    term = f"{io.long_date(t.start)} to {io.long_date(t.end)}"
    auto = (f"Auto-renew: Yes, for 12 months unless notice is given {t.notice_days} days before the term ends [{ids['src']}]"
            if t.auto_renew else f"Auto-renew: No, the term ends unless a new order is signed [{ids['src']}]")
    out = [
        f"# {vendor} / {title}: Renewal Brief", "",
        f"**Vendor / Title:** {vendor} / {title}. **Mode:** Renewal, tracker.",
        f"**As of:** {io.long_date(d)}. **ServiceNow Contract #:** {t.sn_number}.",
        f"**Current term:** {term}.",
        "**Sources:** vendor folder, renewals tracker, ServiceNow contract record, contract matrix.", "",
        "## 1. Bottom line",
        f"- Paying {io.money(t.annual)} a year under {ids['current']} [{ids['src']}]",
        f"- Term runs {term}" + (f"; non-renewal notice is due {io.long_date(t.notice_by)}" if t.notice_by else "; no notice is needed to let it end") + f" [{ids['src']}]",
        f"- On the table: {story['table']}",
        f"- Posture: {story['posture']}",
        f"- Next action: {story['action']}", "",
        "## 2. What we buy",
        f"{title} from {vendor}" + (f", bought through {t.reseller}" if t.reseller else ", bought direct") + f". The business owner sits in {t.category.lower()}.", "",
        "## 3. Commercial history",
    ]
    kids = sorted(t.children, key=lambda c: c["start"])
    for c in kids:
        if c["end"] <= t.end:
            out.append(f"- {io.long_date(c['start'])} to {io.long_date(c['end'])}: {io.money(c['cost'])}")
    out += ["", "## 4. Current term and pricing",
            f"- Instrument: {ids['current']}, executed, {term}",
            f"- Annual fee: {io.money(t.annual)}, billed annually in advance, net 30"]
    out += ["", "## 5. Renewal mechanics", f"- {auto}",
            "- A purchase order is required before the vendor invoices",
            f"- Tracker status on the brief date: {'purchase order issued' if t.kind == 'po' else 'open'}", "",
            "## 6. Protections and risks"]
    for c in M.cl:
        if c["agreement_id"] in ids.values():
            out.append(f"- {c['direction']}: {c['summary']} [{c['section_ref']}]")
    out += ["", "## 7. Market and leverage",
            "The vendor's renewal desk works to quarter ends; a decision made early leaves room to negotiate. Alternatives exist but a move would take more than one renewal cycle.", "",
            "## 8. Recommended asks", "| # | Ask | Argument and evidence | Fallback | Owner |", "|---|---|---|---|---|"]
    for n, (ask, arg, fb, owner) in enumerate(story["asks"], 1):
        out.append(f"| {n} | {ask} | {arg} | {fb} | {owner} |")
    out += ["", "## 9. Open gaps"]
    for n, g in enumerate(story["gaps"], 1):
        out.append(f"{n}. {g}")
    out += ["", "## 10. Tracker feed", "| Field | Value |", "|---|---|",
            f"| Contract # | {t.sn_number} |", f"| Title | {title} |",
            f"| Reseller | {t.reseller or 'Direct (no reseller)'} |",
            f"| Start | {t.start.isoformat()} |", f"| End | {t.end.isoformat()} |",
            f"| Service Owner | {t.owner or gap} |",
            f"| Notice Required for Non-renewal? | {'Yes' if t.notice_days else 'No'} |",
            f"| Non-renewal Notice By | {t.notice_by.isoformat() if t.notice_by else 'None in the contract'} |",
            f"| Previous $ | {io.money(t.sn_previous) if t.sn_previous else gap} |",
            f"| FY $ | {io.money(fy_brief) if fy_brief else gap} |",
            f"| Procurement Assignee | {t.assignee or gap} |",
            f"| Notes / Next Steps | {notes} |", ""]
    return "\n".join(out)


def write_briefs(P, M: Matrix, L: Library) -> list[str]:
    paths = []
    for i, vendor in enumerate(BRIEFS):
        d = brief_date(P, vendor)
        when = io.at(d, 16, 5 + i * 6)
        name = brief_name(P, vendor)
        folder = os.path.join(L.root, vendor)
        io.write_text(os.path.join(folder, name), brief_text(P, M, vendor), when)
        stem = name[:-3]
        io.write_text(os.path.join(folder, f"Log_{d.isoformat()}_{vendor.replace(' ', '_')}-Brief.md"),
                      f"# Brief run log\n\nFolder read: {vendor}\nDate: {d.isoformat()}\nFiles read, none skipped.\n", when)
        if i % 2 == 0:
            io.write_text(os.path.join(folder, stem + "_appendix.md"),
                          f"# {vendor}: appendix\n\nDocument list and the passages each figure in the brief was read from.\n", when)
        if i % 3 == 0:
            io.write_bytes(os.path.join(folder, stem + ".docx"), io.docx_bytes([f"{vendor} renewal brief", "Word copy of the brief."], when), when)
        paths.append(os.path.join(folder, name))
    return paths


# ---------------------------------------------------------------- knowledge notes
def write_notes(P, M: Matrix, folder: str) -> None:
    T = P.by_title
    as_of = P.day(-16)
    m = lambda d: f"{d.month}/{d.day}/{d.year}"  # noqa: E731
    rec = lambda n: m(P.day(-n))  # noqa: E731
    money = io.money0
    lines = [f"# {P.name} software portfolio notes", "", f"**As of:** {as_of.isoformat()}", "",
             "Working notes for each title the software asset management team looks after: where the renewal stands, what the contract says and what to check next. One block per title.", "",
             "## Titles", ""]

    def block(title: str, status: str, recorded: int, bullets: list[str], hint: str | None = None) -> None:
        head = f"### {title}" + (f" ({hint})" if hint else "") + f". {status}; last recorded {rec(max(recorded, 16))}"
        lines.extend([head] + [f"- {b}" for b in bullets] + [""])

    t = T["Quillstream Docs Enterprise"]
    block(t.title, f"Renewal due {m(t.end)}, seat review under way", 18,
          [f"Paying {money(t.annual)} in year three of a three-year order ({t.sn_number}).",
           "212 seats showed no sign-in for 90 days; the order form allows a lower count at renewal.",
           "Increase is capped at 4 percent a year for the same seat count.",
           "Open point G7: the data return exhibit to the master agreement is not on file."], hint="via Corvane Licensing")
    t = T["Brightwater ERP Cloud"]
    block(t.title, f"Renewal due {m(t.end)}, notice deadline {m(t.notice_by)}, two options quoted", 20,
          [f"Paying {money(t.annual)} a year ({t.sn_number}); quote Q-48213 offers one year at $436,720 or three years from $424,360.",
           "Auto-renews unless notice is given 30 days before the term ends.",
           "Sofia Marchetti is the vendor's renewals manager; Tomas Reyes owns the budget.",
           "Validated against the signed order form."])
    t = T["Tessaly CRM"]
    block(t.title, f"Renewal due {m(t.end)}, seat increase requested", 25,
          [f"Paying {money(t.annual)} for the current seat count ({t.sn_number}).",
           "Sales asked for 40 more seats; the $251,000 on the tracker is a Candidate figure until the budget owner confirms.",
           "Added seats are priced at list unless the reseller agrees the contracted rate.",
           "Hannah Lindqvist is the customer success manager; Rafael Dominguez handles the reseller side."], hint="via Corvane Licensing")
    t = T["Halcyon Observability"]
    block(t.title, f"Renewal due {m(t.end)}, overage under review", 19,
          [f"Paying {money(t.annual)} a year ({t.sn_number}); log volume ran over plan in two months.",
           "Overage is billed at 1.5 times the plan rate; unused volume rolls over within the year.",
           "Bram de Vries offered a sizing review before the renewal quote.",
           "Watch the quote expiry once it arrives."])
    t = T["Ostrava Assistant Enterprise"]
    block(t.title, f"Term {m(t.start)} to {m(t.end)}, purchase order issued", 30,
          ["1,100 Standard seats at $24/month and 120 Premium seats at $60/month were invoiced upfront: $403,200.",
           f"Spending cap {money(P.seat['spending_cap'])}; a change order is needed at 90 percent.",
           "Seats added during the term are billed pro rata to the term end.",
           "Yuki Tanabe is the account director; Amara Diallo owns the service."])
    t = T["Ironbark Endpoint"]
    block(t.title, f"Renewal due {m(t.end)}, notice deadline {m(t.notice_by)}", 17,
          [f"Paying {money(t.annual)} a year ({t.sn_number}); quote Q-50412 is at the 5 percent cap.",
           "Auto-renews unless notice is given 60 days before the term ends.",
           "Joon-ho Park owns the service."])
    t = T["Kestrel Backup"]
    block(t.title, f"Renewal due {m(t.end)}, notice deadline {m(t.notice_by)}", 22,
          [f"Paying {money(t.annual)} a year ({t.sn_number}) through the reseller.",
           "Notice period is 120 days, the longest in the portfolio.",
           "The facilities team holds its own contract for the same product (memory of a 2024 purchase, not yet found on file)."],
          hint="via Meridian Stack Partners")
    t = T["Sablepoint HRIS"]
    block(t.title, f"Renewal due {m(t.end)}, notice deadline {m(t.notice_by)}", 16,
          [f"Paying {money(t.annual)} a year ({t.sn_number}); the vendor estimate for next year is $277,200.",
           "The tracker shows $26,400 for this year: a conflict with every other source, likely a typing slip.",
           "Renewal uplift is limited to 5 percent."])
    t = T["Wrenfield ITSM"]
    block(t.title, f"Term ended {m(t.end)}, renewal stalled on the security addendum", 16,
          [f"Was paying {money(t.annual)} a year ({t.sn_number}).",
           "The vendor extended access for 45 days while counsel reviews the addendum.",
           "Elena Brandt has the addendum; Ingrid Solheim owns the service."])
    t = T["Quillstream Sign"]
    block(t.title, f"Renewed, purchase order issued for the new term", 40,
          [f"New term costs $28,900 ({t.po}).", "Same reseller terms as the documents product."])
    t = T["Pennant BI Server"]
    block(t.title, f"Renewal due {m(t.end)}", 28,
          [f"Paying {money(t.annual)} a year ({t.sn_number}).",
           "The finance team bought its own server licence on separate dates; open point G8 is whether to fold it in."])
    t = T["Marrowstone Pipelines"]
    block(t.title, f"Renewal due {m(t.end)}, scope growing", 21,
          ["Last year covered 10 connectors for $18,600; this year's figure of $61,200 covers 40 connectors.",
           "Not a like-for-like price change."])
    t = T["Tamarind Compute"]
    block(t.title, f"Renewal due {m(t.end)}, quote in hand", 18,
          [f"Committed spend {money(t.annual)} a year ({t.sn_number}); quote Q-49955 raises the commitment to $166,300.",
           "Unused commitment is forfeited at the end of each year."])
    t = T["Mossgate Code Hosting"]
    block(t.title, f"Renewal due {m(t.end)}", 33,
          [f"Paying {money(t.annual)} a year ({t.sn_number}).", "Quote Q-47208 was Pending with the vendor when last recorded."])
    lapsed = next(x for x in P.titles if x.kind == "open" and x.title not in FIXED and -15 < (x.end - P.today).days < 0)
    block(lapsed.title, f"Renewal due {m(lapsed.end)}, decision with the owner", 17,
          [f"Paying {money(lapsed.annual)} a year." + (f" ({lapsed.sn_number})" if lapsed.sn_number else ""),
           "The owner was weighing whether to keep the service."])
    small = [T[n] for n in ("Runehall Password Manager", "Thornbury Reference Manager", "Starling Transcription", "Lowmoor Whiteboard")]
    lines.append(f"### Smaller items. Reviewed together once a quarter; last recorded {rec(24)}")
    for s in small:
        how = "paid by purchasing card" if s.card else f"renewal due {m(s.end)}"
        lines.append(f"- **{s.title}.** About {money(s.annual)} a year, {how}.")
    lines.append("")
    io.write_text(os.path.join(folder, "Portfolio_Notes.md"), "\n".join(lines), io.at(as_of, 14, 20))

    core = [f"# {P.name} software asset management: core notes", "", f"**As of:** {as_of.isoformat()}", "",
            "## 1. Purpose", "",
            "How the software asset management practice works: the rules it follows, who does what, where the records live and what is still unknown.", "",
            "## 2. How the year runs", "",
            f"The fiscal year starts in month {P.fy_month}. Renewals are worked from the tracker, 120 days ahead of each term end. Purchase orders are raised after the service owner confirms the renewal.", "",
            "## 3. Doctrine", "",
            "- **Read the contract first.** D1: a date or a price is not entered on the tracker until it has been read from a signed document.",
            "- **Notice dates beat end dates.** D2: where a contract renews by itself, the notice date is the real deadline.",
            "- **One title, one row.** D3: a department's own contract for the same product gets its own row, tagged with the department.",
            "- **Quotes expire.** D4: a quote is tracked with its expiry date and dropped once it lapses.",
            "- **Estimates are labelled.** D5: a current-year figure without a signed order is marked as a candidate.",
            "- **ServiceNow follows the purchase order.** D6: the contract record is updated in the same week the purchase order is issued.",
            "- **Seats are counted monthly.** D7: seat licences are reconciled against the directory export every month.",
            "- **Keep the paper.** D8: every executed document goes into the vendor folder under its vendor name.", "",
            "## 4. People and roles", "", "| Person | Role |", "|---|---|"]
    for p in P.people:
        role = p["role"] if p["side"] == "internal" else f"{p['role']}, {p['org']}"
        core.append(f"| {p['name']} | {role} |")
    core += ["", "## 5. Systems and sources", "",
             "The renewals tracker workbook, the ServiceNow contract export, the vendor folder library, the contract matrix and the directory group export for seat licences.", "",
             "## 6. Open gaps", "",
             "- **G1:** No single list of department-owned software contracts exists; three are known so far.",
             "- **G2 to G3:** Reseller margins are not visible on quotes from two of the three resellers.",
             "- **G4:** Titles paid by purchasing card are entered on the tracker only when someone reports them.",
             "- **G5:** ServiceNow contract records are sometimes updated weeks after the purchase order.",
             "- **G6:** No agreed rule for when a multi-year option is worth taking.",
             "- **Watch: seat growth on the AI assistant:** added seats are billed pro rata and count toward the purchase order cap.", ""]
    io.write_text(os.path.join(folder, "Core_Notes.md"), "\n".join(core), io.at(as_of, 14, 35))


# ---------------------------------------------------------------- review registers
def write_registers(P, M: Matrix, L: Library, folder: str, archive_root: str) -> dict:
    T = P.by_title
    A = Library(P, archive_root)
    as_of = P.day(-200)
    generated = P.day(-8)
    docs, checks, gaps, adds, insights, folders = [], [], [], [], [], []

    def cite(vendor: str, name: str, day: dt.date, quote: str, lines: list[str] | None = None, page: int = 1,
             verified: str = "upheld") -> dict:
        path = A.doc(vendor, name, min(day, as_of), (lines or []) + [quote])
        return {"doc_id": f"{vendor}/{name}", "quote": quote, "page": page, "verified": verified,
                "rel": f"{vendor}/{name}", "path": path, "file_name": name, "folder": vendor, "_links": {"document": path}}

    def document(t, doc_type: str, start, end, amount, executed: str = "yes", auto: str = "no", notice=None, n: int = 0) -> dict:
        name = f"{t.title} {doc_type} {start.year}.pdf" if start else f"{t.title} {doc_type}.pdf"
        quote = f"Subscription term {io.long_date(start)} through {io.long_date(end)}" if start and end else f"{t.title} {doc_type}"
        rec = {"entity_id": t.entity_id, "vendor": t.vendor, "product": t.title, "doc_type": doc_type,
               "title": f"{t.title} {doc_type}", "executed": executed, "effective_date": (start - dt.timedelta(days=10)).isoformat() if start else None,
               "start_date": start.isoformat() if start else None, "end_date": end.isoformat() if end else None,
               "auto_renew": auto, "notice_days": notice, "total_amount": amount, "annual_amount": amount,
               "amount_basis": "Annual fee on the order form" if amount else "No amounts",
               **cite(t.vendor, name, (start or as_of) - dt.timedelta(days=10), quote,
                      [f"Annual fee: {io.money(amount)}" if amount else "No fees stated"])}
        docs.append(rec)
        return rec

    def check(t, field: str, dash, ext, verdict: str, d: dict, note: str, verified: str = "upheld") -> None:
        checks.append({"entity_id": t.entity_id, "field": field, "dashboard_value": dash, "ext_value": ext, "verdict": verdict,
                       "note": note, **{k: d[k] for k in ("doc_id", "quote", "page", "rel", "path", "file_name", "folder", "_links")},
                       "verified": verified})

    def old_term(t, k: int) -> tuple[dt.date, dt.date, float]:
        """The term k years before the one ending on the tracker's End Date (dates and cost)."""
        end = io.add_months(t.end, -12 * k)
        start = io.add_months(t.end, -12 * (k + 1)) + ONE
        kid = next((c for c in t.children if c["end"] == end), None)
        return start, end, kid["cost"] if kid else round(t.annual / (1.04 ** k) / 10) * 10.0

    free = [t for t in P.titles if t.title not in FIXED and t.hist >= 3]
    days = lambda t: (t.end - P.today).days  # noqa: E731
    soon = [t for t in free if t.kind == "open" and 0 < days(t) <= 115]
    later = [t for t in free if t.kind == "open" and days(t) > 185]
    done = [t for t in free if t.kind == "po"]
    lapsed = [t for t in free if t.kind == "open" and days(t) < 0]
    no_date = [t for t in P.titles if t.notice_required == "Yes" and t.notice_by is None and t.is_open]

    # confirmations on well documented titles
    for name in ("Quillstream Docs Enterprise", "Brightwater ERP Cloud", "Tessaly CRM", "Ironbark Endpoint", "Sablepoint HRIS",
                 "Kestrel Backup", "Northgate Expense"):
        t = T[name]
        k = 0 if io.add_months(t.end, -12) + ONE < as_of - dt.timedelta(days=20) else 1
        s, e, c = old_term(t, k)
        d = document(t, "order form", s, e, c, auto="yes" if t.auto_renew else "no", notice=t.notice_days)
        if k == 0:
            check(t, "end_date", t.end.isoformat(), e.isoformat(), "confirms", d, "Term end agrees with the order form.")
        check(t, "annual_amount", io.money(c), io.money(c), "confirms", d, "The fee matches the order form.")
        if t.auto_renew:
            check(t, "auto_renew", "Yes", "Yes", "confirms", d, "Renewal wording is the same in the order form.")
        if t.reseller:
            check(t, "reseller", t.reseller, t.reseller, "confirms", d, "The reseller is named on the order form.")
        s2, e2, c2 = old_term(t, k + 1)
        document(t, "renewal", s2, e2, c2)
    # the contract says something else
    t = soon[0]
    s, e, c = old_term(t, 0)
    d = document(t, "order form", s, e + dt.timedelta(days=30), c)
    check(t, "end_date", t.end.isoformat(), (t.end + dt.timedelta(days=30)).isoformat(), "contradicts", d,
          "The order form ends a month later than the tracker.")
    t = soon[1]
    s, e, c = old_term(t, 0)
    d = document(t, "order form", s, e, round(c * 1.18 / 10) * 10.0)
    check(t, "annual_amount", io.money(c), io.money(round(c * 1.18 / 10) * 10.0), "contradicts", d,
          "The order form carries a higher annual fee than ServiceNow.", verified="corrected")
    t = done[2]
    s, e, c = old_term(t, 0)
    d = document(t, "order form", s, e, round(c * 0.9 / 10) * 10.0)
    check(t, "annual_amount", io.money(c), io.money(round(c * 0.9 / 10) * 10.0), "contradicts", d,
          "The executed order form is lower than the figure recorded for last year.")
    t = later[0]
    s, e, c = old_term(t, 0)
    d = document(t, "agreement", s, e, c, auto="yes", notice=45)
    check(t, "auto_renew", "No", "Yes, 45 days notice", "contradicts", d, "The agreement renews by itself; the tracker says no notice is needed.",
          verified="found by checker")
    # newer terms on file than the tracker shows
    for t in lapsed[:2]:
        s, e = t.end + ONE, io.add_months(t.end, 12)
        d = document(t, "renewal", s, e, round(t.annual * 1.04 / 10) * 10.0)
        check(t, "end_date", t.end.isoformat(), e.isoformat(), "newer_info", d, "A signed renewal for the following term is in the archived folder.")
    t = later[1]
    d = document(t, "amendment", t.start, io.add_months(t.end, 12), t.annual)
    check(t, "end_date", t.end.isoformat(), io.add_months(t.end, 12).isoformat(), "newer_info", d,
          "An amendment extends the term by a year.", verified="reviewer only")
    # blanks the files fill
    for t in no_date[:2]:
        s, e, c = old_term(t, 0)
        d = document(t, "order form", s, e, c, auto="yes", notice=60)
        check(t, "notice", None, f"60 days before the term ends ({(t.end - dt.timedelta(days=60)).isoformat()})", "fills_gap", d,
              "The order form gives the notice period the tracker is missing.")
    blank = [t for t in free if t.reseller_cell is None][:2]
    for t in blank:
        s, e, c = old_term(t, 1)
        d = document(t, "order form", s, e, c)
        check(t, "reseller", None, "Direct with the vendor", "fills_gap", d, "No reseller appears on the order form.")
    t = later[2]
    s, e, c = old_term(t, 1)
    d = document(t, "order form", s, e, c)
    check(t, "auto_renew", None, "No", "fills_gap", d, "Fixed term with no renewal clause.")
    # older documents that add nothing new
    for t in done[3:5]:
        s, e, c = old_term(t, 2)
        d = document(t, "order form", s, e, c)
        check(t, "annual_amount", io.money(t.annual), io.money(c), "older_info", d, "An earlier term at a lower fee.")
    # quotes and correspondence that were read but are not contracts
    for t in (T["Halcyon Observability"], T["Mossgate Code Hosting"]):
        s, e, c = old_term(t, 1)
        document(t, "quote", s, e, round(c * 1.05 / 10) * 10.0, executed="no")
    document(T["Wrenfield ITSM"], "data/privacy", None, None, None, executed="unknown")

    # matrix gaps the archive answers
    def answer(title: str, key: str, text: str, resolution: str, confidence: str, name: str, quote: str) -> None:
        t = T[title]
        aid = M.ids[title][key]
        gaps.append({"agreement_id": aid, "gap": text, "resolution": resolution, "confidence": confidence,
                     **cite(t.vendor, name, as_of - dt.timedelta(days=400), quote)})

    answer("Quillstream Docs Enterprise", "msa", "Data return terms at exit are referenced but the exhibit is missing.",
           "Exhibit C is in the archived folder: data is returned within 30 days in a standard format.", "high",
           "MSA Exhibit C data return.pdf", "Vendor shall return Customer Data within thirty (30) days of termination")
    answer("Brightwater ERP Cloud", "current", "Module list on the order form does not match the invoice line for analytics.",
           "An earlier order form shows analytics as an included module at no charge.", "medium",
           "Brightwater ERP Cloud module schedule.pdf", "Analytics module included at no additional fee")
    answer("Sablepoint HRIS", "current", "Employee band used for pricing (4,001 to 4,500) should be checked against headcount.",
           "The pricing schedule lets the band be reset once a year on request.", "low",
           "Sablepoint HRIS pricing schedule.pdf", "Customer may request one band adjustment per contract year")

    # contracts in the archive that the tracker does not carry
    def addition(vendor: str, product: str, status: str, end: dt.date | None, amount, auto: str, scope: str = "software",
                 why: str = "No tracker row and no ServiceNow contract with this name.", notice=None, hint: str = "") -> None:
        start = io.add_months(end, -12) + ONE if end else None
        name = f"{product} order form.pdf"
        quote = f"{product}: term through {io.long_date(end)}" if end else f"{product} order form"
        adds.append({"vendor": vendor, "product": product, "suggested_name": product, "scope": scope, "why_not_tracked": why,
                     "status_guess": status, "latest_start": start.isoformat() if start else None,
                     "latest_end": end.isoformat() if end else None, "annual_amount": amount, "auto_renew": auto,
                     "notice_days": notice, "owner_hint": hint, **cite(vendor, name, as_of - dt.timedelta(days=60), quote)})

    addition("Welkin Sky", "Welkin Virtual Desktops", "active", P.day(155), 58400.0, "yes", notice=60, hint="Infrastructure team")
    addition("Glasswing Labs", "Glasswing Forms", "likely-active", P.day(96), 9200.0, "no", hint="Research operations")
    addition("Driftline", "Driftline Route Planner", "unknown", P.day(240), 31500.0, "unknown", hint="Field operations")
    addition("Wrenfield Systems", "Wrenfield Implementation Services", "active", P.day(60), 42000.0, "no", scope="it-services",
             why="A services engagement, not a software subscription.")
    addition("Hollowell Print", "Hollowell Scan Station", "expired", P.day(-420), 3900.0, "no")
    addition("Emberwick", "Emberwick Webinar", "ended", P.day(-260), 7800.0, "no", why="Cancelled by the marketing team.")
    addition("Aldertree", "Aldertree Knowledge Base", "active", T["Aldertree Knowledge Base"].end, T["Aldertree Knowledge Base"].annual, "no",
             why="Filed under an older product name.")

    # renewal-time facts
    def insight(title: str, kind: str, text: str, name: str, quote: str) -> None:
        t = T[title]
        insights.append({"entity_id": t.entity_id, "vendor": t.vendor, "kind": kind, "text": text,
                         **cite(t.vendor, name, as_of - dt.timedelta(days=150), quote)})

    insight("Brightwater ERP Cloud", "uplift_cap", "Earlier order forms carried the same 6 percent cap, so it has held through two renewals.",
            "Brightwater ERP Cloud order form 2023.pdf", "annual increase shall not exceed six percent (6%)")
    insight("Brightwater ERP Cloud", "pricing_history", "The fee rose 4 to 5 percent at each of the last three renewals.",
            "Brightwater ERP Cloud renewal history.pdf", "Renewal fee schedule by contract year")
    insight("Tessaly CRM", "negotiation", "At the last renewal the reseller matched the contracted rate for added seats when asked.",
            "Tessaly CRM reseller email.txt", "we can honour the contracted per-seat rate for the additional licences")
    insight("Quillstream Docs Enterprise", "savings", "A seat reduction of 10 percent was accepted at the 2023 renewal without a rate change.",
            "Quillstream Docs Enterprise renewal 2023.pdf", "Licensed seats reduced from 1,600 to 1,450")
    insight("Halcyon Observability", "risk", "The overage rate was 1.25 times plan until the current order form raised it to 1.5.",
            "Halcyon Observability order form 2024.pdf", "Overage: 1.25x the Plan Rate")
    insight("Ironbark Endpoint", "renewal_terms", "Notice may be sent by email to the address in the order form.",
            "Ironbark Endpoint order form 2024.pdf", "Notices may be delivered by email to the addresses set out above")
    insight("Kestrel Backup", "termination", "The 120 day notice period first appeared in the 2023 order form; before that it was 60 days.",
            "Kestrel Backup order form 2022.pdf", "sixty (60) days prior written notice")
    insight("Sablepoint HRIS", "scope", "The learning module was split into its own product in 2024 and is priced separately.",
            "Sablepoint HRIS amendment 2024.pdf", "Learning module removed from this Order")
    insight("Pennant BI Server", "relationship", "The finance licence was bought by the finance team on its own order in 2024.",
            "Pennant BI Server finance order 2024.pdf", "Bill to: Finance department")
    insight("Marrowstone Warehouse", "pricing_history", "Committed credits doubled in 2024; the unit rate fell by 12 percent.",
            "Marrowstone Warehouse order form 2024.pdf", "Committed Credits: 2x prior term")
    insight("Wrenfield ITSM", "risk", "The security addendum was also late at the previous renewal and delayed the order by six weeks.",
            "Wrenfield ITSM correspondence 2025.txt", "addendum still with your legal team")
    insight("Tamarind Compute", "savings", "A three-year commitment was offered at 9 percent below the one-year rate in 2024 and declined.",
            "Tamarind Compute proposal 2024.pdf", "Three-year commitment discount: 9%")
    insight("Mossgate Code Hosting", "renewal_terms", "Seats can be reduced by 10 percent at each renewal.",
            "Mossgate Code Hosting order form 2024.pdf", "Customer may reduce Seats by up to ten percent (10%) at renewal")
    insight("Feldspar Contract Vault", "uplift_cap", "No cap on increases appears in any Feldspar document on file.",
            "Feldspar Contract Vault order form 2023.pdf", "Fees for any Renewal Term at then-current rates")

    # folders reviewed
    seen: dict[str, list[str]] = {}
    for r in docs + insights:
        seen.setdefault(r["vendor"], [])
        name = r.get("product") or next((t.title for t in P.titles if t.entity_id == r.get("entity_id")), None)
        if name and name not in seen[r["vendor"]]:
            seen[r["vendor"]].append(name)
    for vendor, names in seen.items():
        n = sum(1 for k in A.made if k.startswith(vendor + "/"))
        folders.append({"group": vendor, "scope": "software", "maps_to": names, "vendor": vendor, "docs_read": n,
                        "summary": f"{n} document(s) read; covers {', '.join(names[:3])}."})
    for a in adds:
        if a["vendor"] not in seen:
            folders.append({"group": a["vendor"], "scope": a["scope"], "maps_to": [], "vendor": a["vendor"], "docs_read": 1,
                            "summary": f"One order form for {a['product']}, which is not on the tracker."})
            seen[a["vendor"]] = []
    A.doc("Old tender files", "Tender summary 2021.md", as_of - dt.timedelta(days=900), ["Summary of a past tender."])
    folders.append({"group": "Old tender files", "scope": "reference", "maps_to": [], "vendor": "", "docs_read": 1,
                    "summary": "Reference material from a past tender; no contract terms."})
    os.makedirs(os.path.join(archive_root, "Unsorted scans"), exist_ok=True)
    folders.append({"group": "Unsorted scans", "scope": "empty", "maps_to": [], "vendor": "", "docs_read": 0, "summary": "Empty folder."})

    register = {
        "generated": generated.isoformat(),
        "collection": {"id": "archive", "label": "Archived vendor folders", "short": "Archive", "root": P.ref(os.path.basename(archive_root)),
                       "as_of": as_of.isoformat(), "as_of_basis": "newest file in the archived folders",
                       "files": len(A.made), "folders_reviewed": len(folders)},
        "folders": folders, "documents": docs, "checks": checks, "gaps": gaps, "additions": adds, "insights": insights,
    }
    _write_json(os.path.join(folder, "file_review_archive.json"), register, generated)

    # ---- annual prices checked against the documents in the vendor library
    cur = P.fy
    items = []
    price_titles = [name for _v, name in MATRIX_TITLES] + ["Northgate Expense", "Marrowstone Pipelines"] + \
        [t.title for t in free if t.children and t.vendor not in L.no_paper][:13]
    edited = [t for t in P.titles if t.flags.get("previous_edited")]
    for t in edited:
        if t.title not in price_titles:
            price_titles.append(t.title)
    for name in price_titles:
        t = T[name]
        points = []
        for c in sorted(t.children, key=lambda c: c["start"])[-3:]:
            if c["start"] > P.today:
                continue
            is_matrix = name in M.ids
            rel = (M.ids[name]["src"] if is_matrix and c["end"] == t.end else f"Archive/{order_form_name(c['start'])}")
            path = L.doc(t.vendor, rel, c["start"] - dt.timedelta(days=12), _doc_lines(t, "Order form", c["start"], c["end"], c["cost"]))
            points.append({"fiscal_year": io.fy_label(io.fy_of(c["start"] + (c["end"] - c["start"]) / 2, P.fy_month)),
                           "period_start": c["start"].isoformat(), "period_end": c["end"].isoformat(), "annual_amount": c["cost"],
                           "basis": "Annual fee on the executed order form", "executed": "yes", "path": path, "page": 2,
                           "quote": f"Annual fee: {io.money(c['cost'])}"})
        item = {"entity_id": t.entity_id, "title": t.title, "previous_check": "matches", "current_check": "no documentation",
                "corrected_previous": None, "corrected_current": None, "scope_note": None,
                "notes": "Previous $ agrees with the order forms on file."}
        if t.flags.get("previous_edited"):
            item.update(previous_check="wrong", corrected_previous=t.sn_previous,
                        notes="Previous $ on the tracker was typed over; the order forms give the corrected figure.")
        elif t.previous is None:
            item.update(previous_check="no documentation", notes="Previous $ is blank on the tracker.")
        if t.kind == "po" and t.fy:
            item["current_check"] = "matches"
        items.append(item)
        item["points"] = points
    by = {i["title"]: i for i in items}
    by["Sablepoint HRIS"].update(current_check="wrong", corrected_current=277200.0,
                                 notes="This year's figure on the tracker is a tenth of the vendor estimate; corrected from the renewal estimate.")
    by["Tessaly CRM"].update(current_check="not like-for-like", scope_note="This year's figure includes 40 added seats.")
    by["Pennant BI Server"].update(previous_check="not like-for-like", current_check="wrong", corrected_current=T["Pennant BI Server"].annual,
                                   scope_note="The tracker figure adds the finance team's own licence to the central agreement.")
    by["Brightwater ERP Cloud"]["current_check"] = "matches"
    by["Ironbark Endpoint"]["current_check"] = "matches"
    mp = T["Marrowstone Pipelines"]
    inv = L.doc(mp.vendor, f"Annual invoice {P.label(cur - 1)}.pdf", io.fy_bounds(cur - 1, P.fy_month)[0] + dt.timedelta(days=20),
                _doc_lines(mp, "Invoice", None, None, 18600.0, ["10 connectors."]))
    by["Marrowstone Pipelines"].update(
        scope_note="Last year's invoice covers 10 connectors; this year's tracker figure covers 40.",
        notes="The two figures are not the same scope.",
        points=[{"fiscal_year": P.label(cur - 1), "period_start": io.fy_bounds(cur - 1, P.fy_month)[0].isoformat(),
                 "period_end": io.fy_bounds(cur - 1, P.fy_month)[1].isoformat(), "annual_amount": 18600.0,
                 "basis": "Annual invoice, 10 connectors", "executed": "yes", "path": inv, "page": 1,
                 "quote": "Annual fee: $18,600.00"}])
    _write_json(os.path.join(folder, "price_points.json"), {"generated": generated.isoformat(), "items": items}, generated)

    # ---- older years from the archived folders
    old_items = []
    for t in [x for x in P.titles if x.hist >= 4 and x.children][:20]:
        pts = []
        cost = min(c["cost"] for c in t.children)
        for k in range(t.hist, t.hist + 3):
            end = io.add_months(t.end, -12 * k)
            start = io.add_months(t.end, -12 * (k + 1)) + ONE
            cost = round(cost / 1.045 / 10) * 10.0
            name = f"{t.title} order form {start.year}.pdf"
            path = A.doc(t.vendor, name, start - dt.timedelta(days=10), _doc_lines(t, "Order form", start, end, cost))
            pts.append({"fiscal_year": io.fy_label(io.fy_of(start + (end - start) / 2, P.fy_month)), "period_start": start.isoformat(),
                        "period_end": end.isoformat(), "annual_amount": cost, "basis": "Annual fee on an archived order form",
                        "executed": "yes", "doc_type": "order form", "path": path, "file_date": (start - dt.timedelta(days=10)).isoformat(),
                        "quote": f"Annual fee: {io.money(cost)}"})
        old_items.append({"entity_id": t.entity_id, "title": t.title, "scope_note": None, "source": "Archived vendor folders", "points": pts})
    _write_json(os.path.join(folder, "price_points_archive.json"), {"generated": as_of.isoformat(), "items": old_items}, generated)
    return {"documents": len(docs), "checks": len(checks), "gaps": len(gaps), "additions": len(adds), "insights": len(insights),
            "folders": len(folders), "price_items": len(items), "archive_price_items": len(old_items), "archive_files": len(A.made)}


def _write_json(path: str, doc: dict, day: dt.date) -> None:
    io.write_text(path, json.dumps(doc, indent=1, ensure_ascii=True) + "\n", io.at(day, 10, 45))
