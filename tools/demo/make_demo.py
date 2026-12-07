"""Generate the SAM Runway demo data: the source files of a fictional organization, in the formats the loaders read.

    python tools/demo/make_demo.py                      write demo/ under the app folder, dated today
    python tools/demo/make_demo.py --today 2027-03-01   the same portfolio as it would look on another day
    python tools/demo/make_demo.py --out some/folder    write somewhere else
    python tools/demo/make_demo.py --write-sources      also write config/sources.json pointing at the demo

A run with the default seed into the default folder also rewrites tools/demo/portfolio.json: the per-title facts
of the portfolio with no dates in them (days to the term end, notice days, amounts, PO state, owner). A run with
another --seed or --out leaves it alone, so another tool can run the generator into a temp folder without writing
here. That file is committed, and the other demos of the SAM family carry an unchanged copy of it and of
portfolio_resolve.py, which turns the facts into the tracker rows of any day. So every demo built on the same day
shows the same dates, amounts and statuses.

Everything is invented and comes from tools/demo/company.json (company, vendors, products, resellers, people, the
seat license). The output is deterministic for a given --seed and --today. All dates are relative to the day the
generator runs, so the demo always looks current: run it again whenever the dates have gone stale. File times are
set on purpose (newest file per folder, files newer than a brief); a copy made by a tool that resets file times
(a fresh clone, for example) should be regenerated.

What is written under the output folder:
    tracker/          the working renewals workbook, and earlier versions under tracker/Archive
    servicenow/       the ServiceNow contract export (parents and yearly children), an earlier one under Archive
    contract_matrix/  the contract matrix workbook (seven sheets)
    vendor_library/   one folder per vendor with placeholder documents, and the vendor briefs
    vendor_archive/   an older collection of vendor folders, the subject of the review registers
    notes/            the portfolio and core knowledge notes
    registers/        vendor folder review, price review and archived prices (JSON)
    notice_sweep/     the non-renewal notice sweep workbook
    ai_seats/         the seat-license group export

Unless --no-snapshots is given, the earlier tracker and ServiceNow versions are also recorded as snapshots under
<data dir>/snapshots (default: data/ in the app folder), with the app's own loaders, so the "what changed" list
has content after the first refresh. Standard library plus openpyxl only.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
APP_DIR = os.path.dirname(os.path.dirname(HERE))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import _demo_core as core  # noqa: E402
import _demo_docs as docs  # noqa: E402
from _demo_portfolio import DEPARTMENT_TITLES, OFF_TRACKER, Portfolio, facts, facts_text  # noqa: E402

DEFAULT_SEED = 20240
SUBFOLDERS = ("tracker", "servicenow", "contract_matrix", "vendor_library", "vendor_archive", "notes", "registers",
              "notice_sweep", "ai_seats")


# ---------------------------------------------------------------- sources.json
def sources_config(base: str = "demo", company: dict | None = None) -> dict:
    """The source list for the demo. base is the demo folder as the config should name it: relative to the app
    folder ("demo") for the shipped config, or an absolute path (tests)."""
    if company is None:
        with open(os.path.join(HERE, "company.json"), encoding="utf-8") as fh:
            company = json.load(fh)

    def p(*parts: str) -> str:
        if os.path.isabs(base):
            return os.path.join(base, *parts)
        return "/".join((base,) + parts)

    aliases: dict[str, list[str]] = {}
    words: set[str] = set(company["company"]["name"].split())
    for v in company["vendors"]:
        # each folder is known by its products as the tracker names them. A product with no tracker row is left out,
        # and so is the vendor's bare first word: either would hand another product's contracts to a sibling title
        names = [n for n in v["products"] if n not in OFF_TRACKER and n not in DEPARTMENT_TITLES]
        aliases[v["vendor"]] = names
        words.update(v["vendor"].split())
    for r in company["resellers"]:
        words.update(r.split())
    for d in company["company"]["departments"]:
        words.update(w for w in d.split() if w[:1].isupper())
    library = p("vendor_library")
    return {
        "roots": [base],
        "sources": [
            {"id": "renewals", "type": "renewals_sheet", "label": "Renewals tracker (Excel workbook)", "short": "Renewals tracker",
             "group": "core", "enabled": True, "path": p("tracker"), "glob": "CURRENT*Renewals*Tracker*.xlsx",
             "pick": "newest", "stale_after_days": 21, "alert_when_stale": True, "options": {"sheet": "Renewals"},
             "note": "Only the file named CURRENT in this folder is read (not its subfolders)."},
            {"id": "sn", "type": "sn_contracts", "label": "ServiceNow parent contracts (contract export)", "short": "ServiceNow",
             "group": "core", "enabled": True, "path": p("servicenow"), "glob": "ast_contract*.csv", "pick": "newest",
             "stale_after_days": 45, "options": {"parents_only": True}},
            {"id": "sn_children", "type": "sn_child_contracts", "label": "ServiceNow child contracts, for spend (contract export)",
             "short": "SN spend", "group": "core", "enabled": True, "path": p("servicenow"), "glob": "ast_contract*.csv",
             "pick": "newest", "stale_after_days": 45},
            {"id": "matrix", "type": "contract_matrix", "label": "Contract matrix (deep reads of vendor contract documents)",
             "short": "Contract matrix", "group": "core", "enabled": True, "path": p("contract_matrix", "Contract_Matrix.xlsx"),
             "stale_after_days": 45},
            {"id": "vendors", "type": "vendor_folders", "label": "Vendor folder library", "short": "Vendor folders",
             "group": "core", "enabled": True, "path": library, "stale_after_days": 30,
             "options": {"junk_pattern": "^New folder( \\(\\d+\\))?$", "category_folders": ["Templates", "RFPs"],
                         "reseller_folders": list(company["resellers"]),
                         "duplicate_groups": {"Halcyon Grid": "Halcyon Grid", "Halcyon Grid (old quotes)": "Halcyon Grid"},
                         "aliases": aliases}},
            {"id": "briefs", "type": "vendor_briefs", "label": "Vendor renewal briefs", "short": "Briefs", "group": "core",
             "enabled": True, "path": library, "stale_after_days": 45, "options": {"confirm_with": ["the owner"]}},
            {"id": "knowledge", "type": "portfolio_notes", "label": "Knowledge notes (portfolio and core)", "short": "Knowledge notes",
             "group": "core", "enabled": True, "path": p("notes"), "stale_after_days": 60,
             "options": {"portfolio": "Portfolio_Notes.md", "core": "Core_Notes.md", "vendor_keys": {"Smaller items": None},
                         "stop_words": sorted(words)}},
            {"id": "files", "type": "file_review", "label": "Vendor folder review (contract documents compared with the tracker)",
             "short": "Vendor folder review", "group": "core", "enabled": True, "path": p("registers"),
             "glob": "file_review_*.json", "stale_after_days": 120},
            {"id": "prices", "type": "price_review", "label": "Annual prices verified against vendor documentation",
             "short": "Price review", "group": "core", "enabled": True, "path": p("registers", "price_points.json"),
             "stale_after_days": 120},
            {"id": "prices_archive", "type": "price_review", "label": "Historical prices from the archived vendor folders",
             "short": "Archive prices", "group": "core", "enabled": True, "path": p("registers", "price_points_archive.json"),
             "stale_after_days": 3650},
            {"id": "sweep", "type": "generic_workbook",
             "label": "Non-renewal notice sweep evidence (contract basis for the tracker's notice columns)", "short": "Notice sweep",
             "group": "core", "enabled": True, "path": p("notice_sweep"), "glob": "*NonRenewal_Notice_Sweep_Evidence_*.xlsx",
             "pick": "newest", "stale_after_days": 60,
             "options": {"sheets": ["Updated rows", "Open gaps"], "header_row": "auto", "as_of": "mtime",
                         "date_fields": ["End Date (tracker)", "K before", "K after"]}},
            {"id": "ai_seats", "type": "entra_groups", "label": "AI assistant license holders (Entra groups)", "short": "AI seats",
             "group": "core", "enabled": True, "path": p("ai_seats"), "glob": "*Entra Group Members*.xlsx", "pick": "newest",
             "stale_after_days": 2, "alert_when_stale": False, "expected": "twice a day",
             "options": {"attributes": ["Department", "UserType", "AccountEnabled", "EmployeeType"]}},
        ],
    }


# ---------------------------------------------------------------- snapshots ("what changed")
def seed_snapshots(P: Portfolio, out: str, data_dir: str, tracker_files: list[tuple[dt.date, str]],
                   sn_files: list[tuple[dt.date, str]]) -> list[str]:
    """Record the earlier tracker and ServiceNow versions as snapshots, with the app's own loaders and snapshot
    writer. Snapshots made from an earlier run of this generator (their source file sits under out) are replaced."""
    if APP_DIR not in sys.path:
        sys.path.insert(0, APP_DIR)
    from server import snapshots, util
    from server.loaders import LoadContext, discover

    cfg_path = os.path.join(APP_DIR, "config", "dashboard.json")
    config = util.read_json(cfg_path, {}) if os.path.isfile(cfg_path) else {}
    config = config if isinstance(config, dict) else {}
    config.setdefault("fiscal_year_start_month", P.fy_month)
    spec = snapshots._spec(config, include_disabled=True)
    registry = discover()
    sources = {s["id"]: s for s in sources_config(out, P.company_doc)["sources"]}
    snap_dir = os.path.join(data_dir, "snapshots")
    out_norm = os.path.normcase(os.path.abspath(out)) + os.sep
    written = []
    for name, files in (("renewals", tracker_files), ("sn", sn_files)):
        s = spec.get(name) or {}
        if s.get("enabled", True) is False:
            continue
        folder = os.path.join(snap_dir, snapshots._safe(name))
        if os.path.isdir(folder):
            for fn in os.listdir(folder):
                doc = util.read_json(os.path.join(folder, fn), None) if fn.endswith(".json") else None
                paths = (doc or {}).get("source_paths") or [] if isinstance(doc, dict) else []
                if paths and all(os.path.normcase(os.path.abspath(str(x))).startswith(out_norm) for x in paths):
                    os.remove(os.path.join(folder, fn))
        key, fields = s.get("key") or "title", list(s.get("fields") or [])
        for day, path in files:
            src = dict(sources[name], path=path)
            src.pop("glob", None)
            src.pop("pick", None)
            ctx = LoadContext(config=config, roots=[out], previous={}, today=day.isoformat())
            res = registry[src["type"]](src, ctx)
            as_of = (res.meta or {}).get("as_of") or day.isoformat()
            slim = snapshots._slim((res.datasets or {}).get("") or [], key, fields)
            target = os.path.join(folder, f"{snapshots._safe(str(as_of))}.json")
            snapshots._write(target, name, as_of, key, fields, [path], slim)
            written.append(target)
    return written


# ---------------------------------------------------------------- the shared portfolio
PORTFOLIO_FILE = os.path.join(HERE, "portfolio.json")


def portfolio_doc(seed: int = DEFAULT_SEED, today: dt.date | None = None) -> dict:
    """The per-title facts behind the demo, relative to the build day (the same whatever day it is built)."""
    return facts(Portfolio(today or dt.date.today(), seed, os.path.join(APP_DIR, "demo")))


def write_portfolio(path: str = PORTFOLIO_FILE, seed: int = DEFAULT_SEED) -> str:
    """Write tools/demo/portfolio.json, the file the other SAM family demos copy."""
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(facts_text(portfolio_doc(seed)))
    return path


# ---------------------------------------------------------------- the generator
def generate(out: str, today: dt.date, seed: int = DEFAULT_SEED, snapshots: bool = True, data_dir: str | None = None) -> dict:
    out = os.path.abspath(out)
    for sub in SUBFOLDERS:
        shutil.rmtree(os.path.join(out, sub), ignore_errors=True)
    os.makedirs(out, exist_ok=True)
    P = Portfolio(today, seed, out)
    versions = P.tracker_versions()

    # renewals tracker: the current workbook, earlier versions under Archive (not picked up by the source)
    tracker_dir = os.path.join(out, "tracker")
    tracker_files = []
    for day, rows in versions:
        current = day == today
        path = os.path.join(tracker_dir if current else os.path.join(tracker_dir, "Archive"), core.tracker_name(P, day, current))
        core.write_tracker(P, rows, day, path)
        tracker_files.append((day, path))
    tracker_path = tracker_files[-1][1]

    # ServiceNow export
    sn_dir = os.path.join(out, "servicenow")
    sn_path = os.path.join(sn_dir, f"ast_contract_{today.isoformat()}.csv")
    core.write_sn(P.sn_rows, sn_path, today)
    old_day, old_rows = P.sn_earlier()
    sn_old = os.path.join(sn_dir, "Archive", f"ast_contract_{old_day.isoformat()}.csv")
    core.write_sn(old_rows, sn_old, old_day)

    # contract matrix, vendor library and briefs
    M = core.build_matrix(P)
    core.write_matrix(P, M, os.path.join(out, "contract_matrix", "Contract_Matrix.xlsx"))
    L = docs.write_library(P, M, os.path.join(out, "vendor_library"))
    briefs = docs.write_briefs(P, M, L)

    docs.write_notes(P, M, os.path.join(out, "notes"))
    reg = docs.write_registers(P, M, L, os.path.join(out, "registers"), os.path.join(out, "vendor_archive"))
    sweep_day = P.day(-1)
    core.write_sweep(P, M, os.path.join(out, "notice_sweep", f"NonRenewal_Notice_Sweep_Evidence_{sweep_day.isoformat()}.xlsx"), sweep_day)
    seats = core.write_seats(P, os.path.join(out, "ai_seats", "AI Assistant Entra Group Members.xlsx"))

    recorded: list[str] = []
    if snapshots:
        recorded = seed_snapshots(P, out, data_dir or os.path.join(APP_DIR, "data"), tracker_files[:-1], [(old_day, sn_old)])
    return {"out": out, "today": today.isoformat(), "seed": seed, "tracker": tracker_path, "servicenow": sn_path,
            "titles": len(P.titles), "sn_rows": len(P.sn_rows), "matrix_agreements": len(M.ag), "briefs": len(briefs),
            "library_files": len(L.made), "registers": reg, "seats": seats, "snapshots": recorded,
            "changes": getattr(P, "change_titles", {})}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=os.path.join(APP_DIR, "demo"), help="output folder (default: demo/ in the app folder)")
    ap.add_argument("--today", default=None, help="YYYY-MM-DD to date the demo from (default: the day it runs)")
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED, help=f"random seed (default {DEFAULT_SEED})")
    ap.add_argument("--no-snapshots", action="store_true", help="do not record the earlier versions as snapshots")
    ap.add_argument("--data-dir", default=None, help="where snapshots go (default: data/ in the app folder)")
    ap.add_argument("--write-sources", action="store_true", help="write config/sources.json for this demo folder")
    args = ap.parse_args(argv)
    today = dt.date.fromisoformat(args.today) if args.today else dt.date.today()
    info = generate(args.out, today, args.seed, snapshots=not args.no_snapshots, data_dir=args.data_dir)
    if args.write_sources:
        rel = os.path.relpath(info["out"], APP_DIR)
        base = info["out"] if rel.startswith("..") else rel.replace("\\", "/")
        path = os.path.join(APP_DIR, "config", "sources.json")
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(sources_config(base), fh, indent=2)
            fh.write("\n")
        print("wrote", path)
    if args.seed != DEFAULT_SEED:
        print(f"tools/demo/portfolio.json left as is: it describes seed {DEFAULT_SEED}, not seed {args.seed}")
    elif os.path.normcase(os.path.abspath(args.out)) != os.path.normcase(os.path.join(APP_DIR, "demo")):
        print("tools/demo/portfolio.json left as is: the demo went to another folder")
    else:
        print("wrote", write_portfolio())
    print(f"demo written to {info['out']} (as of {info['today']}, seed {info['seed']})")
    print(f"  {info['titles']} tracker titles, {info['sn_rows']} ServiceNow rows, {info['matrix_agreements']} matrix instruments, "
          f"{info['briefs']} briefs, {info['library_files']} library documents")
    print(f"  registers: {info['registers']}")
    print(f"  seats: {info['seats']}")
    if info["snapshots"]:
        print(f"  {len(info['snapshots'])} earlier snapshots recorded")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
