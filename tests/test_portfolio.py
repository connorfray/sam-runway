"""The shared portfolio: tools/demo/portfolio.json and portfolio_resolve.py, which the other SAM family demos copy.

The committed file must be what the generator produces, the same whatever day it is built, and the resolver must
turn it back into the generator's own tracker cells on any day. Then a demo that builds its tracker from the copy
shows the same dates, amounts and statuses as this one.
"""
from __future__ import annotations

import datetime as dt
import glob
import json
import os

import openpyxl
import pytest

from conftest import APP_DIR, SEED, TODAY

DEMO_TOOLS = os.path.join(APP_DIR, "tools", "demo")
NOTES = 16   # the Notes / Next Steps cell, 0-based
# days across three fiscal years: early in the year (PO rows are held inside it), a leap day, year ends
DAYS = ["2026-07-01", "2026-07-03", "2026-07-20", "2026-08-15", "2026-11-03", "2026-12-07", "2026-12-31", "2027-01-01",
        TODAY, "2027-06-30", "2027-10-12", "2028-02-29", "2028-03-01", "2028-06-29"]


def _plain(cells: list) -> list:
    return [c.isoformat() if isinstance(c, dt.date) else c for c in cells]


def test_committed_portfolio_is_what_the_generator_writes():
    import make_demo
    from _demo_portfolio import facts_text

    doc = make_demo.portfolio_doc(SEED, dt.date.fromisoformat(TODAY))
    with open(make_demo.PORTFOLIO_FILE, encoding="utf-8", newline="") as fh:
        committed = fh.read()
    assert json.loads(committed) == json.loads(json.dumps(doc)), "run tools/demo/make_demo.py and commit portfolio.json"
    assert committed.replace("\r\n", "\n") == facts_text(doc)
    assert committed.isascii()
    assert set(doc["fields"]) == set(doc["titles"][0])            # every field is explained in the file itself


def test_portfolio_facts_do_not_depend_on_the_build_day():
    import make_demo

    first = make_demo.portfolio_doc(SEED, dt.date.fromisoformat(DAYS[0]))
    for day in DAYS[1:]:
        assert make_demo.portfolio_doc(SEED, dt.date.fromisoformat(day)) == first, day


def test_portfolio_titles_are_company_products():
    import make_demo
    from _demo_portfolio import OFF_TRACKER

    with open(os.path.join(DEMO_TOOLS, "company.json"), encoding="utf-8") as fh:
        company = json.load(fh)
    products = {p: v["vendor"] for v in company["vendors"] for p in v["products"]}
    people = {p["name"] for p in company["people"]}
    doc = make_demo.portfolio_doc(SEED, dt.date.fromisoformat(TODAY))
    for t in doc["titles"]:
        assert products.get(t["title"]) == t["vendor"] and products.get(t["product"]) == t["vendor"], t["title"]
        assert t["reseller"] is None or t["reseller"] in company["resellers"]
        for name in (t["owner"] or "").split(" / ") + [t["sam_owner"], t["procurement_assignee"]]:
            assert not name or name in people, (t["title"], name)
    # and the other way round: every product is on the tracker or deliberately off it
    assert set(products) - {t["title"] for t in doc["titles"]} == OFF_TRACKER


@pytest.mark.parametrize("day", DAYS)
def test_resolver_gives_the_generators_tracker_cells(day):
    import _demo_core as core
    import portfolio_resolve as pr
    from _demo_portfolio import Portfolio, facts

    today = dt.date.fromisoformat(day)
    P = Portfolio(today, SEED, os.path.join(APP_DIR, "demo"))
    doc = json.loads(json.dumps(facts(P)))                      # as read back from the file
    rows = pr.resolve(doc, today)
    assert [r["title"] for r in rows] == [t.title for t in P.titles]
    assert pr.tracker_headers(rows[0]["fy_label"]) == core.tracker_headers(P.label())
    for r, t in zip(rows, P.titles):
        got, want = _plain(pr.tracker_cells(r)), _plain(core.tracker_cells(P, t, today))
        if not r["notes"]:                                      # generated notes are not shared
            got[NOTES] = want[NOTES] = None
        assert got == want, (day, t.title)
        assert r["vendor"] == t.vendor and r["po_previous"] == t.po_prev


def test_resolver_matches_the_workbook_on_disk(demo, today):
    """End to end: the committed file, resolved for the demo's day, against the tracker the generator wrote."""
    import portfolio_resolve as pr

    rows = {r["title"]: r for r in pr.resolve(pr.load(), today)}
    path = glob.glob(os.path.join(demo.out, "tracker", "Renewals Tracker FY*.xlsx"))[0]
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        sheet = list(wb[pr.TRACKER_SHEET].iter_rows(values_only=True))
    finally:
        wb.close()
    assert list(sheet[0]) == pr.tracker_headers(rows[sheet[1][3]]["fy_label"])
    assert len(sheet) - 1 == len(rows)
    for cells in sheet[1:]:
        r = rows[cells[3]]
        got = _plain(pr.tracker_cells(r))
        want = [c.date().isoformat() if isinstance(c, dt.datetime) else c for c in cells]
        if not r["notes"]:
            got[NOTES] = want[NOTES] = None
        assert got == want, r["title"]


def test_a_run_into_another_folder_leaves_the_committed_file_alone(tmp_path, monkeypatch, today):
    """The other demos run this generator into a temp folder (SAM Daybook's tests do); that must not write here."""
    import make_demo

    def refuse(*_a, **_k):
        raise AssertionError("portfolio.json written by a run into another folder")

    monkeypatch.setattr(make_demo, "write_portfolio", refuse)
    assert make_demo.main(["--out", str(tmp_path / "demo"), "--data-dir", str(tmp_path / "data"), "--no-snapshots",
                           "--today", today.isoformat()]) == 0


def test_the_shared_files_keep_lf_line_ends():
    """git checks the copies the other demos compare byte for byte out unchanged, whatever core.autocrlf is."""
    with open(os.path.join(APP_DIR, ".gitattributes"), encoding="utf-8") as fh:
        attributes = fh.read().splitlines()
    for name in ("company.json", "portfolio.json", "portfolio_resolve.py"):
        assert f"tools/demo/{name} text eol=lf" in attributes, name
        with open(os.path.join(DEMO_TOOLS, name), "rb") as fh:
            assert b"\r\n" not in fh.read(), name
