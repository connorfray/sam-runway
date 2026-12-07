"""Knowledge notes about the portfolio (two markdown files: a title-by-title file and a core file) as datasets.

Source config example:
    {"id": "knowledge", "type": "portfolio_notes", "label": "Portfolio knowledge notes",
     "path": "demo/notes",
     "options": {"portfolio": "Portfolio_Notes.md", "core": "Core_Notes.md",
                 "vendor_keys": {"Halden Backup": "Halden Systems", "Smaller items": null},
                 "first_name_aliases": {"Priya": "Priya Raman"},
                 "extra_people": [{"name": "Dana Whitlock", "role": "Procurement signatory"}]}}

Files
    "path" is the folder holding both files; a file not found there is looked for in options.fallback_dir.
    The portfolio file is required; without the core file the people, gaps and doctrine datasets are empty.
    Both files carry a line "**As of:** YYYY-MM-DD" near the top: that is the as-of date, never the file's
    modified time. A date written without a year takes the as-of year.

Portfolio file (markdown)
    Everything up to the first "## " heading is a preamble. After it, each "### " heading starts one title block:
        ### <Title> (<hint>, via <Reseller>). <Status phrase with dates>; last recorded <date>
        - <bullet>
        - <bullet>
    The heading splits at the first ". " into the title and the status phrase. Parentheticals and "via <Name>"
    in the title become vendor_hint. "last recorded <date>" (or "as of <date>") is when the block was last
    updated. "<date> to <date>" in the heading is the term. Other heading dates are classified by the words
    before them: "ends", "expires", "renewal", "due", "deadline" give a deadline; "signed", "renewed" give a
    term start. Dates may be M/D, M/D/YY, M/D/YYYY, "Mon D, YYYY", "Mon YYYY", "Mon D" or YYYY-MM-DD.
    Body lines are "- " bullets. A block with three or more bullets of the form "- **<Sub title>.** <text>" is
    an aggregate: each such bullet also becomes its own record with parent_block set.
    Read from the text of each block: dollar figures ("$12,500", "$1.2M", "$40/user"), identifiers (CNTR plus 7
    digits, PO-<digits>, quote numbers "Q-12345", CHG plus 7 digits, gap ids "G1" to "G99"), people named in
    the core file's table, and the markers Candidate, Watch, Validated, Pending, "(memory", "conflict" and the
    warning sign (U+26A0), which set the block's confidence.

Core file (markdown), numbered "## <n>. <Heading>" sections; three are read:
    ## 3.   doctrine: one "- " bullet per rule, optionally "- **<Lead>.** <text>"; "D1", "D2" numbers are indexed
    ## 4.   people: a pipe table whose first two columns are  Person | Role  (several names in one cell are
            split on "," and ";")
    ## 6.   open gaps: bullets "- **G1:** <text>", "- **G2 to G4:** <text>" (one record per id) or
            "- **Watch: <label>:** <text>"; a black star (U+2605) in the label marks a starred gap

Datasets
    titles    one record per "### " block of the portfolio file, plus one record per bold sub-item of an
              aggregate block (sub-item records carry parent_block)
    people    the core section 4 table (one row per person) plus options.extra_people
    gaps      core section 6 bullets expanded per G id, plus G ids that only the portfolio file mentions,
              attached to the title block or sub-item that mentions them
    doctrine  one record per bullet of core section 3

Options (all optional)
    portfolio            file name of the portfolio file (default "Portfolio_Notes.md")
    core                 file name of the core file (default "Core_Notes.md")
    fallback_dir         second folder to look in (through util.expand)
    vendor_keys          {"title without parentheticals": "vendor name" or null} giving vendor_key for a block
                         or sub-item whose title is not the vendor's name; null for an aggregate block
                         (default: none; vendor_key is then null and the model matches on the title)
    vendor_first_words   {"First word of a title": "vendor name"}, used when the full title is not in vendor_keys
    extra_people         [{"name": "Dana Whitlock", "role": "Procurement signatory"}] people to add when the
                         core table does not list them
    first_name_aliases   {"Priya": "Priya Raman"}: a first name used alone in the notes counts as that person
    name_variants        {"Marc Hale": "Marcus Hale"}: another spelling of a person in the core table
    stop_words           extra capitalized words that are never part of a person's name (vendor contacts are
                         found as "Capitalized Capitalized" pairs; contract vocabulary and every word of every
                         title are already excluded)
    quote_patterns       extra regular expressions for quote numbers (default pattern: Q-<4 or more digits>)
"""
from __future__ import annotations

import datetime as _dt
import os
import re

from . import LoadResult
from . import _common as C
from .. import util

TYPE = "portfolio_notes"

DEFAULT_PORTFOLIO = "Portfolio_Notes.md"
DEFAULT_CORE = "Core_Notes.md"
MAX_DOLLARS = 12
MAX_CONTACTS = 10
WARNING_GLYPH = "\u26a0"
STAR_GLYPH = "\u2605"

# ---------------------------------------------------------------- regexes
AS_OF_RX = re.compile(r"\*\*As of:\*\*\s*(\d{4}-\d{2}-\d{2})")
MONTHS = {m: i for i, m in enumerate(
    ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)}
DATE_RX = re.compile(
    r"(?<![\d/])(\d{1,2})/(\d{1,2})(?:/(\d{4}|\d{2}))?(?![\d/])"          # M/D or M/D/YYYY or M/D/YY
    r"|\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(\d{1,2}),\s+(\d{4})\b"  # Mon D, YYYY
    r"|\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(\d{4})\b"  # Mon YYYY
    r"|\b(\d{4})-(\d{2})-(\d{2})\b"                                        # ISO
    r"|\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(\d{1,2})(?![\d,/])\b"  # Mon D (no year)
)
MONEY_RX = re.compile(
    r"\$\s?(\d[\d,]*(?:\.\d+)?)\s*(K|M|B)?(?=[^\w]|$)"
    r"(\s*(?:/|per )\s*(?:yr|year|user|seat|month|mo|seat/month|user/month|refresh|device|hour|hr))?",
    re.I)
LAST_RECORDED_RX = re.compile(r"last recorded\s+([^;)]+)")
AS_OF_FALLBACK_RX = re.compile(r"as of\s+(\d{1,2}/\d{1,2}(?:/\d{4})?)")
LAST_RECORDED_STRIP_RX = re.compile(r";\s*last recorded[^;]*")
TERM_RANGE_RX = re.compile(r"(\d{1,2}/\d{1,2}(?:/\d{2,4})?)\s+to\s+(\d{1,2}/\d{1,2}(?:/\d{2,4})?)")
PAREN_RX = re.compile(r"\(([^()]*)\)")
VIA_RX = re.compile(r"via ([A-Z][\w&' ]+?)(?:,|\)|$)")
SUB_ITEM_RX = re.compile(r"^\*\*(.+?)[.:]?\*\*:?\s*(.*)$")
GAP_BULLET_RX = re.compile(r"^- \*\*(.+?):\*\*\s*(.*)$")
SECTION_RX_TMPL = r"^## {num}\..*?$(.*?)(?=^## \d|\Z)"
NAME_RX = re.compile(r"\b([A-Z][a-z]+(?:\s[A-Z]\.)?)\s([A-Z][a-z]+(?:-[A-Z][a-z]+)?)\b")
CONTACT_RX = re.compile(r"(?:Contacts?|cc|signer|rep|AE|AM|Procurement|Owner|Vendor)[:\s]+([A-Z][a-z]+ [A-Z][a-z]+(?:-[A-Z][a-z]+)?)")
MARKERS = {
    "candidate": re.compile(r"\bCandidate\b"),
    "watch": re.compile(r"\bWatch\b"),
    "validated": re.compile(r"\bValidated\b"),
    "warning_glyph": re.compile(WARNING_GLYPH),
    "memory": re.compile(r"\(memory"),
    "conflict": re.compile(r"\bconflict", re.I),
    "pending": re.compile(r"\bPending\b"),
    "not_in_record": re.compile(r"not (?:in|logged in) the record|not logged|unconfirmed|unanswered"),
}
DEFAULT_QUOTE_PATTERN = r"\bQ-\d{4,}(?:-\d+)?\b"
IDENTIFIERS = {
    "cntr": re.compile(r"\bCNTR\d{7}\b"),
    "po": re.compile(r"\bPO-\d+\b"),
    "quote": re.compile(DEFAULT_QUOTE_PATTERN),
    "chg": re.compile(r"\bCHG\d{7}\b"),
    "gap": re.compile(r"\bG\d{1,2}\b"),
}
DOCTRINE_RX = re.compile(r"\bD\d{1,2}\b")

# Capitalized word pairs that are contract vocabulary, not people ("Order Form", "Effective Date"). Words from
# every title in the notes and from options.stop_words are added at load time.
DEFAULT_STOP_WORDS = set("""Customer Agreement Order Form Forms Product Descriptions Administrative Users Data
Learning Total Invoice Solution Support Underlying General Terms Known Folder Move Platform API Monthly Status
Board Standing Committees Title Managed Titles Renewals Working Tracker Enterprise Premium Standard Commercial Special
Extra Usage Compliance Playbook Privacy Leadership License Request Access Software Management Library Admin
Console User Sync Tool High Water Marks Student Use Benefit Unified Credits Public Field Sales Reduction Option
Extend Professional Media Cloud Success Plans Experience Count Date Associate Strategic Sourcing Manager Senior
Director Marketing Remote Services Change Addendum Procurement Finance Education Both Pass Audit Legal Main
Apps Owner Contact Contacts Signed Each About Mailing Domains Renewal Period Amendment No Low Risk Jan Feb Mar
Apr May Jun Jul Aug Sep Oct Nov Dec Step Up Non Effective Net Realistic Second Reply Position Pending Paper
Frame Counter Finding Migration Storage Sequence Also Executed Negotiation Rollout Design Annual Posture Market
Runway Footprint Decision Preferred Tentative Disputed Calls Prevails Term Initial Pro Candidate Watch Validated
Smaller Legacy Items Tenants Plus Analytics Systems Security Labs Group Partners Technology Licensing""".split())


class Naming:
    """The naming options of one source (see the module docstring), read once per load."""

    def __init__(self, opts: dict | None) -> None:
        opts = opts or {}

        def mapping(key: str) -> dict:
            v = opts.get(key)
            return {str(k).strip(): v[k] for k in v if str(k or "").strip()} if isinstance(v, dict) else {}

        self.vendor_keys = {k: (str(v).strip() or None) if v is not None else None for k, v in mapping("vendor_keys").items()}
        self.vendor_first_words = {k: str(v).strip() for k, v in mapping("vendor_first_words").items() if v}
        self.first_name_aliases = {k: str(v).strip() for k, v in mapping("first_name_aliases").items() if v}
        self.name_variants = {k: str(v).strip() for k, v in mapping("name_variants").items() if v}
        self.extra_people: list[tuple[str, str]] = []
        for p in opts.get("extra_people") or []:
            if isinstance(p, dict) and str(p.get("name") or "").strip():
                self.extra_people.append((str(p["name"]).strip(), str(p.get("role") or "").strip()))
            elif isinstance(p, str) and p.strip():
                self.extra_people.append((p.strip(), ""))
        self.stop_words = set(DEFAULT_STOP_WORDS) | {w for s in C.str_list(opts.get("stop_words")) for w in s.split()}
        quote = [DEFAULT_QUOTE_PATTERN]
        for pat in C.str_list(opts.get("quote_patterns")):
            try:
                re.compile(pat)
            except re.error:
                continue
            quote.append(pat)
        self.identifiers = dict(IDENTIFIERS, quote=re.compile("|".join(f"(?:{p})" for p in quote)))

    def add_title_words(self, text: str) -> None:
        """Words of every title ('### ' headings and bold sub-items) are never read as a person's name."""
        for m in re.finditer(r"(?m)^### (.*?)(?:\.\s.*)?$|^- \*\*(.+?)[.:]?\*\*", text or ""):
            for w in re.findall(r"[A-Za-z][\w'&-]*", m.group(1) or m.group(2) or ""):
                self.stop_words.add(w)
        for v in list(self.vendor_keys.values()) + list(self.vendor_first_words.values()):
            for w in re.findall(r"[A-Za-z][\w'&-]*", v or ""):
                self.stop_words.add(w)


# ---------------------------------------------------------------- helpers
def _read_text(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8-sig") as fh:
            return fh.read()
    except PermissionError:
        with open(util.copy_for_read(path), "r", encoding="utf-8-sig") as fh:
            return fh.read()


def _find_file(folder: str, name: str, fallback_dir: str | None) -> tuple[str | None, str | None]:
    """(path, note). Looks in folder first, then fallback_dir."""
    for base, label in ((folder, None), (fallback_dir, "fallback_dir")):
        if not base:
            continue
        cand = os.path.join(util.expand(base), name)
        if os.path.isfile(cand):
            return cand, label
    return None, None


def _section(text: str, num: int) -> str:
    m = re.search(SECTION_RX_TMPL.format(num=num), text, re.S | re.M)
    return m.group(1) if m else ""


def _parse_dates(s: str, assume_year: int) -> list[dict]:
    """Dates in free text: {raw, iso, precision, year_assumed, start, end}."""
    out: list[dict] = []
    for m in DATE_RX.finditer(s or ""):
        raw = m.group(0)
        assumed = False
        precision = "day"
        try:
            if m.group(1):
                mo, d = int(m.group(1)), int(m.group(2))
                y = m.group(3)
                if y:
                    y = int(y)
                    y = y + 2000 if y < 100 else y
                else:
                    y = assume_year
                    assumed = True
                iso = _dt.date(y, mo, d).isoformat()
            elif m.group(4):
                iso = _dt.date(int(m.group(6)), MONTHS[m.group(4)], int(m.group(5))).isoformat()
            elif m.group(7):
                iso = _dt.date(int(m.group(8)), MONTHS[m.group(7)], 1).isoformat()
                precision = "month"
            elif m.group(9):
                iso = _dt.date(int(m.group(9)), int(m.group(10)), int(m.group(11))).isoformat()
            else:
                iso = _dt.date(assume_year, MONTHS[m.group(12)], int(m.group(13))).isoformat()
                assumed = True
        except (ValueError, KeyError):
            continue  # ratios like 0/59 or impossible days
        out.append({"raw": raw, "iso": iso, "precision": precision, "year_assumed": assumed,
                    "start": m.start(), "end": m.end()})
    return out


def _classify_date(text: str, d: dict) -> str:
    pre = text[max(0, d["start"] - 30):d["start"]].lower()
    if re.search(r"\bto\s*$", pre):
        return "term_end"
    if re.search(r"end|expir|renewal\b|due|co-termed|lapse|event|deadline", pre):
        return "deadline"
    if re.search(r"signed|renewed|initial term|\bterm\s*$", pre):
        return "term_start"
    if re.search(r"as of|after|decision", pre):
        return "record_date"
    return "unclassified"


def _parse_money(s: str) -> list[dict]:
    out: list[dict] = []
    for m in MONEY_RX.finditer(s or ""):
        try:
            num = float(m.group(1).replace(",", ""))
        except ValueError:
            continue
        mult = {"K": 1e3, "M": 1e6, "B": 1e9}.get((m.group(2) or "").upper(), 1)
        value = round(num * mult, 2)
        if float(value).is_integer():
            value = int(value)
        unit = (m.group(3) or "").strip() or None
        approx = bool(re.search(r"about\s*$", s[max(0, m.start() - 8):m.start()], re.I))
        out.append({"raw": m.group(0).strip(), "value": value, "unit": unit, "approx": approx})
    return out


def _term_range(text: str, assume_year: int) -> tuple[str | None, str | None]:
    m = TERM_RANGE_RX.search(text or "")
    if not m:
        return None, None
    a = _parse_dates(m.group(1), assume_year)
    b = _parse_dates(m.group(2), assume_year)
    if not a or not b:
        return None, None
    start, end = a[0]["iso"], b[0]["iso"]
    if end < start and b[0]["year_assumed"]:
        # "8/1 to 7/31" style annual term: the end falls in the following year
        end = _dt.date.fromisoformat(end).replace(year=int(end[:4]) + 1).isoformat()
    return start, end


def _days_between(later_iso: str | None, earlier_iso: str | None) -> int | None:
    if not later_iso or not earlier_iso:
        return None
    try:
        return (_dt.date.fromisoformat(later_iso) - _dt.date.fromisoformat(earlier_iso)).days
    except ValueError:
        return None


def _vendor_key(title_clean: str, naming: Naming) -> str | None:
    if title_clean in naming.vendor_keys:
        return naming.vendor_keys[title_clean]
    first = (title_clean.split() or [""])[0]
    return naming.vendor_first_words.get(first)


class _PeopleMatcher:
    def __init__(self, names: list[str], naming: Naming | None = None):
        naming = naming or Naming(None)
        self.variants = naming.name_variants
        self.stop = naming.stop_words
        self.names = sorted(set(names), key=len, reverse=True)
        self.name_rx = [(n, re.compile(r"\b" + re.escape(n) + r"\b")) for n in self.names]
        self.alias_rx = [(full, re.compile(r"\b" + re.escape(first) + r"\b(?!\s[A-Z])"))
                         for first, full in naming.first_name_aliases.items() if full in set(self.names)]
        self.variant_rx = [(full, re.compile(r"\b" + re.escape(v) + r"\b"))
                           for v, full in naming.name_variants.items() if full in set(self.names)]

    def match(self, text: str) -> tuple[list[str], list[str]]:
        """(core people found, heuristic vendor contacts not in the Core table)."""
        found: set[str] = set()
        for n, rx in self.name_rx:
            if rx.search(text):
                found.add(n)
        for full, rx in self.alias_rx + self.variant_rx:
            if rx.search(text):
                found.add(full)
        cands: set[str] = set()
        for m in NAME_RX.finditer(text):
            a, b = m.group(1), m.group(2)
            full = a + " " + b
            if full in found or full in self.variants or a in self.stop or b in self.stop:
                continue
            if any(full in f or f in full for f in found):
                continue
            cands.add(full)
        for c in CONTACT_RX.findall(text):
            a, b = c.split(" ", 1)
            if c in found or c in self.variants or a in self.stop or b in self.stop:
                continue
            cands.add(c)
        return sorted(found), sorted(cands)


def _markers(text: str) -> dict:
    return {k: len(rx.findall(text)) for k, rx in MARKERS.items()}


def _identifiers(text: str, patterns: dict | None = None) -> dict:
    return {k: sorted({m.group(0) for m in rx.finditer(text)}) for k, rx in (patterns or IDENTIFIERS).items()}


def _confidence(text: str) -> str:
    if WARNING_GLYPH in text or re.search(r"conflict", text, re.I):
        return "Conflict"
    if "(memory" in text:
        return "Memory"
    if re.search(r"\bCandidate\b", text):
        return "Candidate"
    if re.search(r"\bWatch\b", text):
        return "Watch"
    return "Validated"


def _heading_date_fields(heading_text: str, exclude_spans: list[tuple[int, int]], assume_year: int, today: str) -> dict:
    """Dates in a heading (or sub-item line) with kind, plus the derived key-date fields."""
    dates = []
    for d in _parse_dates(heading_text, assume_year):
        if any(a <= d["start"] < b for a, b in exclude_spans):
            continue
        d["kind"] = _classify_date(heading_text, d)
        if d["kind"] == "term_end" and d["year_assumed"] and dates and dates[-1]["iso"] > d["iso"]:
            # "8/1 to 7/31" style annual term: the end falls in the following year
            d["iso"] = _dt.date.fromisoformat(d["iso"]).replace(year=int(d["iso"][:4]) + 1).isoformat()
        dates.append(d)
    key = [d for d in dates if d["kind"] in ("deadline", "term_end")]
    future = sorted((d["iso"] for d in key if d["iso"] >= today))
    past = sorted((d["iso"] for d in key if d["iso"] < today))
    if key:
        all_past = "Yes" if past and not future else "No"
        confirm = "Yes" if past else "No"
    else:
        all_past = None
        confirm = None
    return {
        "heading_dates": [{"raw": d["raw"], "iso": d["iso"], "kind": d["kind"], "precision": d["precision"],
                           "year_assumed": d["year_assumed"]} for d in dates],
        "next_key_date": future[0] if future else None,
        "most_recent_past_key_date": past[-1] if past else None,
        "all_heading_deadlines_past": all_past,
        "confirm_outcome": confirm,
    }


def _dollar_fields(text: str, warnings: list[str], label: str) -> dict:
    figs = _parse_money(text)
    top = max((f["value"] for f in figs), default=None)
    if len(figs) > MAX_DOLLARS:
        warnings.append(f"{label}: {len(figs)} dollar figures, keeping the first {MAX_DOLLARS}")
    return {"dollar_figures": figs[:MAX_DOLLARS], "dollar_count": len(figs), "top_dollar": top}


# ---------------------------------------------------------------- portfolio
def _parse_portfolio(text: str, as_of_year: int, today: str, matcher: _PeopleMatcher,
                     warnings: list[str], source_file: str, naming: Naming | None = None) -> tuple[list[dict], int, int]:
    naming = naming or Naming(None)
    _head, _sep, body = text.partition("\n## ")
    if not body:
        body = text
        warnings.append("portfolio: no '## ' section found; parsing the whole file")
    raw_blocks = re.split(r"^### ", body, flags=re.M)
    records: list[dict] = []
    sub_total = 0
    for i, raw in enumerate(raw_blocks[1:], 1):
        heading, _nl, rest = raw.partition("\n")
        heading = heading.strip()
        m = re.match(r"^(.*?)\.\s(.*)$", heading)
        if m:
            title, status_full = m.group(1).strip(), m.group(2).strip()
            split_ok = True
        else:
            title, status_full = heading, ""
            split_ok = False
            warnings.append(f"block {i} ({heading[:40]}): heading has no '. ' separator; status_phrase empty")

        # last recorded
        exclude: list[tuple[int, int]] = []
        date_text = status_full if split_ok else heading  # where heading dates are read from
        lr = LAST_RECORDED_RX.search(date_text)
        lr_source = "last recorded" if lr else None
        if lr:
            exclude.append((lr.start(), lr.end()))
        else:
            lr = AS_OF_FALLBACK_RX.search(heading)
            if lr:
                lr_source = "as of (fallback)"
                off = heading.find(date_text) if date_text else 0
                if off >= 0:
                    exclude.append((lr.start() - off, lr.end() - off))
        last_recorded_raw = lr.group(1).strip() if lr else None
        lr_dates = _parse_dates(last_recorded_raw, as_of_year) if last_recorded_raw else []
        last_recorded = lr_dates[0]["iso"] if lr_dates else None
        last_precision = lr_dates[0]["precision"] if lr_dates else None
        if not last_recorded:
            warnings.append(f"block {i} ({title[:40]}): no 'last recorded' date in heading")
        elif last_precision == "month":
            warnings.append(f"block {i} ({title[:40]}): last recorded is month precision ({last_recorded_raw})")
        status_phrase = LAST_RECORDED_STRIP_RX.sub("", status_full).strip() if status_full else ""

        parens = PAREN_RX.findall(title)
        via = VIA_RX.findall(title)
        title_clean = re.sub(r"\s*\([^()]*\)", "", title).strip()
        vendor_hint = "; ".join([p.strip() for p in parens] + ["via " + v.strip() for v in via]) or None

        bullets: list[str] = []
        sub_items: list[tuple[str, str, str]] = []  # (title, text, original bullet)
        for ln in rest.splitlines():
            if ln.startswith("- "):
                bt = ln[2:].strip()
                bullets.append(bt)
                sm = SUB_ITEM_RX.match(bt)
                if sm:
                    sub_items.append((sm.group(1).strip().rstrip(".:").strip(), sm.group(2).strip(), bt))
            elif ln.strip():
                bullets.append(ln.strip())
                warnings.append(f"block {i} ({title[:40]}): non-bullet body line kept as a bullet")
        is_aggregate = len(sub_items) >= 3
        full_text = heading + "\n" + rest
        text_md = "### " + heading + ("\n" + "\n".join("- " + b for b in bullets) if bullets else "")
        people, contacts = matcher.match(full_text)
        term_start, term_end = _term_range(heading, as_of_year)
        rec = {
            "block_index": i,
            "title": title,
            "parent_block": None,
            "is_aggregate": is_aggregate,
            "sub_item_count": len(sub_items) if is_aggregate else 0,
            "heading": heading,
            "title_clean": title_clean,
            "vendor_hint": vendor_hint,
            "vendor_key": _vendor_key(title_clean, naming),
            "status_phrase": status_phrase,
            "last_recorded": last_recorded,
            "last_recorded_precision": last_precision,
            "last_recorded_source": lr_source,
            "term_start": term_start,
            "term_end": term_end,
            "bullets": bullets,
            "text_md": text_md,
            "people": people,
            "vendor_contacts": contacts[:MAX_CONTACTS],
            "identifiers": _identifiers(full_text, naming.identifiers),
            "confidence": _confidence(full_text),
            "markers": _markers(full_text),
            "days_since_recorded": _days_between(today, last_recorded),
            "source_file": source_file,
        }
        rec.update(_heading_date_fields(date_text, exclude, as_of_year, today))
        rec.update(_dollar_fields(rest, warnings, f"block {i} ({title[:40]})"))
        records.append(rec)

        if not is_aggregate:
            continue
        for s_title, s_text, s_bullet in sub_items:
            sub_total += 1
            s_parens = PAREN_RX.findall(s_title)
            s_via = VIA_RX.findall(s_title)
            s_clean = re.sub(r"\s*\([^()]*\)", "", s_title).strip()
            s_hint = "; ".join([p.strip() for p in s_parens] + ["via " + v.strip() for v in s_via]) or None
            first_clause = re.split(r"(?<=\w\w\w)\.\s(?=[A-Z])|;\s", s_text, 1)[0].strip().rstrip(".")
            s_full = s_title + "\n" + s_text
            s_people, s_contacts = matcher.match(s_full)
            s_start, s_end = _term_range(s_text, as_of_year)
            srec = {
                "block_index": i,
                "title": s_title,
                "parent_block": title_clean,
                "is_aggregate": False,
                "sub_item_count": 0,
                "heading": s_bullet,
                "title_clean": s_clean,
                "vendor_hint": s_hint,
                "vendor_key": _vendor_key(s_clean, naming),
                "status_phrase": first_clause,
                "last_recorded": last_recorded,
                "last_recorded_precision": last_precision,
                "last_recorded_source": ("parent block " + lr_source) if lr_source else None,
                "term_start": s_start,
                "term_end": s_end,
                "bullets": [s_text],
                "text_md": "### " + s_title + "\n- " + s_text,
                "people": s_people,
                "vendor_contacts": s_contacts[:MAX_CONTACTS],
                "identifiers": _identifiers(s_full, naming.identifiers),
                "confidence": _confidence(s_full),
                "markers": _markers(s_full),
                "days_since_recorded": _days_between(today, last_recorded),
                "source_file": source_file,
            }
            srec.update(_heading_date_fields(s_text, [], as_of_year, today))
            srec.update(_dollar_fields(s_text, warnings, f"sub-item {s_title[:40]}"))
            records.append(srec)
    return records, len(raw_blocks) - 1, sub_total


# ---------------------------------------------------------------- core
def _parse_people(core_text: str, source_file: str, extra_people=()) -> list[dict]:
    people: list[dict] = []
    for line in _section(core_text, 4).splitlines():
        line = line.strip()
        if not line.startswith("|") or set(line) <= set("|-: "):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) < 2 or cells[0] == "Person":
            continue
        raw, role = cells[0], cells[1]
        names = [n.strip() for n in re.split(r"[;,]", raw) if n.strip()]
        for n in names:
            people.append({"name": n, "role": role, "shared_role_cell": len(names) > 1, "raw_cell": raw,
                           "source": f"{source_file} section 4"})
    have = {p["name"] for p in people}
    for n, r in extra_people:
        if n not in have:
            people.append({"name": n, "role": r, "shared_role_cell": False, "raw_cell": n,
                           "source": "options.extra_people (not in the table)"})
    for p in people:
        p["first_name"] = p["name"].split()[0] if p["name"] else None
    return people


def _parse_gaps(core_text: str, source_file: str) -> tuple[list[dict], set[str]]:
    gaps: list[dict] = []
    ids: set[str] = set()
    for ln in _section(core_text, 6).splitlines():
        m = GAP_BULLET_RX.match(ln.strip())
        if not m:
            continue
        label_raw, txt = m.group(1), m.group(2)
        starred = STAR_GLYPH in label_raw
        label = label_raw.replace(STAR_GLYPH, "").strip()
        nums: set[int] = set()
        for a, b in re.findall(r"G(\d+) to G(\d+)", label):
            nums.update(range(int(a), int(b) + 1))
        for n in re.findall(r"G(\d+)", label):
            nums.add(int(n))
        is_watch = label.startswith("Watch")
        base = {"label": label, "text": txt, "starred": starred, "is_watch": is_watch, "title": None,
                "block_index": None, "source": f"{source_file} section 6", "shared_text": len(nums) > 1}
        if not nums:
            gaps.append(dict(base, gap_id=None, gap_number=None))
            continue
        for n in sorted(nums):
            gid = f"G{n}"
            ids.add(gid)
            gaps.append(dict(base, gap_id=gid, gap_number=n))
    return gaps, ids


def _portfolio_only_gaps(titles: list[dict], core_ids: set[str], source_file: str) -> list[dict]:
    """G ids mentioned in the portfolio file but absent from core section 6, attached to their title."""
    out: list[dict] = []
    seen: set[str] = set()
    # sub-items first so the most specific title wins over its aggregate parent
    ordered = sorted(titles, key=lambda r: (r["parent_block"] is None, r["block_index"]))
    for rec in ordered:
        for gid in rec["identifiers"].get("gap", []):
            if gid in core_ids or gid in seen:
                continue
            rx = re.compile(r"\b" + gid + r"\b")
            lines = [b for b in rec["bullets"] if rx.search(b)]
            if not lines and rx.search(rec["heading"]):
                lines = [rec["heading"]]
            seen.add(gid)
            out.append({
                "label": f"{gid} ({rec['title_clean']})",
                "text": " ".join(lines) if lines else rec["status_phrase"],
                "starred": False, "is_watch": False,
                "title": rec["title_clean"], "block_index": rec["block_index"],
                "source": f"{source_file} title block (not in Core section 6)",
                "shared_text": False,
                "gap_id": gid, "gap_number": int(gid[1:]),
            })
    return out


def _parse_doctrine(core_text: str, source_file: str) -> list[dict]:
    out: list[dict] = []
    for ln in _section(core_text, 3).splitlines():
        ln = ln.strip()
        if not ln.startswith("- "):
            continue
        txt = ln[2:].strip()
        lead = re.match(r"^\*\*(.+?)\*\*", txt)
        out.append({
            "index": len(out) + 1,
            "lead": lead.group(1).strip().rstrip(".:") if lead else None,
            "text": txt,
            "text_plain": txt.replace("**", ""),
            "d_numbers": sorted(set(DOCTRINE_RX.findall(txt)), key=lambda s: int(s[1:])),
            "source": f"{source_file} section 3",
        })
    return out


# ---------------------------------------------------------------- entry point
def load(source: dict, ctx) -> LoadResult:
    opts = source.get("options") or {}
    folder = util.expand(source.get("path") or "")
    fallback = util.expand(str(opts.get("fallback_dir") or "")) or None
    naming = Naming(opts)
    warnings: list[str] = []
    today = getattr(ctx, "today", None) or util.today_iso()

    port_path, note = _find_file(folder, opts.get("portfolio") or DEFAULT_PORTFOLIO, fallback)
    if not port_path:
        raise FileNotFoundError(f"portfolio file {opts.get('portfolio') or DEFAULT_PORTFOLIO!r} not found in {folder!r} or {fallback!r}")
    if note:
        warnings.append(f"portfolio file read from {note}: {port_path}")
    core_path, note = _find_file(folder, opts.get("core") or DEFAULT_CORE, fallback)
    if core_path and note:
        warnings.append(f"core file read from {note}: {core_path}")
    if not core_path:
        warnings.append(f"core file {opts.get('core') or DEFAULT_CORE!r} not found; people, gaps and doctrine are empty")

    port_text = _read_text(port_path)
    core_text = _read_text(core_path) if core_path else ""

    m = AS_OF_RX.search(port_text)
    as_of = m.group(1) if m else None
    cm = AS_OF_RX.search(core_text) if core_text else None
    core_as_of = cm.group(1) if cm else None
    if not as_of:
        as_of = core_as_of or util.file_mtime_iso(port_path)
        warnings.append("portfolio: no '**As of:**' line; using the core as-of or file mtime")
    if core_as_of and as_of and core_as_of != as_of:
        warnings.append(f"as-of mismatch: portfolio {as_of} vs core {core_as_of}")
    as_of_year = int(as_of[:4]) if as_of else int(today[:4])

    core_name = os.path.basename(core_path) if core_path else DEFAULT_CORE
    port_name = os.path.basename(port_path)
    people = _parse_people(core_text, core_name, naming.extra_people) if core_text else []
    naming.add_title_words(port_text)
    matcher = _PeopleMatcher([p["name"] for p in people], naming)
    titles, block_count, sub_count = _parse_portfolio(port_text, as_of_year, today, matcher, warnings, port_name, naming)
    if not titles:
        warnings.append("portfolio: no '### ' title blocks found")
    gaps, core_ids = _parse_gaps(core_text, core_name) if core_text else ([], set())
    gaps.extend(_portfolio_only_gaps(titles, core_ids, port_name))
    doctrine = _parse_doctrine(core_text, core_name) if core_text else []

    paths = [port_path] + ([core_path] if core_path else [])
    meta = {
        "as_of": as_of,
        "as_of_basis": "As of line in the knowledge files (not mtime)",
        "paths": paths,
        "warnings": warnings,
        "extra": {
            "block_count": block_count,
            "sub_item_count": sub_count,
            "people_count": len(people),
            "core_gap_ids": sorted(core_ids, key=lambda s: int(s[1:])),
            "portfolio_only_gap_ids": sorted({g["gap_id"] for g in gaps if g["gap_id"] and g["gap_id"] not in core_ids}, key=lambda s: int(s[1:])),
            "portfolio_mtime": util.file_mtime_iso(port_path),
            "core_mtime": util.file_mtime_iso(core_path) if core_path else None,
            "today": today,
        },
    }
    return LoadResult({"titles": titles, "people": people, "gaps": gaps, "doctrine": doctrine}, meta)
