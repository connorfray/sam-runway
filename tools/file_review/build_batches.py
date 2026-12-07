"""Split the extracted documents into review batches with a per-batch index and known facts.

Usage: python build_batches.py --work <work folder> [N_BATCHES]   (default 9)

Inputs: inventory.json, text_manifest.json, known_facts.json, the app's datasets cache.
Outputs (batches/):
  entity_catalog.tsv         every dashboard entity (id, name, vendor, folder, owner, term end, annual amount)
  batch_NN.md                folder sections: candidate titles, open gaps, ranked document index
  batch_NN_known.json        known facts for the batch's folders (entities, gaps, knowledge, hygiene)
  batches.json               [{batch, folders, docs, weight}]
  workflow_args.json         the arguments for review_workflow.js: paths, today's date, the fiscal year, and the
                             organization and context wording from collection.json
Metadata only on the source side (os.stat); document text comes from text/<id>.txt.
"""
import datetime as dt
import json
import os
import re
import sys
from collections import defaultdict

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _paths import (APP, TOOLS, WORK as HERE, COLLECTION, COMPARE_ROOTS, INVENTORY_FILE, PYTHON,  # noqa: E402
                    fiscal_context, group_of, load_cache, require_root, strip_work_args, today)

SRC = require_root()
TODAY = today()
_a = strip_work_args(sys.argv[1:])
N_BATCHES = int(_a[0]) if _a else 9
OUT = os.path.join(HERE, "batches")
os.makedirs(OUT, exist_ok=True)
os.makedirs(os.path.join(HERE, "results"), exist_ok=True)  # where the review step writes its findings

man = json.load(open(os.path.join(HERE, "text_manifest.json"), encoding="utf-8"))
inv = json.load(open(os.path.join(HERE, INVENTORY_FILE), encoding="utf-8"))
kf = json.load(open(os.path.join(HERE, "known_facts.json"), encoding="utf-8"))
cache = load_cache()
ds = cache["datasets"]

# ------------------------------------------------------------------ entity catalog
with open(os.path.join(OUT, "entity_catalog.tsv"), "w", encoding="utf-8") as fh:
    fh.write("id\tname\tvendor\tvendor_folder\treseller\tkind\tstatus\tsam_owner\tend_date\tannual_current\n")
    for e in sorted(ds["entities"], key=lambda x: (str(x.get("vendor") or ""), x["name"])):
        fh.write("\t".join(str(e.get(k) or "") for k in (
            "id", "name", "vendor", "vendor_folder", "reseller", "kind", "status", "sam_owner", "end_date",
            "annual_current")) + "\n")

# ------------------------------------------------------------------ document features
TYPES = [
    ("order form", r"order[ _-]?form|service order|sales order|\bsof\b|orderform|ordering document"),
    ("amendment", r"amend|change order|\bco\d|addendum(?! .*data)"),
    ("renewal", r"renewal|renew"),
    ("quote", r"quote|quotation|pricing|price|proposal|estimate|\bq-\d|offer"),
    ("sow", r"\bsow\b|statement of work|scope of work"),
    ("data/privacy", r"\bdpa\b|data (protection|security|use|processing)|data addendum|\bbaa\b|business associate|privacy|gdpr"),
    ("security/compliance", r"security|soc ?2|soc2|vpat|pen ?test|questionnaire|risk|accessib|insurance|\bcoi\b|w-?9"),
    ("agreement", r"\bmsa\b|master|agreement|contract|terms|license|eula|subscription|\bt&c|conditions"),
    ("invoice/PO", r"invoice|receipt|\bpo\b|purchase order|po-\d|po\d"),
    ("RFP/response", r"\brfp\b|\brfi\b|response|submission|scoring|evaluation"),
    ("spend data", r"spend|budget|forecast|expense|usage|report"),
]
SIGNED_NAME = re.compile(r"fully[ _-]?(executed|signed)|executed|signed|countersign|\bfe\b|_fe[_.]", re.I)
SIGNED_TEXT = re.compile(r"docusign envelope id|adobe sign|signed electronically|electronically signed|/s/ ", re.I)
MONTHS = "january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec"
DATE_RES = [
    re.compile(rf"\b({MONTHS})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(20\d\d)\b", re.I),
    re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:day of\s+)?({MONTHS})\.?,?\s+(20\d\d)\b", re.I),
    re.compile(r"\b(\d{1,2})/(\d{1,2})/(20\d\d|\d\d)\b"),
    re.compile(r"\b(20\d\d)-(\d{2})-(\d{2})\b"),
]
MNUM = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
KEY_CTX = re.compile(r"effective|commence|start|term|expir|end date|through|renew|until|ending|signed|dated|period", re.I)
# dates worth indexing: from 12 years back to 8 years ahead of today
DATE_MIN, DATE_MAX = f"{TODAY.year - 12}-01-01", f"{TODAY.year + 8}-12-31"
RECENT_FROM = TODAY.year - 6  # documents newer than this rank higher, a little more per year
MONEY = re.compile(r"\$\s?(\d{1,3}(?:,\d{3})+|\d+)(\.\d{2})?(?!\d)")


def to_iso(m, kind):
    try:
        if kind == 0:
            return dt.date(int(m.group(3)), MNUM[m.group(1).lower()[:3]], int(m.group(2))).isoformat()
        if kind == 1:
            return dt.date(int(m.group(3)), MNUM[m.group(2).lower()[:3]], int(m.group(1))).isoformat()
        if kind == 2:
            y = int(m.group(3))
            y = y + 2000 if y < 100 else y
            return dt.date(y, int(m.group(1)), int(m.group(2))).isoformat()
        return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
    except (ValueError, KeyError):
        return None


def features(doc_id, entry):
    path = os.path.join(HERE, "text", doc_id + ".txt")
    try:
        text = open(path, encoding="utf-8").read()
    except OSError:
        text = ""
    head = text[:200000]
    name = os.path.basename(entry["rel"]).lower()
    dtype = "email" if entry["ext"] in ("msg", "eml") else None
    if not dtype:
        for t, rx in TYPES:
            if re.search(rx, name, re.I):
                dtype = t
                break
    if not dtype:
        first = head[:3000].lower()
        for t, rx in TYPES:
            if re.search(rx, first, re.I):
                dtype = t + "?"
                break
    dtype = dtype or "other"
    signed = bool(SIGNED_NAME.search(name)) or bool(SIGNED_TEXT.search(head))
    keyed, alld = [], set()
    for kind, rx in enumerate(DATE_RES):
        for m in rx.finditer(head):
            d = to_iso(m, kind)
            if not d or not (DATE_MIN <= d <= DATE_MAX):
                continue
            alld.add(d)
            ctx = head[max(0, m.start() - 60):m.start()]
            k = KEY_CTX.findall(ctx)
            if k:
                keyed.append((d, k[-1].lower()))
    seen, kd = set(), []
    for d, k in keyed:
        if (d, k) not in seen:
            seen.add((d, k))
            kd.append(f"{k} {d}")
    amounts = []
    for m in MONEY.finditer(head):
        try:
            v = float(m.group(1).replace(",", "") + (m.group(2) or ""))
        except ValueError:
            continue
        if v >= 100:
            amounts.append(v)
    try:
        mtime = dt.datetime.fromtimestamp(os.stat(os.path.join(SRC, entry["rel"])).st_mtime).date().isoformat()
    except OSError:
        mtime = None
    return {
        "id": doc_id, "rel": entry["rel"], "ext": entry["ext"], "type": dtype, "signed": signed,
        "pages": entry.get("pages"), "scanned": len(entry.get("scanned_pages") or []), "chars": entry.get("chars", 0),
        "error": entry.get("error"), "mtime": mtime,
        "key_dates": kd[:6], "latest_date": max(alld) if alld else None,
        "money_top": sorted(set(amounts), reverse=True)[:3], "money_n": len(amounts),
    }


RANK = {"order form": 10, "amendment": 9, "renewal": 9, "agreement": 8, "quote": 7, "sow": 6, "invoice/PO": 6,
        "email": 5, "spend data": 5, "data/privacy": 4, "security/compliance": 2, "RFP/response": 2, "other": 3}


def score(f):
    base = RANK.get(f["type"].rstrip("?"), 3) - (1 if f["type"].endswith("?") else 0)
    rec = (f["latest_date"] or f["mtime"] or str(RECENT_FROM))[:4]
    return base + (3 if f["signed"] else 0) + max(0, int(rec) - RECENT_FROM) * 0.6


groups = defaultdict(list)
for doc_id, entry in man.items():
    groups[group_of(entry["rel"])].append(features(doc_id, entry))

dup_by_group = defaultdict(int)
for r in inv["files"]:
    if "key" in r and not r.get("new"):
        dup_by_group[group_of(r["rel"])] += 1

g_info = []
for g, docs in groups.items():
    docs.sort(key=lambda f: -score(f))
    weight = sum(min(f["chars"], 25000) if score(f) >= 8 else min(f["chars"], 6000) for f in docs) + 4000
    g_info.append({"group": g, "docs": docs, "weight": weight})


def known_for(g):
    """Known facts for a folder group (known_facts.py covers every group, nested ones included)."""
    return kf["folders"].get(g) or {"entities": [], "matrix_open_gaps": [], "knowledge": [], "hygiene": []}


# ------------------------------------------------------------------ bin packing
g_info.sort(key=lambda x: -x["weight"])
bins = [{"batch": i + 1, "groups": [], "weight": 0, "docs": 0} for i in range(max(1, min(N_BATCHES, len(g_info))))]
for gi in g_info:
    b = min(bins, key=lambda x: x["weight"])
    b["groups"].append(gi)
    b["weight"] += gi["weight"]
    b["docs"] += len(gi["docs"])

summary = []
for b in bins:
    n = b["batch"]
    lines = [f"# Review batch {n:02d}", "",
             f"{len(b['groups'])} folder groups, {b['docs']} documents. Text for document <id> is in text/<id>.txt "
             "(first line SOURCE: original path; PDFs delimited '=== page N ===').", "",
             "Columns: id | type (? = guessed from text) | signed signal | pages/chars | scanned pages | file date | "
             "latest date in text | key dates (word before the date) | top amounts | relative path", ""]
    known = {}
    for gi in sorted(b["groups"], key=lambda x: x["group"].lower()):
        g = gi["group"]
        k = known_for(g)
        known[g] = k
        ent_names = ", ".join(f"{e['id']} ({e.get('name')})" for e in k.get("entities", [])) or "none mapped by name"
        lines += [f"## {g}", "",
                  f"- Already in the compare folders (skipped, same name and size): {dup_by_group.get(g, 0)} files",
                  f"- Candidate dashboard titles: {ent_names}",
                  f"- Open matrix gaps: {len(k.get('matrix_open_gaps', []))}, knowledge blocks: {len(k.get('knowledge', []))}, "
                  f"hygiene findings: {len(k.get('hygiene', []))} (details in batch_{n:02d}_known.json)", ""]
        for f in gi["docs"]:
            money = ", ".join(f"${v:,.0f}" for v in f["money_top"]) + (f" (+{f['money_n'] - 3})" if f["money_n"] > 3 else "")
            lines.append(" | ".join(str(x) for x in (
                f["id"], f["type"], "signed" if f["signed"] else "", f"{f['pages'] or '-'}p/{f['chars']}c",
                f"scan {f['scanned']}" if f["scanned"] else "", f["mtime"] or "", f["latest_date"] or "",
                "; ".join(f["key_dates"]), money, f["rel"] + (f"  [ERROR {f['error'][:60]}]" if f["error"] else ""))))
        lines.append("")
    open(os.path.join(OUT, f"batch_{n:02d}.md"), "w", encoding="utf-8").write("\n".join(lines))
    json.dump(known, open(os.path.join(OUT, f"batch_{n:02d}_known.json"), "w", encoding="utf-8"), indent=1,
              ensure_ascii=False)
    summary.append({"batch": n, "folders": [gi["group"] for gi in b["groups"]], "docs": b["docs"],
                    "weight": b["weight"]})

json.dump(summary, open(os.path.join(OUT, "batches.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)

# ------------------------------------------------------------------ arguments for review_workflow.js
# The workflow script cannot read files or the clock, so everything it needs is handed over here. Paths use forward
# slashes: they work on every platform and cannot be mistaken for escape sequences on the way through.


def fwd(p):
    return str(p).replace("\\", "/")


try:
    large_amount = float(COLLECTION.get("large_amount") or 50000)
except (TypeError, ValueError):
    large_amount = 50000
fy = fiscal_context(TODAY)
wf_args = {
    "work": fwd(HERE), "tools": fwd(TOOLS), "python": fwd(PYTHON), "batches": len(summary),
    "today": TODAY.isoformat(),
    "fiscal_year": fy,
    "organization": str(COLLECTION.get("organization") or ""),
    "about": str(COLLECTION.get("about") or ""),
    "reviewer_context": str(COLLECTION.get("reviewer_context") or ""),
    "collection_label": str(COLLECTION.get("label") or COLLECTION.get("short") or COLLECTION.get("id") or ""),
    "as_of": COLLECTION.get("as_of"),
    "large_amount": large_amount,
    "read_only_roots": [fwd(SRC)] + [fwd(r) for r in COMPARE_ROOTS],
}
json.dump(wf_args, open(os.path.join(OUT, "workflow_args.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
for s in summary:
    print(s["batch"], s["docs"], s["weight"], len(s["folders"]), s["folders"][:6])
