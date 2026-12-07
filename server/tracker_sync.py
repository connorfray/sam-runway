"""Keep the renewals tracker in step with ServiceNow and with edits made in the dashboard.

ServiceNow export (dropped on the Tracker updates view, or the one already loaded):
  * Previous $ of every tracker title becomes that title's ServiceNow spend (central contracts) for the
    fiscal year before the tracker's. A change that looks drastic (see is_drastic) waits
    for approval; the rest are written at once. A Previous $ you set in the dashboard is pinned for that sheet's year:
    ServiceNow does not overwrite it.
  * Titles that are new in ServiceNow (not in the previous export, not on the tracker, still running, with spend) are
    proposed as new tracker rows; each waits for approval.
  * Titles that dropped out of the export are listed for information.
Every write checks that the cell still holds the value the change was based on; one that changed since is marked
"stale" for review instead of being overwritten. Dashboard edits (Start Date, End Date, Previous $, FY $) are written
at once, with the same check.

State lives in data/tracker_sync.json: items, batches, the ServiceNow titles seen in the last export (sn_seen), and
pins. Writes go through server.tracker_write (backups in data/backups/tracker).

Write-back is off by default. Nothing here writes the tracker or saves an export unless dashboard.json has
"tracker_write": {"enabled": true}; the server refuses the write routes otherwise, and apply_ready and save_export
check again (write_enabled).
"""
from __future__ import annotations

import csv
import datetime as _dt
import glob
import hashlib
import io
import os
import re
import threading
import time
import uuid
from typing import Any

from server import tracker_write as TW
from server import util

STATE_PATH = os.path.join(util.DATA_DIR, "tracker_sync.json")
BACKUP_DIR = os.path.join(util.DATA_DIR, "backups", "tracker")
LOCK = threading.RLock()
MAX_DONE_ITEMS = 600          # applied, info, rejected, superseded items kept; open items are never trimmed
OPEN = ("pending", "approved", "waiting", "failed", "stale")
SN_COLUMNS = ["number", "state", "vendor", "starts", "ends", "yearly_cost", "short_description"]
CENTRAL = ("Central", "Central (line item)", "Central (earlier agreement)")
DEFAULTS = {"drastic_pct": 25, "drastic_min_usd": 2500, "drastic_abs_usd": 25000, "fill_review_usd": 25000,
            "min_rows_pct": 80, "min_titles_pct": 90}


WRITE_OFF = ("Tracker write-back is off. Set tracker_write.enabled to true in config/dashboard.json "
             "to turn it on.")


def write_enabled(config: Any) -> bool:
    """True only for dashboard.json "tracker_write": {"enabled": true}."""
    tw = config.get("tracker_write") if isinstance(config, dict) else None
    return isinstance(tw, dict) and tw.get("enabled") is True


# ---------------------------------------------------------------- state
def load() -> dict:
    st = util.read_json(STATE_PATH, None) or {}
    st.setdefault("items", [])
    st.setdefault("batches", [])
    st.setdefault("pins", {})
    st.setdefault("sn_seen", None)
    return st


def save(st: dict) -> None:
    done = [i for i in st["items"] if i.get("status") not in OPEN]
    drop = {id(i) for i in done[:-MAX_DONE_ITEMS]} if len(done) > MAX_DONE_ITEMS else set()
    st["items"] = [i for i in st["items"] if id(i) not in drop]
    st["batches"] = st["batches"][-60:]
    util.atomic_write_json(STATE_PATH, st)


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M")


def thresholds(config: dict) -> dict:
    t = dict(DEFAULTS)
    for k, v in ((config or {}).get("tracker_sync") or {}).items():
        if k in DEFAULTS and util.to_number(v) is not None:
            t[k] = float(util.to_number(v))
    return t


def _key(t: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(t or "").lower()).strip()


def _money(v: Any) -> str:
    n = util.to_number(v)
    return "blank" if n is None else f"${n:,.0f}"


# ---------------------------------------------------------------- which file
def tracker_path(state) -> str:
    """The tracker file the last refresh loaded. Refuses when the folder holds other files that also match (a
    sync conflict copy, a "- Copy"), because a write could then land where the dashboard is not looking."""
    st = next((s for s in (state.source_status or []) if isinstance(s, dict) and s.get("id") == "renewals"), None)
    paths = (st or {}).get("paths") or []
    if not paths or not os.path.isfile(paths[0]):
        raise TW.TrackerError("the dashboard has not loaded the renewals tracker yet; refresh and try again")
    path = paths[0]
    src = next((s for s in state.sources.get("sources", []) if s.get("id") == "renewals"), {}) or {}
    folder = os.path.dirname(path)
    others = [p for p in glob.glob(os.path.join(folder, src.get("glob") or "CURRENT*Renewals*Tracker*.xlsx"))
              if os.path.normcase(p) != os.path.normcase(path) and not os.path.basename(p).startswith("~$")]
    if others:
        names = ", ".join(os.path.basename(p) for p in others[:3])
        raise TW.TrackerAmbiguous(f"the tracker folder also holds {names}; remove or rename the extra copy so the dashboard "
                              "and the writer use the same file, then refresh")
    return path


def sheet_fy(datasets: dict) -> int | None:
    """The tracker's fiscal year as a number (2027 for a sheet labelled FY27), from its rows' fy_label."""
    for r in datasets.get("renewals") or []:
        m = re.match(r"FY\s?(\d{2})", str(r.get("fy_label") or ""))
        if m:
            return 2000 + int(m.group(1))
    return None


def fy_money_column(datasets: dict) -> str | None:
    fy = sheet_fy(datasets)
    return f"FY{fy % 100:02d} $" if fy else None


# ---------------------------------------------------------------- proposals from ServiceNow
def sn_title_keys(datasets: dict) -> dict:
    """ServiceNow titles in the loaded export {key: title}: tracker titles it covers and titles it holds alone."""
    return {_key(t.get("name")): t.get("name") for t in datasets.get("sn_title_spend") or [] if t.get("name")}


def is_drastic(old: float | None, new: float, th: dict) -> bool:
    """Drastic: a change of drastic_abs_usd or more; or drastic_pct percent and drastic_min_usd or more; or filling a
    blank cell (or replacing an explicit $0) with fill_review_usd or more."""
    if old is None or old == 0:
        return new >= th["fill_review_usd"] or (old == 0 and new >= th["drastic_min_usd"])
    diff = abs(new - old)
    return diff >= th["drastic_abs_usd"] or (diff >= th["drastic_min_usd"] and diff / abs(old) * 100 >= th["drastic_pct"])


def _central_spend(datasets: dict, fy: int) -> dict:
    """ServiceNow spend per tracker title for one fiscal year, central contracts only."""
    out: dict[str, float] = {}
    for r in datasets.get("sn_fy_spend") or []:
        if r.get("entity_id") and r.get("fy_year") == fy and r.get("stream") in CENTRAL:
            out[r["entity_id"]] = out.get(r["entity_id"], 0.0) + (util.to_number(r.get("amount")) or 0)
    return out


def propose(datasets: dict, config: dict, st: dict, batch: str, previous_seen: dict | None) -> list[dict]:
    th = thresholds(config)
    items: list[dict] = []
    pins = st.get("pins") or {}
    fy = sheet_fy(datasets) or (util.fiscal_year(util.today_iso()) or 0)
    target = fy - 1
    label = f"FY{target % 100:02d}"
    spend = _central_spend(datasets, target)
    rejected = {(i.get("entity_id"), i.get("column"), round(util.to_number(i.get("new")) or 0, 2))
                for i in st["items"] if i.get("status") == "rejected" and i.get("kind") == "set"}
    open_by_cell = {(i.get("entity_id"), i.get("column")): i for i in st["items"]
                    if i.get("status") in ("pending", "approved", "waiting", "failed", "stale") and i.get("kind") == "set"}
    for r in datasets.get("renewals") or []:
        eid = r.get("entity_id")
        sn = spend.get(eid)
        if not eid or not sn or sn <= 0:
            continue
        new = round(sn, 2)
        old = util.to_number(r.get("tracker_previous"))
        if old is not None and abs(new - old) < 1:
            continue
        pin = (pins.get(eid) or {}).get("Previous $")
        base = {"id": uuid.uuid4().hex[:12], "batch": batch, "entity_id": eid, "title": r.get("title"), "row": r.get("_row"),
                "column": "Previous $", "old": old, "new": new, "at": _now(), "sheet_fy": fy}
        if pin and pin.get("fy") in (None, fy):
            items.append(dict(base, kind="info", status="info", drastic=False,
                              reason=f"You set Previous $ to {_money(pin.get('value'))} in the dashboard; ServiceNow {label} is "
                                     f"{_money(new)}. Kept your figure."))
            continue
        if (eid, "Previous $", new) in rejected:
            continue   # you rejected this exact change before
        prior = open_by_cell.get((eid, "Previous $"))
        if prior is not None:
            if abs((util.to_number(prior.get("new")) or 0) - new) < 1:
                continue   # the same change is already waiting
            prior["status"], prior["note"] = "superseded", f"replaced by a newer ServiceNow figure ({_money(new)})"
        drastic = is_drastic(old, new, th)
        why = f"ServiceNow {label} spend (central contracts)"
        if drastic:
            why += ": " + (f"{(new - old) / abs(old) * 100:+.0f}% ({_money(old)} to {_money(new)})" if old else
                           f"fills {'a blank' if old is None else 'a $0'} cell with {_money(new)}") + " versus the tracker"
        items.append(dict(base, kind="set", status="pending" if drastic else "approved", drastic=drastic, reason=why))

    # titles new in ServiceNow: not in the previous export, not on the tracker, still running, with spend
    if previous_seen is not None:
        today = util.today_iso()
        on_tracker = {TW.norm_title(r.get("title")) for r in datasets.get("renewals") or []}
        proposed = {TW.norm_title(i.get("title")) for i in st["items"] if i.get("kind") == "new_row" and i.get("status") in OPEN + ("rejected",)}
        spend_rows = datasets.get("sn_spend") or []
        for t in datasets.get("sn_title_spend") or []:
            key, nt = _key(t.get("name")), TW.norm_title(t.get("name"))
            if t.get("on_tracker") == "Yes" or key in previous_seen or nt in on_tracker or nt in proposed:
                continue
            kids = [k for k in spend_rows if k.get("entity_name") == t.get("name") and k.get("stream") != "No cost recorded"]
            if not kids or max(str(k.get("ends") or "") for k in kids) < today:
                continue   # nothing running any more
            money = max(util.to_number(t.get(f)) or 0 for f in ("sn_prev_fy", "sn_cur_fy", "sn_next_fy"))
            if money <= 0:
                continue
            current = [k for k in kids if str(k.get("starts") or "") <= today <= str(k.get("ends") or "")]
            pick = min(current, key=lambda k: str(k.get("ends") or "")) if current else \
                min((k for k in kids if str(k.get("starts") or "") > today), key=lambda k: str(k.get("starts") or ""))
            values = {"Title": t.get("name"), "Reseller": t.get("vendor") or pick.get("vendor"),
                      "Start Date": pick.get("starts"), "End Date": pick.get("ends"),
                      "Previous $": round(_central_spend_one(datasets.get("sn_fy_spend") or [], t.get("name"), target), 2) or None,
                      "Notes / Next Steps": f"{time.strftime('%m/%d/%y')}: added from the ServiceNow export "
                                            f"({len(kids)} child contract{'s' if len(kids) != 1 else ''}); review"}
            proposed.add(nt)
            items.append({"id": uuid.uuid4().hex[:12], "batch": batch, "kind": "new_row", "status": "pending", "drastic": True,
                          "entity_id": None, "title": t.get("name"), "row": None, "column": "(new row)", "old": None,
                          "new": values, "at": _now(),
                          "reason": f"New in ServiceNow: {_money(util.to_number(t.get('sn_cur_fy')) or 0)} this fiscal year, "
                                    f"current term ends {pick.get('ends') or '?'}. Approve to add it to the tracker."})
        now_keys = sn_title_keys(datasets)
        for key, title in previous_seen.items():
            if key not in now_keys:
                items.append({"id": uuid.uuid4().hex[:12], "batch": batch, "kind": "info", "status": "info", "drastic": False,
                              "entity_id": None, "title": title, "row": None, "column": "", "old": None, "new": None, "at": _now(),
                              "reason": "No longer in the ServiceNow export (retired or renamed?). Nothing was changed."})
    return items


def _central_spend_one(fy_rows: list, name: str, fy: int) -> float:
    """A title's central spend in one fiscal year, from the model's split of its child contracts (sn_fy_spend: each
    child's cost spread over the fiscal years by days, util.fy_split), so it matches the dashboard."""
    total = 0.0
    for r in fy_rows:
        if r.get("entity_name") == name and r.get("fy_year") == fy and r.get("stream") in CENTRAL + ("Not on tracker",):
            total += util.to_number(r.get("amount")) or 0
    return total


# ---------------------------------------------------------------- applying
def _write(items: list[dict], path: str, reason: str, make_backup: bool) -> dict:
    edits = [{"title": i["title"], "row": i.get("row"), "column": i["column"], "value": i["new"], "expect": i.get("old")}
             for i in items if i["kind"] == "set"]
    rows = [i["new"] for i in items if i["kind"] == "new_row"]
    return TW.write(path, edits, rows, backup_dir=BACKUP_DIR, reason=reason, make_backup=make_backup)


def _mark(items: list[dict], status: str, error: str | None = None) -> None:
    stamp = _now()
    for i in items:
        i["status"], i["error"] = status, error
        if status == "applied":
            i["applied_at"] = stamp


def apply_ready(st: dict, state, reason: str) -> dict:
    """Write every approved or waiting item, in one write when possible. Updates item statuses in st (caller saves).
    A pinned cell is skipped; a cell that changed since the proposal is marked stale; the tracker open in Excel
    leaves items waiting; an item that cannot be written fails alone and the rest still go."""
    if not write_enabled(getattr(state, "config", None)):
        return {"written": 0, "error": WRITE_OFF}
    ready = [i for i in st["items"] if i.get("status") in ("approved", "waiting") and i.get("kind") in ("set", "new_row")]
    if not ready:
        return {"written": 0}
    for i in ready:   # a figure you set yourself since this was proposed wins
        pin = (st.get("pins", {}).get(i.get("entity_id")) or {}).get(i.get("column")) if i["kind"] == "set" else None
        if pin and pin.get("fy") in (None, i.get("sheet_fy")):
            i["status"], i["note"] = "info", f"not written: you set {i['column']} to {_money(pin.get('value'))} in the dashboard"
    ready = [i for i in ready if i["status"] in ("approved", "waiting")]
    if not ready:
        return {"written": 0}
    try:
        path = tracker_path(state)
    except TW.TrackerError as exc:
        _mark(ready, "waiting", str(exc))
        return {"written": 0, "waiting": len(ready), "error": str(exc)}
    out = {"written": 0, "failed": 0, "waiting": 0, "stale": 0}
    todo, need_backup = list(ready), True   # until a write has actually made a backup
    while todo:
        try:
            res = _write(todo, path, reason, make_backup=need_backup)
            _mark(todo, "applied")
            out["written"] += len(todo)
            out["backup"] = out.get("backup") or res.get("backup")
            return out
        except TW.TrackerBusy as exc:
            _mark(todo, "waiting", str(exc))
            out["waiting"] += len(todo)
            out["error"] = str(exc)
            return out
        except TW.TrackerConflict as exc:
            sets = [i for i in todo if i["kind"] == "set"]
            stale = [sets[k] for k in exc.indices]
            for k, i in zip(exc.indices, stale):
                cur = exc.current.get(k)
                i["status"], i["error"], i["current"] = "stale", None, util.to_number(cur) if TW.is_money(i["column"]) else cur
                i["note"] = f"the tracker now holds {_money(cur) if TW.is_money(i['column']) else cur}; approve again to write over it"
            out["stale"] += len(stale)
            todo = [i for i in todo if i not in stale]  # nothing was written (or backed up) by the refused try
        except TW.TrackerError as exc:
            if len(todo) == 1:
                msg = str(exc)
                if "already on the tracker" in msg:
                    todo[0]["status"], todo[0]["note"] = "info", msg
                else:
                    _mark(todo, "failed", msg)
                    out["failed"] += 1
                return out
            # one by one, so a single bad item does not hold up the rest; the first write that goes through takes the backup
            for i in todo:
                r = apply_ready_one(i, path, reason, make_backup=need_backup)
                if r == "written":
                    need_backup = False
                out[r] = out.get(r, 0) + 1
            return out
    return out


def apply_ready_one(i: dict, path: str, reason: str, make_backup: bool = False) -> str:
    try:
        _write([i], path, reason, make_backup=make_backup)
        _mark([i], "applied")
        return "written"
    except TW.TrackerBusy as exc:
        _mark([i], "waiting", str(exc))
        return "waiting"
    except TW.TrackerConflict as exc:
        cur = exc.current.get(0)
        i["status"], i["error"], i["current"] = "stale", None, util.to_number(cur) if TW.is_money(i["column"]) else cur
        i["note"] = f"the tracker now holds {_money(cur) if TW.is_money(i['column']) else cur}; approve again to write over it"
        return "stale"
    except TW.TrackerError as exc:
        if "already on the tracker" in str(exc):
            i["status"], i["note"] = "info", str(exc)
            return "info"
        _mark([i], "failed", str(exc))
        return "failed"


def decide(st: dict, ids: list[str], decision: str) -> int:
    n = 0
    for i in st["items"]:
        if i["id"] in ids and i.get("status") in ("pending", "failed", "waiting", "stale"):
            if i.get("status") == "stale" and decision == "approve" and "current" in i:
                i["old"] = i.pop("current")   # you have seen the tracker's newer figure: write over it
            i["status"] = "approved" if decision == "approve" else "rejected"
            i["decided_at"] = _now()
            n += 1
    return n


# ---------------------------------------------------------------- ServiceNow upload
def parse_export(text: str) -> tuple[list[str], list[dict]]:
    rd = csv.DictReader(io.StringIO((text or "").lstrip("\ufeff")))
    header = [h or "" for h in (rd.fieldnames or [])]
    return header, [r for r in rd if any((v or "").strip() for v in r.values() if isinstance(v, str))]


def validate_csv(text: str) -> list[str]:
    """Problems that make an uploaded file unusable as a ServiceNow export (empty list when it is usable)."""
    header, rows = parse_export(text)
    names = [h.strip() for h in header]
    missing = [c for c in SN_COLUMNS if c not in names]
    if missing:
        wrong_case = [c for c in missing if c in [n.lower() for n in names]]
        if wrong_case:
            return [f"column names must be lowercase as ServiceNow exports them ({', '.join(wrong_case)})"]
        return [f"missing columns: {', '.join(missing)} (export the ast_contract table with these fields)"]
    if not rows:
        return ["the file has a header but no rows"]
    return []


def compare_with_loaded(text: str, datasets: dict, th: dict) -> list[str]:
    """Warnings when an export looks partial next to the one loaded now (fewer rows or titles, e.g. a filtered view)."""
    _h, rows = parse_export(text)
    loaded = datasets.get("sn_children") or []
    if not loaded:
        return []
    n_new, n_old = len(rows), len(loaded)
    from server.loaders.sn_child_contracts import split_title   # the loader's own title rule, so the sets compare
    titles_new = {_key(split_title(r.get("short_description") or "")[0]) for r in rows}
    titles_old = {_key(r.get("title")) for r in loaded}
    out = []
    if n_new < n_old * th["min_rows_pct"] / 100:
        out.append(f"it has {n_new} rows; the export loaded now has {n_old}")
    if titles_old and len(titles_new & titles_old) < len(titles_old) * th["min_titles_pct"] / 100:
        out.append(f"it covers {len(titles_new & titles_old)} of the {len(titles_old)} contract titles in the export loaded now")
    return out


def save_export(text: str, folder: str) -> tuple[str, bool]:
    """Write the export into the ServiceNow exports folder as ast_contract_<M.D.YY>.csv (never over another file).
    Returns (path, is_new); an identical export already in the folder is reused instead of saved again."""
    os.makedirs(folder, exist_ok=True)
    body = text.lstrip("\ufeff").encode("utf-8")
    digest = hashlib.sha1(body).hexdigest()
    for p in glob.glob(os.path.join(folder, "ast_contract*.csv")):
        try:
            if hashlib.sha1(open(p, "rb").read().lstrip(b"\xef\xbb\xbf")).hexdigest() == digest:
                os.utime(p)   # make it the newest, so the loaders pick it
                return p, False
        except OSError:
            pass
    d = _dt.date.today()
    base = f"ast_contract_{d.month}.{d.day}.{d.year % 100}"
    dest = os.path.join(folder, base + ".csv")
    n = 2
    while os.path.exists(dest):
        dest = os.path.join(folder, f"{base} ({n}).csv")
        n += 1
    tmp = dest + ".part"
    with open(tmp, "wb") as fh:
        fh.write(body)
    os.replace(tmp, dest)
    return dest, True


def record_edit(st: dict, entity_id: str, title: str, written: list[dict], sheet_year: int | None) -> None:
    """Log dashboard edits as applied items, pin a Previous $ you set, and retire open proposals for those cells."""
    stamp = _now()
    batch = "edit-" + uuid.uuid4().hex[:8]
    for w in written:
        for i in st["items"]:
            if i.get("entity_id") == entity_id and i.get("column") == w["column"] and i.get("status") in OPEN:
                i["status"], i["note"] = "superseded", "replaced by your edit in the dashboard"
        st["items"].append({"id": uuid.uuid4().hex[:12], "batch": batch, "kind": "edit", "status": "applied", "drastic": False,
                            "entity_id": entity_id, "title": w["title"], "row": w["row"], "column": w["column"],
                            "old": w["old"], "new": w["new"], "at": stamp, "applied_at": stamp, "reason": "Your edit in the dashboard"})
        if w["column"] == "Previous $":
            if w["new"] is None:
                st["pins"].get(entity_id, {}).pop("Previous $", None)
            else:
                st["pins"].setdefault(entity_id, {})["Previous $"] = {"value": w["new"], "at": stamp, "title": title, "fy": sheet_year}
