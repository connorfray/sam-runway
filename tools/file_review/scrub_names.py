"""Remove people's names and email addresses from the text of review registers (data/registers/*.json).

Names are only allowed where they are part of a file or folder name, so path-like fields are left alone:
path, paths, rel, file_name, folder, _links, doc_id, doc_ids, rid, collection, entity_id, entity_name and the
other fields in KEEP. Everything else that is text (quotes, notes, summaries, values) has:
  - email addresses replaced by "(email)"
  - known names (from the dashboard's data cache: knowledge-note people, contract-matrix contacts, tracker owners)
    and any "First Last" whose first word is a common first name replaced by "(name)"
A vendor or product whose name looks like a person's ("Marlow Finch Software" is a fictional example) would be
masked too. List such names in the work folder's collection.json as "keep_terms" (default: none), or pass
--keep "Name One;Name Two"; text inside a keep term is left as it is.

Usage: python scrub_names.py [--work <work folder>] [--keep "A;B"] [register.json ...]
       (default: every register in data/registers)
"""
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _paths import APP, KEEP_TERMS, strip_work_args  # noqa: E402

KEEP = {"path", "paths", "rel", "file_name", "folder", "_links", "doc_id", "doc_ids", "rid", "collection", "entity_id",
        "entity_name", "entity_hint", "maps_to", "group", "collection_label", "matched_existing", "duplicate_of"}
# generic list of common first names, used only to spot "First Last" pairs; extend it for your own region
COMMON_FIRST = set("""
aaron adam alan albert alex alexander alice alicia allison amanda amber amy andrea andrew angela ann anna anne anthony
april arthur ashley barbara ben benjamin beth betty bill bob bonnie brad bradley brandon brenda brian bruce bryan carl
carol caroline carolyn catherine chad charles cheryl chris christina christine christopher cindy claire colleen
craig cynthia dale dan daniel danielle dave david dawn dean deborah debra denise dennis derek diana diane donald donna
doug douglas dylan ed edward elizabeth ellen emily emma eric erica erin eugene evan frank gary george gerald gina glenn
gloria grace greg gregory hannah harold heather helen henry holly jack jacob james jamie jane janet janice jason jay
jean jeff jeffrey jen jennifer jeremy jerry jesse jessica jill jim joan joanne joe joel john jon jonathan jordan joseph
josh joshua joyce juan judith judy julia julie justin karen kate katherine kathleen kathy katie keith kelly ken kenneth
kevin kim kimberly kristen kyle larry laura lauren lawrence leah lee linda lisa lori louis lynn marc margaret maria
marie marilyn mark martha martin mary matt matthew megan melissa michael michele michelle mike molly monica nancy
natalie nathan nicholas nick nicole nikki noah pamela pat patricia patrick paul peter philip phillip rachel ralph
randy raymond rebecca richard rick rob robert robin roger ronald rose ross russell ruth ryan sam samantha sandra
sara sarah scott sean sharon shawn sheila shirley stephanie stephen steve steven susan suzanne tammy
teresa terry theresa thomas tim timothy tina todd tom tony tracy travis tyler valerie vanessa victor victoria
vincent virginia walter wayne wendy william zachary
""".split())
# a common first name (capitalized) followed by an optional initial and a capitalized surname; matched on its own so
# a capitalized word in front of it does not hide it. Not a person: "Bill To" or "Bill From" on an invoice.
FIRST_LAST_RX = re.compile(r"\b(?:" + "|".join(sorted((n.capitalize() for n in COMMON_FIRST), key=len, reverse=True))
                           + r")(?:\s+[A-Z]\.)?\s+(?!(?:To|From)\b)[A-Z][a-zA-Z'\-]+\b")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")


def known_names():
    path = os.path.join(APP, "data", "cache", "datasets.json")
    try:
        c = json.load(open(path, encoding="utf-8"))["datasets"]
    except (OSError, ValueError, KeyError):
        return set()
    out = set()
    for p in (c.get("knowledge.people") or []) + (c.get("matrix.contacts") or []):
        if isinstance(p, dict):
            out.add(str(p.get("name") or "").strip())
    for r in c.get("renewals") or []:
        if not isinstance(r, dict):
            continue
        for f in ("service_owner", "sam_owner", "procurement_assignee"):
            for n in re.split(r"[;,/&]| and ", str(r.get(f) or "")):
                out.add(n.strip())
    return {n for n in out if len(n.split()) >= 2 and len(n) < 40}


def make_scrubber(keep_terms=()):
    names = sorted(known_names(), key=len, reverse=True)
    rx = re.compile("|".join(re.escape(n) for n in names)) if names else None
    terms = sorted({t.strip() for t in keep_terms if t and t.strip()}, key=len, reverse=True)
    keep_rx = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(t) for t in terms) + r")(?!\w)", re.I) if terms else None

    def scrub(s: str) -> str:
        held = []

        def hold(m):
            held.append(m.group(0))
            return f"\x00{len(held) - 1}\x00"

        if keep_rx:
            s = keep_rx.sub(hold, s)
        s = EMAIL.sub("(email)", s)
        if rx:
            s = rx.sub("(name)", s)
        s = FIRST_LAST_RX.sub("(name)", s)
        return re.sub("\x00(\\d+)\x00", lambda m: held[int(m.group(1))], s) if held else s
    return scrub


def walk(v, scrub, key=None):
    if key in KEEP:
        return v
    if isinstance(v, str):
        return scrub(v)
    if isinstance(v, list):
        return [walk(x, scrub) for x in v]
    if isinstance(v, dict):
        return {k: walk(x, scrub, k) for k, x in v.items()}
    return v


def main(paths, keep_terms=()):
    scrub = make_scrubber(keep_terms)
    for p in paths:
        doc = json.load(open(p, encoding="utf-8"))
        before = json.dumps(doc, ensure_ascii=False)
        doc = walk(doc, scrub)
        col = doc.get("collection")
        if isinstance(col, dict):
            col.pop("owner", None)
        after = json.dumps(doc, ensure_ascii=False)
        json.dump(doc, open(p, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
        print(os.path.basename(p), "names/emails replaced:", after.count("(name)") - before.count("(name)"),
              after.count("(email)") - before.count("(email)"))


if __name__ == "__main__":
    argv = strip_work_args(sys.argv[1:])
    keep = list(KEEP_TERMS)
    if "--keep" in argv:
        i = argv.index("--keep")
        keep += [t for t in (argv[i + 1] if i + 1 < len(argv) else "").split(";") if t.strip()]
        del argv[i:i + 2]
    main(argv or sorted(glob.glob(os.path.join(APP, "data", "registers", "*.json"))), keep_terms=keep)
