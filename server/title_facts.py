"""Everything the dashboard knows about one title, for questions such as "what are we paying for Brightwell Insight",
"spend history for Halden Backup" or "when does Quillmark Sign end and is notice required". Read only.

Built from the datasets the dashboard already merges (tracker, ServiceNow spend, contract matrix, briefs, vendor folder
reviews, verified and historical prices, knowledge notes, dated items, quality findings, your saved notes). Used by
GET /api/title and GET /api/titles on the local server, and by "app.py title" and "app.py titles", which read the saved
cache, so a lookup works with the server off.

Levels: "overview" (the default: the key facts of every area, small enough to read in one go), one "section" at full
detail (tracker, servicenow, price_history, contract_matrix, brief, vendor_files_review, vendor_folder, knowledge_notes,
dated_items, data_quality, changes), or "full" (every section at full detail).

Left out: the seat license holders (ai_seats), contact lists and signatories, and colleague names (the owner columns,
assignee, owners of dated items) unless owners=True. ServiceNow lines that match no tracker title are
findable as kind "servicenow-only" (ids starting "snt:").
"""
from __future__ import annotations

import datetime as _dt
import difflib
import os
import re
from collections import defaultdict
from typing import Any

SECTIONS = ("tracker", "servicenow", "price_history", "contract_matrix", "brief", "vendor_files_review", "vendor_folder",
            "knowledge_notes", "dated_items", "data_quality", "changes")
DROP = {"_row", "_links", "_sheet", "_source_file", "annotation_key", "search_text", "rid", "people", "vendor_contacts",
        "signatory_customer", "signatory_vendor", "owner_hint", "title_key", "vendor_token", "service_owner_list",
        "raw_renewal_status", "raw_fy_qtr_due", "first_seen_run", "last_updated_run", "bottom_line_keyed",
        "bottom_line_citations", "mode_source", "log_path", "header_vendor", "_row_hash"}
OWNER_FIELDS = {"service_owner", "sam_owner", "procurement_assignee", "owner", "tracker_service_owner",
                "tracker_service_owner_primary", "tracker_procurement_assignee", "assignee"}
TEXT = {"overview": 400, "section": 20000, "full": 20000}
LONG_FIELDS = {"scope_note", "notes", "bottom_line", "next_action", "posture", "on_the_table", "basis", "check_note",
               "message", "text_md", "status_phrase", "tracker_notes", "note", "summary"}   # kept at 1,200 in overview
SHEET_FIELDS = ("title", "status", "fy_qtr_due", "reseller", "po", "po_issued", "start_date", "end_date",
                "notice_required", "notice_by", "tracker_previous", "fy_dollars", "intake_ticket", "notes",
                "updated_in_sn", "contract_number", "row_fill_flag", "service_owner", "sam_owner", "procurement_assignee")
DERIVED_FIELDS = ("previous_dollars", "previous_source", "fy_dollars_est", "fy_dollars_basis", "fy_label", "open",
                  "po_current", "po_previous", "req", "is_card_purchase", "sn_prev_fy_spend", "sn_cur_fy_spend", "sn_separate_spend")
POSITION_KEYS = ("status", "open", "evidence", "reseller", "is_card_purchase", "po_issued", "po_current", "req",
                 "start_date", "end_date", "term_end_source", "days_to_end", "notice_required", "notice_required_source",
                 "notice_by", "notice_by_source", "auto_renew", "annual_current", "annual_current_source",
                 "annual_current_annualized", "annual_previous", "previous_source", "fy_dollars", "sn_spend_prev_fy",
                 "sn_spend_cur_fy", "sn_separate_count", "sn_separate_cur_fy", "sn_number", "sn_state_now", "sn_ends",
                 "matrix_term_end", "matrix_notice_required", "matrix_notice_by", "matrix_auto_renew",
                 "matrix_next_deadline_date", "matrix_next_deadline_type", "matrix_best_quote_annual", "matrix_uplift_pct",
                 "brief_as_of", "knowledge_status", "knowledge_last_recorded", "next_date", "next_date_type",
                 "folder_path", "folder_has_executed_paper", "folder_newest", "service_owner")
LIST_FIELDS = ("id", "name", "vendor", "kind", "status", "open", "evidence", "start_date", "end_date", "notice_required",
               "notice_by", "auto_renew", "po_issued", "is_card_purchase", "annual_current", "annual_source",
               "annual_current_annualized", "annual_previous", "previous_source", "fy_dollars", "checked_current",
               "sn_spend_prev_fy", "sn_spend_cur_fy", "sn_separate_cur_fy", "quality_findings", "high_findings")
SOURCE_SHORT = {"ServiceNow spend, last fiscal year": "ServiceNow last FY", "Renewals sheet FY $": "Tracker FY $",
                "Renewals sheet Previous $": "Tracker Previous $", "Contract matrix (executed contract)": "Contract matrix",
                "Contract matrix last paid year (nothing covers today)": "Contract matrix, last paid year"}


def _norm(s: Any) -> str:
    s = str(s or "").lower().replace("&", " and ")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


class _Ctx:
    def __init__(self, level: str, owners: bool):
        self.level = level
        self.owners = owners
        self.counts: dict = {}

    def clean(self, v: Any, field: str = "") -> Any:
        if isinstance(v, dict):
            out = {}
            for k, x in v.items():
                if k in DROP or str(k).startswith("raw_") or (k in OWNER_FIELDS and not self.owners):
                    continue
                x = self.clean(x, k)
                if x in (None, "", [], {}):
                    continue
                out[str(k).replace("(paper)", "(contract)")] = x
            return out
        if isinstance(v, list):
            return [x for x in (self.clean(i, field) for i in v) if x not in (None, "", [], {})]
        if isinstance(v, str):
            limit = TEXT[self.level]
            if self.level == "overview" and field in LONG_FIELDS:
                limit = 1200
            if len(v) > limit:
                return v[:limit].rstrip() + " ... (cut; more with --section)"
        return v

    def rows(self, rows: list, name: str, cap: int | None = None, fields: tuple | None = None, sort=None,
             reverse: bool = False) -> list:
        rows = list(rows)
        self.counts[name] = len(rows)
        if sort:
            rows.sort(key=sort, reverse=reverse)
        if self.level == "overview":
            if cap is not None:
                rows = rows[:cap]
            if fields:
                rows = [{k: r.get(k) for k in fields if k in r} for r in rows]
        return [self.clean(r) for r in rows]


def _date_key(r: dict, *fields: str) -> str:
    for f in fields:
        if r.get(f):
            return str(r[f])
    return ""


# ---------------------------------------------------------------- ServiceNow-only titles
def _sn_only(datasets: dict) -> list[dict]:
    """ServiceNow titles that match no dashboard title, as small pseudo-entities (their sn_title_spend id, "snt:...")."""
    out = []
    today = _dt.date.today().isoformat()
    for r in datasets.get("sn_title_spend") or []:
        if r.get("entity_id"):
            continue
        n = _norm(r.get("name"))
        lines = [x for x in datasets.get("sn_spend") or [] if not x.get("entity_id") and _norm(x.get("title")) == n]
        live = [x for x in lines if str(x.get("starts") or "") <= today <= str(x.get("ends") or "")]
        pick = live or sorted(lines, key=lambda x: str(x.get("starts") or ""))[-1:]
        yearly = sum(float(x.get("cost") or 0) for x in pick) if pick else None
        out.append({"id": str(r.get("id")), "name": r.get("name"), "vendor": r.get("vendor"),
                    "kind": "servicenow-only", "status": "Not on tracker", "end_date": r.get("latest_end"),
                    "sn_spend_prev_fy": r.get("sn_prev_fy"), "sn_spend_cur_fy": r.get("sn_cur_fy"),
                    "sn_separate_cur_fy": r.get("separate_cur_fy"), "annual_current": yearly,
                    "annual_current_source": "ServiceNow contract line, yearly cost" + ("" if live else " (latest line, not in effect today)"),
                    "_sn_row": r})
    return out


def _all_entities(datasets: dict) -> list[dict]:
    return list(datasets.get("entities") or []) + _sn_only(datasets)


# ---------------------------------------------------------------- finding a title
def _candidate(e: dict) -> dict:
    out = {k: e.get(k) for k in ("id", "name", "vendor", "kind", "status", "end_date", "annual_current",
                                 "sn_spend_prev_fy")}
    out["annual_source"] = _short_source(e.get("annual_current_source"))
    return {k: v for k, v in out.items() if v not in (None, "", [])}


def find(datasets: dict, query: str, limit: int = 12) -> list[tuple[float, dict, str]]:
    """Titles ranked by how well their name, aliases or vendor match the query: (score 0 to 1, entity, how)."""
    q = _norm(query)
    if not q:
        return []
    qt = set(q.split())
    scored = []
    for e in _all_entities(datasets):
        if e.get("id") == query:
            scored.append((1.01, e, "id"))
            continue
        best, how = 0.0, ""
        names = [(e.get("name"), 1.0, "name")] + [(a, 1.0, "alias") for a in (e.get("aliases") or [])] + \
                [(e.get("matrix_title"), 0.95, "matrix title"), (e.get("knowledge_title"), 0.9, "knowledge title"),
                 (e.get("brief_title"), 0.9, "brief title"), (e.get("vendor"), 0.85, "vendor"),
                 (e.get("sn_vendor"), 0.8, "ServiceNow vendor"), (e.get("reseller"), 0.8, "reseller")]
        for raw, weight, label in names:
            n = _norm(raw)
            if not n:
                continue
            nt = set(n.split())
            if n == q:
                s = 1.0
            elif qt <= nt:
                s = 0.9 - 0.02 * max(0, len(nt) - len(qt))   # every query word is in the name
            elif n.startswith(q) or q in n:
                s = 0.8
            elif nt and nt <= qt:
                s = 0.75                                      # the name is part of a longer query
            else:
                s = 0.75 * difflib.SequenceMatcher(None, q, n).ratio()
            if s * weight > best:
                best, how = s * weight, label
        if best >= 0.5:
            scored.append((round(best, 3), e, how))
    scored.sort(key=lambda x: (-x[0], str(x[1].get("name") or "")))
    return scored[:limit]


def resolve(datasets: dict, query: str) -> dict:
    """{"match_id", "related"} when one title clearly fits, else {"candidates": [...]} to choose from (or none).
    A title whose own name is exactly the query wins; titles that also match are listed as related."""
    found = find(datasets, query, limit=25)
    if not found:
        return {"query": query, "candidates": []}
    exact = [x for x in found if x[2] == "id" or (x[2] == "name" and _norm(x[1].get("name")) == _norm(query))]
    top = found[0]
    second = found[1][0] if len(found) > 1 else 0.0
    pick = None
    if len(exact) == 1:
        pick = exact[0]
    elif top[0] >= 0.95 and second < top[0] - 0.05:
        pick = top
    elif top[0] >= 0.8 and second <= 0.75:   # only one title fits well ("kestrel", "halden backup")
        pick = top
    if pick:
        related = [dict(_candidate(e), matched_on=how) for s, e, how in found if e is not pick[1] and s >= 0.8][:8]
        return {"query": query, "match_id": pick[1]["id"], "related": related}
    return {"query": query, "candidates": [dict(_candidate(e), score=s, matched_on=how) for s, e, how in found]}


# ---------------------------------------------------------------- the record
def _sn_by_fy(rows: list) -> list:
    """ServiceNow spend summed by fiscal year and stream (Central, Separate (check), ...), oldest first."""
    acc: dict = defaultdict(float)
    timing: dict = {}
    for r in rows:
        key = (r.get("fy") or "", r.get("stream") or "")
        acc[key] += float(r.get("amount") or 0)
        timing[key] = r.get("timing")
    out = [{"fy": fy, "stream": st, "amount": round(v, 2), "timing": timing.get((fy, st))} for (fy, st), v in acc.items()]
    return sorted(out, key=lambda x: (x["fy"], x["stream"]))


def _resolve_paths(rows: list, folder: str | None) -> list:
    """Matrix rows carry source_file relative to the vendor folder; give the full path, or say the file has moved."""
    if not folder:
        return rows
    out = []
    for r in rows:
        sf = r.get("source_file")
        if sf and not re.match(r"^[A-Za-z]:\\|^\\\\", str(sf)):
            full = os.path.join(folder, str(sf))
            r = dict(r)
            if os.path.exists(full):
                r["source_file"] = full
            else:
                r["source_file_note"] = "not found under " + folder + " (moved or renamed since the matrix run)"
        out.append(r)
    return out


def _events(ctx: _Ctx, rows: list, cap_up: int, cap_past: int) -> list:
    today = _dt.date.today().isoformat()
    up = sorted([r for r in rows if str(r.get("date") or "") >= today], key=lambda r: str(r.get("date")))
    past = sorted([r for r in rows if str(r.get("date") or "") < today], key=lambda r: str(r.get("date")), reverse=True)
    ctx.counts["dated_items"] = len(rows)
    if ctx.level == "overview":
        up, past = up[:cap_up], past[:cap_past]
        f = ("date", "type", "label", "amount", "status", "source_label", "note")
        return [ctx.clean({k: r.get(k) for k in f}) for r in up + past]
    return [ctx.clean(r) for r in up + past]


def _title_dates(datasets: dict, e: dict, eid: str, status: dict | None) -> dict:
    """Dates that belong to THIS title (data_as_of holds the latest date across all titles for some sources)."""
    runs = {r.get("run_id"): r.get("date") for r in datasets.get("matrix.runs") or []}
    seen = [runs.get(r.get("last_updated_run")) or runs.get(r.get("first_seen_run"))
            for name in ("matrix.agreements", "matrix.deadlines", "matrix.clauses", "matrix.pricing_lines")
            for r in _mine(datasets, name, eid)]
    seen = [d for d in seen if d]
    price_review = next((s.get("as_of") for s in (status or {}).get("sources") or []
                         if isinstance(s, dict) and s.get("id") == "prices"), None)
    out = {"contract_matrix_last_read": max(seen) if seen else None, "brief_as_of": e.get("brief_as_of"),
           "vendor_folder_newest_file": e.get("folder_newest"), "price_review": price_review if _mine(datasets, "prices", eid) else None}
    newest = str(e.get("folder_newest") or "")
    for k, d in (("contract_matrix_last_read", out["contract_matrix_last_read"]), ("brief_as_of", out["brief_as_of"]),
                 ("price_review", out["price_review"])):
        if d and newest and newest[:10] > str(d)[:10]:
            out.setdefault("newer_files_than", []).append(k)
    if out.get("newer_files_than"):
        out["note"] = ("the vendor folder has files newer than " + ", ".join(out["newer_files_than"]) +
                       ": a newer quote, order or renewal may not be in the dashboard yet; check the folder")
    return {k: v for k, v in out.items() if v}


HISTORY_FIELDS = ("po_issued", "po_current", "start_date", "end_date", "fy_dollars", "notice_required", "notice_by",
                  "reseller", "intake_ticket")


def tracker_history(snapshot_dir: str | None, titles: set, limit: int = 40) -> list:
    """Changes to this title's tracker row across the daily snapshots: [{date, field, from, to}], oldest first."""
    import glob
    import json
    if not snapshot_dir or not os.path.isdir(snapshot_dir):
        return []
    prev: dict = {}
    out = []
    for path in sorted(glob.glob(os.path.join(snapshot_dir, "*.json"))):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                doc = json.load(fh)
        except (OSError, ValueError):
            continue
        date = doc.get("as_of") or os.path.basename(path)[:10]
        recs = doc.get("records") or []
        rows = [r for r in recs if isinstance(r, dict) and _norm(r.get("_key") or r.get("title")) in titles]
        for r in rows:
            key = _norm(r.get("_key") or r.get("title"))
            for f in HISTORY_FIELDS:
                if f not in r:
                    continue
                old = prev.get((key, f), "__unset__")
                if old == "__unset__":
                    prev[(key, f)] = r.get(f)
                    continue
                if r.get(f) != old:
                    out.append({"date": date, "field": f, "from": old, "to": r.get(f)})
                    prev[(key, f)] = r.get(f)
    return out[-limit:]


def first_snapshot_date(snapshot_dir: str | None) -> str | None:
    import glob
    files = sorted(glob.glob(os.path.join(snapshot_dir, "*.json"))) if snapshot_dir and os.path.isdir(snapshot_dir) else []
    return os.path.basename(files[0])[:10] if files else None


def _mine(datasets: dict, name: str, eid: str) -> list:
    return [r for r in (datasets.get(name) or []) if isinstance(r, dict) and r.get("entity_id") == eid]


def record(datasets: dict, eid: str, *, status: dict | None = None, annotations: dict | None = None,
           level: str = "overview", section: str | None = None, owners: bool = False,
           snapshot_dir: str | None = None) -> dict | None:
    if eid.startswith("snt:"):
        return _sn_record(datasets, eid, status, level, owners)  # snapshot_dir: no tracker row to follow
    ents = {e.get("id"): e for e in datasets.get("entities") or []}
    e = ents.get(eid)
    if not e:
        return None
    lvl = "section" if section else level
    ctx = _Ctx(lvl if lvl in TEXT else "overview", owners)
    ov = ctx.level == "overview"
    want = (lambda s: True) if not section else (lambda s: s == section)
    M = lambda name: _mine(datasets, name, eid)  # noqa: E731

    rec: dict = {"id": eid, "title": e.get("name"), "vendor": e.get("vendor"), "kind": e.get("kind"),
                 "level": "section " + section if section else ctx.level, "data_as_of": _as_of(status)}
    rec["this_title_as_of"] = _title_dates(datasets, e, eid, status)
    if not section:
        pos = {k: e.get(k) for k in POSITION_KEYS} if ov else {k: v for k, v in e.items() if k not in ("links", "aliases", "sources")}
        if e.get("auto_renew") is not None:
            pos["auto_renew_source"] = ("contract matrix" if e.get("matrix_auto_renew") == e.get("auto_renew")
                                        else "renewal brief" if e.get("brief_auto_renew") == e.get("auto_renew")
                                        else "vendor folder review")
        rec["position"] = ctx.clean(pos)
        rec["matched_from"] = e.get("sources")
    tracker_rows = M("renewals")
    tracker_titles = {_norm(r.get("title")) for r in tracker_rows} | {_norm(e.get("name"))}

    if want("tracker"):
        rec["tracker"] = [ctx.clean({"sheet": {k: r.get(k) for k in SHEET_FIELDS},
                                     "dashboard_derived": {k: r.get(k) for k in DERIVED_FIELDS}}) for r in tracker_rows]
        hist = tracker_history(snapshot_dir, {_norm(r.get("title")) for r in tracker_rows})
        hist = [h for h in hist if owners or h["field"] not in OWNER_FIELDS]
        ctx.counts["tracker_history"] = len(hist)
        first = first_snapshot_date(snapshot_dir)
        if hist:
            rec["tracker_history"] = ctx.clean(hist[-8:] if ov else hist)
        if first and tracker_rows:
            rec["tracker_history_from"] = first + " (first daily snapshot; the Renewal Status column itself is not kept in snapshots)"
        set_on = [h["date"] for h in hist if h["field"] == "po_issued" and h.get("to") in ("Yes", "REQ in Progress")]
        po_moves = [h["date"] for h in hist if h["field"] == "po_current"]
        if set_on and not [d for d in po_moves if d >= set_on[0]]:
            since = po_moves[-1] if po_moves else (first or "the first snapshot")
            rec["po_note"] = ("PO Issued? changed to " + str(next(h["to"] for h in hist if h["field"] == "po_issued"
                                                                   and h["date"] == set_on[-1])) + " on " + set_on[-1] +
                              ", but the PO number on the row has been the same since " + since +
                              ", before the renewal started: it is probably the previous term's PO, and the new PO number "
                              "is not on the tracker yet")
    if want("servicenow"):
        rec["servicenow"] = ctx.clean({
            "by_fiscal_year": _sn_by_fy(M("sn_fy_spend")),
            "summary": ctx.rows(M("sn_title_spend"), "sn_summary"),
            "contracts": ctx.rows(M("sn_spend"), "sn_contracts", cap=8,
                                  fields=("number", "contract", "starts", "ends", "months", "cost", "state", "stream", "qualifier"),
                                  sort=lambda r: _date_key(r, "starts"), reverse=True),
            "parent_records": ctx.rows(M("sn"), "sn_parents", cap=3,
                                       fields=("number", "state_now", "vendor", "starts", "ends")),
        })
    if want("price_history"):
        ph = M("price_history")
        if ov:
            ph = [{"points": [{k: p.get(k) for k in ("fy", "amount", "source", "executed", "basis")} for p in (r.get("points") or [])],
                   "scope_note": r.get("scope_note"), "current_fy": r.get("current_fy")} for r in ph]
        rec["price_history"] = ctx.clean({
            "by_fiscal_year": ctx.rows(ph, "price_history"),
            "checked_against_documents": ctx.rows(M("prices"), "prices_checked",
                                                  fields=("previous_check", "current_check", "corrected_previous",
                                                          "corrected_current", "scope_note", "notes")),
            "checked_points": ctx.rows(M("prices.points"), "checked_points", cap=0,
                                       sort=lambda r: _date_key(r, "period_start", "fiscal_year")),
            "older_points": ctx.rows(M("prices_archive.points"), "older_points", cap=0,
                                     sort=lambda r: _date_key(r, "period_start", "fiscal_year")),
        })
    if want("contract_matrix"):
        folder = e.get("folder_path")
        rec["contract_matrix"] = ctx.clean({
            "summary": ctx.rows(M("matrix.titles"), "matrix_summary",
                                fields=("title", "agreement_count", "status_counts", "primary_annual", "primary_term_label",
                                        "primary_period_start", "primary_period_end", "term_end", "auto_renew",
                                        "notice_required", "notice_days", "notice_by", "last_paid_annual",
                                        "last_paid_term_end", "next_committed_annual", "next_committed_start", "status_drift")),
            "paid_history": ctx.rows(M("matrix.paid_history"), "paid_history",
                                     fields=("term_label", "period_start", "period_end", "annual_total", "status",
                                             "instrument_type", "is_option", "third_party"),
                                     sort=lambda r: _date_key(r, "period_start")),
            "agreements": ctx.rows(_resolve_paths(M("matrix.agreements"), folder), "agreements", cap=0,
                                   sort=lambda r: _date_key(r, "term_start", "effective_date"), reverse=True),
            "deadlines": ctx.rows(_resolve_paths(M("matrix.deadlines"), folder), "deadlines", cap=6,
                                  fields=("date", "deadline_type", "status", "agreement_id"),
                                  sort=lambda r: (str(r.get("status") or "") != "Open", _date_key(r, "date"))),
            "key_clauses": ctx.rows([r for r in M("matrix.clauses") if re.search(r"notice|renew|terminat|cancel",
                                                                             str(r.get("clause_type") or "") + " " + str(r.get("summary") or ""), re.I)],
                                    "key_clauses", cap=4,
                                    fields=("clause_type", "direction", "summary", "trigger_or_window", "deadline_date",
                                            "section_ref", "agreement_id")) if ov else None,
            "clauses": ctx.rows(_resolve_paths(M("matrix.clauses"), folder), "clauses", cap=0),
            "pricing_lines": ctx.rows(_resolve_paths(M("matrix.pricing_lines"), folder), "pricing_lines", cap=0),
            "open_gaps": ctx.rows([r for r in M("matrix.open_gaps") if not r.get("closed_run")], "open_gaps", cap=0),
        })
    if want("brief"):
        briefs = sorted(M("briefs"), key=lambda r: _date_key(r, "as_of"), reverse=True)
        bf = ("as_of", "mode", "header_title", "current_term_start", "current_term_end", "bottom_line", "next_action",
              "posture", "on_the_table", "auto_renew", "tracker_notes", "section_titles", "docx_path", "files_newer_than_brief")
        rec["brief"] = ctx.clean({
            "briefs": ctx.rows(briefs, "briefs", cap=1, fields=bf),
            "asks": ctx.rows(M("briefs.asks"), "brief_asks", cap=8, fields=("n", "ask")),
            "gaps": ctx.rows(M("briefs.gaps"), "brief_gaps", cap=0),
        })
    if want("vendor_files_review"):
        checks = sorted(M("files.checks"), key=lambda r: str(r.get("verdict") or "") in ("agree", "match", "same", "confirms"))
        rec["vendor_files_review"] = ctx.clean({
            "checks_against_tracker": ctx.rows(checks, "file_checks", cap=6,
                                               fields=("field_label", "dashboard_value", "ext_value", "verdict_label",
                                                       "file_name", "note")),
            "documents": ctx.rows(M("files.documents"), "file_documents", cap=0,
                                  sort=lambda r: _date_key(r, "effective_date", "start_date"), reverse=True),
            "renewal_terms": ctx.rows(M("files.insights"), "file_renewal_terms", cap=0),
            "gaps": ctx.rows(M("files.gaps"), "file_gaps", cap=0),
            "possible_untracked": ctx.rows(M("files.additions"), "file_additions", cap=0),
        })
    if want("vendor_folder"):
        folders = M("vendors")
        names = {f.get("folder") for f in folders if f.get("folder")}
        rec["vendor_folder"] = ctx.clean({
            "folders": ctx.rows(folders, "folders", fields=("folder", "path", "file_count", "newest_file", "newest_mtime",
                                                              "has_executed_paper", "has_brief", "brief_as_of")),
            "files": ctx.rows([r for r in datasets.get("vendors.files") or [] if r.get("folder") in names], "folder_files",
                              cap=0, sort=lambda r: _date_key(r, "mtime"), reverse=True),
        })
    if want("knowledge_notes"):
        kt = M("knowledge.titles")
        knames = {_norm(k.get("title")) for k in kt}
        rec["knowledge_notes"] = ctx.clean({
            "titles": ctx.rows(kt, "knowledge", fields=("title", "status_phrase", "last_recorded", "term_end", "next_key_date")),
            "gaps": ctx.rows([r for r in datasets.get("knowledge.gaps") or [] if _norm(r.get("title")) in knames],
                             "knowledge_gaps", cap=0),
        })
    if want("dated_items"):
        rec["dated_items"] = _events(ctx, M("events"), 8, 3)
    if want("data_quality"):
        rec["data_quality"] = ctx.rows(M("quality"), "data_quality", cap=6, fields=("severity", "category", "message", "action"))
    if want("changes"):
        rec["recent_tracker_changes"] = ctx.rows([r for r in datasets.get("changes") or [] if _norm(r.get("title")) in tracker_titles],
                                                 "changes", cap=5)
        rec["notice_sweep"] = ctx.rows([r for r in (datasets.get("sweep.updated_rows") or []) + (datasets.get("sweep.open_gaps") or [])
                                        if _norm(r.get("Title")) in tracker_titles], "notice_sweep", cap=3)
    note = ((annotations or {}).get("items") or {}).get(eid)
    if note and not section:
        rec["your_notes_in_dashboard"] = ctx.clean(note)
    if ov:
        rec["more_with_section"] = {
            "row_counts": dict(ctx.counts),
            "zero_means": "nothing on file for this title in that area",
            "how": "run app.py title --id " + eid + " --section <name>, name one of: " + ", ".join(SECTIONS),
        }
    return {k: v for k, v in rec.items() if v not in (None, "", [], {})}


def _sn_record(datasets: dict, eid: str, status: dict | None, level: str, owners: bool) -> dict | None:
    row = next((x for x in _sn_only(datasets) if x["id"] == eid), None)
    if not row:
        return None
    ctx = _Ctx("full" if level == "full" else "section", owners)
    snr = row["_sn_row"]
    n = _norm(snr.get("name"))
    lines = [r for r in datasets.get("sn_spend") or [] if not r.get("entity_id") and _norm(r.get("title")) == n]
    ids = {r.get("id") for r in lines}
    fy = [r for r in datasets.get("sn_fy_spend") or [] if r.get("child_id") in ids]
    return {"id": eid, "title": snr.get("name"), "vendor": snr.get("vendor"), "kind": "servicenow-only", "level": ctx.level,
            "note": "In ServiceNow but on no tracker row and in no other source the dashboard reads.",
            "data_as_of": _as_of(status),
            "servicenow": ctx.clean({"by_fiscal_year": _sn_by_fy(fy), "summary": [ctx.clean(snr)],
                                     "contracts": [ctx.clean(r) for r in lines]})}


def _as_of(status: dict | None) -> dict:
    if not isinstance(status, dict):
        return {}
    srcs = {}
    for s in status.get("sources") or []:
        if isinstance(s, dict) and s.get("id") != "ai_seats" and s.get("enabled", True) is not False:
            label = str(s.get("short") or s.get("label") or s.get("id"))
            basis = str(s.get("as_of_basis") or "")
            if s.get("id") in ("matrix", "briefs", "files", "prices", "prices_archive", "vendors"):
                basis = (basis + "; " if basis else "") + "latest across all titles, see this_title_as_of"
            srcs[label] = (str(s.get("as_of") or "?") + (" (" + basis + ")" if basis else ""))
    return {k: v for k, v in {"refreshed_at": status.get("refreshed_at"), "sources": srcs}.items() if v}


def lookup(datasets: dict, *, query: str | None = None, eid: str | None = None, status: dict | None = None,
           annotations: dict | None = None, level: str = "overview", section: str | None = None,
           owners: bool = False, snapshot_dir: str | None = None) -> dict:
    """The answer for one question: a record (with related titles), or candidates when the query fits several."""
    if section and section not in SECTIONS:
        return {"error": f"unknown section {section!r}; use one of: " + ", ".join(SECTIONS)}
    kw = dict(status=status, annotations=annotations, level=level, section=section, owners=owners, snapshot_dir=snapshot_dir)
    if eid:
        rec = record(datasets, eid, **kw)
        return {"record": rec} if rec else {"error": f"no title with id {eid!r}"}
    res = resolve(datasets, query or "")
    if res.get("match_id"):
        out = {"query": query, "record": record(datasets, res["match_id"], **kw)}
        if res.get("related"):
            out["related_titles"] = res["related"]
        return out
    res["data_as_of"] = _as_of(status)
    if not res["candidates"]:
        res["note"] = "no title matches; try another spelling, the vendor name, or the titles list"
    return res


def _short_source(s: Any) -> str | None:
    if not s:
        return None
    s = str(s)
    if s in SOURCE_SHORT:
        return SOURCE_SHORT[s]
    if s.startswith("Vendor folder review"):
        return "Vendor files (candidate)" if "Candidate" in s else "Vendor files"
    return s.split(" (")[0]


def titles(datasets: dict, status: dict | None = None, *, vendor: str | None = None, kind: str | None = None,
           status_is: str | None = None, ends_from: str | None = None, ends_to: str | None = None,
           min_annual: float | None = None, open_only: bool = False) -> dict:
    """A compact table, one row per title, for questions across titles ("what ends next quarter", "titles over
    $100k"): {"fields": [...], "rows": [[...], ...]}, optionally filtered. annual_current is the dashboard's best annual
    figure and annual_source says where it came from (mixed bases: name the basis when ranking); fy_dollars is the
    tracker's FY $ for the current fiscal year; checked_current is that figure as corrected by the price review;
    sn_spend_prev_fy is ServiceNow central spend for the last fiscal year."""
    def keep(e: dict) -> bool:
        if vendor and _norm(vendor) not in _norm(" ".join(str(e.get(k) or "") for k in ("name", "vendor", "sn_vendor", "reseller"))):
            return False
        if kind and str(e.get("kind") or "").lower() != kind.lower():
            return False
        if status_is and _norm(status_is) not in _norm(e.get("status")):
            return False
        end = str(e.get("end_date") or "")
        if ends_from and (not end or end < ends_from):
            return False
        if ends_to and (not end or end > ends_to):
            return False
        if min_annual is not None and float(e.get("annual_current") or 0) < min_annual:
            return False
        if open_only and str(e.get("open") or "") not in ("Yes", "yes", "True", "true"):
            return False
        return True

    ents = sorted([e for e in _all_entities(datasets) if keep(e)], key=lambda e: str(e.get("name") or "").lower())
    checked = {r.get("entity_id"): r.get("corrected_current") for r in datasets.get("prices") or [] if r.get("entity_id")}
    q_all: dict = defaultdict(int)
    q_high: dict = defaultdict(int)
    for r in datasets.get("quality") or []:
        if r.get("entity_id"):
            q_all[r["entity_id"]] += 1
            if str(r.get("severity") or "").lower() in ("high", "critical"):
                q_high[r["entity_id"]] += 1
    rows = []
    for e in ents:
        eid = e.get("id")
        vals = dict(e, annual_source=_short_source(e.get("annual_current_source")), checked_current=checked.get(eid),
                    quality_findings=q_all.get(eid) or None, high_findings=q_high.get(eid) or None)
        rows.append([vals.get(k) if vals.get(k) not in ("", []) else None for k in LIST_FIELDS])
    filters = {k: v for k, v in {"vendor": vendor, "kind": kind, "status": status_is, "ends_from": ends_from,
                                 "ends_to": ends_to, "min_annual": min_annual, "open_only": open_only or None}.items() if v}
    return {"data_as_of": _as_of(status), "filters": filters, "count": len(rows), "fields": list(LIST_FIELDS), "rows": rows}


def load_cache(app_dir: str) -> tuple[dict, dict, dict]:
    """(datasets, status, annotations) from the saved cache, for lookups with the server off."""
    import json
    with open(os.path.join(app_dir, "data", "cache", "datasets.json"), "r", encoding="utf-8") as fh:
        doc = json.load(fh)
    status = {"refreshed_at": doc.get("refreshed_at"), "sources": doc.get("sources")}
    try:
        with open(os.path.join(app_dir, "config", "annotations.json"), "r", encoding="utf-8") as fh:
            ann = json.load(fh)
    except (OSError, ValueError):
        ann = {}
    return doc.get("datasets") or {}, status, ann
