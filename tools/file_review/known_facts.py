"""Build known_facts.json: what the dashboard already believes, keyed by folder group, for the review.

Usage: python known_facts.py --work <work folder>     (refresh the dashboard first, so its data cache is current)

For every folder group of the collection: the candidate entities (titles) it likely covers, with their current
facts, the open contract-matrix gaps for those vendors, knowledge-note blocks (Candidate claims to confirm), and
hygiene findings. Also a list of matrix gaps that say a document is missing. Datasets the dashboard does not
have (no contract matrix, no knowledge notes) simply leave those parts empty.
"""
import json
import os
import re
import sys
from collections import defaultdict

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _paths import APP, WORK as HERE, INVENTORY_FILE, group_of, load_cache, today  # noqa: E402
sys.path.insert(0, APP)
from server import util  # noqa: E402

cache = load_cache()
ds = cache["datasets"]
inv = json.load(open(os.path.join(HERE, INVENTORY_FILE), encoding="utf-8"))

entities = {e["id"]: e for e in ds.get("entities", [])}
vendors = {v["folder"]: v for v in ds.get("vendors", []) if v.get("folder")}

# alias index: normalized alias -> entity ids (from vendor folders and entity names)
alias_to_ent = defaultdict(set)
for v in vendors.values():
    ids = v.get("entity_ids") or ([v["entity_id"]] if v.get("entity_id") else [])
    for a in [v["folder"]] + list(v.get("aliases") or []):
        k = util.norm_name(a)
        if k:
            for i in ids:
                alias_to_ent[k].add(i)
for e in entities.values():
    for a in [e.get("name"), e.get("vendor"), e.get("sn_vendor"), e.get("reseller")] + list(e.get("aliases") or []):
        k = util.norm_name(a)
        if k and len(k) >= 3:
            alias_to_ent[k].add(e["id"])

KEEP = ("id", "name", "vendor", "vendor_folder", "kind", "status", "open", "po_issued", "po_current", "sam_owner",
        "service_owner", "procurement_assignee", "reseller", "start_date", "end_date", "term_end_source",
        "notice_required", "notice_by", "notice_by_source", "auto_renew", "annual_previous", "fy_dollars",
        "annual_current", "annual_current_source", "matrix_title", "matrix_primary_agreement_id",
        "matrix_best_quote_id", "matrix_best_quote_annual", "sn_number", "sn_state_now", "brief_as_of",
        "knowledge_title", "knowledge_status", "knowledge_confidence", "evidence")


def ent_view(e):
    return {k: e.get(k) for k in KEEP if e.get(k) not in (None, "", [])}


gaps_by_vendor = defaultdict(list)
for g in ds.get("matrix.open_gaps", []):
    if not g.get("closed_run"):
        gaps_by_vendor[g.get("vendor")].append({"agreement_id": g.get("agreement_id"), "gap": g.get("gap"),
                                                "where_to_look": g.get("where_to_look")})
quality_by_ent = defaultdict(list)
for q in ds.get("quality", []):
    if q.get("entity_id"):
        quality_by_ent[q["entity_id"]].append(f"[{q.get('severity')}] {q.get('category')}: {q.get('message')}")
know_by_ent = {}
for k in ds.get("knowledge.titles", []):
    if k.get("entity_id"):
        know_by_ent[k["entity_id"]] = {"title": k.get("title"), "status": k.get("status_phrase"),
                                       "confidence": k.get("confidence"), "last_recorded": k.get("last_recorded"),
                                       "text": (k.get("text_md") or "")[:3500]}

# folder groups: every top-level folder, plus the sub-folders of collection.json "nested_folders"
groups = {}
for f in inv["folders"]:
    groups[f["folder"]] = {"files": f["files"], "new": f["new"], "dup_known": f["dup_known"],
                           "vendors_match": f.get("vendors_match")}
for r in inv["files"]:
    if "key" not in r:
        continue
    g = group_of(r["rel"])
    if g not in groups:
        groups[g] = {"files": 0, "new": 0, "dup_known": 0, "vendors_match": None, "_nested": True}
    if groups[g].get("_nested"):
        groups[g]["files"] += 1
        groups[g]["new" if r.get("new") else "dup_known"] += 1

folders_out = {}
for name, f in groups.items():
    f.pop("_nested", None)
    cands = set()
    k = util.norm_name(name.rsplit("/", 1)[-1])
    if k in alias_to_ent:
        cands |= alias_to_ent[k]
    if f.get("vendors_match") and f["vendors_match"] in vendors:
        v = vendors[f["vendors_match"]]
        cands |= set(v.get("entity_ids") or ([v["entity_id"]] if v.get("entity_id") else []))
    # token containment fallback (4+ letters)
    if not cands and len(k) >= 4:
        for a, ids in alias_to_ent.items():
            if len(a) >= 4 and (a == k or a.startswith(k + " ") or k.startswith(a + " ")):
                cands |= ids
    ents = [entities[i] for i in sorted(cands) if i in entities]
    mvendors = {e.get("matrix_vendor") for e in ents if e.get("matrix_vendor")}
    folders_out[name] = {
        **f,
        "entities": [ent_view(e) for e in ents],
        "matrix_open_gaps": [g for mv in mvendors for g in gaps_by_vendor.get(mv, [])][:25],
        "knowledge": [know_by_ent[e["id"]] for e in ents if e["id"] in know_by_ent],
        "hygiene": [q for e in ents for q in quality_by_ent.get(e["id"], [])][:15],
    }

not_in_folder = [g for gs in gaps_by_vendor.values() for g in gs
                 if re.search(r"not in (the )?(folder|hand)|missing|not on file|no paper", str(g.get("gap")), re.I)]
json.dump({"generated_from": "data/cache/datasets.json", "today": today().isoformat(),
           "renewals_as_of": next((s.get("as_of") for s in cache.get("sources", []) if s.get("id") == "renewals"), None),
           "folders": folders_out, "matrix_gaps_missing_documents": not_in_folder},
          open(os.path.join(HERE, "known_facts.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
mapped = sum(1 for v in folders_out.values() if v["entities"])
print("folder groups", len(folders_out), "with candidate titles", mapped,
      "| matrix gaps about missing documents", len(not_in_folder))
