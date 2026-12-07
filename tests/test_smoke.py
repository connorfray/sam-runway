"""Smoke suite: generate the demo, run the loaders and the model in-process, and check the business rules.

    .venv\\Scripts\\python.exe -m pytest -q        (from the app folder; needs openpyxl and pytest)
"""
from __future__ import annotations

import datetime as dt
import glob
import hashlib
import json
import os

import openpyxl

from conftest import APP_DIR, SEED, TODAY

EXPECTED_DATASETS = [
    "renewals", "sn", "sn_children", "matrix.agreements", "matrix.pricing_lines", "matrix.clauses", "matrix.deadlines",
    "matrix.open_gaps", "matrix.runs", "matrix.paid_history", "matrix.titles", "vendors", "vendors.files", "briefs",
    "briefs.gaps", "briefs.asks", "knowledge.titles", "knowledge.gaps", "knowledge.doctrine", "files", "files.folders",
    "files.documents", "files.checks", "files.gaps", "files.additions", "files.insights", "prices", "prices.points",
    "prices_archive", "prices_archive.points", "sweep.updated_rows", "sweep.open_gaps", "ai_seats", "entities", "events",
    "quality", "portfolio_summary", "price_history", "sn_spend", "sn_fy_spend", "sn_title_spend", "changes",
]


def metric(run, name):
    return next(r["value"] for r in run.datasets["portfolio_summary"] if r["metric"] == name)


# ---------------------------------------------------------------- loading
def test_every_source_loads_fresh(run):
    assert len(run.statuses) == 12
    for s in run.statuses:
        assert s["status"] == "ok", (s["id"], s["error"])
        assert not s["cached"] and s["error"] is None
        assert s["as_of"], s["id"]
    # the tracker and the exports are dated the day the demo was generated for
    as_of = {s["id"]: s["as_of"] for s in run.statuses}
    assert as_of["renewals"] == as_of["sn"] == as_of["ai_seats"] == TODAY


def test_key_datasets_are_not_empty(run):
    empty = [name for name in EXPECTED_DATASETS if not run.datasets.get(name)]
    assert not empty, empty


def test_titles_link_across_sources(run):
    links = run.info["links"]
    n = links["renewals"]
    assert 60 <= n <= 90
    assert links["renewals_linked_to_folder"] == n
    assert links["renewals_linked_to_sn"] >= 0.9 * n
    assert links["renewals_linked_to_matrix"] >= 12
    assert links["renewals_linked_to_knowledge"] >= 12
    assert not links["unlinked_matrix_titles"] and not links["unlinked_briefs"] and not links["unlinked_knowledge_titles"]
    assert not links["ambiguous_links"]
    ids = {e["id"] for e in run.datasets["entities"]}
    # the shipped notes are keyed to these titles
    notes = json.load(open(os.path.join(APP_DIR, "config", "annotations.json"), encoding="utf-8"))
    assert set(notes["items"]) <= ids
    # register findings name entities that exist
    for name in ("files.checks", "files.documents", "prices", "prices_archive"):
        missing = {r["entity_id"] for r in run.datasets[name] if r.get("entity_id")} - ids
        assert not missing, (name, missing)


def test_tracker_workbook_layout(demo, today):
    """The tracker is also read by a sibling product: file name, sheet and column order are a contract."""
    import _demo_core as core

    from server import util

    fy = util.fy_label(util.current_fiscal_year(TODAY, 7))     # the label of the fiscal year the fixed day falls in
    files = glob.glob(os.path.join(demo.out, "tracker", "FY* Renewals Tracker_*.xlsx"))
    assert [os.path.basename(f) for f in files] == [f"{fy} Renewals Tracker_{today.month}.{today.day}.{today.year % 100}.xlsx"]
    wb = openpyxl.load_workbook(files[0], read_only=True)
    assert wb.sheetnames == ["Renewals", "Dashboard", "PO History"]
    header = [c for c in next(wb["Renewals"].iter_rows(min_row=1, max_row=1, values_only=True))]
    assert header == core.tracker_headers(fy) and f"{fy} $" in header
    assert header[9] == "Notice Required for Non-renewal?" and header[10] == "Non-renewal Notice By"   # columns J and K
    wb.close()


# ---------------------------------------------------------------- (a) status windows and date status
def test_tracker_status_windows(run, today):
    from server.loaders.renewals_sheet import status_for

    day = lambda n: (today + dt.timedelta(days=n)).isoformat()  # noqa: E731
    assert status_for("Yes", day(-400), today) == "PO Issued"
    assert status_for("Not Renewing", day(5), today) == "Not Renewing"
    assert status_for("REQ in Progress", day(-5), today) == "REQ in Progress"
    assert status_for(None, None, today) == "No end date"
    assert status_for(None, day(-1), today) == "Overdue / Lapsed"
    assert status_for(None, day(0), today) == "Within 30 days"
    for edge in (30, 60, 90, 120, 180):
        assert status_for(None, day(edge), today) == f"Within {edge} days"
    for inside, label in ((31, 60), (61, 90), (91, 120), (121, 180)):
        assert status_for(None, day(inside), today) == f"Within {label} days"
    assert status_for("No", day(181), today) == "Beyond 180 days"
    # every loaded row carries the status the rule gives, and the demo covers every window
    rows = run.datasets["renewals"]
    for r in rows:
        assert r["status"] == status_for(r["po_issued"], r["end_date"], today), r["title"]
    seen = {r["status"] for r in rows}
    assert seen >= {"PO Issued", "REQ in Progress", "Not Renewing", "Overdue / Lapsed", "Within 30 days", "Within 60 days",
                    "Within 90 days", "Within 120 days", "Within 180 days", "Beyond 180 days"}


def test_passed_dates_confirm_or_overdue(run):
    """A past date on or after its source's as-of day is "confirm" (nobody has recorded the outcome); a date
    before the as-of day was already past when the source was last updated ("overdue")."""
    def status(date: str, as_of: str | None) -> str | None:
        if date >= TODAY:
            return None
        return "confirm" if not as_of or date >= as_of else "overdue"

    events = [e for e in run.datasets["events"] if e["status"] != "Done"]
    confirm = [e for e in events if status(e["date"], e.get("as_of")) == "confirm"]
    overdue = [e for e in events if status(e["date"], e.get("as_of")) == "overdue"]
    assert metric(run, "events_passed_since_as_of") == len(confirm)
    assert confirm and overdue
    # the tracker is dated today, so its lapsed rows were already past at the last update
    assert all(e["source"] != "renewals" for e in confirm)
    assert any(e["source"] == "renewals" and e["type"] == "term end" for e in overdue)
    # the matrix was last run a few days ago; one payment date has passed since
    assert any(e["source"] == "matrix.deadlines" and e["type"] == "payment due" for e in confirm)
    finding = [q for q in run.datasets["quality"] if q["category"] == "Events to confirm"]
    assert len(finding) == 1 and finding[0]["message"].startswith(f"{len(confirm)} dated obligation")


# ---------------------------------------------------------------- (b) fiscal-year proration by days
def test_fy_split_prorates_by_days():
    from server import util

    # the docstring example: 36,500 over 365 days from August 31, fiscal year starting in July
    out = util.fy_split("2026-08-31", "2027-08-30", 36500, 7)
    assert out == {2027: 30400.0, 2028: 6100.0}
    days_first = (dt.date(2027, 6, 30) - dt.date(2026, 8, 31)).days + 1
    days_second = (dt.date(2027, 8, 30) - dt.date(2027, 7, 1)).days + 1
    assert (days_first, days_second) == (304, 61)
    assert out[2027] == 100 * days_first and out[2028] == 100 * days_second
    # shares always add up to the cost, a calendar fiscal year keeps a calendar term whole, bad input is empty
    odd = util.fy_split("2025-11-17", "2028-03-02", 100000.01, 7)
    assert round(sum(odd.values()), 2) == 100000.01 and sorted(odd) == [2026, 2027, 2028]
    assert util.fy_split("2026-01-01", "2026-12-31", 1200, 1) == {2026: 1200.0}
    assert util.fy_split("2027-01-01", "2026-12-31", 1200, 7) == {}
    assert util.fy_split("2026-01-01", "2026-12-31", None, 7) == {}


def test_sn_spend_matches_tracker_previous(run):
    """Last fiscal year's ServiceNow spend is the Previous $ of most tracker rows, with a few deliberate differences."""
    rows = [r for r in run.datasets["renewals"] if r.get("previous_dollars") is not None]
    same = [r for r in rows if r["previous_source"] == "ServiceNow"]
    edited = [r for r in rows if r["previous_source"] == "Tracker"]
    assert len(same) >= 0.8 * len(rows)
    assert 3 <= len(edited) <= 8
    fy = {}
    for r in run.datasets["sn_fy_spend"]:
        fy[r["fy"]] = fy.get(r["fy"], 0) + r["amount"]
    assert len([k for k, v in fy.items() if v > 0]) >= 5      # five or more fiscal years of spend


# ---------------------------------------------------------------- (c) "check scope" on the price movers
def compare_one_year(rec: dict) -> dict | None:
    """The 1-year comparison of the price movers widget (web/widgets/movers.js), in Python."""
    pts = [p for p in rec["points"] if p["fy"] <= rec["current_fy"] and p["amount"] > 0]
    if len(pts) < 2:
        return None
    last = pts[-1]
    base = next((p for p in reversed(pts[:-1]) if p["fy"] == last["fy"] - 1), None)
    if base is None:
        return None
    pct = (last["amount"] - base["amount"]) / base["amount"]
    mixed = base["source"] != last["source"] and "Renewals tracker" in (base["source"], last["source"])
    return {"pct": pct, "check": mixed and (pct > 2 or pct < -0.67), "base": base, "last": last}


def test_check_scope_flag(run):
    by_name = {r["name"]: r for r in run.datasets["price_history"]}
    engineered = compare_one_year(by_name["Marrowstone Pipelines"])
    assert engineered["check"] and engineered["pct"] > 2
    assert engineered["base"]["source"] == "Vendor documentation" and engineered["last"]["source"] == "Renewals tracker"
    assert (engineered["base"]["amount"], engineered["last"]["amount"]) == (18600.0, 61200.0)
    normal = compare_one_year(by_name["Northgate Expense"])
    assert normal is not None and not normal["check"] and abs(normal["pct"]) < 0.25
    flagged = [n for n, r in by_name.items() if (compare_one_year(r) or {}).get("check")]
    assert flagged == ["Marrowstone Pipelines"]
    # a big jump between two documented prices is a price change, not a scope flag
    big = compare_one_year(by_name["Ostrava Assistant Enterprise"])
    assert big["pct"] > 2 and not big["check"]
    assert max(len(r["points"]) for r in by_name.values()) >= 5


# ---------------------------------------------------------------- (d) seat cost projection
def test_seat_projection(run, demo, today):
    # counted straight from the workbook, not from the loader
    wb = openpyxl.load_workbook(os.path.join(demo.out, "ai_seats", "AI Assistant Entra Group Members.xlsx"), read_only=True)
    count = {ws.title: sum(1 for _ in ws.iter_rows(min_row=2, values_only=True)) for ws in wb.worksheets}
    wb.close()
    standard = count["Standard Seat - Primary"] + count["Standard Seat - Regulated"]
    premium = count["Premium Seat - Primary"] + count["Premium Seat - Regulated"]
    assert (standard, premium) == (1180, 140)

    cost = run.config["seat_cost"]
    assert (cost["standard_rate"], cost["premium_rate"]) == (24, 60)
    run_rate = standard * 24 + premium * 60
    assert run_rate == 36720
    term_end = dt.date(2027, 6, 30)                       # {FY_END} for a July fiscal year, as of February 2027
    months = round(((term_end - today).days + 1) / 30.44, 4)
    added = (standard - cost["invoiced_standard"]) * 24 + (premium - cost["invoiced_premium"]) * 60
    assert added == 80 * 24 + 20 * 60
    projection = round(cost["invoiced_to_date"] + added * months + cost["extra_usage"], 2)

    assert metric(run, "seat_standard_seats") == standard and metric(run, "seat_premium_seats") == premium
    assert metric(run, "seat_seats_total") == standard + premium
    assert metric(run, "seat_monthly_run_rate") == run_rate
    assert metric(run, "seat_invoiced_to_date") == 403200
    assert metric(run, "seat_projection_to_term_end") == projection
    assert metric(run, "seat_headroom") == round(cost["nte"] - projection, 2) > 0
    assert metric(run, "seat_headroom_trigger") == round(cost["change_order_trigger"] - projection, 2) > 0
    assert metric(run, "seat_two_license_people") == 12
    assert 24 <= metric(run, "seat_disabled_seats") <= 60
    assert not [q for q in run.datasets["quality"] if q["category"].startswith("Seat")]
    # identities never leave the loader
    keys = set().union(*(r.keys() for r in run.datasets["ai_seats"]))
    assert not keys & {"SAMAccountName", "DisplayName", "Mail", "samaccountname", "displayname", "mail"}


# ---------------------------------------------------------------- (e) card purchases
def test_is_card_purchase(run):
    from server import util

    # compared on letters only, lower case: spacing, hyphens and digits do not matter
    for text in ("Purchasing card", "purchasing  CARD", "P-Card", "p card", "Credit card", "P-Card 10/14"):
        assert util.is_card_purchase(text)
    for text in ("Corvane Licensing", "Brightwater Software", "", None, "Paid by P-Card, receipt filed"):
        assert not util.is_card_purchase(text)
    assert util.is_card_purchase("Paid by P-Card, receipt filed", contains=True)   # a label inside a longer PO cell
    assert not util.is_card_purchase("PO-1048213", contains=True)
    assert util.is_card_purchase("Corporate card", ["Corporate card"]) and not util.is_card_purchase("P-Card", ["Corporate card"])
    cards = [r["title"] for r in run.datasets["renewals"] if r["is_card_purchase"] == "Yes"]
    assert cards == ["Lowmoor Whiteboard"]


# ---------------------------------------------------------------- what changed, findings, privacy
def test_changes_between_snapshots(run):
    changes = run.datasets["changes"]
    assert 8 <= len(changes) <= 20
    kinds = {(c["dataset"], c["field"]) for c in changes}
    assert {("renewals", "po_issued"), ("renewals", "end_date"), ("renewals", "fy_dollars"), ("renewals", "notes"),
            ("renewals", "(row)"), ("sn", "(row)")} <= kinds
    assert ("renewals", "service_owner") not in kinds


def test_service_owner_is_not_tracked_in_changes(run):
    """A person-valued field only shows as "(name) to (name)" after the privacy pass, so the Service Owner column
    stays out of the "what changed" list: not in the shipped config, not in the built-in default."""
    from server import snapshots

    for config in (run.config, {}):
        spec = snapshots._spec(config)["renewals"]
        assert "service_owner" not in spec["fields"]
        old = {"as_of": "2027-02-03", "fields": spec["fields"] + ["service_owner"],
               "records": [{"_key": "Tessaly CRM", "notes": "a", "service_owner": "One Person"}]}
        new = {"as_of": "2027-02-10", "fields": spec["fields"] + ["service_owner"],
               "records": [{"_key": "Tessaly CRM", "notes": "a", "service_owner": "Another Person"}]}
        out, fields, skipped = snapshots._diff_pair("renewals", "Renewals tracker", spec, old, new)
        assert out == [] and "service_owner" not in fields and "service_owner" in skipped


def test_findings_have_a_spread(run):
    sev = {}
    for q in run.datasets["quality"]:
        sev[q["severity"]] = sev.get(q["severity"], 0) + 1
    assert 3 <= sev["high"] < sev["low"] and sev["high"] < sev["medium"]
    cats = {q["category"] for q in run.datasets["quality"]}
    assert {"Contract not on the tracker", "Vendor files disagree with the tracker", "SN duplicate contract number",
            "SN blank vendor", "SN snapshot stale", "Notice date missing", "Junk folders"} <= cats


def test_privacy_pass_keeps_products_and_hides_people(run):
    company = json.load(open(os.path.join(APP_DIR, "tools", "demo", "company.json"), encoding="utf-8"))
    people = [p["name"] for p in company["people"]]
    keep = {"service_owner", "service_owner_list"}
    name_fields = {"title", "vendor", "name", "folder", "entity_name", "suggested_name", "product"}
    leaks, mangled = [], []

    def walk(value, key, dataset):
        if isinstance(value, str):
            if key not in keep and any(p in value for p in people):
                leaks.append((dataset, key, value[:60]))
            if key in name_fields and "(name)" in value:
                mangled.append((dataset, key, value))
        elif isinstance(value, list):
            for v in value:
                walk(v, key, dataset)
        elif isinstance(value, dict):
            for k, v in value.items():
                walk(v, k, dataset)

    for dataset, rows in run.shown.items():
        if isinstance(rows, list):
            for r in rows:
                walk(r, None, dataset)
    assert not leaks, leaks[:5]
    assert not mangled, mangled[:5]


# ---------------------------------------------------------------- (f) determinism
def _fingerprint(root: str) -> dict:
    out = {}
    for folder, _dirs, files in os.walk(root):
        for fn in files:
            path = os.path.join(folder, fn)
            with open(path, "rb") as fh:
                digest = hashlib.sha1(fh.read()).hexdigest()
            out[os.path.relpath(path, root)] = (digest, int(os.path.getmtime(path)))
    return out


def test_generator_is_deterministic(demo, today, run):
    """Same seed and day, same bytes and file times. (run is requested first so the reload does not race it.)"""
    import make_demo

    before = _fingerprint(demo.out)
    assert len(before) > 300
    make_demo.generate(demo.out, today, SEED, snapshots=False)
    after = _fingerprint(demo.out)
    assert set(before) == set(after)
    changed = [k for k in before if before[k] != after[k]]
    assert not changed, changed[:5]
    # and the generated text carries no long dashes
    for rel in before:
        if rel.endswith((".md", ".json", ".csv", ".txt")):
            with open(os.path.join(demo.out, rel), encoding="utf-8") as fh:
                text = fh.read()
            assert chr(0x2014) not in text and chr(0x2013) not in text, rel


def test_write_features_are_off_in_the_shipped_config(monkeypatch):
    """Tracker write-back and publishing both stay off unless a user turns them on in config/dashboard.json."""
    import types

    from server import app, tracker_sync

    shipped = json.load(open(os.path.join(APP_DIR, "config", "dashboard.json"), encoding="utf-8"))
    monkeypatch.delenv(app.NO_PUBLISH_ENV, raising=False)
    for config in (shipped, {}):
        assert not tracker_sync.write_enabled(config)
        assert not app._publish_wanted(types.SimpleNamespace(config=config))
    assert shipped["tracker_write"] == {"enabled": False} and "publish" not in shipped


# ---------------------------------------------------------------- (g) the family: ping, and a sibling's tracker
def test_source_profile_is_demo_only_inside_the_demo_folder(demo):
    import make_demo
    from server import app

    shipped = json.load(open(os.path.join(APP_DIR, "config", "sources.json"), encoding="utf-8"))
    assert app.source_profile(shipped) == "demo"                       # the shipped config points at demo/
    assert app.source_profile(make_demo.sources_config("demo")) == "demo"
    assert app.source_profile(make_demo.sources_config(os.path.join(APP_DIR, "demo"))) == "demo"
    assert app.source_profile(make_demo.sources_config(demo.out)) == "real"   # the same files anywhere else
    one_outside = make_demo.sources_config("demo")
    one_outside["sources"][0]["also_paths"] = [os.path.join(demo.base, "inbox")]
    assert app.source_profile(one_outside) == "real"
    lookalike = make_demo.sources_config("demo")
    lookalike["sources"][1]["path"] = "demo2/servicenow"
    assert app.source_profile(lookalike) == "real"
    assert app.source_profile({}) == "real" and app.source_profile({"sources": []}) == "real"


def test_api_ping_answers_app_version_and_profile(monkeypatch):
    """GET /api/ping over HTTP on a free port: no data is loaded and nothing is refreshed for it."""
    import threading
    import urllib.request

    import make_demo
    from server import app

    monkeypatch.setattr(app.STATE, "sources", make_demo.sources_config("demo"))
    httpd = app.DashboardServer(("127.0.0.1", 0), app.Handler)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=10) as resp:
            assert resp.status == 200
            assert json.loads(resp.read().decode("utf-8")) == {"app": "sam-runway", "version": app.VERSION, "profile": "demo"}
        monkeypatch.setattr(app.STATE, "sources", make_demo.sources_config(os.path.join(os.path.dirname(APP_DIR), "elsewhere")))
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=10) as resp:
            assert json.loads(resp.read().decode("utf-8"))["profile"] == "real"
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=10)


def test_tracker_with_sam_daybook_headers_loads_every_column(tmp_path, today):
    """SAM Daybook names six tracker columns differently; a tracker in that format loads with none of them empty."""
    from server.loaders import LoadContext, renewals_sheet

    headers = ["Renewal Status", "Quarter Due", "Business Owner", "Title", "Reseller", "PO", "PO Issued?", "Start Date",
               "End Date", "Notice Required for Non-renewal?", "Non-renewal Notice By", "Previous $", "Renewal $", "Buyer",
               "Contract Owner", "Intake Ticket", "Notes / Next Steps", "Ticket Updated?"]
    end = today + dt.timedelta(days=50)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Renewals"
    ws.append(headers)
    ws.append(["Within 60 days", "FY27 Q3", "Tomas Reyes", "Brightwater ERP Cloud", "Brightwater Software", "PO-1048201", "Yes",
               dt.datetime(2026, 4, 2), dt.datetime(end.year, end.month, end.day), "Yes",
               dt.datetime(2027, 3, 2), 402880.82, 436720, "Priya Raman", "Dana Whitlock", "PRC0030420",
               "Options under review", "No"])
    path = str(tmp_path / "Renewals_Tracker_DEMO.xlsx")
    wb.save(path)
    wb.close()
    ctx = LoadContext(config={"fiscal_year_start_month": 7}, roots=[str(tmp_path)], previous={}, today=TODAY)
    res = renewals_sheet.load({"id": "renewals", "type": "renewals_sheet", "path": path, "options": {"sheet": "Renewals"}}, ctx)
    (rec,) = res.datasets[""]
    assert rec["raw_fy_qtr_due"] == "FY27 Q3" and rec["service_owner"] == "Tomas Reyes"
    assert rec["procurement_assignee"] == "Priya Raman" and rec["sam_owner"] == "Dana Whitlock"
    assert rec["updated_in_sn"] == "No" and rec["fy_dollars"] == 436720 and rec["fy_dollars_basis"] == "Renewal $"
    assert rec["intake_ticket"] == "PRC0030420" and rec["tracker_previous"] == 402880.82
    assert rec["end_date"] == end.isoformat() and rec["notice_by"] == "2027-03-02" and rec["po_issued"] == "Yes"
    found = res.meta["extra"]["columns_found"]
    assert not [k for k, v in found.items() if v is None and k not in ("contract_number", "po_prev")], found
    assert not [w for w in res.meta["warnings"] if "columns not found" in w]
    # this app's own header still wins when a sheet has both
    assert renewals_sheet.COLUMNS["service_owner"][0] == "Service Owner"
    assert renewals_sheet.COLUMNS["raw_fy_qtr_due"][0] == "FY Qtr Due"
