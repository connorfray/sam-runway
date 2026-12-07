"""Inventory of a vendor folder library: one record per top-level folder plus a file list.

Source config example:
    {"id": "vendors", "type": "vendor_folders", "label": "Vendor folder library",
     "path": "demo/vendors", "path_fallback_glob": "vendors*",
     "options": {"junk_pattern": "^New folder( \\(\\d+\\))?$",
                 "category_folders": ["Templates", "RFPs"],
                 "reseller_folders": ["Pennant Technology Partners", "Bluefoot Licensing"],
                 "person_folders": ["Tomas Ibarra"],
                 "duplicate_groups": {"Tessera": "Tessera Labs", "Tessera Labs": "Tessera Labs"},
                 "aliases": {"Halden Systems": ["Halden Backup", "Halden"], "Quillmark": ["Quillmark Sign"]}}}

Folder layout
    "path" is the library root. Every folder directly under it is one record (loose files at the root are
    ignored with a warning). The convention is one folder per vendor, named for the vendor; a product or
    former name may follow in parentheses ("Ostrava Cloud (Ostrava Sync)") and becomes an alias. Inside a vendor
    folder any structure is allowed; these names are recognized:
        <Vendor>_Brief_YYYY-MM-DD.md            the vendor brief (top level of the folder; newest date wins)
        <Vendor>_Brief_YYYY-MM-DD_appendix.md   its appendix
        <Vendor>_Brief_YYYY-MM-DD.docx          its Word copy
        Log_YYYY-MM-DD_<Vendor>-Brief.md        the log of the run that wrote the brief
        a file name containing "executed", "signed", "fully executed" or "countersigned" counts as executed
        paper; "executed 30Aug2023" or "Executed 10.17.22" (month.day.year) in a name gives an execution date
        a subfolder named "REQ" at any depth sets has_req_subfolder
    File dates are the files' modified times (see upload_stamp_windows below). When "path" is missing and
    "path_fallback_glob" is set, the one sibling folder matching it is used and a warning says so.

Datasets
    ""      one record per top-level folder: folder, path, kind (vendor | junk | category), counts by type,
            newest_mtime, active_this_fy (Yes when the newest dated file falls in the current fiscal year, from
            ctx.today and dashboard.json "fiscal_year_start_month"), executed-paper flags, brief state
            (has_brief, brief_path, brief_as_of, files_newer_than_brief), duplicate_group, is_person,
            is_reseller, vendor_key, aliases
    files   one record per file found under any top-level folder

Options (all optional; folder names are compared ignoring case)
    junk_pattern          regular expression; a matching folder name is kind "junk"
                          (default "^New folder( \\(\\d+\\))?$")
    category_folders      folder names that hold reference material, not one vendor's paper: kind "category"
                          (default: none), for example ["Templates", "RFPs"]
    reseller_folders      folder names that belong to a reseller, not a publisher: is_reseller "Yes"
                          (default: none), for example ["Pennant Technology Partners"]
    person_folders        folder names that are an individual (a contractor or consultant), not a company:
                          is_person "Yes" (default: none), for example ["Tomas Ibarra"]
    duplicate_groups      {"folder name": "group name"} for folders that are the same vendor under two names
                          (typos, rebrands, reseller and publisher); sets duplicate_group (default: none)
    aliases               {"folder name": ["other name", ...]}: names the same vendor or its products go by in
                          the tracker, ServiceNow or the contract matrix, added to the folder's own name, the
                          name without its parenthetical and the parenthetical (default: none)
    former_paths          folders the library used to live in (each through util.expand); the model re-points
                          paths recorded there
    upload_stamp_windows  [["YYYY-MM-DDTHH:MM:SS", "YYYY-MM-DDTHH:MM:SS"], ...] local time ranges in which
                          modified times are only a bulk-upload stamp, not the date of the document
    original_dates_file   JSON file {"files": {"relative\\path under the root": "YYYY-MM-DDTHH:MM:SS"}} giving
                          the real dates of files stamped inside those windows; others count as undated

The walk is read only (os.walk, symlinks not followed). Nothing inside the library is ever created, moved, or
modified.
"""
from __future__ import annotations

import datetime as _dt
import os
import re
from collections import Counter

from . import LoadResult
from . import _common as C
from .. import filedates, util

TYPE = "vendor_folders"

EXEC_RE = re.compile(r"(fully[ _-]?executed|fully[ _-]?signed|executed|signed|countersigned)", re.I)
BRIEF_RE = re.compile(r"^(?P<vendor>.+?)_Brief_(?P<date>\d{4}-\d{2}-\d{2})(?P<suffix>_appendix)?\.(?P<ext>md|docx)$", re.I)
LOG_RE = re.compile(r"^Log_(?P<date>\d{4}-\d{2}-\d{2})_(?P<vendor>.+?)-Brief\.md$", re.I)
EXEC_DATE_TEXT_RE = re.compile(r"executed\s+(\d{1,2})([A-Za-z]{3})(\d{4})", re.I)
EXEC_DATE_NUM_RE = re.compile(r"executed\s+(\d{1,2})[./-](\d{1,2})[./-](\d{2,4})", re.I)
_MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
           "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}

DEFAULT_JUNK_PATTERN = r"^New folder( \(\d+\))?$"


def _name_set(value) -> set[str]:
    """A list option of folder names as a lower-case set."""
    return {s.lower() for s in C.str_list(value)}


def _name_map(value) -> dict:
    """A {"folder name": ...} option keyed by lower-case folder name."""
    return {str(k).strip().lower(): v for k, v in value.items() if str(k or "").strip()} if isinstance(value, dict) else {}


class Naming:
    """The library's naming options (see the module docstring), read once per load."""

    def __init__(self, opts: dict | None) -> None:
        opts = opts or {}
        self.categories = _name_set(opts.get("category_folders"))
        self.resellers = _name_set(opts.get("reseller_folders"))
        self.people = _name_set(opts.get("person_folders"))
        self.duplicates = {k: str(v) for k, v in _name_map(opts.get("duplicate_groups")).items() if v}
        self.aliases = {k: C.str_list(v) for k, v in _name_map(opts.get("aliases")).items()}


# ---------------------------------------------------------------- small helpers
def _iso_date(ts: float | None) -> str | None:
    if ts is None:
        return None
    try:
        return _dt.datetime.fromtimestamp(ts).strftime("%Y-%m-%d")
    except (OSError, OverflowError, ValueError):
        return None


def _end_of_day(iso: str | None) -> float | None:
    """The last second of an ISO date, as a timestamp (a brief dated in its name was written on that day)."""
    try:
        return (_dt.datetime.strptime(str(iso)[:10], "%Y-%m-%d") + _dt.timedelta(days=1, seconds=-1)).timestamp()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _yes_no(flag: bool) -> str:
    return "Yes" if flag else "No"


def _executed_dates(name: str) -> list[str]:
    """ISO dates from tokens like 'executed 30Aug2023' or 'Executed 10.17.22' in a file name."""
    out: list[str] = []
    for m in EXEC_DATE_TEXT_RE.finditer(name):
        mon = _MONTHS.get(m.group(2).lower())
        if mon:
            try:
                out.append(_dt.date(int(m.group(3)), mon, int(m.group(1))).isoformat())
            except ValueError:
                pass
    for m in EXEC_DATE_NUM_RE.finditer(name):
        y = int(m.group(3))
        y = y + 2000 if y < 100 else y
        try:
            out.append(_dt.date(y, int(m.group(1)), int(m.group(2))).isoformat())
        except ValueError:
            pass
    return out


def _strip_parens(s: str) -> str:
    return re.sub(r"\s*\([^)]*\)", "", s).strip()


def _parens(s: str) -> list[str]:
    return [p.strip() for p in re.findall(r"\(([^)]*)\)", s) if p.strip()]


def _aliases(folder: str, manual: dict | None = None) -> list[str]:
    """Folder name, the name without its parenthetical, the parenthetical, then the configured aliases."""
    out: list[str] = []
    seen: set[str] = set()

    def add(v: str) -> None:
        v = (v or "").strip()
        if v and v.lower() not in seen:
            seen.add(v.lower())
            out.append(v)

    add(folder)
    add(_strip_parens(folder))
    for p in _parens(folder):
        add(p)
    for a in (manual or {}).get(folder.strip().lower(), []):
        add(a)
    return out


def _is_brief_artifact(name: str) -> bool:
    return bool(BRIEF_RE.match(name) or LOG_RE.match(name))


# ---------------------------------------------------------------- walk
def _walk_folder(top: str, warnings: list[str], dates: filedates.FileDates | None = None) -> tuple[list[dict], list[dict]]:
    """Return (files, subfolders) for one top-level folder.

    files: {name, rel, ext, size, mtime (epoch or None), in_subfolder, undated}. mtime is the real date of the
    file: a time that is only the library upload stamp is replaced by the original, or None (undated).
    subfolders: {rel, mtime}
    """
    files: list[dict] = []
    subfolders: list[dict] = []

    def on_error(exc: OSError) -> None:
        warnings.append(f"{os.path.basename(top)}: cannot list {getattr(exc, 'filename', '')}: {exc.strerror or exc}")

    for dirpath, dirnames, filenames in os.walk(top, topdown=True, onerror=on_error, followlinks=False):
        # never descend into junctions or symlinked folders
        dirnames[:] = [d for d in sorted(dirnames, key=str.lower) if not os.path.islink(os.path.join(dirpath, d))]
        rel_dir = os.path.relpath(dirpath, top)
        if rel_dir != ".":
            try:
                dm = os.stat(dirpath).st_mtime
            except OSError:
                dm = None
            subfolders.append({"rel": rel_dir.replace("\\", "/"), "mtime": dm})
        for fn in sorted(filenames, key=str.lower):
            fp = os.path.join(dirpath, fn)
            if os.path.islink(fp):
                continue
            rel = os.path.relpath(fp, top).replace("\\", "/")
            try:
                st = os.stat(fp)
                size, mtime = st.st_size, st.st_mtime
            except OSError as exc:
                warnings.append(f"{os.path.basename(top)}: cannot stat {rel}: {exc.strerror or exc}")
                size, mtime = None, None
            undated = False
            if dates is not None and mtime is not None:
                mtime = dates.real(fp, mtime)
                undated = mtime is None
            ext = os.path.splitext(fn)[1].lower().lstrip(".")
            files.append({
                "name": fn,
                "rel": rel,
                "ext": ext,
                "size": size,
                "mtime": mtime,
                "in_subfolder": rel.split("/")[0] if "/" in rel else "",
                "undated": undated,
            })
    return files, subfolders


# ---------------------------------------------------------------- records
def _folder_record(name: str, path: str, kind: str, files: list[dict], subfolders: list[dict],
                   warnings: list[str], stamped_library: bool = False, naming: Naming | None = None,
                   fy_start: str | None = None) -> dict:
    naming = naming or Naming(None)
    key = name.strip().lower()
    ext_counts = Counter((f["ext"] or "(none)") for f in files)
    ext_counts = dict(sorted(ext_counts.items(), key=lambda kv: (-kv[1], kv[0])))
    timed = [f for f in files if f["mtime"] is not None]
    newest = max(timed, key=lambda f: f["mtime"]) if timed else None
    oldest = min(timed, key=lambda f: f["mtime"]) if timed else None
    newest_mtime = _iso_date(newest["mtime"]) if newest else None

    exec_files = [f for f in files if EXEC_RE.search(f["name"])]
    exec_dates: list[str] = []
    for f in files:
        for d in _executed_dates(f["name"]):
            if d not in exec_dates:
                exec_dates.append(d)
    exec_dates.sort()

    # brief artifacts live at the top level of the vendor folder
    briefs: list[dict] = []
    appendices: list[dict] = []
    docx: list[dict] = []
    logs: list[dict] = []
    for f in files:
        if f["in_subfolder"]:
            continue
        m = BRIEF_RE.match(f["name"])
        if m:
            if m.group("ext").lower() == "docx":
                docx.append({"file": f, "date": m.group("date")})
            elif m.group("suffix"):
                appendices.append({"file": f, "date": m.group("date")})
            else:
                briefs.append({"file": f, "date": m.group("date"), "stem": f["name"][: -len(".md")]})
            continue
        if LOG_RE.match(f["name"]):
            logs.append({"file": f})

    brief = max(briefs, key=lambda b: b["date"]) if briefs else None
    brief_path = brief["file"]["rel"] if brief else None
    brief_as_of = brief["date"] if brief else None
    brief_docx = None
    brief_appendix = None
    brief_log = None
    files_newer = 0
    if brief:
        stem = brief["stem"]
        for d in docx:
            if d["file"]["name"].lower() == (stem + ".docx").lower():
                brief_docx = d["file"]["rel"]
        if brief_docx is None and docx:
            brief_docx = max(docx, key=lambda d: d["date"])["file"]["rel"]
        for a in appendices:
            if a["file"]["name"].lower() == (stem + "_appendix.md").lower():
                brief_appendix = a["file"]["rel"]
        if brief_appendix is None and appendices:
            brief_appendix = max(appendices, key=lambda a: a["date"])["file"]["rel"]
        if logs:
            same_day = [l for l in logs if LOG_RE.match(l["file"]["name"]).group("date") == brief["date"]]
            pick = same_day or logs
            brief_log = max(pick, key=lambda l: (l["file"]["mtime"] or 0))["file"]["rel"]
        if len(briefs) > 1:
            warnings.append(f"{name}: {len(briefs)} brief .md files, using {brief_path}")
        bm = brief["file"]["mtime"]
        if bm is None:
            bm = _end_of_day(brief["date"])  # only the upload stamp is known: go by the date in the name
        if bm is None:
            warnings.append(f"{name}: brief {brief_path} has no readable modified time")
        else:
            files_newer = sum(
                1 for f in files
                if f["mtime"] is not None and f["mtime"] > bm and not _is_brief_artifact(f["name"])
            )

    sub_names = [s["rel"] for s in subfolders]
    # the subfolder holding the newest dated file; folder dates themselves moved when the library was reorganized
    in_subs = [f for f in timed if "/" in f["rel"]]
    timed_subs = [s for s in subfolders if s["mtime"] is not None]
    if in_subs:
        latest_sub = max(in_subs, key=lambda f: f["mtime"])["rel"].rsplit("/", 1)[0]
    else:
        latest_sub = max(timed_subs, key=lambda s: s["mtime"])["rel"] if (timed_subs and not stamped_library) else None
    has_req = any(seg.lower() == "req" for s in sub_names for seg in s.split("/"))

    return {
        "folder": name,
        "path": path,
        "kind": kind,
        "is_empty": _yes_no(len(files) == 0),
        "file_count": len(files),
        "undated_file_count": sum(1 for f in files if f.get("undated")),
        "root_file_count": sum(1 for f in files if not f["in_subfolder"]),
        "subfolder_count": len(subfolders),
        "subfolders": sub_names[:30],
        "ext_counts": ext_counts,
        "pdf_count": ext_counts.get("pdf", 0),
        "docx_count": ext_counts.get("docx", 0),
        "email_count": ext_counts.get("msg", 0) + ext_counts.get("eml", 0),
        "xlsx_count": ext_counts.get("xlsx", 0),
        "total_bytes": sum(f["size"] or 0 for f in files),
        "newest_mtime": newest_mtime,
        "newest_file": newest["rel"] if newest else None,
        "oldest_mtime": _iso_date(oldest["mtime"]) if oldest else None,
        "active_this_fy": _yes_no(bool(newest_mtime and fy_start and newest_mtime >= fy_start)),
        "has_executed_paper": _yes_no(bool(exec_files)),
        "executed_file_count": len(exec_files),
        "executed_dates": exec_dates[:10],
        "has_brief": _yes_no(brief is not None),
        "brief_path": brief_path,
        "brief_as_of": brief_as_of,
        "brief_docx": brief_docx,
        "brief_appendix": brief_appendix,
        "brief_log": brief_log,
        "files_newer_than_brief": files_newer,
        "has_req_subfolder": _yes_no(has_req),
        "latest_subfolder": latest_sub,
        "duplicate_group": naming.duplicates.get(key),
        "is_person": _yes_no(key in naming.people),
        "is_reseller": _yes_no(key in naming.resellers),
        "vendor_key": util.norm_name(name),
        "aliases": _aliases(name, naming.aliases),
        "file_list_dataset_key": name,
    }


def _file_record(folder: str, f: dict) -> dict:
    return {
        "folder": folder,
        "rel_path": f["rel"],
        "name": f["name"],
        "ext": f["ext"],
        "size": f["size"],
        "mtime": _iso_date(f["mtime"]),
        "is_brief_artifact": _yes_no(_is_brief_artifact(f["name"])),
        "looks_executed": _yes_no(bool(EXEC_RE.search(f["name"]))),
        "in_subfolder": f["in_subfolder"],
        **({"undated": "Yes"} if f.get("undated") else {}),
    }


# ---------------------------------------------------------------- entry point
def load(source: dict, ctx) -> LoadResult:
    opts = source.get("options") or {}
    root, moved = C.resolve_dir(source)

    try:
        junk_rx = re.compile(opts.get("junk_pattern") or DEFAULT_JUNK_PATTERN)
    except re.error as exc:
        junk_rx = re.compile(DEFAULT_JUNK_PATTERN)
        bad_pattern = f"options.junk_pattern invalid ({exc}); using default"
    else:
        bad_pattern = None
    naming = Naming(opts)
    today = getattr(ctx, "today", None) or util.today_iso()
    fy_start = C.fiscal_year_start(today, C.fy_start_month(ctx))

    warnings: list[str] = []
    if moved:
        warnings.append(moved)
    if bad_pattern:
        warnings.append(bad_pattern)
    dates = filedates.FileDates(root, opts, warnings)

    try:
        entries = sorted(os.listdir(root), key=str.lower)
    except OSError as exc:
        raise FileNotFoundError(f"cannot list {root}: {exc}") from exc

    folders: list[dict] = []
    file_records: list[dict] = []
    loose_files = 0
    for name in entries:
        p = os.path.join(root, name)
        if os.path.islink(p):
            continue
        if not os.path.isdir(p):
            loose_files += 1
            continue
        if junk_rx.search(name):
            kind = "junk"
        elif name.strip().lower() in naming.categories:
            kind = "category"
        else:
            kind = "vendor"
        try:
            files, subfolders = _walk_folder(p, warnings, dates)
        except Exception as exc:  # noqa: BLE001 - one unreadable folder must not sink the load
            warnings.append(f"{name}: walk failed: {type(exc).__name__}: {exc}")
            files, subfolders = [], []
        try:
            folders.append(_folder_record(name, p, kind, files, subfolders, warnings, dates.active, naming, fy_start))
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"{name}: record failed: {type(exc).__name__}: {exc}")
            continue
        for f in files:
            file_records.append(_file_record(name, f))
    if loose_files:
        warnings.append(f"{loose_files} loose file(s) at the top of the vendor library were ignored (only folders are inventoried)")

    bulk = dates.bulk_hours()
    for hit in bulk[:3]:
        warnings.append(f"{hit['files']} files in {hit['folders']} folders were all modified in the hour from {hit['from']}: "
                        "that looks like a bulk change to the library, not edits. If the documents did not really change, "
                        "add that time to upload_stamp_windows (vendors and briefs in sources.json), so their dates are "
                        "not read as new")
    kinds = Counter(r["kind"] for r in folders)
    extra = {
        "folder_count": len(folders),
        "vendor_count": kinds.get("vendor", 0),
        "junk_count": kinds.get("junk", 0),
        "category_count": kinds.get("category", 0),
        "file_count": len(file_records),
        "briefs": sum(1 for r in folders if r["has_brief"] == "Yes"),
        "undated_files": dates.unknown,
        "dates_restored": dates.restored,
        "bulk_change_hours": bulk[:10],
        "fiscal_year_start": fy_start,
        # folders the library used to live in: the model re-points paths recorded there (contract matrix runs)
        "former_paths": C.expand_list(opts.get("former_paths")),
    }
    # as of the newest dated file: a library that nobody adds to (a frozen copy) then shows its age
    newest = max((r["newest_mtime"] for r in folders if r.get("newest_mtime")), default=None)
    basis = "newest file in the library" if newest else "folder scanned at refresh (no dated file found)"
    if dates.unknown:
        basis += f"; {dates.unknown} files carry only the library's upload date and count as undated"
    meta = {
        "as_of": min(newest, today) if newest else today,
        "as_of_basis": basis,
        "paths": [root],
        "warnings": warnings,
        "extra": extra,
    }
    return LoadResult({"": folders, "files": file_records}, meta)
