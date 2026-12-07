"""Annual prices by fiscal year, verified against vendor documentation (a JSON register).

Source config example:
    {"id": "prices", "type": "price_review", "label": "Annual prices verified against vendor documentation",
     "path": "data/registers/price_points.json"}

Input
    One JSON file ("path", resolved with util.expand; a missing file loads as an empty dataset with a warning).
    The register is written by a review of the tracker's Previous $ and current-year $ columns against the
    vendor folders (executed order forms, renewals, signed quotes, invoices):
        {"generated": "YYYY-MM-DD...",            the first 10 characters become the as-of date
         "items": [                               one object per tracker title
            {"entity_id": "...", "title": "Brightwell Insight",
             "previous_check": "matches" | "wrong" | "not like-for-like" | "no documentation",
             "current_check":  (same four values),
             "corrected_previous": number or null, "corrected_current": number or null,
             "scope_note": "...", "notes": "...",
             "points": [                          one object per documented price
                {"fiscal_year": 2027, "period_start": "YYYY-MM-DD", "period_end": "YYYY-MM-DD",
                 "annual_amount": 1234.5, "basis": "order form", "executed": true,
                 "path": "path of the document", "page": 2, "quote": "verbatim text"}]}]}
    Every key of an item other than "points" is passed through unchanged; point_count is added.

Datasets: "" (one record per title), points (one record per price point, with entity_id and title copied from
its item and _links.document set from path, resolved with util.expand). En dashes become hyphens and em dashes are normalized in every string.
No options.
"""
from __future__ import annotations

import json
import os

from . import LoadResult
from ._common import normalize_dash_text
from .. import util

TYPE = "price_review"


def _clean(v):
    if isinstance(v, str):
        return normalize_dash_text(v.replace(chr(0x2013), "-"))
    return v


def load(source: dict, ctx) -> LoadResult:
    path = util.expand(source.get("path") or "")
    if not os.path.isfile(path):
        return LoadResult(datasets={"": [], "points": []}, meta={"as_of": None, "as_of_basis": "no price review yet",
                                                                 "paths": [], "warnings": [f"not found: {path}"]})
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    titles, points = [], []
    for it in doc.get("items") or []:
        if not isinstance(it, dict):
            continue
        rec = {k: _clean(v) for k, v in it.items() if k != "points"}
        pts = [p for p in (it.get("points") or []) if isinstance(p, dict)]
        rec["point_count"] = len(pts)
        titles.append(rec)
        for p in pts:
            q = {k: _clean(v) for k, v in p.items()}
            q["entity_id"] = it.get("entity_id")
            q["title"] = it.get("title")
            if q.get("path"):
                q["_links"] = {"document": util.expand(str(q["path"]))}  # a relative path is under the app folder
            points.append(q)
    as_of = str(doc.get("generated") or "")[:10] or None
    return LoadResult(datasets={"": titles, "points": points},
                      meta={"as_of": as_of, "as_of_basis": f"price review of {len(titles)} titles, {len(points)} documented prices",
                            "paths": [path], "warnings": []})
