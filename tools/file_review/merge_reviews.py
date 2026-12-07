"""Merge a collection's review results into one dashboard register (data/registers/file_review_<id>.json).

Usage:
  python merge_reviews.py --work <work folder> [--xlsx]
                          [--id archive --label "..." --short "..." --root "<collection root>"
                           --as-of YYYY-MM-DD --as-of-basis "..."]

The collection's id, label, short name, root and as-of date come from the work folder's collection.json; the
options in brackets replace them for one run. The work folder holds what the pipeline produced (see README.md
in this folder):
  text_manifest.json        doc_id -> {rel, folder, ext, pages, chars, method}
  inventory.json            the metadata inventory (counts only are used here)
  text/<doc_id>.txt         extracted text, used to re-check every quote
  results/batch_NN.json     reviewer findings; results/batch_NN_verify.json the second reader's verdicts

Rules applied:
  - a finding the second reader rejected is dropped; "corrected" applies the second reader's fix; findings the
    second reader added ("missed") are kept and marked "found by checker"
  - every kept finding must cite a document whose text contains the quote (normalized match); others
    are dropped and counted
  - entity ids are checked against the dashboard cache; unknown ids are cleared (kept as entity_hint)
  - people's names and email addresses are removed from the text (scrub_names.py; collection.json "keep_terms"
    lists vendor or product names that look like a person's name and must stay)
Writes the register and, with --xlsx, a workbook of the same sections next to it (needs openpyxl).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _paths import APP, WORK, COLLECTION, ROOT, KEEP_TERMS, INVENTORY_FILE, load_cache  # noqa: E402
from check_quotes import found  # noqa: E402

RENAME = {"instruments": "documents", "verifications": "checks", "gaps_closed": "gaps",
          "additions": "additions", "insights": "insights"}
NUM_FIELDS = ("total_amount", "annual_amount", "notice_days")
DATE_FIELDS = ("effective_date", "start_date", "end_date", "latest_start", "latest_end")


def iso(v):
    if v in (None, ""):
        return None
    s = str(v).strip()[:10]
    try:
        return dt.date.fromisoformat(s).isoformat()
    except ValueError:
        return None


def num(v):
    if v in (None, ""):
        return None
    try:
        return float(str(v).replace(",", "").replace("$", ""))
    except ValueError:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default=WORK, help="work folder (default: the environment variable or current folder)")
    ap.add_argument("--id", default=COLLECTION.get("id"))
    ap.add_argument("--label", default=COLLECTION.get("label"))
    ap.add_argument("--short", default=COLLECTION.get("short"))
    ap.add_argument("--root", default=ROOT)
    ap.add_argument("--as-of", default=COLLECTION.get("as_of"), help="date the files were last current, YYYY-MM-DD")
    ap.add_argument("--as-of-basis", default=COLLECTION.get("as_of_basis") or "")
    ap.add_argument("--xlsx", action="store_true")
    a = ap.parse_args()
    a.work = WORK  # _paths read the same option
    if not a.id or not re.fullmatch(r"[A-Za-z0-9_-]+", str(a.id)):
        ap.error("the collection needs an id of letters, digits, _ or - (collection.json \"id\" or --id)")
    if not a.root:
        ap.error("the collection needs a root folder (collection.json \"root\" or --root)")
    a.label = a.label or a.short or a.id
    a.short = a.short or a.label
    a.root = os.path.normpath(a.root)  # native separators, so the record drawer recognizes the paths as files to open

    man = json.load(open(os.path.join(a.work, "text_manifest.json"), encoding="utf-8"))
    inv_path = os.path.join(a.work, INVENTORY_FILE)
    inv = json.load(open(inv_path, encoding="utf-8")) if os.path.exists(inv_path) else {}
    cache = load_cache()
    ents = {e["id"]: e for e in cache["datasets"].get("entities", [])}
    texts: dict[str, str | None] = {}

    def text_of(doc_id):
        if doc_id not in texts:
            p = os.path.join(a.work, "text", f"{doc_id}.txt")
            texts[doc_id] = open(p, encoding="utf-8").read() if doc_id and os.path.exists(p) else None
        return texts[doc_id]

    out = {s: [] for s in ("folders", "documents", "checks", "gaps", "additions", "insights")}
    stats = {"rejected": 0, "corrected": 0, "upheld": 0, "unchecked": 0, "checker_found": 0, "quote_dropped": 0,
             "entity_cleared": 0}
    res_dir = os.path.join(a.work, "results")
    batches = sorted(f for f in os.listdir(res_dir) if re.fullmatch(r"batch_\d+\.json", f))
    for bf in batches:
        rev = json.load(open(os.path.join(res_dir, bf), encoding="utf-8"))
        vf = os.path.join(res_dir, bf.replace(".json", "_verify.json"))
        ver = json.load(open(vf, encoding="utf-8")) if os.path.exists(vf) else {}
        verdicts = {}
        for r in ver.get("reviews") or []:
            try:
                verdicts[(str(r.get("section")), int(r.get("index")))] = r
            except (TypeError, ValueError):
                continue
        for f in rev.get("folders") or []:
            f = dict(f)
            f["batch"] = bf[6:8]
            out["folders"].append(f)
        items = []
        for sec, new in RENAME.items():
            for i, rec in enumerate(rev.get(sec) or []):
                v = verdicts.get((sec, i))
                rec = dict(rec)
                if v and v.get("verdict") == "rejected":
                    stats["rejected"] += 1
                    continue
                if v and v.get("verdict") == "corrected":
                    fix = v.get("fix") if isinstance(v.get("fix"), dict) else {}
                    rec.update({k: val for k, val in fix.items() if k not in ("doc_id",) or val})
                    rec["verified"] = "corrected"
                    rec["check_note"] = v.get("reason")
                    stats["corrected"] += 1
                elif v:
                    rec["verified"] = "upheld"
                    rec["check_note"] = v.get("reason")
                    stats["upheld"] += 1
                else:
                    rec["verified"] = "reviewer only"
                    stats["unchecked"] += 1
                items.append((new, rec))
        missed = ver.get("missed") or []
        for rec in missed:
            sec = str(rec.get("section") or "")
            if sec not in RENAME:
                continue
            rec = {k: v for k, v in rec.items() if k != "section"}
            rec["verified"] = "found by checker"
            stats["checker_found"] += 1
            items.append((RENAME[sec], rec))
        for new, rec in items:
            doc_id = rec.get("doc_id")
            t = text_of(doc_id)
            if not t or not rec.get("quote") or not found(rec["quote"], t):
                stats["quote_dropped"] += 1
                continue
            m = man.get(doc_id) or {}
            rel = m.get("rel") or ""
            rec["rel"] = rel
            rec["path"] = os.path.join(a.root, rel.replace("/", os.sep)) if rel else None
            rec["file_name"] = os.path.basename(rel) if rel else None
            rec["folder"] = rel.split("/")[0] if rel else None
            for k in DATE_FIELDS:
                if k in rec:
                    rec[k] = iso(rec[k])
            for k in NUM_FIELDS:
                if k in rec:
                    rec[k] = num(rec[k])
            if rec.get("doc_ids"):
                rec["paths"] = [os.path.join(a.root, (man.get(d) or {}).get("rel", "").replace("/", os.sep))
                                for d in rec["doc_ids"] if (man.get(d) or {}).get("rel")]
            # the record drawer shows an "Open ..." button per _links entry
            if rec.get("path"):
                rec["_links"] = {"document": rec["path"]}
                if rec.get("folder"):
                    rec["_links"]["folder"] = os.path.join(a.root, rec["folder"])
            eid = rec.get("entity_id")
            if eid and eid not in ents:
                rec["entity_hint"] = eid
                rec["entity_id"] = None
                stats["entity_cleared"] += 1
            if rec.get("entity_id"):
                rec["entity_name"] = ents[rec["entity_id"]].get("name")
            out[new].append(rec)

    collection = {
        "id": a.id, "label": a.label, "short": a.short, "root": a.root,
        "as_of": a.as_of, "as_of_basis": a.as_of_basis,
        "files": len([f for f in inv.get("files", []) if "key" in f]) or None,
        "new_unique": inv.get("new_unique_count"),
        "extracted": len(man),
        "folders_reviewed": len(out["folders"]),
        "merge_stats": stats,
    }
    reg = {"generated": dt.date.today().isoformat(), "collection": collection, **out}
    reg_dir = os.path.join(APP, "data", "registers")
    os.makedirs(reg_dir, exist_ok=True)
    path = os.path.join(reg_dir, f"file_review_{a.id}.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(reg, fh, indent=1, ensure_ascii=False)
    print("wrote", path)
    print({k: len(v) for k, v in out.items()}, stats)
    # people's names and emails out of the prose (file and folder names stay)
    import scrub_names
    scrub_names.main([path], keep_terms=KEEP_TERMS)
    if a.xlsx:
        write_xlsx(json.load(open(path, encoding="utf-8")), path[:-5] + ".xlsx")


def write_xlsx(reg, path):
    import openpyxl
    from openpyxl.styles import Font, PatternFill
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    cols = {
        "checks": ["entity_name", "field", "dashboard_value", "ext_value", "verdict", "verified", "note", "check_note",
                   "file_name", "page", "quote", "path"],
        "additions": ["suggested_name", "vendor", "product", "status_guess", "latest_start", "latest_end", "annual_amount",
                      "auto_renew", "notice_days", "owner_hint", "why_not_tracked", "verified", "file_name", "quote", "path"],
        "documents": ["entity_name", "vendor", "product", "doc_type", "title", "executed", "effective_date", "start_date",
                      "end_date", "auto_renew", "notice_days", "annual_amount", "total_amount", "amount_basis", "po",
                      "order_number", "uplift_cap", "verified", "file_name", "page", "quote", "path"],
        "gaps": ["agreement_id", "gap", "resolution", "confidence", "verified", "file_name", "page", "quote", "path"],
        "insights": ["entity_name", "vendor", "kind", "text", "verified", "file_name", "page", "quote", "path"],
        "folders": ["group", "scope", "vendor", "maps_to", "docs_read", "summary"],
    }
    head_fill = PatternFill("solid", fgColor="1F2937")
    for sec, cl in cols.items():
        ws = wb.create_sheet(sec.capitalize())
        ws.append(cl)
        for c in ws[1]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = head_fill
        for r in reg.get(sec) or []:
            ws.append([", ".join(map(str, r.get(c))) if isinstance(r.get(c), list) else r.get(c) for c in cl])
        ws.freeze_panes = "A2"
        for i, c in enumerate(cl, 1):
            ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = 60 if c in ("quote", "summary", "text", "path", "gap", "resolution") else 18
    wb.save(path)
    print("wrote", path)


if __name__ == "__main__":
    main()
