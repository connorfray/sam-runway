"""Dataset snapshots and the "what changed" diff.

Every refresh stores a copy of selected datasets under data/snapshots/<dataset>/<as_of>.json,
one file per source as-of date. Each snapshot carries a content hash: re-reading the same file
never creates a new snapshot, and when a sheet is edited in place (same as-of date, different
content) its snapshot is overwritten and the rewrite is noted in the file and in the diff info.
A source with no as-of date is not recorded.
``diff_latest`` compares each snapshot of the last 14 days (``window_days``) with the one before it and
returns dated change records that the dashboard shows as the ``changes`` dataset, newest first.
Only fields present in both snapshots (and still tracked by the spec) are compared; fields
skipped for that reason are listed in the info.

Renewal status is not tracked: the loader recomputes it as of today, not as of the sheet date.

Configure in config/dashboard.json (merged over DEFAULT_SPEC):
    "snapshots": {
      "renewals": {"key": "title", "fields": ["po_issued", "end_date", "notice_by", "fy_dollars", "notes"]},
      "sn": {"enabled": false}
    }
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import time
from typing import Any

from . import util

SNAP_DIR = os.path.join(util.DATA_DIR, "snapshots")

DEFAULT_SPEC = {
    "renewals": {"key": "title", "label": "Renewals sheet",
                 "fields": ["po_issued", "end_date", "notice_by", "fy_dollars", "sam_owner",
                            "procurement_assignee", "service_owner", "notes", "po_current", "reseller",
                            "intake_ticket", "notice_required", "start_date"]},
    "sn": {"key": "key", "label": "ServiceNow export", "fields": ["state", "ends", "starts", "vendor"]},
}

# what the last record() call did per dataset (written, overwritten, unchanged, skipped ...); shown in diff info
LAST_RECORD: dict[str, str] = {}


def _spec(config: dict, include_disabled: bool = False) -> dict:
    spec = copy.deepcopy(DEFAULT_SPEC)
    for k, v in ((config or {}).get("snapshots") or {}).items():
        if isinstance(v, dict):
            spec[k] = {**spec.get(k, {}), **v}
    if include_disabled:
        return spec
    return {k: v for k, v in spec.items() if v.get("enabled", True) is not False}


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name)


def _slim(recs: list, key: str, fields: list[str]) -> list[dict]:
    slim = []
    for r in recs:
        if not isinstance(r, dict):
            continue
        row = {"_key": r.get(key)}
        for f in fields:
            row[f] = r.get(f)
        slim.append(row)
    return slim


def content_hash(fields: list[str], records: list[dict]) -> str:
    blob = json.dumps({"fields": list(fields), "records": records}, sort_keys=True, ensure_ascii=False,
                      default=util._json_default)
    return hashlib.sha1(blob.encode("utf-8")).hexdigest()


def _stored_hash(doc: dict) -> str | None:
    if not isinstance(doc, dict):
        return None
    return doc.get("content_hash") or content_hash(doc.get("fields") or [], doc.get("records") or [])


def _write(path: str, name: str, as_of: str, key: str, fields: list[str], source_paths: list, slim: list,
           previous: dict | None = None, reason: str | None = None) -> None:
    doc = {"dataset": name, "as_of": as_of, "key": key, "fields": list(fields), "source_paths": list(source_paths or []),
           "content_hash": content_hash(fields, slim), "written_at": time.strftime("%Y-%m-%d %H:%M:%S")}
    rewrites = list((previous or {}).get("rewrites") or [])
    if previous is not None:
        rewrites.append({"at": doc["written_at"], "reason": reason or "content changed",
                         "previous_hash": _stored_hash(previous), "previous_written_at": previous.get("written_at")})
        doc["rewrites"] = rewrites[-20:]
    doc["records"] = slim
    util.atomic_write_json(path, doc, keep_backup=False)


def record(datasets: dict, statuses: list, config: dict) -> list[str]:
    """Store a snapshot per configured dataset for the source's as-of date.

    No snapshot exists yet for that date: write it. One exists with the same content hash: leave it.
    One exists with different content (the sheet was edited in place, or the tracked fields changed):
    overwrite it and note the rewrite in the file. No as-of date: skip.
    """
    written: list[str] = []
    by_source = {s.get("id"): s for s in statuses if isinstance(s, dict)}
    for name, spec in _spec(config, include_disabled=True).items():
        if spec.get("enabled", True) is False:
            LAST_RECORD[name] = "disabled in config"
            continue
        recs = datasets.get(name)
        if not isinstance(recs, list) or not recs:
            continue
        src = by_source.get(name.split(".")[0]) or {}
        if src.get("status") not in (None, "ok"):
            LAST_RECORD[name] = f"skipped: source status {src.get('status')}"
            continue
        as_of = src.get("as_of")
        if not as_of:
            LAST_RECORD[name] = "skipped: source has no as-of date"
            continue
        key = spec.get("key") or "title"
        fields = list(spec.get("fields") or [])
        slim = _slim(recs, key, fields)
        folder = os.path.join(SNAP_DIR, _safe(name))
        path = os.path.join(folder, f"{_safe(str(as_of))}.json")
        previous = None
        reason = None
        if os.path.exists(path):
            previous = util.read_json(path, None)
            if isinstance(previous, dict) and _stored_hash(previous) == content_hash(fields, slim):
                LAST_RECORD[name] = f"unchanged ({as_of})"
                continue
            if not isinstance(previous, dict):
                previous, reason = {}, "previous snapshot unreadable"
            elif list(previous.get("fields") or []) != fields:
                reason = "tracked fields changed"
            else:
                reason = "sheet edited in place (same as-of date, different content)"
        _write(path, name, as_of, key, fields, src.get("paths") or [], slim, previous, reason)
        LAST_RECORD[name] = f"overwritten ({as_of}): {reason}" if previous is not None else f"written ({as_of})"
        written.append(path)
    return written


def reseed(dataset: str, loader_source_cfg: dict, config: dict | None = None, files: list[str] | None = None) -> list[dict]:
    """Rewrite existing snapshots of a dataset with the current spec fields.

    Each snapshot is rebuilt by running the source's loader on the file recorded in its
    source_paths (loader_source_cfg is the source entry from sources.json; its path is replaced
    by that file). The snapshot keeps its as-of date. Returns one result dict per file.
    Run by hand (never at startup), e.g. after the tracked fields change.
    """
    from .loaders import LoadContext, discover  # local import: loaders import util, not snapshots

    spec = _spec(config or {}, include_disabled=True).get(dataset)
    if not spec:
        raise ValueError(f"no snapshot spec for dataset {dataset!r}")
    registry = discover()
    fn = registry.get(loader_source_cfg.get("type"))
    if fn is None:
        raise ValueError(f"unknown loader type {loader_source_cfg.get('type')!r}")
    sid = dataset.split(".")[0]
    suffix = dataset[len(sid) + 1:] if "." in dataset else ""
    key = spec.get("key") or "title"
    fields = list(spec.get("fields") or [])
    results = []
    for path in (files or _list(dataset)):
        doc = util.read_json(path, None)
        if not isinstance(doc, dict):
            results.append({"snapshot": path, "ok": False, "error": "snapshot unreadable"})
            continue
        src_file = next((p for p in (doc.get("source_paths") or []) if p and os.path.isfile(p)), None)
        if not src_file:
            results.append({"snapshot": path, "ok": False, "error": f"source file missing: {doc.get('source_paths')}"})
            continue
        src = dict(loader_source_cfg, path=src_file)
        src.pop("glob", None)
        src.pop("pick", None)
        ctx = LoadContext(config=config or {}, roots=[], previous={}, today=util.today_iso())
        res = fn(src, ctx)
        recs = (res.datasets or {}).get(suffix) or []
        loader_as_of = (res.meta or {}).get("as_of")
        as_of = doc.get("as_of") or loader_as_of
        slim = _slim(recs, key, fields)
        _write(path, dataset, as_of, key, fields, [src_file], slim, doc, "reseeded with the current tracked fields")
        results.append({"snapshot": path, "ok": True, "as_of": as_of, "loader_as_of": loader_as_of,
                        "records": len(slim), "fields": fields, "source": src_file})
    return results


def _list(name: str) -> list[str]:
    folder = os.path.join(SNAP_DIR, _safe(name))
    if not os.path.isdir(folder):
        return []
    files = [f for f in os.listdir(folder) if f.endswith(".json")]
    files.sort()  # ISO dates sort chronologically
    return [os.path.join(folder, f) for f in files]


def _fmt(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


DEFAULT_WINDOW_DAYS = 14


def _diff_pair(name: str, label: str, spec: dict, old: dict, new: dict) -> tuple[list[dict], list[str], list[str]]:
    """Change records between two snapshots of one dataset, the fields compared and the fields skipped."""
    old_as_of, new_as_of = old.get("as_of"), new.get("as_of")
    spec_fields = list(spec.get("fields") or [])
    old_fields = old.get("fields") or spec_fields
    new_fields = new.get("fields") or spec_fields
    fields = [f for f in spec_fields if f in old_fields and f in new_fields]
    skipped = sorted({f for f in list(spec_fields) + list(old_fields) + list(new_fields) if f not in fields})
    names = spec.get("labels") if isinstance(spec.get("labels"), dict) else {}
    old_by = {str(r.get("_key")).strip().lower(): r for r in old.get("records", []) if r.get("_key") is not None}
    new_by = {str(r.get("_key")).strip().lower(): r for r in new.get("records", []) if r.get("_key") is not None}
    out: list[dict] = []

    def add(k: str, row: dict, field: str, change: str, ov: Any, nv: Any, text: str) -> None:
        out.append({"id": f"{name}|{k}|{field if change == 'changed' else change}|{new_as_of}", "dataset": name,
                    "source_label": label, "key": row.get("_key"), "title": row.get("_key"), "field": field,
                    "field_label": names.get(field) or field, "change": change, "old": ov, "new": nv, "date": new_as_of,
                    "old_as_of": old_as_of, "new_as_of": new_as_of, "label": f"{row.get('_key')}: {text}"})

    for k, nr in new_by.items():
        orow = old_by.get(k)
        if orow is None:
            add(k, nr, "(row)", "added", None, "new row", f"new row in {label}")
            continue
        for f in fields:
            ov, nv = orow.get(f), nr.get(f)
            if _fmt(ov) != _fmt(nv):
                add(k, nr, f, "changed", ov, nv, f"{names.get(f) or f} changed")
    for k, orow in old_by.items():
        if k not in new_by:
            add(k, orow, "(row)", "removed", "row present", None, f"row removed from {label}")
    return out, fields, skipped


def diff_latest(config: dict, today: str | None = None) -> tuple[list[dict], dict]:
    """Change records for every configured dataset over a rolling window, newest first.

    Each snapshot dated inside the window (snapshots.<dataset>.window_days, default 14, counted back from today) is
    compared with the snapshot before it, and every change carries the date of the snapshot it first appeared in
    ("date"). A change therefore stays listed for the whole window instead of vanishing when the next day's snapshot is
    written. Snapshots with the same content as the one before add nothing."""
    import datetime as _dt

    changes: list[dict] = []
    info: dict = {}
    try:
        today_d = _dt.date.fromisoformat(str(today or util.today_iso())[:10])
    except ValueError:
        today_d = _dt.date.today()
    for name, spec in _spec(config).items():
        files = _list(name)
        info[name] = {"snapshots": [os.path.basename(f)[:-5] for f in files]}
        if name in LAST_RECORD:
            info[name]["recorded"] = LAST_RECORD[name]
        try:
            window = max(1, int(spec.get("window_days") or DEFAULT_WINDOW_DAYS))
        except (TypeError, ValueError):
            window = DEFAULT_WINDOW_DAYS
        start = (today_d - _dt.timedelta(days=window)).isoformat()
        info[name].update({"window_days": window, "window_from": start})
        if len(files) < 2:
            continue
        label = spec.get("label") or name
        docs: dict[int, dict] = {}

        def doc(i: int, files=files, docs=docs) -> dict:
            if i not in docs:
                docs[i] = util.read_json(files[i], {}) or {}
            return docs[i]

        n, pairs, skipped_all, notes = 0, 0, set(), []
        compared_fields: list[str] = []
        for i in range(len(files) - 1, 0, -1):
            newest_pair = i == len(files) - 1
            in_window = os.path.basename(files[i])[:-5] >= start
            if not in_window and not newest_pair:
                break  # file names are as-of dates, oldest first: nothing earlier is in the window
            old, new = doc(i - 1), doc(i)
            if newest_pair:
                # the newest pair is always described (Settings shows it), even when it lies before the window
                info[name]["compared"] = [old.get("as_of"), new.get("as_of")]
                for d in (old, new):
                    for rw in (d.get("rewrites") or [])[-3:]:
                        notes.append(f"{d.get('as_of')} snapshot rewritten {rw.get('at')}: {rw.get('reason')}")
            if not in_window:
                break
            pairs += 1
            if _stored_hash(old) == _stored_hash(new) and (old.get("fields") or []) == (new.get("fields") or []):
                continue
            found, fields, skipped = _diff_pair(name, label, spec, old, new)
            compared_fields = compared_fields or fields
            skipped_all.update(skipped)
            changes.extend(found)
            n += len(found)
        if skipped_all:
            info[name]["fields_skipped"] = sorted(skipped_all)
            info[name]["fields_skipped_note"] = ("not compared because a field is missing from one of the two snapshots "
                                                 "or is no longer tracked; reseed the snapshots to compare it")
        if notes:
            info[name]["notes"] = notes
        info[name].update({"fields_compared": compared_fields or list(spec.get("fields") or []), "changes": n,
                           "snapshots_in_window": pairs})
    changes.sort(key=lambda c: (str(c.get("date") or ""), str(c.get("dataset") or "")), reverse=True)
    return changes, info
