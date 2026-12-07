"""Findings from document reviews of archived vendor file collections (JSON registers).

Source config example:
    {"id": "files", "type": "file_review", "label": "Archived vendor folders (document review)",
     "path": "data/registers", "glob": "file_review_*.json"}

Input
    "path" (resolved with util.expand) is one JSON file, or a folder whose files matching "glob" (default
    "file_review_*.json") are all read, in name order. Each register file is written by one review run over one
    collection of files (for example an archive inherited from a previous contract owner) and holds:
        {"generated": "YYYY-MM-DD...",
         "collection": {"id": "archive", "label": "Archived vendor folders", "short": "Archive",
                        "root": "folder reviewed", "as_of": "YYYY-MM-DD (when the files were last current)",
                        "counts": {...}},
         "folders":   [...]  one object per reviewed folder group: scope, mapped dashboard titles, summary
         "documents": [...]  commercial instruments read (order forms, agreements, amendments, quotes) with terms
         "checks":    [...]  a dashboard fact compared with a document; "verdict" is one of
                             confirms | contradicts | fills_gap | newer_info | older_info, "field" is one of
                             end_date | start_date | annual_amount | po | reseller | auto_renew | notice |
                             vendor | scope | knowledge_claim
         "gaps":      [...]  open contract-matrix gaps a document answers
         "additions": [...]  software contracts found in the files that the dashboard does not track
         "insights":  [...]  renewal-time facts (price caps, termination rights, history, savings)}
    Every finding is an object that cites a document and a verbatim quote; "verified" says whether a second
    reader upheld it. All keys are passed through; the loader adds collection, collection_label, as_of (the
    collection's) and rid ("<collection id>:<section>:<index>") when absent, and verdict_label / field_label
    on checks.

Datasets: "" (collections), folders, documents, checks, gaps, additions, insights. Records carry their
collection's as_of, so a date after it reads "passed, confirm" (the files cannot know what happened).
The register files are app-owned; the reviewed folders themselves are never written. No options.
"""
from __future__ import annotations

import fnmatch
import json
import os

from . import LoadResult
from ._common import normalize_dash_text
from .. import util

TYPE = "file_review"
SECTIONS = ("folders", "documents", "checks", "gaps", "additions", "insights")
# display words for the check codes (the codes stay for logic: the model keys its findings on them)
VERDICT_LABELS = {"confirms": "Confirmed", "contradicts": "Contract disagrees", "newer_info": "Newer in contract",
                  "fills_gap": "Fills a blank", "older_info": "Older contract"}
FIELD_LABELS = {"end_date": "Term end", "start_date": "Term start", "annual_amount": "Annual $", "po": "PO",
                "reseller": "Reseller", "auto_renew": "Auto-renew", "notice": "Notice terms", "vendor": "Vendor",
                "scope": "Scope", "knowledge_claim": "Knowledge-note claim"}


def _clean(v):
    """Em dashes out of every string (quotes included), recursively through lists."""
    if isinstance(v, str):
        return normalize_dash_text(v.replace(chr(0x2013), "-"))  # en dash to hyphen, em dashes per the app rule
    if isinstance(v, list):
        return [_clean(x) for x in v]
    return v


def _files(source: dict) -> list[str]:
    path = util.expand(source.get("path") or "")
    if os.path.isfile(path):
        return [path]
    if not os.path.isdir(path):
        raise FileNotFoundError(f"register folder not found: {path}")
    pat = source.get("glob") or "file_review_*.json"
    return sorted(os.path.join(path, f) for f in os.listdir(path) if fnmatch.fnmatch(f, pat))


def load(source: dict, ctx) -> LoadResult:
    out: dict[str, list[dict]] = {"": [], **{s: [] for s in SECTIONS}}
    warnings: list[str] = []
    paths = _files(source)
    if not paths:
        warnings.append("no review registers found yet")
    generated: list[str] = []
    for p in paths:
        try:
            with open(p, encoding="utf-8") as fh:
                doc = json.load(fh)
        except (OSError, ValueError) as exc:
            warnings.append(f"{os.path.basename(p)}: {exc}")
            continue
        col = dict(doc.get("collection") or {})
        cid = col.get("id") or os.path.splitext(os.path.basename(p))[0]
        col.setdefault("id", cid)
        col["register"] = p
        if doc.get("generated"):
            generated.append(str(doc["generated"])[:10])
            col["reviewed_on"] = str(doc["generated"])[:10]
        out[""].append(col)
        for sec in SECTIONS:
            for i, rec in enumerate(doc.get(sec) or []):
                if not isinstance(rec, dict):
                    continue
                r = {k: _clean(v) for k, v in rec.items()}
                r.setdefault("collection", cid)
                r.setdefault("collection_label", col.get("short") or col.get("label") or cid)
                r.setdefault("as_of", col.get("as_of"))
                r.setdefault("rid", f"{cid}:{sec}:{i}")
                if sec == "checks":
                    r["verdict_label"] = VERDICT_LABELS.get(str(r.get("verdict") or ""), r.get("verdict"))
                    r["field_label"] = FIELD_LABELS.get(str(r.get("field") or ""), r.get("field"))
                out[sec].append(r)
    as_of = max(generated) if generated else None
    basis = "; ".join(f"{c.get('short') or c.get('id')}: files current to {c.get('as_of') or 'unknown'}, reviewed "
                      f"{c.get('reviewed_on') or 'unknown'}" for c in out[""]) or "no registers"
    counts = {s: len(out[s]) for s in SECTIONS}
    return LoadResult(datasets=out, meta={"as_of": as_of, "as_of_basis": basis, "paths": paths, "warnings": warnings,
                                          "extra": {"collections": len(out[""]), **counts}})
