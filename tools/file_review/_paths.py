"""Shared paths and settings for the folder-review pipeline.

Every step works inside one work folder per collection. The work folder is taken from, in this order:
the --work <folder> option, the SAM_RUNWAY_REVIEW_WORK environment variable, the current folder.
It holds collection.json, which describes the collection being reviewed (all keys but "root" are optional):

    {"id": "archive",
     "label": "Archived vendor folders (shared drive export)",
     "short": "Archive",
     "root": "../shared/vendor-archive",
     "compare_roots": ["../shared/vendors", "../shared/procurement"],
     "vendor_root": "../shared/vendors",
     "as_of": "2025-01-31",
     "as_of_basis": "date the folders were exported",
     "owner": "previous contract manager",
     "organization": "Alderline Group",
     "about": "A colleague who left the team shared the working vendor files.",
     "reviewer_context": "The dashboard joins a renewals tracker, a ServiceNow contract export and vendor folders.",
     "fiscal_year_start_month": 7,
     "today": null,
     "skip_dirs": ["Templates"],
     "exclude_paths": ["/Chat exports/"],
     "nested_folders": ["Contracts by owner"],
     "large_amount": 50000,
     "keep_terms": ["Marlow Finch Software"]}

Relative paths are resolved against the work folder. root is only ever read. Everything the pipeline writes goes
into the work folder, and the final register into the app's data/registers folder. See README.md for what each
key does.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys

TOOLS = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(os.path.dirname(TOOLS))
WORK_ENV = "SAM_RUNWAY_REVIEW_WORK"
INVENTORY_FILE = "inventory.json"
DEFAULT_SKIP_DIRS = ("node_modules", ".git", "__pycache__")


def _work_dir() -> str:
    argv = sys.argv
    for i, a in enumerate(argv):
        if a == "--work" and i + 1 < len(argv):
            return os.path.abspath(argv[i + 1])
        if a.startswith("--work="):
            return os.path.abspath(a.split("=", 1)[1])
    return os.path.abspath(os.environ.get(WORK_ENV) or os.getcwd())


WORK = _work_dir()


def resolve(path: str) -> str:
    """Absolute form of a path from collection.json; relative paths are relative to the work folder."""
    if not path:
        return ""
    p = os.path.expandvars(os.path.expanduser(str(path)))
    return os.path.normpath(p if os.path.isabs(p) else os.path.join(WORK, p))


def _read_json(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        return doc if isinstance(doc, dict) else {}
    except (OSError, ValueError):
        return {}


COLLECTION = _read_json(os.path.join(WORK, "collection.json"))
ROOT = resolve(COLLECTION.get("root") or "")
COMPARE_ROOTS = [resolve(r) for r in (COLLECTION.get("compare_roots") or []) if r]
VENDOR_ROOT = resolve(COLLECTION.get("vendor_root") or "")
SKIP_DIRS = set(DEFAULT_SKIP_DIRS) | {str(d) for d in (COLLECTION.get("skip_dirs") or [])}
EXCLUDE_PATHS = [str(x).replace("\\", "/") for x in (COLLECTION.get("exclude_paths") or []) if x]
NESTED_FOLDERS = [str(x).replace("\\", "/").strip("/") for x in (COLLECTION.get("nested_folders") or []) if x]
KEEP_TERMS = [str(x) for x in (COLLECTION.get("keep_terms") or []) if str(x).strip()]
PYTHON = sys.executable


def require_root() -> str:
    """The collection root, or a clear error when collection.json is missing or has no usable root."""
    if not ROOT or not os.path.isdir(ROOT):
        sys.exit(f"collection.json in {WORK} must name an existing folder as \"root\" (found: {ROOT or 'nothing'})")
    return ROOT


def today() -> dt.date:
    """Today's date, or the collection's "today" (YYYY-MM-DD) when a run has to be reproduced."""
    t = COLLECTION.get("today")
    if t:
        try:
            return dt.date.fromisoformat(str(t)[:10])
        except ValueError:
            pass
    return dt.date.today()


def fiscal_year_start_month() -> int:
    """From collection.json, else the app's config/dashboard.json, else July."""
    for src in (COLLECTION, _read_json(os.path.join(APP, "config", "dashboard.json"))):
        try:
            m = int(src.get("fiscal_year_start_month"))
        except (TypeError, ValueError):
            continue
        if 1 <= m <= 12:
            return m
    return 7


def fiscal_context(day: dt.date | None = None) -> dict:
    """Label and bounds of the fiscal year that holds the given day (named for the year it ends in)."""
    day = day or today()
    m = fiscal_year_start_month()
    start_year = day.year if day.month >= m else day.year - 1
    start = dt.date(start_year, m, 1)
    end = dt.date(start_year + 1, m, 1) - dt.timedelta(days=1)
    return {"start_month": m, "label": f"FY{end.year % 100:02d}", "start": start.isoformat(), "end": end.isoformat()}


def group_of(rel: str) -> str:
    """Folder group of a file: its top-level folder, or one level deeper under a "nested_folders" prefix."""
    rel = rel.replace("\\", "/")
    for prefix in NESTED_FOLDERS:
        if rel.lower().startswith(prefix.lower() + "/"):
            rest = rel[len(prefix) + 1:].split("/")
            return prefix + "/" + (rest[0] if len(rest) > 1 else "(root)")
    p = rel.split("/")
    return p[0] if len(p) > 1 else "(root)"


def strip_work_args(argv):
    """argv without the --work option, for scripts that parse their own flags."""
    out, skip = [], False
    for a in argv:
        if skip:
            skip = False
            continue
        if a == "--work":
            skip = True
            continue
        if a.startswith("--work="):
            continue
        out.append(a)
    return out


def load_cache() -> dict:
    """The dashboard's data cache (written whenever the dashboard refreshes its data), or a clear error."""
    path = os.path.join(APP, "data", "cache", "datasets.json")
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError) as exc:
        sys.exit(f"cannot read the dashboard's data cache ({path}): {exc}. Start the dashboard and refresh its data first.")
