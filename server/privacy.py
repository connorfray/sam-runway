"""Keep people's names out of what the dashboard shows (dashboard.json "redact_names", default true).

Applied to the datasets after the model runs, so the views, the record drawer, search and snapshots all see the same
text. In string fields, email addresses become "(email)" and people's names become "(name)": the names known from
the sources (knowledge-note people, contract-matrix contacts, tracker owners) and any "First Last" whose first word is
a common first name. A "First Last" inside a known title, alias or vendor name ("Rose Ledger Pro", "Pellucid Dean
Suite") is a product, not a person, and stays; known names are always hidden. Fields that hold file or folder names,
ids, and the fields listed in "redact_keep_fields" (default: service_owner, the tracker's business owner column) are
left as they are. Datasets listed in "redact_drop_datasets" (default: matrix.contacts, knowledge.people) are emptied.

More settings in dashboard.json, all optional:
    redact_keep_terms    vendor or product names that read like a person and must stay as written, default []
                         (example: ["Marlow Finch Software"])
    redact_first_names   more first names to treat as the start of a person's name, default []
    plain_wording        default true: "paper" in generated text becomes "contract" or "documentation"
The source files are never changed.
"""
from __future__ import annotations

import re
from typing import Any

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
FIRST_LAST = re.compile(r"\b([A-Z][a-z]+)(\s+[A-Z]\.)?\s+([A-Z][a-zA-Z'\-]+)\b")
PATH_FIELDS = {"path", "paths", "rel", "rel_path", "file_name", "name", "folder", "folder_path", "_links", "doc_id",
               "doc_ids", "rid", "id", "key", "entity_id", "entity_ids", "annotation_key", "collection", "source",
               "source_label", "type", "status", "title", "vendor", "reseller", "group", "register", "brief_path",
               "_source_file", "_sheet", "number", "agreement_id", "vendor_folder", "matrix_title"}
DEFAULT_KEEP = ("service_owner", "service_owner_list")
# organization unit names from the directory (not people): a unit such as "Dean Office Finance" must not read as a
# person and be masked
KEEP_BY_DATASET = {"ai_seats": ("department", "department_code", "usertype")}
DEFAULT_DROP = ("matrix.contacts", "knowledge.people")
# a generic list of common first names, lower case; dashboard.json "redact_first_names" adds to it
COMMON_FIRST = set("""
aaron adam alan albert alex alexander alice alicia allison amanda amber amy andrea andrew angela ann anna anne anthony
april arthur ashley barbara ben benjamin beth betty bill bob bonnie brad bradley brandon brenda brian bruce bryan carl
carol caroline carolyn catherine chad charles cheryl chris christina christine christopher cindy claire colleen
craig cynthia dale dan dana daniel danielle dave david dawn dean deborah debra denise dennis derek diana diane donald donna
doug douglas dylan ed edward elizabeth ellen emily emma eric erica erin eugene evan frank gary george gerald gina glenn
gloria grace greg gregory hannah harold heather helen henry holly jack jacob james jamie jane janet janice jason jay
jean jeff jeffrey jen jennifer jeremy jerry jesse jessica jill jim joan joanne joe joel john jon jonathan jordan joseph
josh joshua joyce juan judith judy julia julie justin karen kate katherine kathleen kathy katie keith kelly ken kenneth
kevin kim kimberly kristen kyle larry laura lauren lawrence leah lee linda lisa lori louis lynn marc marcus margaret maria
marie marilyn mark martha martin mary matt matthew megan melissa michael michele michelle mike molly monica nancy
natalie nathan nicholas nick nicole nikki noah pamela pat patricia patrick paul peter philip phillip priya rachel ralph
randy raymond rebecca richard rick rob robert robin roger ronald rose ross russell ruth ryan sam samantha sandra
sara sarah scott sean sharon shawn sheila shirley stephanie stephen steve steven susan suzanne tammy
teresa terry theresa thomas tim timothy tina todd tom tomas tony tracy travis tyler valerie vanessa victor victoria
vincent virginia walter wayne wendy william zachary
""".split())


def first_last_rx(first_names: set) -> re.Pattern:
    """A common first name (capitalized) followed by an optional initial and a capitalized surname; matched on its own
    so a preceding capitalized word ("Alderline Dana Whitlock") does not hide it. Not a person: "Bill To" on an
    invoice, a place named for a saint ("Saint Mary hall")."""
    return re.compile(r"(?<!Saint )(?<!St\. )\b(?:"
                      + "|".join(sorted((re.escape(n.capitalize()) for n in first_names), key=len, reverse=True))
                      + r")(?:\s+[A-Z]\.)?\s+(?!(?:To|From)\b)[A-Z][a-zA-Z'\-]+\b")


FIRST_LAST_RX = first_last_rx(COMMON_FIRST)
FIRST_WORDS = {n.capitalize() for n in COMMON_FIRST}


def _str_list(v: Any) -> list[str]:
    return [x.strip() for x in v if isinstance(x, str) and x.strip()] if isinstance(v, list) else []


# plain wording in generated text: "contract" or "documentation", not "paper" (dashboard.json "plain_wording")
WORDING = [
    (re.compile(r"\bexecuted paper\b"), "executed contract"), (re.compile(r"\bExecuted paper\b"), "Executed contract"),
    (re.compile(r"\b(the|this|that|its|their|vendor|signed|current|other|any) paper\b"), r"\1 contract"),
    (re.compile(r"\bThe paper\b"), "The contract"), (re.compile(r"\bon paper\b"), "in writing"),
    (re.compile(r"\bpaper trail\b"), "document trail"), (re.compile(r"\bPaper trail\b"), "Document trail"),
    (re.compile(r"\bpaper\b"), "documentation"), (re.compile(r"\bPaper\b"), "Documentation"),
]


def _known_names(ds: dict) -> list[str]:
    out = set()
    for name in ("knowledge.people", "matrix.contacts"):
        for p in ds.get(name) or []:
            if isinstance(p, dict):
                out.add(str(p.get("name") or "").strip())
    for r in ds.get("renewals") or []:
        if isinstance(r, dict):
            for f in ("procurement_assignee", "sam_owner"):
                for n in re.split(r"[;,/&]| and ", str(r.get(f) or "")):
                    out.add(n.strip())
    return sorted((n for n in out if len(n.split()) >= 2 and len(n) < 40), key=len, reverse=True)


def _product_names(ds: dict, people: list[str], first_words: set = FIRST_WORDS) -> list[str]:
    """Titles, aliases and vendor names (entities, tracker, ServiceNow, contract matrix, vendor folders) of two or more
    words that hold a common first name: "Rose Ledger Pro", "Pellucid Dean Suite", "Studio Victor". Text inside one of
    these is a product or a company, not a person. Vendor folders marked as a person, and anything holding a known
    person's name, are left out, so those names stay hidden."""
    out: set[str] = set()
    persons: set[str] = set()

    def add(v: Any, into: set) -> None:
        if isinstance(v, str) and len(v.strip()) > 3:
            into.add(v.strip())

    for e in ds.get("entities") or []:
        if isinstance(e, dict):
            for v in [e.get("name"), e.get("vendor")] + list(e.get("aliases") or []):
                add(v, out)
    for name, fields in (("renewals", ("title",)), ("sn", ("title", "vendor")), ("matrix.titles", ("title", "vendor")),
                         ("matrix.agreements", ("title", "vendor"))):
        for r in ds.get(name) or []:
            if isinstance(r, dict):
                for f in fields:
                    add(r.get(f), out)
    for v in ds.get("vendors") or []:
        if isinstance(v, dict) and v.get("kind") in (None, "vendor"):
            into = persons if str(v.get("is_person") or "").lower() in ("yes", "true") else out
            for a in [v.get("folder")] + list(v.get("aliases") or []):
                add(a, into)
    people_l = [p.lower() for p in people] + [p.lower() for p in persons]
    return sorted((p for p in out - persons if len(p.split()) >= 2 and first_words.intersection(re.findall(r"\w+", p))
                   and not any(n in p.lower() for n in people_l)), key=len, reverse=True)


def redact(datasets: dict, config: dict) -> dict:
    if (config or {}).get("redact_names", True) is False:
        return datasets
    keep = set(PATH_FIELDS) | set((config or {}).get("redact_keep_fields") or DEFAULT_KEEP)
    wording = (config or {}).get("plain_wording", True) is not False
    names = _known_names(datasets)
    rx = re.compile("|".join(re.escape(n) for n in names)) if names else None
    extra_first = {n.lower() for n in _str_list((config or {}).get("redact_first_names")) if re.fullmatch(r"[A-Za-z'\-]+", n)}
    first_names = COMMON_FIRST | extra_first
    name_rx = first_last_rx(first_names) if extra_first else FIRST_LAST_RX
    first_words = {n.capitalize() for n in first_names}
    # "redact_keep_terms": vendor or product names that read like a person; text inside one is never masked
    keep_terms = [t for t in _str_list((config or {}).get("redact_keep_terms")) if len(t) > 3]
    products = sorted(set(_product_names(datasets, names, first_words)) | set(keep_terms), key=len, reverse=True)
    prx = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(p) for p in products) + r")(?!\w)") if products else None
    # a first name that starts a product or vendor name ("Rose" in "Rose Ledger Pro") is not a person in a record that
    # mentions that product ("Rose Lessons", "Rose Data Addendum"), nor when the next word is in the title or vendor of
    # the record or its linked title ("Rose Cloud" on "Facilities Education Cloud migration"); a known surname stays
    # hidden
    brand_of = {p: {m.group(0).split()[0] for m in name_rx.finditer(p)} for p in products}
    brands = set().union(*brand_of.values()) if brand_of else set()
    surnames = {n.split()[-1] for n in names}
    entities = {e["id"]: e for e in datasets.get("entities") or [] if isinstance(e, dict) and isinstance(e.get("id"), str)}
    cache: dict[str, str] = {}

    def spans(t: str) -> list[tuple[int, int]]:
        return [m.span() for m in prx.finditer(t)] if prx else []

    def inside(sp: list, i: int) -> bool:
        return any(a <= i < b for a, b in sp)

    def row_context(row: dict) -> tuple[set, set]:
        """The brand first names of the products a record mentions, and the words of its own title and vendor."""
        found: set[str] = set()

        def look(v: Any) -> None:
            if isinstance(v, str):
                for p in prx.findall(v):
                    found.update(brand_of.get(p, ()))
            elif isinstance(v, list):
                for x in v:
                    look(x)
            elif isinstance(v, dict):
                for x in v.values():
                    look(x)

        look(row)
        ids = row.get("entity_ids") if isinstance(row.get("entity_ids"), list) else [row.get("entity_id")]
        own = [row] + [entities[i] for i in ids if isinstance(i, str) and i in entities]
        words = " ".join(str(r.get(f) or "") for r in own for f in ("title", "vendor", "name", "entity_name"))
        return found, set(re.findall(r"\w+", words))

    def scrub(s: str, ctx: dict) -> str:
        if s in cache:
            return cache[s]
        t = EMAIL.sub("(email)", s)
        by_row = False
        if rx:
            t = rx.sub("(name)", t)  # known people: always hidden
        if name_rx.search(t):
            sp = spans(t)

            def person(m: re.Match) -> str:
                nonlocal by_row
                if inside(sp, m.start()):
                    return m.group(0)
                words = m.group(0).split()
                if words[0] in brands and words[-1] not in surnames:
                    by_row = True
                    if "brands" not in ctx:
                        ctx["brands"], ctx["own"] = row_context(ctx["row"])
                    if words[0] in ctx["brands"] or words[-1] in ctx["own"]:
                        return m.group(0)
                return "(name)"

            t = name_rx.sub(person, t)
        if wording:
            for rx_w, rep_w in WORDING:
                t = rx_w.sub(rep_w, t)
        if not by_row:
            cache[s] = t
        return t

    def walk(v: Any, ctx: dict, key: str | None = None, extra: tuple = ()) -> Any:
        if key in keep or key in extra:
            return v
        if isinstance(v, str):
            return scrub(v, ctx) if len(v) > 3 else v
        if isinstance(v, list):
            return [walk(x, ctx, None, extra) for x in v]
        if isinstance(v, dict):
            return {k: walk(x, ctx, k, extra) for k, x in v.items()}
        return v

    drop = set((config or {}).get("redact_drop_datasets") or DEFAULT_DROP)
    out = {}
    for name, rows in datasets.items():
        if name in drop:
            out[name] = []
        elif isinstance(rows, list):
            extra = KEEP_BY_DATASET.get(name, ())
            out[name] = [walk(r, {"row": r}, None, extra) if isinstance(r, dict) else r for r in rows]
        else:
            out[name] = rows
    # the people fields themselves (not the business owner column) carry no names at all
    for r in out.get("renewals") or []:
        if isinstance(r, dict):
            r.pop("sam_owner", None)
            r.pop("sam_owner_bucket", None)
            r.pop("procurement_assignee", None)
    for e in out.get("entities") or []:
        if isinstance(e, dict):
            for f in ("sam_owner", "sam_owner_bucket", "procurement_assignee"):
                e.pop(f, None)
    return out
