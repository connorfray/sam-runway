"""SAM Runway unification layer.

build(datasets, source_statuses, config, annotations) -> (derived, info)

Pure transformation: no file or network access. It reads the loader datasets,
links every record about the same title to one canonical entity, writes
entity_id / annotation_key back onto the source records (in place, on the private
copy app.py hands over), and emits the derived datasets:

    entities           one record per title the organization manages
    events             every dated obligation, one record each
    quality            data hygiene findings
    portfolio_summary  long-format KPI rows {metric, value, unit, note, as_of}
    price_history      one record per title: annual price by fiscal year
    sn_spend, sn_fy_spend, sn_title_spend   fiscal-year spend from the ServiceNow child contracts

Every dataset may be missing (source disabled or failed); every access is guarded.

The one read outside the arguments: the "roots" list of config/sources.json (or config["roots"]
when the caller passes one), used to tell whether a brief path sits under the vendor library.

Config keys read from dashboard.json (all optional):
    fiscal_year_start_month  1 to 12, default 7: the first month of the fiscal year
    thresholds               {"soon_days": 30, "near_days": 90, "runway_days": 120}
    normalize_dashes         default true: em dashes in model labels, notes and messages become ', '
    resellers                names of resellers, default []: a reseller is never shown as a title's vendor group
                             (example: ["Pennant Technology Partners", "Bluefoot Licensing"])
    payment_method_labels    card payment labels that may sit in a Reseller or vendor cell and are not a vendor
                             (default: "Purchasing card", "P-Card", "Credit card")
    own_name_words           words of your own organization's name, default []: they never link two records on
                             their own (example: ["alderline"])
    seat_cost                seat licensing terms for the seat views (see SEAT_COST_DEFAULTS)
    today                    an ISO date to compute against instead of the real day (tests)
"""
from __future__ import annotations

import datetime as _dt
import os
import re
from typing import Any

from server import util
from server.loaders._common import normalize_dash_text

# Linking confidence levels (see entity["links"])
EXACT = 1.0
STRONG = 0.9
FUZZY = 0.7

EVENT_PRIORITY = {"matrix": 0, "renewals": 1, "briefs": 2, "knowledge": 3, "annotations": 4, "files": 5}
SOURCE_LABELS = {
    "renewals": "Renewals tracker",
    "matrix": "Contract matrix",
    "briefs": "Brief",
    "knowledge": "Knowledge notes",
    "annotations": "Your notes",
    "files": "Vendor folder review",
}
# folder-review additions (file_review loader) with these status guesses may still be live and become entities
FILES_ADDITION_ACTIVE = {"active", "likely-active", "unknown"}
DEADLINE_TYPES = {
    "term end", "non-renewal notice", "quote expiry", "po cut", "true-up report", "payment due",
    "option exercise", "reporting", "restructure notice", "next key date", "next action", "other",
}
DEADLINE_TYPE_CANON = {"po cut": "PO cut"}

# Seat licensing terms for a per-seat subscription with two license levels (Standard, Premium) and up to two
# tenants (Primary, Regulated). These are neutral placeholders: the real terms belong in dashboard.json "seat_cost",
# which overrides any key. With no "seat_cost" block the seat counts are still summarized and every cost row is
# skipped.
#   product_name            shown in labels and findings
#   standard_rate           price per Standard seat per month
#   premium_rate            price per Premium seat per month
#   standard_rate_proposed  a Standard price under discussion (0: no comparison row)
#   billing_start, term_end ISO dates of the current term (no term_end: no projection); the tokens "{FY_START}"
#                           and "{FY_END}" mean the first and last day of the current fiscal year
#                           (util.fy_date_token; "{FY_END+1}" is a year later)
#   invoiced_to_date        amount invoiced so far; invoiced_standard / invoiced_premium: the seats that invoice covers
#   extra_usage             usage charges expected on top of seats, to the term end
#   nte                     the purchase order's not-to-exceed amount (0: no cap rows)
#   change_order_trigger    spend at which a change order is raised (0: CHANGE_ORDER_SHARE of the nte)
#   baseline_seats, baseline_amount   the seats and amount of the first order (shown by the seat views)
SEAT_COST_DEFAULTS = {
    "product_name": "AI assistant",
    "standard_rate": 0, "premium_rate": 0, "baseline_seats": 0, "baseline_amount": 0,
    "billing_start": None, "term_end": None, "extra_usage": 0, "nte": 0,
    "change_order_trigger": 0, "invoiced_to_date": 0, "invoiced_standard": 0, "invoiced_premium": 0,
    "standard_rate_proposed": 0,
}
SEAT_TEXT_KEYS = ("product_name",)
SEAT_DATE_KEYS = ("billing_start", "term_end")
CHANGE_ORDER_SHARE = 0.9
SEAT_DATASET = "ai_seats"       # the Entra seat export (loader type entra_groups)
SEAT_NOTE_KEY = "ai:seats"      # annotations item that holds seat counts entered by hand
DAYS_PER_MONTH = 30.44


# ---------------------------------------------------------------- small helpers
LEGAL_TAIL = re.compile(r"(?:[\s,]+(?:inc|llc|ltd|limited|corp|corporation|co|company|holdings?|group|gmbh|ag|pty|plc|lp|llp|"
                        r"bv|sa|us|usa|of america|americas))+\.?$", re.I)


def _vendor_group(e: dict, resellers: tuple = (), card_labels: Any = None) -> str:
    """A clean vendor name for grouping a title's spend: the vendor folder, else the vendor unless it is a
    reseller (dashboard.json "resellers", lower case) or a card payment label, else the title itself. Legal tails
    (Inc, LLC...) and reseller notes in parentheses are dropped; ALL-CAPS names are title-cased; "X DBA Y" keeps Y."""
    for cand in (e.get("vendor_folder"), e.get("matrix_vendor"), e.get("vendor"), e.get("reseller")):
        v = str(cand or "").strip()
        if not v or any(w in v.lower() for w in resellers) or util.is_card_purchase(v, card_labels):
            continue
        if re.search(r"\bdba\b", v, re.I):
            v = re.split(r"\bdba\b", v, flags=re.I)[-1]
        v = re.sub(r"\s*\([^)]*\)", "", v)
        v = re.split(r"\s+(?:inc|llc|ltd|corp|corporation)\b\.?", v, flags=re.I)[0]  # "Halden Systems Inc Backup Suite..." -> "Halden Systems"
        v = LEGAL_TAIL.sub("", v).strip(" ,.-")
        if v.isupper() and len(v) > 4:
            v = v.title()
        if v:
            return v
    return str(e.get("name") or "")


def _rows(datasets: dict, name: str) -> list[dict]:
    v = datasets.get(name) if isinstance(datasets, dict) else None
    if not isinstance(v, list):
        return []
    return [r for r in v if isinstance(r, dict)]


def _norm(s: Any) -> str:
    return util.norm_name(s if isinstance(s, str) else ("" if s is None else str(s)))


def _toks(s: Any) -> set[str]:
    return set(_norm(s).split())


def _norm_keep(s: Any) -> str:
    """norm_name but keeping parenthetical content, so 'Quillmark (Legal Team)' differs from 'Quillmark'."""
    if not s:
        return ""
    return util.norm_name(re.sub(r"[()]", " ", str(s)))


def _toks_keep(s: Any) -> set[str]:
    """Tokens including parenthetical content (norm_name strips parentheticals)."""
    return set(_norm_keep(s).split())


# single generic words that must not link a title to a folder on their own
GENERIC_TOKENS = {
    "cloud", "data", "security", "learning", "research", "systems", "system", "solutions", "services", "service",
    "platform", "enterprise", "network", "online", "digital", "global", "international", "media", "labs",
    "university", "tools", "tool", "suite", "pro", "team", "web", "search", "connect", "campus", "education",
}


def _yes(v: Any) -> bool:
    return isinstance(v, str) and v.strip().lower() in ("yes", "y", "true")


def _num(v: Any) -> float | None:
    n = util.to_number(v)
    return n


def _iso(v: Any) -> str | None:
    if v is None or v == "":
        return None
    if isinstance(v, str) and re.match(r"^\d{4}-\d{2}-\d{2}$", v):
        return v
    return util.to_iso_date(v)


def _date(iso: str | None) -> _dt.date | None:
    iso = _iso(iso)
    if not iso:
        return None
    try:
        return _dt.date.fromisoformat(iso[:10])
    except ValueError:
        return None


def _months_between(start: Any, end: Any) -> int | None:
    """Whole months covered by an inclusive period (the 15th of one month to the 14th, fifteen months later, is 15)."""
    s, e = _date(start), _date(end)
    if s is None or e is None or e < s:
        return None
    return max(1, round(((e - s).days + 1) / DAYS_PER_MONTH))


def _is_annual_months(m: Any) -> bool:
    """A period of about one year (11 to 13 months)."""
    return isinstance(m, (int, float)) and 11 <= m <= 13


def _join_note(*parts: Any) -> str | None:
    vals = [str(p).strip() for p in parts if isinstance(p, str) and p.strip()]
    return "; ".join(vals) if vals else None


def _blank(v: Any) -> bool:
    return v is None or v == "" or (isinstance(v, (list, dict)) and not v)


def _first(*vals):
    for v in vals:
        if not _blank(v):
            return v
    return None


def _contains(hay: str, needle: str) -> bool:
    """Whole-token containment of needle in hay (both normalized strings)."""
    if not hay or not needle:
        return False
    return (" " + hay + " ").find(" " + needle + " ") >= 0


def _containment_ok(hay: str, needle: str) -> bool:
    """Containment counts on 4+ letters, or a 3-letter key that opens the title."""
    letters = len(needle.replace(" ", ""))
    if letters >= 4:
        return _contains(hay, needle)
    if letters == 3:
        return hay == needle or hay.startswith(needle + " ")
    return False


def _basename(p: Any) -> str:
    if not isinstance(p, str) or not p:
        return ""
    return os.path.basename(p.rstrip("\\/").replace("\\", "/"))


def _fmt_money(n: Any, cents: bool = False) -> str:
    v = _num(n)
    if v is None:
        return ""
    return ("${:,.2f}" if cents else "${:,.0f}").format(v)


def _word_list(v: Any) -> list[str]:
    """A config list of names or words, lower case, blanks dropped (anything else: empty)."""
    if not isinstance(v, list):
        return []
    return [str(x).strip().lower() for x in v if isinstance(x, str) and x.strip()]


def _norm_path(p: Any) -> str:
    if not isinstance(p, str) or not p.strip():
        return ""
    return os.path.normcase(os.path.normpath(util.expand(p.strip())))


def _path_under(path: Any, root: Any) -> bool:
    """True when path is root or sits inside it (case-insensitive on Windows)."""
    p, r = _norm_path(path), _norm_path(root)
    if not p or not r:
        return False
    return p == r or p.startswith(r.rstrip("\\/") + os.sep)


# ---------------------------------------------------------------- the model
class _Model:
    def __init__(self, datasets: dict, source_statuses: list, config: dict, annotations: dict):
        self.ds = datasets if isinstance(datasets, dict) else {}
        self.config = config if isinstance(config, dict) else {}
        self.annotations = annotations if isinstance(annotations, dict) else {}
        self.statuses = [s for s in (source_statuses or []) if isinstance(s, dict)]
        self.as_of = {s.get("id"): s.get("as_of") for s in self.statuses}
        self.short = {s.get("id"): s.get("short") for s in self.statuses}
        today = self.config.get("today") if isinstance(self.config.get("today"), str) else None
        self.today_iso = _iso(today) or util.today_iso()
        self.today = _dt.date.fromisoformat(self.today_iso)
        th = self.config.get("thresholds") if isinstance(self.config.get("thresholds"), dict) else {}
        self.soon_days = int(th.get("soon_days") or 30)
        self.near_days = int(th.get("near_days") or 90)
        self.runway_days = int(th.get("runway_days") or 120)
        # fiscal years follow dashboard.json "fiscal_year_start_month"; nothing below names a year
        self.fy_start = util.set_fiscal_year_start_month(self.config.get("fiscal_year_start_month"))
        self.cur_fy = util.current_fiscal_year(self.today_iso, self.fy_start)
        self.cur_fy_label = util.fy_label(self.cur_fy)
        self.resellers = tuple(_word_list(self.config.get("resellers")))
        self.card_labels = util.payment_method_labels(self.config)
        own = {w for n in _word_list(self.config.get("own_name_words")) for w in util.norm_name(n).split()}
        self.generic_tokens = GENERIC_TOKENS | own
        self.sn_stop = self.SN_STOP | own

        self.entities: list[dict] = []
        self.by_id: dict[str, dict] = {}
        self.warnings: list[str] = []
        self.ambiguous: list[dict] = []
        self.unlinked_matrix: list[str] = []
        self.unlinked_briefs: list[str] = []
        self.unlinked_knowledge: list[str] = []
        self.quality: list[dict] = []
        self._qn = 0

        # folder index
        self.folders: dict[str, dict] = {}          # folder name -> vendors record
        self.folder_aliases: list[tuple[str, dict, bool, int]] = []  # (norm alias, folder, is_name, length)
        self.folder_entities: dict[str, list[dict]] = {}  # folder name -> entities linked to it
        self.matrix_title_entity: dict[tuple[str, str], str | None] = {}  # (vendor, title) -> entity id
        self.agreement_entity: dict[str, str | None] = {}  # agreement_id -> entity id
        self.vendor_entities: dict[str, list[str]] = {}  # matrix vendor -> entity ids
        self.entity_primary_aids: dict[str, set[str]] = {}  # entity id -> primary agreement ids of its matrix titles
        self.entity_primary_start: dict[str, str] = {}  # entity id -> earliest primary period start
        nd = self.config.get("normalize_dashes", True)
        self.normalize_dashes = (nd.strip().lower() not in ("false", "no", "0", "off")) if isinstance(nd, str) else bool(nd)
        self.vendor_roots = self._vendor_roots()
        self.library_maps = self._library_maps()

    # ------------------------------------------------------------ utilities
    def _vendor_roots(self) -> list[str]:
        """Folders a brief link may point into: every folder a vendor_folders source read, whatever it is called,
        plus the configured roots whose last path segment is 'Vendors' (config["roots"] when given, else
        config/sources.json)."""
        roots = self.config.get("roots")
        if not isinstance(roots, list):
            try:
                doc = util.read_json(os.path.join(util.CONFIG_DIR, "sources.json"), {})
            except Exception:  # noqa: BLE001 - a missing or broken file only loses the check
                doc = {}
            roots = doc.get("roots") if isinstance(doc, dict) else None
        out = [r for r in (roots or []) if isinstance(r, str) and _basename(r).lower() == "vendors"]
        for st in self.statuses:
            if st.get("type") == "vendor_folders":
                out += [p for p in (st.get("paths") or []) if isinstance(p, str) and p.strip() and p not in out]
        return out

    def _library_maps(self) -> list[tuple[str, str]]:
        """(former home, folder read now) pairs for the vendor library. The vendor_folders source lists the folders the
        library used to live in ("former_paths": an earlier copy, a folder merged into it); a path recorded
        under one of them is looked up at the same place in the library read now."""
        out: list[tuple[str, str]] = []
        for st in self.statuses:
            if st.get("type") != "vendor_folders":
                continue
            now = next((p for p in (st.get("paths") or []) if isinstance(p, str) and p.strip()), None)
            extra = st.get("extra") if isinstance(st.get("extra"), dict) else {}
            for old in extra.get("former_paths") or []:
                if now and isinstance(old, str) and old.strip() and _norm_path(old) != _norm_path(now):
                    out.append((old, now))
        return out

    def library_path(self, path: Any) -> Any:
        """A path recorded under a former home of the vendor library, moved to the library read now when something
        sits at the same place there. Anything else comes back unchanged (the contract matrix itself is never edited)."""
        if not isinstance(path, str) or not path.strip():
            return path
        for old, now in self.library_maps:
            if not _path_under(path, old):
                continue
            full = os.path.normpath(util.expand(path.strip()))
            rest = full[len(os.path.normpath(util.expand(old.strip()))):].lstrip("/" + os.sep)
            new = os.path.join(now, rest) if rest else now
            try:
                if os.path.exists(new):
                    return new
            except OSError:
                pass
        return path

    def brief_path_ok(self, path: Any, e: dict | None) -> bool:
        """A brief path may become a link only under the vendor library or the entity's own folder."""
        if not isinstance(path, str) or not path.strip():
            return False
        if any(_path_under(path, r) for r in self.vendor_roots):
            return True
        return bool(e and e.get("folder_path") and _path_under(path, e.get("folder_path")))

    def not_card(self, v: Any) -> Any:
        """None for a card payment label (a payment method, not a vendor), else the value."""
        return None if isinstance(v, str) and util.is_card_purchase(v, self.card_labels) else v

    def text(self, v: Any) -> Any:
        """Model-produced display text with em dashes normalized (config normalize_dashes, default on)."""
        return normalize_dash_text(v) if self.normalize_dashes else v

    def days_to(self, iso: str | None) -> int | None:
        d = _date(iso)
        return None if d is None else (d - self.today).days

    def _paper_figure(self, e: dict) -> tuple[float | None, str | None]:
        """The best figure on paper for a title's coming year, with where it came from.

        Order: next term already executed (matrix), brief tracker FY $ (Validated), best live quote
        (matrix), brief tracker FY $ (Candidate), current paid year on executed paper.
        """
        if not hasattr(self, "_mt_by_title"):
            self._mt_by_title = {(t.get("vendor"), t.get("title")): t for t in _rows(self.ds, "matrix.titles")}
            self._brief_by_ent = {b.get("entity_id"): b for b in _rows(self.ds, "briefs") if b.get("entity_id")}
        t = self._mt_by_title.get((e.get("matrix_vendor"), e.get("matrix_title"))) or {}
        b = self._brief_by_ent.get(e.get("id")) or {}
        cand = _yes(b.get("tracker_fy_is_candidate"))
        options = [
            (_num(t.get("next_committed_annual")), f"next term already signed ({t.get('next_committed_agreement_id')})"),
            (None if cand else _num(b.get("tracker_fy_dollars")), "the vendor brief"),
            (_num(e.get("matrix_best_quote_annual")), f"the best live quote ({e.get('matrix_best_quote_id')})"),
            (_num(b.get("tracker_fy_dollars")) if cand else None, "the vendor brief (Candidate, not executed)"),
            (_num(e.get("annual_current")) if "matrix" in str(e.get("annual_current_source") or "").lower() else None,
             "the current year of the executed contract"),
        ]
        for v, src in options:
            if v:
                return v, src
        return None, None

    def _check_sheet_vs_paper(self, r: dict, e: dict | None) -> None:
        """Flag the tracker's FY $ when it is blank or far from what the contract paper says."""
        if not e:
            return
        paper, src = self._paper_figure(e)
        if not paper:
            return
        sheet = _num(r.get("fy_dollars"))
        title = r.get("title")
        if sheet is None:
            self.add_quality("medium", "FY $ blank, contract has a figure", "renewals", title,
                             f"{title}: FY $ is blank on the sheet; {src} shows {_fmt_money(paper)}.",
                             f"Enter {_fmt_money(paper)} in the sheet's FY $ column, or the figure you expect if it differs.",
                             entity=e)
            return
        ratio = sheet / paper if paper else None
        if ratio is None or 0.9 <= ratio <= 1.1:
            return
        far = ratio > 3 or ratio < 1 / 3
        hint = " That looks like another title's figure." if far else ""
        self.add_quality("high" if far else "medium", "FY $ differs from the contract", "renewals", title,
                         f"{title}: sheet FY $ is {_fmt_money(sheet)}; {src} shows {_fmt_money(paper)} "
                         f"({(ratio - 1) * 100:+.0f}%).{hint}",
                         "Check the tracker's FY $ against the contract and correct whichever is wrong.", entity=e)

    def add_quality(self, severity: str, category: str, dataset: str, key: Any, message: str, action: str,
                    entity: dict | None = None, as_of: str | None = None, entity_id: str | None = None,
                    entity_name: str | None = None) -> None:
        self._qn += 1
        if entity is not None:
            entity_id = entity.get("id")
            entity_name = entity.get("name")
        self.quality.append({
            "id": f"q:{util.slug(category)}:{self._qn}",
            "severity": severity,
            "category": category,
            "dataset": dataset,
            "key": None if key is None else str(key),
            "entity_id": entity_id,
            "entity_name": entity_name,
            "message": self.text(message),
            "action": self.text(action),
            "as_of": as_of or self.as_of.get(dataset.split(".")[0]) or self.today_iso,
            "annotation_key": entity_id,
        })

    def new_entity(self, prefix: str, key: str, name: str, kind: str) -> dict:
        base = f"{prefix}:{util.slug(key)}"
        eid = base
        n = 2
        while eid in self.by_id:
            eid = f"{base}_{n}"
            n += 1
        e: dict[str, Any] = {
            "id": eid, "name": name, "vendor": None, "vendor_folder": None, "kind": kind,
            "status": None, "open": None, "po_issued": None, "po_current": None, "req": None,
            "sam_owner": None, "sam_owner_bucket": None, "service_owner": None, "procurement_assignee": None,
            "reseller": None, "is_card_purchase": None, "start_date": None, "end_date": None, "term_end_source": None,
            "fy_qtr_due": None, "notice_required": None, "notice_by": None, "notice_by_source": None,
            "auto_renew": None, "annual_previous": None, "fy_dollars": None,
            "annual_current": None, "annual_current_source": None, "annual_matrix": None,
            "matrix_vendor": None, "matrix_title": None, "matrix_titles": [], "matrix_primary_agreement_id": None,
            "matrix_best_quote_id": None, "matrix_best_quote_annual": None, "matrix_uplift_pct": None,
            "matrix_live_quote_count": None, "matrix_overdue_deadline_count": None, "matrix_open_gap_count": None,
            "matrix_evidence": None, "matrix_term_end": None, "matrix_notice_required": None, "matrix_notice_by": None,
            "matrix_auto_renew": None, "matrix_next_deadline_date": None, "matrix_next_deadline_type": None,
            "matrix_primary_has_pricing": None, "matrix_governing_paper_id": None, "matrix_primary_term_label": None,
            "matrix_primary_period_months": None,
            "sn_number": None, "sn_state": None, "sn_state_now": None, "sn_vendor": None, "sn_duplicate_number": None,
            "sn_ends": None,
            "folder_path": None, "folder_file_count": None, "folder_newest": None, "folder_has_executed_paper": None,
            "brief_path": None, "brief_as_of": None, "brief_next_action": None, "brief_posture": None,
            "brief_on_the_table": None, "brief_auto_renew": None, "brief_files_newer": None, "brief_title": None,
            "brief_tracker_end": None, "brief_tracker_notice_required": None, "brief_tracker_notice_by": None,
            "brief_tracker_fy_dollars": None,
            "knowledge_title": None, "knowledge_last_recorded": None, "knowledge_status": None,
            "knowledge_next_key_date": None, "knowledge_confidence": None, "knowledge_confirm_outcome": None,
            "knowledge_term_end": None,
            "evidence": None, "sources": [], "link_count": 0, "links": [],
            "next_date": None, "next_date_type": None, "last_touched": None,
            "aliases": [], "search_text": "", "_links": {}, "annotation_key": eid,
        }
        self.entities.append(e)
        self.by_id[eid] = e
        return e

    @staticmethod
    def link(e: dict, source: str, key: Any, how: str, confidence: float) -> None:
        e["links"].append({"source": source, "key": None if key is None else str(key), "how": how, "confidence": confidence})
        if source not in e["sources"]:
            e["sources"].append(source)

    @staticmethod
    def alias(e: dict, *names: Any) -> None:
        for n in names:
            if isinstance(n, str) and n.strip() and n.strip() not in e["aliases"]:
                e["aliases"].append(n.strip())

    # ------------------------------------------------------------ 1. renewals
    def build_renewals(self) -> None:
        for r in _rows(self.ds, "renewals"):
            title = r.get("title") or ""
            key = r.get("title_key") or _norm(title) or f"row{r.get('_row')}"
            e = self.new_entity("r", key, title or key, "renewal")
            e["_renewals"] = r
            self.link(e, "renewals", r.get("_row"), "sheet row", EXACT)
            self.alias(e, title)
            self._apply_user_updates(e["id"], r)
            e.update({
                "status": r.get("status"), "open": r.get("open"), "po_issued": r.get("po_issued"),
                "po_current": r.get("po_current") or r.get("po"), "req": r.get("req"), "sam_owner": r.get("sam_owner"),
                "po_current_text": r.get("po_current_text"), "po_previous_text": r.get("po_previous_text"),
                "po_current_new": r.get("po_current_new"), "procurement_case": r.get("intake_ticket"),
                "sam_owner_bucket": r.get("sam_owner_bucket"), "service_owner": r.get("service_owner"),
                "procurement_assignee": r.get("procurement_assignee"), "reseller": r.get("reseller"),
                "is_card_purchase": r.get("is_card_purchase"), "start_date": _iso(r.get("start_date")),
                "fy_qtr_due": r.get("fy_qtr_due"), "annual_previous": _num(r.get("previous_dollars")),
                "fy_dollars": _num(r.get("fy_dollars")),
            })
            if _iso(r.get("end_date")):
                e["end_date"] = _iso(r.get("end_date"))
                e["term_end_source"] = "Your update" if r.get("user_updated_end_date") else "Renewals sheet"
            if r.get("user_updates"):
                e["user_updates"] = r["user_updates"]
                e["tracker_end_date"] = r.get("tracker_end_date", _iso(r.get("end_date")))
                e["tracker_po_issued"] = r.get("tracker_po_issued", r.get("po_issued") or "No")
            if r.get("notice_required") is not None:
                e["notice_required"] = r.get("notice_required")
            if _iso(r.get("notice_by")):
                e["notice_by"] = _iso(r.get("notice_by"))
                e["notice_by_source"] = "Renewals sheet"
            r["entity_id"] = e["id"]
            r["annotation_key"] = e["id"]

    def _apply_user_updates(self, key: str, r: dict) -> None:
        """Term end and PO issued entered in the dashboard (notes fields end_date_update, po_issued_update) win over the
        tracker until the tracker catches up; the row's status, open flag and quarter are recomputed as of today."""
        items = self.annotations.get("items") if isinstance(self.annotations.get("items"), dict) else {}
        a = items.get(key) if isinstance(items.get(key), dict) else {}
        changed = []
        end = _iso(a.get("end_date_update"))
        tr_end = _iso(r.get("end_date"))
        if end and (end == tr_end or ("end_date_base" in a and (_iso(a.get("end_date_base")) or None) != tr_end)):
            # the tracker caught up, or someone changed it after the override was set: the tracker wins again
            self._override_done(key, "end_date", tr_end)
            end = None
        if end and end != tr_end:
            r["tracker_end_date"] = _iso(r.get("end_date"))
            r["end_date"] = end
            r["user_updated_end_date"] = "Yes"
            changed.append(f"term end {end} (tracker {r['tracker_end_date'] or 'blank'})")
        from server.loaders.renewals_sheet import CLOSED_PO, PO_ISSUED_VALUES, PO_REQ, status_for
        po = a.get("po_issued_update")
        tr_po = r.get("po_issued") or "No"
        if po and (po == tr_po or ("po_issued_base" in a and (a.get("po_issued_base") or "No") != tr_po)
                   or (po == PO_REQ and r.get("po_issued") in CLOSED_PO)):
            # same rule; REQ in Progress also ends once the tracker shows the PO (or not renewing)
            self._override_done(key, "po_issued", tr_po)
            po = None
        if po in PO_ISSUED_VALUES:
            new_po = None if po == "No" else po
            if new_po != r.get("po_issued"):
                r["tracker_po_issued"] = r.get("po_issued") or "No"
                r["po_issued"] = new_po
                changed.append(f"PO Issued? {po} (tracker {r['tracker_po_issued']})")
        if not changed:
            return
        r["status"] = status_for(r.get("po_issued"), _iso(r.get("end_date")), self.today)
        r["open"] = "No" if r.get("po_issued") in CLOSED_PO else "Yes"
        if _iso(r.get("end_date")):
            r["fy_qtr_due"] = util.fiscal_quarter(_iso(r.get("end_date")), self.fy_start)
        r["user_updates"] = "; ".join(changed)

    def _override_done(self, key: str, field: str, tracker_value: Any) -> None:
        """Note an override that no longer applies; the live server removes it from the notes after this run."""
        done = getattr(self, "overrides_done", None)
        if done is None:
            self.overrides_done = done = []
        done.append({"key": key, "field": field, "tracker": tracker_value})

    # ------------------------------------------------------------ 2. ServiceNow
    @staticmethod
    def _loose_key(k: Any) -> str:
        toks = [t for t in _norm(k).split() if t != "and"]
        return " ".join(toks)

    def link_sn(self) -> None:
        sn = _rows(self.ds, "sn")
        if not sn:
            return
        exact: dict[str, list[dict]] = {}
        loose: dict[str, list[dict]] = {}
        for s in sn:
            s.setdefault("entity_id", None)
            k = s.get("title_key") or _norm(s.get("title"))
            exact.setdefault(k, []).append(s)
            loose.setdefault(self._loose_key(s.get("title") or k), []).append(s)
        for e in self.entities:
            r = e.get("_renewals")
            if r is None:
                continue
            k = r.get("title_key") or _norm(r.get("title"))
            hits = [s for s in exact.get(k, []) if not s.get("entity_id")]
            how, conf = "title_key equality", EXACT
            if not hits:
                hits = [s for s in loose.get(self._loose_key(r.get("title") or k), []) if not s.get("entity_id")]
                how, conf = "title_key equality ignoring 'and'", STRONG
            if not hits:
                continue
            # prefer an In Effect row when several match
            hits.sort(key=lambda s: (0 if str(s.get("state_now") or "").startswith("In Effect") else 1, s.get("_row") or 0))
            s = hits[0]
            for extra in hits:
                extra["entity_id"] = e["id"]
                extra["annotation_key"] = e["id"]
            self.link(e, "sn", s.get("number"), how, conf)
            self.alias(e, s.get("title"))
            e.update({
                "sn_number": s.get("number"), "sn_state": s.get("state"), "sn_state_now": s.get("state_now"),
                "sn_vendor": s.get("vendor"), "sn_duplicate_number": s.get("duplicate_number"),
                "sn_starts": _iso(s.get("starts")), "sn_ends": _iso(s.get("ends")),
            })
            if len(hits) > 1:
                e["sn_numbers"] = [h.get("number") for h in hits]

    # ------------------------------------------------------------ 3. vendor folders
    def index_folders(self) -> None:
        for v in _rows(self.ds, "vendors"):
            name = v.get("folder")
            if not isinstance(name, str) or not name:
                continue
            v.setdefault("entity_id", None)
            v.setdefault("entity_ids", [])
            self.folders[name] = v
            if v.get("kind") in ("junk", "category") or _yes(v.get("is_person")):
                continue
            seen: set[str] = set()
            names = [(name, True)]
            no_paren = re.sub(r"\(.*?\)", " ", name).strip()
            if no_paren and no_paren != name:
                names.append((no_paren, True))
            for a in v.get("aliases") or []:
                if isinstance(a, str):
                    names.append((a, False))
            for raw, is_name in names:
                n = _norm(raw)
                if not n or n in seen:
                    continue
                seen.add(n)
                raw_tokens = [t for t in re.sub(r"[^a-z0-9]+", " ", re.sub(r"\(.*?\)", " ", raw.lower())).split() if t]
                # containment is only trusted when normalization kept every word and the alias is not one generic word
                containable = len(n.split()) == len(raw_tokens) and not (len(n.split()) == 1 and n in self.generic_tokens)
                self.folder_aliases.append((n, v, is_name, len(n.replace(" ", "")), containable))

    def folder_by_name(self, name: Any) -> dict | None:
        if not isinstance(name, str) or not name:
            return None
        if name in self.folders:
            return self.folders[name]
        low = name.strip().lower()
        for k, v in self.folders.items():
            if k.lower() == low:
                return v
        return None

    def folder_candidates(self, name: Any) -> list[tuple[float, dict, str, int, bool]]:
        """Folders matching a title/vendor string: [(confidence, folder, how, alias_len, is_name)]."""
        n = _norm(name)
        out: list[tuple[float, dict, str, int, bool]] = []
        if not n:
            return out
        for alias, v, is_name, alen, containable in self.folder_aliases:
            if alias == n:
                out.append((EXACT, v, "folder name equality" if is_name else "folder alias equality", alen, is_name))
            elif alen >= 6 and " " in (alias + n) and alias.replace(" ", "") == n.replace(" ", ""):
                # 'Kestrel Forms' on the sheet, 'KestrelForms' on disk
                out.append((STRONG, v, "folder name equality ignoring spaces", alen, is_name))
            elif not containable:
                continue
            elif _containment_ok(n, alias):
                # a one-word alias must open the title ("Quillmark Sign Pro"); multi-word aliases may sit anywhere
                if " " in alias or n.startswith(alias + " "):
                    out.append((FUZZY, v, "folder alias contained in title", alen, is_name))
            elif _containment_ok(alias, n):
                out.append((FUZZY, v, "title contained in folder alias", alen, is_name))

        def rank(c):
            conf, v, how, alen, is_name = c
            return (-conf, -alen, 0 if is_name else 1, 0 if _yes(v.get("has_brief")) else 1,
                    0 if _yes(v.get("has_executed_paper")) else 1, 1 if _yes(v.get("is_reseller")) else 0,
                    -(v.get("file_count") or 0), v.get("folder") or "")
        out.sort(key=rank)
        # one entry per folder
        dedup: list = []
        seen: set[str] = set()
        for c in out:
            f = c[1].get("folder")
            if f in seen:
                continue
            seen.add(f)
            dedup.append(c)
        return dedup

    def entities_of_folder(self, folder: dict | None) -> list[dict]:
        """Entities linked to a folder, leaving out third-party matrix rows (competing bids, misfiled quotes)."""
        if not folder:
            return []
        return [c for c in self.folder_entities.get(folder.get("folder"), []) if not _yes(c.get("third_party"))]

    def attach_folder(self, e: dict, v: dict, how: str, conf: float) -> None:
        e["vendor_folder"] = v.get("folder")
        e["folder_path"] = v.get("path")
        e["folder_file_count"] = v.get("file_count")
        e["folder_newest"] = _iso(v.get("newest_mtime"))
        e["folder_has_executed_paper"] = v.get("has_executed_paper")
        self.link(e, "vendors", v.get("folder"), how, conf)
        self.alias(e, v.get("folder"), *[a for a in (v.get("aliases") or []) if isinstance(a, str)])
        self.folder_entities.setdefault(v.get("folder"), []).append(e)
        if v.get("entity_id") is None:
            v["entity_id"] = e["id"]
        if e["id"] not in v["entity_ids"]:
            v["entity_ids"].append(e["id"])
        if v.get("path"):
            e["_links"]["folder"] = v.get("path")

    def link_folders(self) -> None:
        if not self.folder_aliases:
            return
        for e in self.entities:
            if e.get("_renewals") is None:
                continue
            cands = self.folder_candidates(e["name"])
            if not cands:
                continue
            conf, v, how, alen, is_name = cands[0]
            if len(cands) > 1 and cands[1][0] == conf and cands[1][3] == alen:
                self.ambiguous.append({"kind": "folder", "title": e["name"], "chosen": v.get("folder"),
                                       "other": cands[1][1].get("folder"), "how": how})
            self.attach_folder(e, v, how, conf)

    # ------------------------------------------------------------ 4. contract matrix
    def _score_candidates(self, name: str, cands: list[dict], prefer_unclaimed: bool = False,
                          claimed_field: str | None = None, date_hints: list | None = None) -> list[tuple]:
        """Rank candidate entities by shared tokens with name; returns [(score tuple, entity)] best first.

        shared counts the candidate's OWN name tokens only. Tokens of matrix titles already attached to a
        candidate are a late tie-breaker (index 6): letting them into shared made a second matrix title
        ('Ostrava Cloud, Campus Safety') follow the first one ('Ostrava Cloud (endpoint backup)') on the
        word 'cloud' and outrank the unclaimed sheet row whose term end agrees.
        """
        nt = _toks_keep(name)
        hints = {d for d in (date_hints or []) if d}
        out = []
        for c in cands:
            own = _toks_keep(c.get("name"))
            shared = len(nt & own)
            attached: set[str] = set()
            for mt in (c.get("matrix_titles") or [c.get("matrix_title")]):
                attached |= _toks_keep(mt)
            matrix_shared = len((nt & attached) - own)
            # a candidate whose own name is fully explained by the incoming name is the natural home
            full_cover = 1 if own and own <= nt else 0
            unclaimed = 1 if (not prefer_unclaimed or not c.get(claimed_field or "matrix_title")) else 0
            date_agree = 1 if hints and (c.get("end_date") in hints or c.get("notice_by") in hints) else 0
            is_open = 1 if _yes(c.get("open")) else 0
            is_renewal = 1 if c.get("kind") == "renewal" else 0
            dollars = c.get("fy_dollars") or c.get("annual_previous") or 0
            coverage = shared / float(len(own) or 1)
            out.append(((shared, unclaimed, full_cover, date_agree, is_open, is_renewal, matrix_shared,
                         round(coverage, 3), dollars), c))
        out.sort(key=lambda x: x[0], reverse=True)
        return out

    def pick_entity(self, name: str, cands: list[dict], source: str, key: Any, **kw) -> tuple[dict | None, str, float, bool]:
        """Choose one entity from cands. Returns (entity, how, confidence, ambiguous)."""
        if not cands:
            return None, "", 0.0, False
        if len(cands) == 1:
            return cands[0], "only title linked to the vendor folder", STRONG, False
        ranked = self._score_candidates(name, cands, **kw)
        (s0, e0), (s1, _e1) = ranked[0], ranked[1]
        if s0[0] == 0 and s1[0] == 0 and s0[3] == 0 and s0[6] == 0:
            return None, "", 0.0, True
        # name-length effects (coverage) and dollars never decide alone: that would be a guess
        if s0[:7] == s1[:7]:
            return None, "", 0.0, True
        how = "largest shared token set among the folder's titles"
        if s0[0] == s1[0]:
            how += " (tie broken by unclaimed status, date agreement, open status, attached matrix titles)"
        return e0, how, FUZZY, False

    def link_matrix(self) -> None:
        titles = _rows(self.ds, "matrix.titles")
        agreements = _rows(self.ds, "matrix.agreements")
        for a in agreements:
            a.setdefault("entity_id", None)
        if self.library_maps:
            # the matrix records each run's folder and brief where they were on the day of the run
            moved = 0
            for row in titles + _rows(self.ds, "matrix.runs"):
                for fld in ("folder", "brief_path"):
                    new = self.library_path(row.get(fld))
                    if new != row.get(fld):
                        row[fld + "_recorded"], row[fld] = row.get(fld), new
                        moved += 1
            self.library_paths_moved = moved
        if not titles and not agreements:
            return

        def order(t):
            return (1 if _yes(t.get("third_party")) else 0, -(_num(t.get("primary_annual")) or 0), t.get("title") or "")

        for t in sorted(titles, key=order):
            t.setdefault("entity_id", None)
            vendor = t.get("vendor") or ""
            title = t.get("title") or ""
            folder = self.folder_by_name(_basename(t.get("folder"))) or self.folder_by_name(vendor)
            if folder is None:
                fc = self.folder_candidates(vendor)
                folder = fc[0][1] if fc and fc[0][0] == EXACT else None
            e: dict | None = None
            how, conf = "", 0.0
            if not _yes(t.get("third_party")):
                cands = list(self.folder_entities.get(folder.get("folder"), [])) if folder else []
                cands = [c for c in cands if c.get("kind") == "renewal"]
                if cands:
                    e, how, conf, amb = self.pick_entity(title, cands, "matrix", title, prefer_unclaimed=True,
                                                         date_hints=[_iso(t.get("term_end")), _iso(t.get("notice_by"))])
                    if amb:
                        self.ambiguous.append({"kind": "matrix", "title": title, "vendor": vendor,
                                               "candidates": [c["name"] for c in cands]})
                        self.add_quality("medium", "linking", "matrix.titles", title,
                                         f"Matrix title '{title}' ({vendor}) matches several sheet titles "
                                         f"({', '.join(c['name'] for c in cands)}); left unlinked.",
                                         "Rename the matrix title or the sheet title so the token overlap is unambiguous.")
                else:
                    # no folder candidates: exact title equality against the sheet
                    n = _norm_keep(title)
                    hits = [c for c in self.entities if c.get("kind") == "renewal" and _norm_keep(c["name"]) == n]
                    if len(hits) == 1:
                        e, how, conf = hits[0], "title equality with the sheet", STRONG
            if e is None:
                e = self.new_entity("m", f"{vendor}_{title}", title or vendor, "matrix-only")
                e["third_party"] = t.get("third_party")
                how, conf = "matrix title (no sheet row)", EXACT
                self.unlinked_matrix.append(f"{vendor}: {title}")
                if folder is not None:
                    self.attach_folder(e, folder, "matrix vendor folder", STRONG)
            self.link(e, "matrix", title, how, conf)
            self.alias(e, title)
            t["entity_id"] = e["id"]
            t["annotation_key"] = e["id"]
            self.matrix_title_entity[(vendor, title)] = e["id"]
            self.vendor_entities.setdefault(vendor, [])
            if e["id"] not in self.vendor_entities[vendor]:
                self.vendor_entities[vendor].append(e["id"])
            e["matrix_titles"].append(title)
            e.setdefault("_matrix_rows", []).append(t)
            if not _yes(t.get("third_party")):
                if t.get("primary_agreement_id"):
                    self.entity_primary_aids.setdefault(e["id"], set()).add(str(t.get("primary_agreement_id")))
                ps = _iso(t.get("primary_period_start"))
                if ps and (e["id"] not in self.entity_primary_start or ps < self.entity_primary_start[e["id"]]):
                    self.entity_primary_start[e["id"]] = ps
            if e.get("matrix_title") is None:
                self._apply_matrix_primary(e, t)
            else:
                self._accumulate_matrix(e, t)

        # agreements
        for a in agreements:
            key = (a.get("vendor") or "", a.get("title") or "")
            eid = self.matrix_title_entity.get(key)
            if eid is None:
                # title not in matrix.titles: fall back to the vendor's single entity
                ids = self.vendor_entities.get(a.get("vendor") or "", [])
                eid = ids[0] if len(ids) == 1 else None
            a["entity_id"] = eid
            a["annotation_key"] = eid
            if a.get("agreement_id"):
                self.agreement_entity[str(a.get("agreement_id"))] = eid

    def _apply_matrix_primary(self, e: dict, t: dict) -> None:
        annual = _num(t.get("primary_annual"))
        has_pricing = t.get("primary_has_pricing")
        if has_pricing == "No" and not annual:
            # governing paper (MSA, addendum) has no pricing lines: it says nothing about the annual figure
            annual = None
        e.update({
            "matrix_vendor": t.get("vendor"), "matrix_title": t.get("title"),
            "matrix_primary_agreement_id": t.get("primary_agreement_id"),
            "matrix_best_quote_id": t.get("best_live_quote_id"),
            "matrix_best_quote_annual": _num(t.get("best_live_quote_annual")),
            "matrix_live_quote_count": len(t.get("live_quotes") or []),
            "matrix_overdue_deadline_count": int(_num(t.get("overdue_deadline_count")) or 0),
            "matrix_open_gap_count": int(_num(t.get("open_gap_count")) or 0),
            "matrix_evidence": t.get("evidence"),
            "matrix_term_end": _iso(t.get("term_end")),
            "matrix_notice_required": t.get("notice_required"),
            "matrix_notice_by": _iso(t.get("notice_by")),
            "matrix_auto_renew": t.get("auto_renew"),
            "matrix_next_deadline_date": _iso(t.get("next_deadline_date")),
            "matrix_next_deadline_type": t.get("next_deadline_type"),
            "matrix_last_paid_annual": _num(t.get("last_paid_annual")),
            "matrix_status_drift": t.get("status_drift"),
            "matrix_primary_has_pricing": has_pricing,
            "matrix_governing_paper_id": t.get("governing_paper_id"),
            "matrix_primary_term_label": t.get("primary_term_label"),
            "matrix_primary_period_months": _months_between(t.get("primary_period_start"), t.get("primary_period_end")),
        })
        uplift = None
        best = t.get("best_live_quote_id")
        for q in t.get("live_quotes") or []:
            if isinstance(q, dict) and q.get("agreement_id") == best:
                uplift = _num(q.get("uplift_pct"))
        if uplift is None and annual and e["matrix_best_quote_annual"]:
            uplift = round((e["matrix_best_quote_annual"] - annual) / annual * 100.0, 2)
        e["matrix_uplift_pct"] = uplift
        e["annual_matrix"] = annual if annual is not None else None
        bp = t.get("brief_path")
        if bp and not e["_links"].get("brief"):
            if self.brief_path_ok(bp, e):
                # link and brief_path always agree; the brief loader fills the rest when it links the same file
                e["_links"]["brief"] = bp
                if not e.get("brief_path"):
                    e["brief_path"] = bp
            else:
                self.add_quality("low", "Matrix run points at a test folder", "matrix.titles", t.get("title"),
                                 f"Matrix title '{t.get('title')}' ({t.get('vendor')}) names the brief {bp}, which is outside "
                                 f"the vendor library and the title's own folder; the brief link is not shown.",
                                 "Build the contract matrix again from the vendor folder in the vendor library.", entity=e)

    def _accumulate_matrix(self, e: dict, t: dict) -> None:
        annual = _num(t.get("primary_annual"))
        if annual is not None and not _yes(t.get("third_party")):
            e["annual_matrix"] = (e.get("annual_matrix") or 0) + annual
        e["matrix_live_quote_count"] = (e.get("matrix_live_quote_count") or 0) + len(t.get("live_quotes") or [])
        e["matrix_overdue_deadline_count"] = (e.get("matrix_overdue_deadline_count") or 0) + int(_num(t.get("overdue_deadline_count")) or 0)
        e["matrix_open_gap_count"] = (e.get("matrix_open_gap_count") or 0) + int(_num(t.get("open_gap_count")) or 0)
        if e.get("matrix_evidence") != "Validated" and t.get("evidence") == "Validated":
            e["matrix_evidence"] = "Validated"
        nd = _iso(t.get("next_deadline_date"))
        if nd and (e.get("matrix_next_deadline_date") is None or nd < e["matrix_next_deadline_date"]):
            e["matrix_next_deadline_date"] = nd
            e["matrix_next_deadline_type"] = t.get("next_deadline_type")
        if e.get("matrix_best_quote_annual") is None and _num(t.get("best_live_quote_annual")) is not None:
            e["matrix_best_quote_id"] = t.get("best_live_quote_id")
            e["matrix_best_quote_annual"] = _num(t.get("best_live_quote_annual"))
        if not e.get("matrix_term_end") and _iso(t.get("term_end")):
            e["matrix_term_end"] = _iso(t.get("term_end"))
        if not e.get("matrix_notice_by") and _iso(t.get("notice_by")):
            e["matrix_notice_by"] = _iso(t.get("notice_by"))
            e["matrix_notice_required"] = t.get("notice_required")

    def propagate_matrix(self) -> None:
        """entity_id onto paid_history, pricing_lines, clauses, open_gaps (via agreement) and contacts (via vendor)."""
        vendor_default: dict[str, str | None] = {}
        for vendor, ids in self.vendor_entities.items():
            if len(ids) == 1:
                vendor_default[vendor] = ids[0]
                continue
            best, best_val = None, -1.0
            for eid in ids:
                e = self.by_id.get(eid) or {}
                val = 0.0
                for t in e.get("_matrix_rows", []):
                    if t.get("vendor") == vendor:
                        val = max(val, _num(t.get("primary_annual")) or 0.0)
                if val > best_val:
                    best, best_val = eid, val
            vendor_default[vendor] = best
        for name in ("matrix.paid_history", "matrix.pricing_lines", "matrix.clauses", "matrix.open_gaps"):
            for r in _rows(self.ds, name):
                eid = None
                aid = r.get("agreement_id")
                if aid:
                    eid = self.agreement_entity.get(str(aid))
                    if eid is None and r.get("title"):
                        eid = self.matrix_title_entity.get((r.get("vendor") or "", r.get("title") or ""))
                if eid is None:
                    if r.get("title"):
                        eid = self.matrix_title_entity.get((r.get("vendor") or "", r.get("title") or ""))
                    if eid is None:
                        eid = vendor_default.get(r.get("vendor") or "")
                r["entity_id"] = eid
                r["annotation_key"] = eid
        for r in _rows(self.ds, "matrix.contacts"):
            eid = vendor_default.get(r.get("vendor") or "")
            r["entity_id"] = eid
            r["annotation_key"] = eid
        for r in _rows(self.ds, "matrix.deadlines"):
            eid = None
            if r.get("title"):
                eid = self.matrix_title_entity.get((r.get("vendor") or "", r.get("title") or ""))
            if eid is None and r.get("agreement_id"):
                eid = self.agreement_entity.get(str(r.get("agreement_id")))
            if eid is None:
                eid = vendor_default.get(r.get("vendor") or "")
            r["entity_id"] = eid
            r["annotation_key"] = eid
        self.vendor_default = vendor_default

    # ------------------------------------------------------------ 5. briefs
    def link_briefs(self) -> None:
        for b in _rows(self.ds, "briefs"):
            b.setdefault("entity_id", None)
            vendor = b.get("vendor") or ""
            header = b.get("header_title") or b.get("tracker_title") or vendor
            folder = self.folder_by_name(vendor) or self.folder_by_name(_basename(b.get("folder")))
            if folder is None:
                fc = self.folder_candidates(vendor)
                folder = fc[0][1] if fc and fc[0][0] == EXACT else None
            cands = self.entities_of_folder(folder)
            e: dict | None = None
            how, conf = "", 0.0
            # exact: the brief header equals a matrix title already on an entity
            for c in cands:
                if header and header in (c.get("matrix_titles") or []):
                    e, how, conf = c, "brief title equals the entity's matrix title", EXACT
                    break
            if e is None and cands:
                e, how, conf, amb = self.pick_entity(header, cands, "briefs", header,
                                                     date_hints=[_iso(b.get("tracker_end")), _iso(b.get("tracker_notice_by"))])
                if amb:
                    self.ambiguous.append({"kind": "brief", "title": header, "vendor": vendor,
                                           "candidates": [c["name"] for c in cands]})
            if e is None:
                e = self.new_entity("b", f"{vendor}_{header}", header, "brief-only")
                how, conf = "brief (no sheet row)", EXACT
                self.unlinked_briefs.append(f"{vendor}: {header}")
                if folder is not None:
                    self.attach_folder(e, folder, "brief vendor folder", STRONG)
            if b.get("path") and not self.brief_path_ok(b.get("path"), e):
                # a brief outside the vendor library and the entity's folder (a test fixture) never becomes a link
                b["entity_id"] = e["id"]
                b["annotation_key"] = e["id"]
                self.add_quality("low", "Matrix run points at a test folder", "briefs", b.get("path"),
                                 f"The brief {b.get('path')} for {header} is outside the vendor library and the title's own "
                                 f"folder; the brief link is not shown.",
                                 "Write the brief again from the vendor folder in the vendor library.", entity=e)
                continue
            if e.get("brief_path") and e.get("brief_as_of") and (b.get("as_of") or "") < e["brief_as_of"]:
                # keep the newest brief on the entity, still stamp the older one
                b["entity_id"] = e["id"]
                b["annotation_key"] = e["id"]
                continue
            self.link(e, "briefs", b.get("path"), how, conf)
            self.alias(e, header, b.get("tracker_title"))
            e.update({
                "brief_path": b.get("path"), "brief_as_of": _iso(b.get("as_of")), "brief_title": header,
                "brief_next_action": b.get("next_action"), "brief_posture": b.get("posture"),
                "brief_on_the_table": b.get("on_the_table"), "brief_auto_renew": b.get("auto_renew"),
                "brief_files_newer": int(_num(b.get("files_newer_than_brief")) or 0),
                "brief_tracker_end": _iso(b.get("tracker_end")),
                "brief_tracker_notice_required": b.get("tracker_notice_required"),
                "brief_tracker_notice_by": _iso(b.get("tracker_notice_by")),
                "brief_tracker_fy_dollars": _num(b.get("tracker_fy_dollars")),
                "brief_mode": b.get("mode"),
            })
            e["_brief"] = b
            if b.get("path"):
                e["_links"]["brief"] = b.get("path")
            for fld, key in (("appendix_path", "appendix"), ("log_path", "log")):
                if b.get(fld) and self.brief_path_ok(b.get(fld), e):
                    e["_links"][key] = b.get(fld)
            b["entity_id"] = e["id"]
            b["annotation_key"] = e["id"]
        for name in ("briefs.gaps", "briefs.asks"):
            for g in _rows(self.ds, name):
                eid = None
                for b in _rows(self.ds, "briefs"):
                    if b.get("vendor") == g.get("vendor"):
                        eid = b.get("entity_id")
                        break
                g["entity_id"] = eid
                g["annotation_key"] = eid

    # ------------------------------------------------------------ 6. knowledge notes
    def _resolve_by_name(self, keys: list[str], hints: list | None = None, allow_global: bool = True):
        """Resolve free-text names to (entity, how, conf, ambiguous) via folders and sheet titles."""
        renewals = [c for c in self.entities if c.get("kind") == "renewal"]
        norm_index: dict[str, list[dict]] = {}
        for c in renewals:
            norm_index.setdefault(_norm_keep(c["name"]), []).append(c)
        # pass 1: exact title equality (parentheticals kept on the sheet side, so 'Quillmark' is not 'Quillmark (Legal Team)')
        for k in keys:
            hits = norm_index.get(_norm_keep(k), []) or norm_index.get(_norm(k), [])
            if len(hits) == 1:
                return hits[0], f"title equality ('{k}')", EXACT, False
        # pass 2: folder via alias (exact first, then containment)
        for conf_floor in (EXACT, FUZZY):
            for k in keys:
                fc = [c for c in self.folder_candidates(k) if c[0] >= conf_floor]
                if not fc:
                    continue
                folder = fc[0][1]
                cands = self.entities_of_folder(folder)
                if not cands:
                    continue
                e, how, conf, amb = self.pick_entity(" ".join(keys), cands, "knowledge", k, date_hints=hints)
                if e is not None:
                    return e, f"vendor folder '{folder.get('folder')}' via '{k}', then {how}", min(conf, fc[0][0]), False
                if amb:
                    return None, "", 0.0, True
        # pass 3: title contained in a sheet title (4+ letters) or 2+ shared tokens
        if allow_global:
            best: list[tuple[int, dict]] = []
            for k in keys:
                n = _norm(k)
                if not n:
                    continue
                for c in renewals:
                    cn = _norm(c["name"])
                    if _containment_ok(cn, n):
                        best.append((100 + len(n), c))
                    else:
                        shared = len(_toks_keep(k) & _toks_keep(c["name"]))
                        if shared >= 2:
                            best.append((shared, c))
            if best:
                best.sort(key=lambda x: x[0], reverse=True)
                top = [c for s, c in best if s == best[0][0]]
                uniq = {c["id"]: c for c in top}
                if len(uniq) == 1:
                    return best[0][1], "sheet title token match", FUZZY, False
                return None, "", 0.0, True
        return None, "", 0.0, False

    def link_knowledge(self) -> None:
        for k in _rows(self.ds, "knowledge.titles"):
            k.setdefault("entity_id", None)
            if k.get("is_aggregate") is True or _yes(k.get("is_aggregate")):
                continue
            title = k.get("title") or ""
            clean = k.get("title_clean") or title
            keys = [x for x in (k.get("vendor_key"), clean, title) if isinstance(x, str) and x.strip()]
            hints = [_iso(k.get("term_end")), _iso(k.get("next_key_date"))]
            e, how, conf, amb = self._resolve_by_name(keys, hints)
            if amb:
                self.ambiguous.append({"kind": "knowledge", "title": title, "vendor": k.get("vendor_key")})
            if e is None:
                e = self.new_entity("k", clean or title, clean or title, "knowledge-only")
                how, conf = "knowledge block (no sheet row)", EXACT
                self.unlinked_knowledge.append(title)
                fc = self.folder_candidates(k.get("vendor_key") or clean)
                if fc and fc[0][0] == EXACT:
                    self.attach_folder(e, fc[0][1], "knowledge vendor folder", STRONG)
                e["knowledge_vendor_key"] = k.get("vendor_key")
            if e.get("knowledge_title") and (k.get("last_recorded") or "") <= (e.get("knowledge_last_recorded") or ""):
                k["entity_id"] = e["id"]
                k["annotation_key"] = e["id"]
                self.link(e, "knowledge", k.get("block_index"), how + " (secondary block)", conf)
                continue
            self.link(e, "knowledge", k.get("block_index"), how, conf)
            self.alias(e, title, clean)
            e.update({
                "knowledge_title": title, "knowledge_last_recorded": _iso(k.get("last_recorded")),
                "knowledge_status": k.get("status_phrase"), "knowledge_next_key_date": _iso(k.get("next_key_date")),
                "knowledge_confidence": k.get("confidence"), "knowledge_confirm_outcome": k.get("confirm_outcome"),
                "knowledge_term_end": _iso(k.get("term_end")), "knowledge_vendor_key": k.get("vendor_key"),
            })
            e["_knowledge"] = k
            k["entity_id"] = e["id"]
            k["annotation_key"] = e["id"]

    # ------------------------------------------------------------ 8b. shared folder reviews
    def link_file_review(self) -> None:
        """Findings from reviews of shared vendor folders (source "files", loader file_review).

        Documents, checks and insights that name a dashboard entity are linked to it and summarized on the entity
        (files_* fields). Gap answers link through the matrix agreement id. Untracked contracts that may still be
        live become entities of kind "untracked" (Candidate evidence), so their term ends reach the register.
        """
        docs, checks = _rows(self.ds, "files.documents"), _rows(self.ds, "files.checks")
        insights, gaps = _rows(self.ds, "files.insights"), _rows(self.ds, "files.gaps")
        adds = _rows(self.ds, "files.additions")
        if not (docs or checks or insights or gaps or adds):
            return
        for sec, rows in (("documents", docs), ("checks", checks), ("insights", insights)):
            for r in rows:
                e = self.by_id.get(r.get("entity_id") or "")
                r["entity_id"] = e["id"] if e else None
                if e is None:
                    continue
                r["entity_name"] = e["name"]
                r["annotation_key"] = e["id"]
                if not any(lk["source"] == "files" for lk in e["links"]):
                    self.link(e, "files", r.get("rid"), "named by the folder reviewer", STRONG)
                cols = e.setdefault("files_collections", [])
                if r.get("collection_label") and r["collection_label"] not in cols:
                    cols.append(r["collection_label"])
                if sec == "documents":
                    e["files_docs"] = (e.get("files_docs") or 0) + 1
                    end = _iso(r.get("end_date"))
                    if str(r.get("executed") or "").lower() == "yes" and end and end > (e.get("files_paper_end") or ""):
                        e["files_paper_end"] = end
                        e["files_paper_doc"] = r.get("file_name")
                elif sec == "checks":
                    key = {"confirms": "files_confirms", "contradicts": "files_contradicts", "newer_info": "files_newer",
                           "fills_gap": "files_fills"}.get(str(r.get("verdict") or ""))
                    if key:
                        e[key] = (e.get(key) or 0) + 1
                else:
                    e["files_insights"] = (e.get("files_insights") or 0) + 1
        for g in gaps:
            e = self.by_id.get(self.agreement_entity.get(str(g.get("agreement_id") or "")) or "")
            g["entity_id"] = e["id"] if e else None
            if e:
                g["entity_name"] = e["name"]
                g["annotation_key"] = e["id"]
                e["files_gaps_answered"] = (e.get("files_gaps_answered") or 0) + 1
        seen: dict = {}  # name key or (vendor word, annual) -> entity
        for a in adds:
            a["entity_id"] = None
            status = str(a.get("status_guess") or "unknown").lower()
            end = _iso(a.get("latest_end"))
            live = status in FILES_ADDITION_ACTIVE and not (status == "unknown" and (not end or end < self.today_iso))
            a["live"] = "Yes" if live else "No"
            # only recurring software becomes a title; IT-services projects stay in the additions list
            if live and str(a.get("scope") or "software").lower() != "software":
                a["live"] = "Yes (services)"
                continue
            if not live:
                continue
            name = (a.get("suggested_name") or " ".join(x for x in (a.get("vendor"), a.get("product")) if x)
                    or "Untracked contract")
            key = _norm(name)
            # only an exact title match counts: the reviewer already searched the catalog, and a vendor-level match
            # (one Halden Systems title) must not swallow a different product from the same vendor
            hit, how, conf, amb = self._resolve_by_name([x for x in (name, a.get("product")) if x], [end])
            if hit is not None and how.startswith("title equality") and hit.get("kind") != "untracked":
                # the reviewer missed an existing title: link to it instead of adding a duplicate
                a["entity_id"] = hit["id"]
                a["entity_name"] = hit["name"]
                a["annotation_key"] = hit["id"]
                a["matched_existing"] = hit["name"]
                a["live"] = "Tracked"
                continue
            # the same contract found twice under different names: same vendor (first word) and same annual amount
            amt = _num(a.get("annual_amount"))
            vkey = (next(iter(_norm(a.get("vendor") or "").split()), ""), round(amt) if amt else None)
            e = seen.get(key) or (seen.get(vkey) if vkey[0] and vkey[1] else None)
            if e is not None:
                # a repeat of a contract already added from another folder or batch: link it, do not count it twice
                self.alias(e, name)
                a["live"] = "Duplicate"
                a["duplicate_of"] = e["name"]
            if e is None:
                e = self.new_entity("u", name, name, "untracked")
                seen[key] = e
                if vkey[0] and vkey[1]:
                    seen[vkey] = e
                e.update({"status": "Untracked", "files_addition": True, "files_vendor": a.get("vendor"),
                          "end_date": end, "start_date": _iso(a.get("latest_start")),
                          "term_end_source": f"Vendor folder review ({a.get('collection_label')})" if end else None,
                          "files_annual": _num(a.get("annual_amount")), "files_collection": a.get("collection_label"),
                          "auto_renew": {"yes": "Yes", "no": "No"}.get(str(a.get("auto_renew") or "").lower()),
                          "files_notice_days": _num(a.get("notice_days")), "files_owner_hint": a.get("owner_hint"),
                          "files_addition_rid": a.get("rid"), "files_status_guess": status,
                          "files_as_of": a.get("as_of")})
                self.alias(e, a.get("product"), a.get("vendor"))
                fc = self.folder_candidates(a.get("vendor") or name)
                if fc and fc[0][0] == EXACT:
                    self.attach_folder(e, fc[0][1], "untracked vendor folder", STRONG)
            self.link(e, "files", a.get("rid"), "contract in a vendor folder, not on the tracker", EXACT)
            a["entity_id"] = e["id"]
            a["entity_name"] = e["name"]
            a["annotation_key"] = e["id"]

    # ------------------------------------------------------------ 9. finish entities
    def _finish_notice(self, e: dict) -> None:
        """notice_by: renewals, else matrix, else brief tracker; a sheet date after every known term end is a typo.

        notice_required follows the date: when a notice-by date is known, notice is required.
        """
        e["notice_by_after_term_end"] = None
        e["notice_required_source"] = "Renewals sheet" if e.get("notice_required") is not None else None
        sheet_nb = e.get("notice_by") if e.get("notice_by_source") == "Renewals sheet" else None
        if sheet_nb:
            term_ends = [d for d in (e.get("end_date"), e.get("matrix_term_end"), e.get("brief_tracker_end")) if d]
            latest_end = max(term_ends) if term_ends else None
            if latest_end and sheet_nb > latest_end:
                e["notice_by_after_term_end"] = sheet_nb
                for val, src in ((e.get("matrix_notice_by"), "Contract matrix"), (e.get("brief_tracker_notice_by"), "Brief tracker")):
                    if val and val <= latest_end:
                        e["notice_by"] = val
                        e["notice_by_source"] = f"{src} (sheet date {sheet_nb} is after the term end)"
                        break
                else:
                    e["notice_by_source"] = "Renewals sheet (date is after the term end; verify)"
        if not e.get("notice_by"):
            for val, src in ((e.get("matrix_notice_by"), "Contract matrix"), (e.get("brief_tracker_notice_by"), "Brief tracker")):
                if val:
                    e["notice_by"], e["notice_by_source"] = val, src
                    break
        if e.get("notice_by"):
            if not _yes(e.get("notice_required")):
                e["notice_required"] = "Yes"
                base = str(e.get("notice_by_source") or "").split(" (")[0]
                e["notice_required_source"] = f"{base} (a notice-by date is known)"
        elif e.get("notice_required") is None:
            for val, src in ((e.get("matrix_notice_required"), "Contract matrix"),
                             (e.get("brief_tracker_notice_required"), "Brief tracker")):
                if not _blank(val):
                    e["notice_required"], e["notice_required_source"] = val, src
                    break

    def _finish_money(self, e: dict, b: dict) -> None:
        """annual_current: matrix primary_annual, else sheet FY $, else sheet previous $, else brief tracker FY $,
        else the matrix last paid year. The source label says when the figure is not a 12-month amount."""
        e["annual_current_annualized"] = None
        no_pricing: list[str] = []
        if e.get("matrix_primary_has_pricing") == "No" and e.get("annual_matrix") is None:
            gov = e.get("matrix_governing_paper_id") or e.get("matrix_primary_agreement_id")
            no_pricing = [f"matrix governing agreement {gov} has no pricing" if gov else "matrix governing agreement has no pricing"]

        def label(base: str, *quals: str) -> str:
            q = [x for x in quals if x]
            return f"{base} ({'; '.join(q)})" if q else base

        value, src, annualized = None, None, None
        if e.get("annual_matrix") is not None:
            period = e.get("matrix_primary_period_months")
            value = e["annual_matrix"]
            if period and not _is_annual_months(period):
                src, annualized = label("Contract matrix", "executed contract", f"{period}-month period, not annualized"), "No"
            else:
                src, annualized = label("Contract matrix", "executed contract"), ("Yes" if period else None)
        elif e.get("fy_dollars") is not None:
            value, src = e["fy_dollars"], label("Renewals sheet FY $", *no_pricing)
        elif e.get("annual_previous") is not None:
            value, src = e["annual_previous"], label("ServiceNow spend, last fiscal year" if e.get("previous_source") == "ServiceNow"
                                                      else "Renewals sheet Previous $", *no_pricing)
        elif e.get("brief_tracker_fy_dollars") is not None:
            span = (_months_between(b.get("tracker_start"), b.get("tracker_end"))
                    or _months_between(b.get("current_term_start"), b.get("current_term_end")))
            if b.get("mode") == "Standalone" or (span and not _is_annual_months(span)):
                quals, annualized = ["Candidate", "not annualized"], "No"
            else:
                quals = ["Candidate"] if _yes(b.get("tracker_fy_is_candidate")) else []
            value, src = e["brief_tracker_fy_dollars"], label("Brief tracker FY $", *quals, *no_pricing)
        elif e.get("matrix_last_paid_annual") is not None:
            value = e["matrix_last_paid_annual"]
            src = label("Contract matrix last paid year", *(no_pricing or ["nothing covers today"]))
        elif e.get("files_annual") is not None:
            value, src = e["files_annual"], label("Vendor folder review", e.get("files_collection") or "", "Candidate")
        if value is not None:
            e["annual_current"], e["annual_current_source"], e["annual_current_annualized"] = value, src, annualized

    def finish_entities(self) -> None:
        ren_as_of = self.as_of.get("renewals")
        for e in self.entities:
            r = e.get("_renewals") or {}
            b = e.get("_brief") or {}
            k = e.get("_knowledge") or {}
            # vendor
            # a card payment label (sheet Reseller or ServiceNow vendor) is a payment method, never the vendor;
            # is_card_purchase keeps it
            e["vendor"] = _first(*(self.not_card(v) for v in (
                e.get("vendor_folder"), e.get("sn_vendor"), r.get("reseller"), e.get("knowledge_vendor_key"),
                e.get("matrix_vendor"), b.get("vendor"), e.get("files_vendor"))))
            # term end
            if not e.get("end_date"):
                for val, src in ((e.get("matrix_term_end"), "Contract matrix"), (e.get("brief_tracker_end"), "Brief tracker"),
                                 (e.get("knowledge_term_end"), "Knowledge notes")):
                    if val:
                        e["end_date"], e["term_end_source"] = val, src
                        break
            if not e.get("start_date"):
                e["start_date"] = _first(_iso(b.get("current_term_start")), _iso(k.get("term_start")))
            if not e.get("fy_qtr_due") and e.get("end_date"):
                e["fy_qtr_due"] = util.fiscal_quarter(e["end_date"], self.fy_start)
            # notice
            self._finish_notice(e)
            e["auto_renew"] = _first(e.get("matrix_auto_renew"), e.get("brief_auto_renew"),
                                     e.get("auto_renew") if e.get("kind") == "untracked" else None)
            # money
            self._finish_money(e, b)
            # evidence
            if e.get("matrix_evidence") == "Validated":
                e["evidence"] = "Validated"
            elif e.get("matrix_title") or e.get("brief_path") or e.get("knowledge_title") or e.get("files_addition"):
                e["evidence"] = "Candidate"
            else:
                e["evidence"] = "Tracker"
            # next date
            cands = [
                (e.get("end_date"), "term end"),
                (e.get("notice_by"), "non-renewal notice"),
                (e.get("matrix_next_deadline_date"), e.get("matrix_next_deadline_type") or "matrix deadline"),
                (e.get("knowledge_next_key_date"), "next key date"),
                (e.get("brief_tracker_end"), "term end"),
                (e.get("brief_tracker_notice_by"), "non-renewal notice"),
            ]
            best = None
            for d, typ in cands:
                d = _iso(d)
                if not d or d < self.today_iso:
                    continue
                if best is None or d < best[0]:
                    best = (d, typ)
            e["next_date"], e["next_date_type"] = (best if best else (None, None))
            # last touched
            touched = [x for x in (e.get("folder_newest"), e.get("brief_as_of"), e.get("knowledge_last_recorded"),
                                   ren_as_of if r else None) if isinstance(x, str) and x]
            e["last_touched"] = max(touched) if touched else None
            e["link_count"] = len(e["links"])
            e["search_text"] = " ".join(x for x in ([e.get("name") or ""] + list(e.get("aliases") or []) + [e.get("vendor") or ""]) if x).lower()
            e["matrix_title_count"] = len(e.get("matrix_titles") or [])
            e["days_to_end"] = self.days_to(e.get("end_date"))
            e["days_to_next"] = self.days_to(e.get("next_date"))
            for private in ("_renewals", "_brief", "_knowledge", "_matrix_rows"):
                e.pop(private, None)

    # ------------------------------------------------------------ 10. events
    def build_events(self) -> list[dict]:
        events: list[dict] = []
        agreements = {str(a.get("agreement_id")): a for a in _rows(self.ds, "matrix.agreements") if a.get("agreement_id")}
        quote_annual: dict[str, float | None] = {}
        title_rows = {(t.get("vendor") or "", t.get("title") or ""): t for t in _rows(self.ds, "matrix.titles")}
        for t in title_rows.values():
            for q in t.get("live_quotes") or []:
                if isinstance(q, dict) and q.get("agreement_id"):
                    quote_annual[str(q["agreement_id"])] = _num(q.get("annual_year1"))

        paid_annual: dict[str, float] = {}
        for p in _rows(self.ds, "matrix.paid_history"):
            v = _num(p.get("annual_total"))
            if p.get("agreement_id") and v is not None and str(p["agreement_id"]) not in paid_annual:
                paid_annual[str(p["agreement_id"])] = v
        subscription_types = ("quote", "order form", "renewal", "subscription", "license", "licence", "maintenance", "support")

        # term-year amounts by agreement and by entity (for term ends of earlier instruments)
        paid_by_aid: dict[str, list[dict]] = {}
        paid_by_entity: dict[str, list[dict]] = {}
        options_by_aid: dict[str, list[dict]] = {}  # quote options (1yr / 2yr) on one paper, never summed
        for p in _rows(self.ds, "matrix.paid_history"):
            if _num(p.get("annual_total")) is None or _yes(p.get("third_party")):
                continue
            if _yes(p.get("is_option")):
                if p.get("agreement_id"):
                    options_by_aid.setdefault(str(p["agreement_id"]), []).append(p)
                continue
            if p.get("agreement_id"):
                paid_by_aid.setdefault(str(p["agreement_id"]), []).append(p)
            if p.get("entity_id") and str(p.get("counts_as_paid_year") or "Yes") != "No":
                paid_by_entity.setdefault(str(p["entity_id"]), []).append(p)
        lines_by_aid: dict[str, list[dict]] = {}
        for ln in _rows(self.ds, "matrix.pricing_lines"):
            if ln.get("agreement_id") and _num(ln.get("annual_price")) is not None and not ln.get("option_group"):
                lines_by_aid.setdefault(str(ln["agreement_id"]), []).append(ln)

        def year_ending(rows: list[dict], date: str | None) -> dict | None:
            """The term-year row ending on date: exact period_end, else the closest within 31 days."""
            dd = _date(date)
            if not rows or dd is None:
                return None
            best, best_gap = None, None
            for p in rows:
                pe = _date(p.get("period_end"))
                if pe is None:
                    continue
                gap = abs((pe - dd).days)
                if gap <= 31 and (best_gap is None or gap < best_gap
                                  or (gap == best_gap and str(p.get("counts_as_paid_year")) == "Yes")):
                    best, best_gap = p, gap
            return best

        def paid_note(p: dict, prefix: str = "") -> str:
            """'amount is <agreement> <term label>', flagged when the period is not about 12 months."""
            note = f"{prefix}amount is {p.get('agreement_id')} {p.get('term_label') or ''}".strip()
            span = _months_between(p.get("period_start"), p.get("period_end"))
            if span and not _is_annual_months(span):
                note += f" (a {span}-month period; amount is not a 12-month figure)"
            return note

        def agreement_amount(aid: Any, date: str | None) -> tuple[float | None, str | None]:
            """Annual amount of one agreement for the term year ending on date: paid history, else pricing lines."""
            if not aid:
                return None, None
            aid = str(aid)
            rows = paid_by_aid.get(aid) or []
            p = year_ending(rows, date)
            if p is None and rows:
                dated = [r for r in rows if _iso(r.get("period_end")) and _iso(r.get("period_end")) <= (date or "")]
                p = max(dated, key=lambda r: _iso(r.get("period_end"))) if dated else None
                if p is None and len(rows) == 1:
                    p = rows[0]
            if p is not None:
                return _num(p.get("annual_total")), paid_note(p)
            lines = lines_by_aid.get(aid) or []
            if lines:
                dated = [ln for ln in lines if _iso(ln.get("period_end")) == date]
                if not dated:
                    years = [int(_num(ln.get("term_year")) or 1) for ln in lines]
                    last = max(years)
                    dated = [ln for ln, y in zip(lines, years) if y == last]
                total = round(sum(_num(ln.get("annual_price")) or 0 for ln in dated), 2)
                note = f"amount is the {aid} pricing lines"
                tm = _num((agreements.get(aid) or {}).get("term_months"))
                if tm and not _is_annual_months(tm):
                    note += f" (a {int(tm)}-month term; amount is not a 12-month figure)"
                return total, note
            # only quote options on this paper: use the cheapest option ending on the date, as the
            # entity's last-paid figure does, and say it was an option
            opts = options_by_aid.get(aid) or []
            ending = [o for o in opts if _iso(o.get("period_end")) and _iso(o.get("period_end")) >= (date or "")] or opts
            if ending:
                o = min(ending, key=lambda r: _num(r.get("annual_total")) or 0)
                return _num(o.get("annual_total")), paid_note(o, prefix=f"option {o.get('option_group') or ''}; cheapest of {len(opts)} options on the quote; ").replace("  ", " ")
            return None, f"no paid or priced amount for {aid} in the matrix"

        def quote_amount(aid: Any) -> tuple[float | None, str | None]:
            """Year-1 annual of a quote; (None, note) when the paper gives no yearly figure."""
            if aid is None:
                return None, None
            aid = str(aid)
            if aid in quote_annual and quote_annual[aid] is not None:
                return quote_annual[aid], None
            a = agreements.get(aid)
            if not a:
                return None, None
            total, months = _num(a.get("printed_term_total")), _num(a.get("term_months"))
            itype = str(a.get("instrument_type") or "").lower()
            if total is not None and months and months >= 12 and any(t in itype for t in subscription_types):
                return round(total / months * 12.0, 2), None
            if aid in paid_annual:
                return paid_annual[aid], None
            if total is not None:
                span = f" over {int(months)} months" if months else ""
                return None, f"term total {_fmt_money(total)}{span} ({a.get('instrument_type') or 'instrument'}), not annualized"
            return None, None

        def owner_of(e: dict | None) -> str | None:
            if not e:
                return None
            return e.get("service_owner")

        def amount_note(e: dict | None) -> str | None:
            if e and e.get("annual_current_annualized") == "No" and e.get("annual_current") is not None:
                return f"amount is not a 12-month figure: {e.get('annual_current_source')}"
            return None

        def add(source: str, date: Any, typ: str, label: str, e: dict | None, amount=None, owner=None, status=None,
                evidence=None, recurrence=None, note=None, key=None, vendor=None, entity_name=None):
            d = _iso(date)
            if not d:
                return
            typ_l = (typ or "other").strip()
            tl = typ_l.lower()
            if tl not in DEADLINE_TYPES:
                tl = "other"
            typ_c = DEADLINE_TYPE_CANON.get(tl, tl)
            events.append({
                "id": None,
                "date": d,
                "type": typ_c,
                "label": self.text(label),
                "entity_id": e["id"] if e else None,
                "entity_name": entity_name or (e["name"] if e else None),
                "vendor": vendor or (e.get("vendor") if e else None),
                "amount": amount,
                "owner": owner,
                "status": status or "Open",
                "source": source,
                "source_label": SOURCE_LABELS.get(source.split(".")[0], source),
                "as_of": self.today_iso if source == "annotations" else self.as_of.get(source.split(".")[0]),
                "evidence": evidence or "Tracker",
                "recurrence": recurrence,
                "note": self.text(note),
                "annotation_key": e["id"] if e else None,
                "_key": key,
            })

        # renewals open rows
        for r in _rows(self.ds, "renewals"):
            if not _yes(r.get("open")):
                continue
            e = self.by_id.get(r.get("entity_id") or "")
            title = r.get("title") or (e or {}).get("name") or "?"
            row_end = _iso(r.get("end_date"))
            primary_start = self.entity_primary_start.get((e or {}).get("id") or "")
            if e is None or not primary_start or not row_end or row_end >= primary_start:
                # the sheet row is the current term: the entity's current figure
                amount, a_note = (e or {}).get("annual_current"), amount_note(e)
            else:
                # the sheet row ends an earlier instrument than the matrix's current term
                p = year_ending(paid_by_entity.get(e["id"]) or [], row_end)
                if p is not None:
                    amount = _num(p.get("annual_total"))
                    a_note = paid_note(p, f"sheet term ends before the current matrix term ({primary_start}); ")
                else:
                    amount = None
                    a_note = f"sheet term ends before the current matrix term ({primary_start}); the ending term's amount is not in the matrix"
            add("renewals", r.get("end_date"), "term end", f"{title}: term end", e, amount=amount, owner=owner_of(e),
                status="Open", evidence="Tracker", note=_join_note(a_note, r.get("notes")), key=f"r{r.get('_row')}")
            nb = _iso(r.get("notice_by"))
            if nb:
                note = r.get("notes")
                if e and e.get("notice_by_after_term_end") == nb:
                    if e.get("notice_by") != nb:
                        continue  # sheet typo; the matrix or brief date replaces it on the entity
                    note = _join_note(f"Sheet notice date {nb} is after the term end {r.get('end_date')}; verify against the contract", note)
                req_on = r.get("po_issued") == "REQ in Progress"
                if req_on:
                    note = _join_note("Closed automatically: the tracker shows a REQ in progress (renewing), so a "
                                      "non-renewal notice no longer applies.", note)
                add("renewals", nb, "non-renewal notice", f"{title}: non-renewal notice due", e,
                    owner=owner_of(e), status="Done" if req_on else "Open", evidence="Tracker", note=note,
                    key=f"r{r.get('_row')}n")

        # matrix deadlines
        deadline_quote_agreements: set[str] = set()
        for d in _rows(self.ds, "matrix.deadlines"):
            e = self.by_id.get(d.get("entity_id") or "")
            title = d.get("title") or (e or {}).get("name") or d.get("vendor") or "?"
            typ = (d.get("deadline_type") or "other")
            tl = typ.lower()
            amount = None
            note = d.get("source_file")
            if tl == "term end":
                aid = d.get("agreement_id")
                if e is not None and (not aid or str(aid) in self.entity_primary_aids.get(e["id"], set())):
                    # the deadline ends the entity's current primary agreement
                    amount = e.get("annual_current")
                    note = _join_note(amount_note(e), note)
                else:
                    # an earlier (or other) instrument: that agreement's own amount, never today's figure
                    amount, a_note = agreement_amount(aid, _iso(d.get("date")))
                    note = _join_note(a_note, note)
            elif tl == "quote expiry":
                amount, qnote = quote_amount(d.get("agreement_id"))
                note = _join_note(qnote, note)
                if d.get("agreement_id"):
                    deadline_quote_agreements.add(str(d.get("agreement_id")))
            a = agreements.get(str(d.get("agreement_id") or ""))
            evidence = (a or {}).get("evidence_status") or "Validated"
            label = f"{title}: {DEADLINE_TYPE_CANON.get(tl, tl)}"
            if d.get("agreement_id") and tl in ("quote expiry", "PO cut".lower(), "option exercise"):
                label += f" ({d.get('agreement_id')})"
            add("matrix.deadlines", d.get("date"), typ, label, e, amount=amount, owner=d.get("owner"),
                status=d.get("status") or "Open", evidence=evidence, recurrence=d.get("recurrence"),
                note=note, key=d.get("agreement_id"), vendor=d.get("vendor") or (e or {}).get("vendor"))

        # live quotes without a deadline row
        for t in title_rows.values():
            e = self.by_id.get(t.get("entity_id") or "")
            for q in t.get("live_quotes") or []:
                if not isinstance(q, dict) or not q.get("quote_expires"):
                    continue
                aid = str(q.get("agreement_id") or "")
                if aid in deadline_quote_agreements:
                    continue
                add("matrix.titles", q.get("quote_expires"), "quote expiry",
                    f"{t.get('title')}: quote expiry ({aid})", e, amount=_num(q.get("annual_year1")), owner="SAM",
                    status="Open", evidence="Validated", note=q.get("stale_reason"), key=aid, vendor=t.get("vendor"))

        # knowledge next key dates
        for k in _rows(self.ds, "knowledge.titles"):
            if not _iso(k.get("next_key_date")):
                continue
            e = self.by_id.get(k.get("entity_id") or "")
            name = (e or {}).get("name") or k.get("title_clean") or k.get("title")
            add("knowledge.titles", k.get("next_key_date"), "next key date", f"{name}: next key date (notes)", e,
                owner=None, status="Open", evidence="Candidate", note=k.get("status_phrase"), key=k.get("block_index"),
                vendor=(e or {}).get("vendor") or k.get("vendor_key"), entity_name=name)

        # shared folder reviews: term ends and notice dates of untracked contracts (Candidate)
        for e in self.entities:
            if e.get("kind") != "untracked" or not e.get("end_date"):
                continue
            col = e.get("files_collection") or "shared"
            n0 = len(events)
            add("files", e["end_date"], "term end", f"{e['name']}: term end (in vendor files, not on the tracker)", e,
                amount=e.get("annual_current"), owner=None, status="Open", evidence="Candidate",
                note=f"From the {col} folder review; not on the renewals tracker or in ServiceNow.", key=e.get("files_addition_rid"))
            nd = e.get("files_notice_days")
            if e.get("auto_renew") == "Yes" and nd:
                nb = _date(e["end_date"]) - _dt.timedelta(days=int(nd))
                add("files", nb.isoformat(), "non-renewal notice",
                    f"{e['name']}: non-renewal notice ({int(nd)} days, auto-renews)", e, owner=None, status="Open",
                    evidence="Candidate", key=e.get("files_addition_rid"))
            for ev in events[n0:]:
                ev["as_of"] = e.get("files_as_of") or ev["as_of"]

        # briefs: tracker notice when nothing else carries one
        have_notice = {ev["entity_id"] for ev in events if ev["type"] == "non-renewal notice" and ev["entity_id"]}
        for b in _rows(self.ds, "briefs"):
            nb = _iso(b.get("tracker_notice_by"))
            e = self.by_id.get(b.get("entity_id") or "")
            if not nb or not e or e["id"] in have_notice:
                continue
            add("briefs", nb, "non-renewal notice", f"{e['name']}: non-renewal notice due (brief tracker)", e,
                owner=owner_of(e), status="Open", evidence="Candidate", note=b.get("tracker_notice_note"), key=b.get("path"))

        # annotations: next actions
        items = self.annotations.get("items") if isinstance(self.annotations.get("items"), dict) else {}
        for key, a in items.items():
            if not isinstance(a, dict) or not _iso(a.get("next_date")):
                continue
            e = self.by_id.get(key)
            name = e["name"] if e else key
            label = f"{name}: {a.get('next_action') or 'next action'}"
            ev_owner = a.get("owner") or owner_of(e)
            add("annotations", a.get("next_date"), "next action", label, e, owner=ev_owner,
                status=a.get("status") or "Open", evidence="Tracker", note=a.get("note"), key=key, entity_name=name,
                vendor=(e or {}).get("vendor"))
            if e is None:
                events[-1]["annotation_key"] = key

        # de-duplicate: same entity + date + type keeps the highest priority source
        events.sort(key=lambda ev: (EVENT_PRIORITY.get(ev["source"].split(".")[0], 9), ev["date"]))
        kept: dict[tuple, dict] = {}
        for ev in events:
            k = (ev["entity_id"] or ev["label"], ev["date"], ev["type"])
            if k in kept:
                first = kept[k]
                for f in ("owner", "status", "amount", "note", "recurrence"):
                    if _blank(first.get(f)) and not _blank(ev.get(f)):
                        first[f] = ev[f]
                if "merged" not in first:
                    first["merged"] = [{"source_label": first["source_label"], "key": first.get("_key"),
                                        "amount": first.get("amount"), "label": first["label"]}]
                first["merged"].append({"source_label": ev["source_label"], "key": ev.get("_key"),
                                        "amount": ev.get("amount"), "label": ev["label"]})
                if ev["source_label"] != first["source_label"]:
                    first.setdefault("also_in", [])
                    if ev["source_label"] not in first["also_in"]:
                        first["also_in"].append(ev["source_label"])
                continue
            kept[k] = ev
        for ev in kept.values():
            if ev["type"] != "quote expiry" or len(ev.get("merged") or []) < 2:
                continue
            # several quotes expiring the same day: name every quote and carry the best one's amount
            quotes = [m for m in ev["merged"] if m.get("key") and m["source_label"] == ev["source_label"]]
            ids: list[str] = []
            for m in quotes:
                if str(m["key"]) not in ids:
                    ids.append(str(m["key"]))
            if len(ids) < 2:
                continue
            ent = self.by_id.get(ev["entity_id"] or "") or {}
            best = next((m for m in quotes if str(m["key"]) == str(ent.get("matrix_best_quote_id") or "")
                         and m.get("amount") is not None), None)
            if best is None:
                priced = [m for m in quotes if m.get("amount") is not None]
                best = min(priced, key=lambda m: m["amount"]) if priced else None
            if best is not None:
                ev["amount"] = best["amount"]
                ev["note"] = _join_note(f"amount is quote {best['key']}; " + ", ".join(
                    f"{m['key']} {_fmt_money(m.get('amount')) or 'no annual'}" for m in quotes), ev.get("note"))
            ev["label"] = re.sub(r"\s*\([^()]*\)$", "", ev["label"]) + f" ({', '.join(ids)})"
        out = list(kept.values())
        out.sort(key=lambda ev: (ev["date"], ev["entity_name"] or "", ev["type"]))
        seen_ids: set[str] = set()
        for ev in out:
            base = f"e:{util.slug(ev['entity_id'] or ev['label'])}:{ev['date']}:{util.slug(ev['type'])}"
            eid, n = base, 2
            while eid in seen_ids:
                eid = f"{base}_{n}"
                n += 1
            seen_ids.add(eid)
            ev["id"] = eid
            ev["days_to"] = self.days_to(ev["date"])
            self._auto_close(ev, agreements)
            ev.pop("_key", None)
        return out

    def _auto_close(self, ev: dict, agreements: dict) -> None:
        """Mark a deadline from a secondary source (matrix, briefs, knowledge notes, folder reviews) Done when it no
        longer applies: the tracker shows the title renewed (PO issued) or not renewing; it comes from an unsigned
        quote or proposal and its date has passed; a quote's expiry has passed (a lapsed quote is not an obligation);
        or the tracker's term already runs past it. The tracker's own dates and your notes are never closed here."""
        src = str(ev.get("source") or "").split(".")[0]
        if src in ("renewals", "annotations") or str(ev.get("status") or "Open") == "Done":
            return
        e = self.by_id.get(ev.get("entity_id") or "") or {}
        d, today = ev.get("date") or "", self.today_iso
        tr_status, tr_end = e.get("status"), _iso(e.get("end_date")) if e.get("term_end_source") in ("Renewals sheet", "Your update") else None
        ag = agreements.get(str(ev.get("_key") or "")) if src == "matrix" else None
        reason = None
        if tr_status in ("PO Issued", "Not Renewing") and (not tr_end or d <= (_date(tr_end) + _dt.timedelta(days=31)).isoformat()):
            reason = f"the tracker shows {'PO issued' if tr_status == 'PO Issued' else 'not renewing'}"
        elif tr_status == "REQ in Progress" and ev.get("type") == "non-renewal notice" and (
                not tr_end or d <= (_date(tr_end) + _dt.timedelta(days=31)).isoformat()):
            # only this term's notice: a notice for the next term (a new order form signed during approvals) stays live
            reason = "the tracker shows a REQ in progress (renewing), so a non-renewal notice no longer applies"
        elif d < today and ag and str(ag.get("status") or "") in ("Quoted", "Proposed", "Superseded", "Expired"):
            reason = f"it comes from a quote or proposal that was not signed (matrix status {ag.get('status')}) and the date passed"
        elif d < today and ev.get("type") == "quote expiry":
            reason = "a quote that lapsed is not an obligation"
        elif ev.get("type") in ("term end", "PO cut") and tr_end and tr_end > d:
            reason = f"the tracker term runs to {tr_end}"
        elif src == "files" and d < today:
            reason = "a past date for a contract found in the vendor files and not on the tracker (see the Vendor files view)"
        if reason:
            ev["status"] = "Done"
            ev["auto_closed"] = self.text(f"Closed automatically: {reason}.")
            ev["note"] = _join_note(ev["auto_closed"], ev.get("note"))

    # ------------------------------------------------------------ 11. quality
    def build_quality(self, events: list[dict]) -> list[dict]:
        today = self.today_iso
        ent_of = lambda rec: self.by_id.get((rec or {}).get("entity_id") or "")  # noqa: E731

        # ServiceNow
        sn = _rows(self.ds, "sn")
        dups: dict[str, list[dict]] = {}
        for s in sn:
            if _yes(s.get("duplicate_number")):
                dups.setdefault(str(s.get("number")), []).append(s)
        for num, rows in sorted(dups.items()):
            titles = ", ".join(str(r.get("title")) for r in rows)
            self.add_quality("medium", "SN duplicate contract number", "sn", num,
                             f"Contract number {num} appears on {len(rows)} ServiceNow rows: {titles}.",
                             "Open the contract in ServiceNow and retire or renumber the duplicate record.",
                             entity=ent_of(rows[0]))
        for s in sn:
            if _yes(s.get("vendor_blank")):
                self.add_quality("low", "SN blank vendor", "sn", s.get("number"),
                                 f"{s.get('number')} ({s.get('title')}) has no vendor in ServiceNow.",
                                 "Set the vendor on the ServiceNow contract record.", entity=ent_of(s))
        for s in sn:
            if str(s.get("state_now") or "").startswith("Ended"):
                self.add_quality("medium", "SN snapshot stale", "sn", s.get("number"),
                                 f"{s.get('number')} ({s.get('title')}) is In Effect in the {self.as_of.get('sn') or '?'} export but ended {s.get('ends')}.",
                                 "Update the contract state in ServiceNow or re-export after the renewal is recorded.",
                                 entity=ent_of(s))

        # Seat licensing: live Entra counts well below the counts entered by hand or the invoiced seats
        rc = self.seat_reconcile()
        if rc and rc["gap"]:
            con = rc["console"]
            self.add_quality(
                "high", "Seat counts disagree", SEAT_DATASET, SEAT_NOTE_KEY,
                f"The Entra groups list {rc['live_standard']:,} Standard and {rc['live_premium']:,} Premium seats; "
                + (f"the counts entered by hand showed {con['standard']:,.0f} and {con['premium']:,.0f} on {con['date']}; " if con else "")
                + f"{rc['invoiced_standard']:,.0f} Standard and {rc['invoiced_premium']:,.0f} Premium are invoiced.",
                "Check that the export flow lists every member, including people in nested groups (transitive "
                "members, with paging on), before relying on the live spend figures.",
                entity_id=SEAT_NOTE_KEY, entity_name=self.seat_cost()["product_name"])

        # Renewals sheet
        ren = _rows(self.ds, "renewals")
        for r in ren:
            e = ent_of(r)
            open_ = _yes(r.get("open"))
            dte = self.days_to(r.get("end_date"))
            if open_ and _blank(r.get("service_owner")):
                self.add_quality("medium", "No service owner", "renewals", r.get("title"),
                                 f"{r.get('title')} is open with no service owner.",
                                 "Record the service owner on the sheet so the renewal has a decision maker.", entity=e)
            req_on = r.get("po_issued") == "REQ in Progress"
            if req_on and dte is not None and dte < 0:
                self.add_quality("medium", "REQ in progress past term end", "renewals", r.get("title"),
                                 f"{r.get('title')}: the term ended {r.get('end_date')} ({-dte} days ago) and the REQ is still "
                                 "in approvals, so no PO has been issued.",
                                 "Chase the approval, and ask the vendor to keep service running until the PO arrives.", entity=e)
            if _yes(r.get("notice_required")) and _blank(r.get("notice_by")):
                # a REQ row is decided for this term, so the gap is low (like a closed row), not dropped
                self.add_quality("high" if open_ and not req_on else "low", "Notice date missing", "renewals", r.get("title"),
                                 f"{r.get('title')} says notice is required but has no notice-by date.",
                                 "Read the contract for the notice window and fill Non-renewal Notice By.", entity=e)
            if open_ and str(r.get("fy_qtr_due") or "").startswith(self.cur_fy_label) and _num(r.get("fy_dollars")) is None:
                self.add_quality("medium", "No FY $ figure", "renewals", r.get("title"),
                                 f"{r.get('title')} is due {r.get('fy_qtr_due')} with no FY $ on the sheet.",
                                 f"Enter the expected {self.cur_fy_label} dollars (quote or last paid) so the spend view is complete.",
                                 entity=e)
            self._check_sheet_vs_paper(r, e)
        sn_keys = {s.get("title_key") for s in sn}
        ren_keys = {r.get("title_key") for r in ren}
        if sn and ren:
            for r in ren:
                if r.get("title_key") not in sn_keys and not any(s.get("entity_id") == r.get("entity_id") for s in sn):
                    self.add_quality("low", "Sheet title not in ServiceNow", "renewals", r.get("title"),
                                     f"Sheet title '{r.get('title')}' has no ServiceNow contract with the same title.",
                                     "Create or rename the ServiceNow contract so titles match.", entity=ent_of(r))
            for s in sn:
                if s.get("title_key") not in ren_keys and not s.get("entity_id"):
                    self.add_quality("low", "ServiceNow title not on sheet", "sn", s.get("number"),
                                     f"ServiceNow contract {s.get('number')} '{s.get('title')}' has no row on the renewals sheet.",
                                     "Add the title to the sheet or mark the contract retired in ServiceNow.")

        # Contract matrix
        for a in _rows(self.ds, "matrix.agreements"):
            te = _iso(a.get("term_end"))
            if a.get("status") == "Executed" and te and te < today:
                self.add_quality("low", "Matrix status not rolled", "matrix.agreements", a.get("agreement_id"),
                                 f"{a.get('vendor')} {a.get('agreement_id')} is Executed but its term ended {te}.",
                                 "Build the contract matrix again from the folder so the status rolls to Expired.", entity=ent_of(a))
        for d in _rows(self.ds, "matrix.deadlines"):
            dd = _iso(d.get("date"))
            if d.get("status") == "Open" and dd and dd < today:
                sev = "high" if (d.get("deadline_type") or "").lower() in ("non-renewal notice", "po cut") else "medium"
                self.add_quality(sev, "Matrix deadline passed", "matrix.deadlines", f"{d.get('agreement_id')}|{dd}",
                                 f"{d.get('title') or d.get('vendor')}: {d.get('deadline_type')} dated {dd} is still Open in the matrix.",
                                 "Confirm what happened and mark the deadline Done, or act on it now.", entity=ent_of(d))
        for t in _rows(self.ds, "matrix.titles"):
            if _yes(t.get("third_party")):
                continue
            dte = self.days_to(t.get("term_end"))
            if dte is not None and 0 <= dte <= self.runway_days and not (t.get("live_quotes") or []):
                self.add_quality("medium", "No live quote", "matrix.titles", t.get("title"),
                                 f"{t.get('title')} ({t.get('vendor')}) ends {t.get('term_end')} ({dte} days) with no live quote in the matrix.",
                                 "Request a renewal quote from the vendor and drop it in the vendor folder.", entity=ent_of(t))

        # Briefs
        for b in _rows(self.ds, "briefs"):
            n = int(_num(b.get("files_newer_than_brief")) or 0)
            if n > 0:
                self.add_quality("medium" if n >= 3 else "low", "Folder changed since brief", "briefs", b.get("vendor"),
                                 f"{b.get('vendor')}: {n} file(s) in the folder are newer than the {b.get('as_of')} brief.",
                                 "Write the brief again from the folder so it covers the new files.", entity=ent_of(b))

        # Knowledge notes
        for k in _rows(self.ds, "knowledge.titles"):
            if k.get("is_aggregate") is True:
                continue
            e = ent_of(k)
            if _yes(k.get("all_heading_deadlines_past")) or _yes(k.get("confirm_outcome")):
                name = k.get("title_clean") or k.get("title")
                rec = _iso(k.get("last_recorded"))
                hd = sorted({_iso(h.get("iso")) for h in (k.get("heading_dates") or []) if isinstance(h, dict) and _iso(h.get("iso"))})
                past = [d for d in hd if d < today]
                past_deadlines = sorted({_iso(h.get("iso")) for h in (k.get("heading_dates") or []) if isinstance(h, dict)
                                         and h.get("kind") == "deadline" and _iso(h.get("iso")) and _iso(h.get("iso")) < today})
                past_after = [d for d in past if not rec or d > rec]
                ahead = [d for d in hd if d >= today]
                recorded = f"recorded {rec}" if rec else "with no recorded date"
                if _yes(k.get("all_heading_deadlines_past")):
                    shown = past_deadlines or past or hd
                    msg = (f"{name}: all heading deadline(s) have passed ({', '.join(shown) or 'no date parsed'}); "
                           f"the notes ({recorded}) predate the outcome.")
                    other = [x for x in past if x not in shown]
                    if other:
                        msg += f" Other past dates mentioned: {', '.join(other)}."
                    if ahead:
                        msg += f" Later non-deadline date(s) still ahead: {', '.join(ahead)}."
                elif past_after:
                    msg = (f"{name}: heading date(s) {', '.join(past_after)} passed after the notes were {recorded}"
                           + (f"; {', '.join(ahead)} still ahead." if ahead else "."))
                elif past:
                    msg = (f"{name}: heading date(s) {', '.join(past)} have passed; the notes ({recorded}) may already cover them"
                           + (f"; {', '.join(ahead)} still ahead." if ahead else "."))
                else:
                    msg = (f"{name}: the notes ({recorded}) ask to confirm the outcome; no heading date has passed yet"
                           + (f" ({', '.join(ahead)} ahead)." if ahead else "."))
                self.add_quality("medium", "Confirm outcome", "knowledge.titles", k.get("title"), msg,
                                 "Confirm the outcome with the owner and record it in the transfer notes.", entity=e)
            markers = k.get("markers") if isinstance(k.get("markers"), dict) else {}
            if k.get("confidence") == "Conflict" or (markers.get("conflict") or 0) > 0:
                self.add_quality("medium", "Knowledge conflict", "knowledge.titles", k.get("title"),
                                 f"{k.get('title_clean') or k.get('title')}: the transfer notes carry a conflict marker (confidence {k.get('confidence')}).",
                                 "Resolve the conflicting figures against the contract in the vendor folder.", entity=e)

        # Seat licensing: the projection against the PO's not-to-exceed amount
        # computed here (not in build_summary) so the quality_high KPI counts it
        cp = self.seat_projection()
        if cp and cp["projection"] is not None and cp["cost"]["nte"] > 0 and cp["projection"] > cp["cost"]["nte"]:
            self.add_quality("high", "Seat projection over NTE", "portfolio_summary", "projection",
                             f"{cp['cost']['product_name']} projection to {cp['cost']['term_end']} is {_fmt_money(cp['projection'])}, over the "
                             f"{_fmt_money(cp['cost']['nte'])} NTE (change-order trigger {_fmt_money(cp['cost']['change_order_trigger'])}).",
                             "Raise the change order or trim seats before the spend crosses the NTE.", as_of=cp["as_of"])

        # Entities
        for e in self.entities:
            bad = e.get("notice_by_after_term_end")
            ends = ", ".join(f"{lbl} {d}" for lbl, d in (("sheet end", e.get("end_date")), ("matrix term end", e.get("matrix_term_end")),
                                                          ("brief tracker end", e.get("brief_tracker_end"))) if d)
            if bad:
                used = (f"The dashboard uses {e.get('notice_by')} from {str(e.get('notice_by_source') or '').split(' (')[0]}."
                        if e.get("notice_by") != bad else "No other source gives a notice date, so the sheet date is shown with a warning.")
                self.add_quality("high" if _yes(e.get("open")) else "medium", "Sheet notice date after term end", "renewals", e["name"],
                                 f"{e['name']}: Non-renewal Notice By {bad} on the sheet falls after the term end ({ends}). {used}",
                                 "Correct Non-renewal Notice By on the renewals tracker from the contract.", entity=e)
            elif (e.get("notice_by") and e.get("end_date") and e.get("term_end_source") == "Renewals sheet"
                  and e["notice_by"] > e["end_date"]):
                later = [d for d in (e.get("matrix_term_end"), e.get("brief_tracker_end")) if d and d >= e["notice_by"]]
                self.add_quality("low", "Sheet end date stale", "renewals", e["name"],
                                 f"{e['name']}: notice-by {e['notice_by']} ({e.get('notice_by_source')}) falls after the sheet end date "
                                 f"{e['end_date']}" + (f"; the contract runs to {max(later)}, so the tracker end date looks stale." if later else "."),
                                 "Update End Date on the renewals tracker to the current term.", entity=e)
            dte = self.days_to(e.get("end_date"))
            if (e.get("vendor_folder") and e.get("folder_has_executed_paper") == "No" and _yes(e.get("open"))
                    and dte is not None and 0 <= dte <= 180):
                self.add_quality("medium", "No executed contract in folder", "vendors", e.get("vendor_folder"),
                                 f"{e['name']} ends {e.get('end_date')} ({dte} days) and folder '{e.get('vendor_folder')}' holds no executed contract.",
                                 "Locate the signed agreement and file it in the vendor folder.", entity=e)

        # Vendor folders
        groups: dict[str, list[str]] = {}
        junk: list[str] = []
        for v in _rows(self.ds, "vendors"):
            if v.get("duplicate_group"):
                groups.setdefault(str(v.get("duplicate_group")), []).append(v.get("folder"))
            if v.get("kind") == "junk":
                junk.append(v.get("folder"))
        for g, folders in sorted(groups.items()):
            if len(folders) < 2:
                continue
            self.add_quality("low", "Duplicate vendor folders", "vendors", g,
                             f"Folders {', '.join(folders)} look like the same vendor ({g}).",
                             "Merge the folders and keep one canonical vendor folder.")
        if junk:
            self.add_quality("low", "Junk folders", "vendors", "junk",
                             f"{len(junk)} junk folder(s) in the vendor library: {', '.join(junk)}.",
                             "Delete the empty 'New folder' entries or move their contents to the right vendor.")

        # events passed since the source as_of (visible on Today; keep one aggregate finding)
        n_confirm = sum(1 for ev in events if ev["date"] < today and (ev.get("as_of") or "") <= ev["date"] and ev.get("status") != "Done")
        if n_confirm:
            self.add_quality("medium", "Events to confirm", "events", "confirm",
                             f"{n_confirm} dated obligation(s) passed after their source was last updated; outcome unknown.",
                             "Work the Today view's 'passed, confirm' list and leave a note on each.")

        self._file_review_quality()
        return self.quality

    def _file_review_quality(self) -> None:
        """Hygiene findings from folder reviews: paper that disagrees, newer paper, blanks paper fills, matrix gaps
        answered, and untracked contracts that may be live. Every message names the file and the collection."""
        field_names = {"end_date": "term end", "start_date": "term start", "annual_amount": "annual amount", "po": "PO",
                       "reseller": "reseller", "auto_renew": "auto-renew", "notice": "notice terms", "vendor": "vendor",
                       "scope": "scope", "knowledge_claim": "knowledge-note claim"}
        for c in _rows(self.ds, "files.checks"):
            v = str(c.get("verdict") or "")
            if v not in ("contradicts", "newer_info", "fills_gap"):
                continue
            e = self.by_id.get(c.get("entity_id") or "")
            fld = field_names.get(str(c.get("field") or ""), str(c.get("field") or "a field"))
            where = f"{c.get('file_name') or 'a document'} ({c.get('collection_label') or 'vendor files'})"
            name = (e or {}).get("name") or c.get("entity_hint") or "A title"
            if v == "contradicts":
                dte = self.days_to((e or {}).get("end_date"))
                soon = e is not None and _yes(e.get("open")) and dte is not None and dte <= self.runway_days
                sev = "high" if soon and c.get("field") in ("end_date", "annual_amount") else "medium"
                self.add_quality(sev, "Vendor files disagree with the tracker", "files.checks", c.get("rid"),
                                 f"{name}: {fld} is {c.get('dashboard_value')} here, {c.get('ext_value')} in {where}.",
                                 "Open the document, decide which is right, and fix the sheet, ServiceNow or the matrix.",
                                 entity=e, as_of=c.get("as_of"))
            elif v == "newer_info":
                self.add_quality("medium", "Newer contract terms in vendor files", "files.checks", c.get("rid"),
                                 f"{name}: {where} shows a later {fld}: {c.get('ext_value')} (dashboard: {c.get('dashboard_value')}).",
                                 "Confirm the newer term and update the sheet and ServiceNow.", entity=e, as_of=c.get("as_of"))
            else:
                self.add_quality("low", "Vendor files fill a blank", "files.checks", c.get("rid"),
                                 f"{name}: {fld} is blank here; {where} says {c.get('ext_value')}.",
                                 "Copy the value onto the sheet or into the matrix if it still holds.", entity=e,
                                 as_of=c.get("as_of"))
        for g in _rows(self.ds, "files.gaps"):
            e = self.by_id.get(g.get("entity_id") or "")
            self.add_quality("low", "Matrix gap answered in vendor files", "files.gaps", g.get("rid"),
                             f"{g.get('agreement_id')}: {g.get('gap')} Answer: {g.get('resolution')} "
                             f"({g.get('file_name')}, {g.get('collection_label')}).",
                             "Record the answer in the contract matrix and close the gap.", entity=e, as_of=g.get("as_of"))
        reported: set[str] = set()
        for a in _rows(self.ds, "files.additions"):
            e = self.by_id.get(a.get("entity_id") or "")
            if a.get("live") != "Yes" or e is None or e.get("kind") != "untracked" or e["id"] in reported:
                continue
            reported.add(e["id"])
            end = e.get("end_date")
            money = f", {_fmt_money(e.get('annual_current'))} a year" if e.get("annual_current") else ""
            self.add_quality("medium", "Contract not on the tracker", "files.additions", a.get("rid"),
                             f"{e['name']} ({a.get('vendor') or 'vendor unknown'}) is not on the renewals tracker; "
                             f"the {a.get('collection_label')} folder shows a term {('ending ' + end) if end else 'with no end date'}{money}.",
                             "Confirm it is still in use; if so add it to the renewals sheet and ServiceNow, if not note that it ended.",
                             entity=e, as_of=a.get("as_of"))

    # ------------------------------------------------------------ seat licensing cost projection
    def seat_cost_configured(self) -> bool:
        """True when dashboard.json carries a "seat_cost" block; without one no cost row is produced."""
        cfg = self.config.get("seat_cost")
        return isinstance(cfg, dict) and bool(cfg)

    def seat_cost(self) -> dict:
        """SEAT_COST_DEFAULTS overlaid with dashboard.json "seat_cost" (bad values keep the default). When no
        change_order_trigger is given it is CHANGE_ORDER_SHARE of the nte."""
        cfg = self.config.get("seat_cost") if isinstance(self.config.get("seat_cost"), dict) else {}
        out: dict[str, Any] = {}
        for k, dv in SEAT_COST_DEFAULTS.items():
            v = cfg.get(k, dv)
            if k in SEAT_TEXT_KEYS:
                out[k] = v.strip() if isinstance(v, str) and v.strip() else dv
            elif k in SEAT_DATE_KEYS:
                v = util.fy_date_token(v, self.today_iso)   # "{FY_START}" / "{FY_END}" follow the current fiscal year
                out[k] = _iso(v) if _date(v) else dv
            else:
                n = _num(v)
                out[k] = float(n) if n is not None else float(dv)
        if not out["change_order_trigger"] and out["nte"]:
            out["change_order_trigger"] = round(out["nte"] * CHANGE_ORDER_SHARE, 2)
        return out

    def seat_entries(self) -> list[dict]:
        """Seat counts entered on the Seats view (annotations item "ai:seats", list "entries"), oldest first."""
        items = self.annotations.get("items") if isinstance(self.annotations.get("items"), dict) else {}
        item = items.get(SEAT_NOTE_KEY) if isinstance(items.get(SEAT_NOTE_KEY), dict) else {}
        out = []
        for en in item.get("entries") or []:
            if not isinstance(en, dict) or not _iso(en.get("date")):
                continue
            row = {"date": _iso(en.get("date"))}
            for k in ("primary_standard", "primary_premium", "regulated_standard", "regulated_premium", "invoiced_to_date"):
                row[k] = _num(en.get(k))
            row["note"] = en.get("note")
            out.append(row)
        out.sort(key=lambda r: r["date"])
        return out

    def seat_live_counts(self) -> dict | None:
        """Seat counts from the Entra group export (dataset ai_seats): every license row is a billed seat,
        including seats held by disabled accounts and second licenses. None when the export is not loaded."""
        rows = _rows(self.ds, SEAT_DATASET)
        if not rows:
            return None
        cnt = lambda t, l: sum(1 for r in rows if r.get("tenant") == t and r.get("license") == l)  # noqa: E731
        return {
            "date": self.as_of.get(SEAT_DATASET) or self.today_iso,
            "primary_standard": cnt("Primary", "Standard"), "primary_premium": cnt("Primary", "Premium"),
            "regulated_standard": cnt("Regulated", "Standard"), "regulated_premium": cnt("Regulated", "Premium"),
            "invoiced_to_date": None,
            "disabled": sum(1 for r in rows if r.get("account") == "Disabled"),
            "disabled_standard": sum(1 for r in rows if r.get("account") == "Disabled" and r.get("license") == "Standard"),
            "disabled_premium": sum(1 for r in rows if r.get("account") == "Disabled" and r.get("license") == "Premium"),
            "two_licenses": sum(1 for r in rows if r.get("also_other_license") == "Yes" and r.get("license") == "Standard"),
            "source": "Entra groups",
        }

    def seat_reconcile(self) -> dict | None:
        """Live Entra seat counts next to the latest counts entered by hand and the invoiced seats.
        None without live counts. gap is True when live Standard or Premium is more than 5 percent below either."""
        live = self.seat_live_counts()
        if not live:
            return None
        c = self.seat_cost()
        entries = self.seat_entries()
        con = entries[-1] if entries else None
        ls = live["primary_standard"] + live["regulated_standard"]
        lp = live["primary_premium"] + live["regulated_premium"]
        out = {"live_standard": ls, "live_premium": lp, "invoiced_standard": c["invoiced_standard"],
               "invoiced_premium": c["invoiced_premium"], "console": None}
        checks = [(ls, c["invoiced_standard"]), (lp, c["invoiced_premium"])]
        if con:
            cs = (con.get("primary_standard") or 0) + (con.get("regulated_standard") or 0)
            cp = (con.get("primary_premium") or 0) + (con.get("regulated_premium") or 0)
            out["console"] = {"date": con["date"], "standard": cs, "premium": cp}
            checks += [(ls, cs), (lp, cp)]
        out["gap"] = any(ref and live_n < ref * 0.95 for live_n, ref in checks)
        # committed floor: invoiced seats are prepaid to the term end, so billing is at least the invoiced count
        out["floor_monthly"] = round(max(ls, c["invoiced_standard"]) * c["standard_rate"] + max(lp, c["invoiced_premium"]) * c["premium_rate"], 2)
        return out

    def seat_projection(self) -> dict | None:
        """Seat counts and, when the terms are configured, the spend projection to the term end, from the live Entra
        seat counts (else the latest counts entered by hand). None when neither exists.

        projection = invoiced to date + (Standard seats beyond those invoiced x standard_rate
                     + Premium seats beyond those invoiced x premium_rate) x months from the count date to term end
                     + extra_usage
        Added seats are billed upfront to the term end, prorated from the day they are added. Without a term end
        (or without a "seat_cost" block) projection, headroom and headroom_trigger are None.
        """
        if hasattr(self, "_seat_proj"):
            return self._seat_proj
        self._seat_proj = None
        live = self.seat_live_counts()
        entries = self.seat_entries()
        if not live and not entries:
            return None
        en = live or dict(entries[-1], source="entered on the Seats view")
        c = self.seat_cost()
        priced = self.seat_cost_configured()
        ps, pp = en["primary_standard"] or 0, en["primary_premium"] or 0
        rs, rp = en["regulated_standard"] or 0, en["regulated_premium"] or 0
        standard, premium = ps + rs, pp + rp
        invoiced = en["invoiced_to_date"] if en["invoiced_to_date"] is not None else c["invoiced_to_date"]
        run_rate = round(standard * c["standard_rate"] + premium * c["premium_rate"], 2)
        new_std = max(0.0, standard - c["invoiced_standard"])
        new_prem = max(0.0, premium - c["invoiced_premium"])
        d0, e = _date(en["date"]), _date(c["term_end"])
        days = max(0, (e - d0).days + 1) if d0 and e else 0
        months = round(days / DAYS_PER_MONTH, 4)
        projection = None
        if priced and e:
            projection = round(invoiced + (new_std * c["standard_rate"] + new_prem * c["premium_rate"]) * months + c["extra_usage"], 2)
        capped = projection is not None and c["nte"] > 0
        self._seat_proj = {
            "cost": c, "priced": priced, "as_of": en["date"], "seats": standard + premium, "standard": standard,
            "premium": premium, "primary": ps + pp, "regulated": rs + rp, "invoiced": invoiced,
            "new_standard": new_std, "new_premium": new_prem,
            "run_rate": run_rate, "days": days, "months": months, "projection": projection, "source": en.get("source"),
            "disabled": en.get("disabled"), "two_licenses": en.get("two_licenses"),
            "run_rate_proposed": (round(standard * c["standard_rate_proposed"] + premium * c["premium_rate"], 2)
                                  if c["standard_rate_proposed"] else None),
            "headroom": round(c["nte"] - projection, 2) if capped else None,
            "headroom_trigger": round(c["change_order_trigger"] - projection, 2) if capped else None,
        }
        return self._seat_proj

    # ------------------------------------------------------------ 11b. price history (biggest movers)
    def build_price_history(self) -> list[dict]:
        """One record per title: its annual price by fiscal year, from the most reliable source for each year.

        Order of preference per fiscal year (the year that holds most of the term; see fiscal_year_start_month):
          1. documented price (price review: executed order form, renewal, signed quote, invoice) and the contract
             matrix's paid years (executed contracts); the same from the archived vendor folders ranks just below
          2. a correction the price review made to the tracker's Previous $ or FY $
          3. an executed document with an annual amount from the vendor folder reviews
          4. a quote or unsigned document from the price review
          5. the tracker's FY $ (current year), unless the review found it wrong (its Previous $ column is not used)
          6. ServiceNow child contracts: yearly rate in effect at mid-year, central contracts summed
        """
        fy_start = self.fy_start

        def fy_of(iso: Any) -> int | None:
            d = _date(_iso(iso))
            if d is None:
                return None
            return d.year + 1 if (fy_start > 1 and d.month >= fy_start) else d.year

        def fy_term(start: Any, end: Any = None) -> int | None:
            """The fiscal year holding most of a term: the year of its midpoint (start alone when no end)."""
            a, b = _date(_iso(start)), _date(_iso(end))
            if a and b and b > a:
                return fy_of((a + (b - a) / 2).isoformat())
            return fy_of(start)

        cur_fy = fy_of(self.today_iso) or self.today.year
        pts: dict[str, dict[int, dict]] = {}

        def put(eid: Any, fy: int | None, amount: Any, rank: int, source: str, basis: str | None = None,
                path: Any = None, executed: Any = None) -> None:
            v = _num(amount)
            if not eid or fy is None or v is None or v <= 0:
                return
            slot = pts.setdefault(str(eid), {})
            old = slot.get(fy)
            if old is None or rank < old["rank"]:
                slot[fy] = {"fy": fy, "amount": round(v, 2), "rank": rank, "source": source, "basis": self.text(basis),
                            "path": path, "executed": executed}

        checks = {str(t.get("entity_id")): t for t in _rows(self.ds, "prices") if t.get("entity_id")}
        older = [dict(q, _archive=True) for q in _rows(self.ds, "prices_archive.points")]
        for q in _rows(self.ds, "prices.points") + older:
            raw_ex = q.get("executed")  # the register may say "yes" / "no" or true / false
            ex = "yes" if raw_ex is True else "no" if raw_ex is False else str(raw_ex or "").lower()
            fy = fy_term(q.get("period_start"), q.get("period_end"))
            if fy is None:
                n = _num(str(q.get("fiscal_year") or "").upper().replace("FY", "") or None)
                fy = int(2000 + n) if n is not None and n < 100 else (int(n) if n else None)
            put(q.get("entity_id"), fy, q.get("annual_amount"), (1 if ex == "yes" else 4) + (0.1 if q.get("_archive") else 0),
                "Archived vendor folders" if q.get("_archive") else "Vendor documentation", q.get("basis"), q.get("path"), ex or None)
        for ph in _rows(self.ds, "matrix.paid_history"):
            if _yes(ph.get("is_option")) or _yes(ph.get("third_party")) or str(ph.get("counts_as_paid_year") or "Yes") == "No":
                continue
            put(ph.get("entity_id"), fy_term(ph.get("period_start"), ph.get("period_end")), ph.get("annual_total"), 1, "Contract matrix",
                f"{ph.get('agreement_id')} {ph.get('term_label') or ''}".strip(), None, "yes")
        for d in _rows(self.ds, "files.documents"):
            if str(d.get("executed") or "").lower() == "yes" and d.get("doc_type") not in ("quote", "email", "invoice/PO"):
                put(d.get("entity_id"), fy_term(d.get("start_date"), d.get("end_date") if d.get("start_date") and d.get("end_date")
                    and (_date(d.get("end_date")) - _date(d.get("start_date"))).days <= 400 else None), d.get("annual_amount"), 3,
                    "Vendor folder review",
                    d.get("amount_basis") or d.get("title"), d.get("path"), "yes")
        # ServiceNow: the yearly rate in effect at the middle of each fiscal year, summed over the title's central
        # contracts running that day. It fills the earlier years the tracker has no figure for; where the tracker
        # has one, the tracker wins (the Spend view sets the two side by side).
        sn_rate: dict[tuple, list] = {}
        for k in getattr(self, "sn_spend_rows", []) or []:
            if not str(k.get("stream") or "").startswith("Central") or not k.get("monthly") or not k.get("entity_id"):
                continue
            a, b = _date(k.get("starts")), _date(k.get("ends"))
            if not a or not b:
                continue
            for fy in range(fy_of(k["starts"]) or 0, (fy_of(k["ends"]) or 0) + 1):
                # six months into the fiscal year (a July start: 1 January; a January start: 1 July)
                mid = _dt.date(fy - 1 if 1 < fy_start <= 6 else fy, (fy_start + 5) % 12 + 1, 1)
                if fy <= cur_fy and a <= mid <= b:
                    sn_rate.setdefault((k["entity_id"], fy), []).append(k)
        for (eid, fy), ks in sn_rate.items():
            put(eid, fy, sum(k["monthly"] * 12 for k in ks), 6, "ServiceNow",
                "; ".join(f"{k.get('number')} {k.get('starts')} to {k.get('ends')}" for k in ks[:4]))
        for r in _rows(self.ds, "renewals"):
            eid = r.get("entity_id")
            if not eid:
                continue
            chk = checks.get(str(eid)) or {}
            for col, fy, check_key, corr_key in (("previous_dollars", cur_fy - 1, "previous_check", "corrected_previous"),
                                                ("fy_dollars", cur_fy, "current_check", "corrected_current")):
                verdict = str(chk.get(check_key) or "")
                if _num(chk.get(corr_key)) is not None:
                    put(eid, fy, chk.get(corr_key), 2, "Corrected from vendor documentation", chk.get("scope_note"))
                if col == "previous_dollars":
                    continue  # now ServiceNow spend, added above from the child contracts
                if verdict not in ("wrong", "not like-for-like"):
                    put(eid, fy, r.get(col), 5, "Renewals tracker", col.replace("_", " "))
        out = []
        for eid, years in pts.items():
            e = self.by_id.get(eid)
            if e is None or len(years) < 2:
                continue
            series = [years[k] for k in sorted(years)]
            chk = checks.get(eid) or {}
            out.append({
                "id": f"ph:{eid}", "entity_id": eid, "name": e.get("name"), "vendor": e.get("vendor"),
                "vendor_group": _vendor_group(e, self.resellers, self.card_labels),
                "points": [{k: v for k, v in pt.items() if k != "rank"} for pt in series],
                "first_fy": series[0]["fy"], "last_fy": series[-1]["fy"], "current_fy": cur_fy,
                "tracker_checked": chk.get("previous_check") or chk.get("current_check"),
                "scope_note": self.text(chk.get("scope_note")), "annotation_key": eid, "as_of": self.today_iso,
            })
        out.sort(key=lambda r: r["name"] or "")
        return out

    # ------------------------------------------------------------ 11b. ServiceNow spend (child contracts)
    SN_STOP = {"software", "license", "licenses", "licensing", "subscription", "subscriptions", "enterprise", "platform",
               "the", "and", "for", "of", "inc", "llc", "services", "service", "support", "maintenance", "renewal",
               "edition", "suite", "annual", "parent", "retired", "includes", "including", "with",
               "sw"}

    def apply_previous(self) -> None:
        """Previous $ per tracker row: the tracker's own column as it stands (the tracker sync keeps it equal to
        ServiceNow's spend for last fiscal year; a figure you edited stays), else ServiceNow's figure. It stands in for
        FY $ while that column is blank. previous_source says which: "ServiceNow" when they agree or the tracker cell is
        blank, "Tracker" when the tracker differs."""
        prev_fy = self.cur_fy - 1
        for r in _rows(self.ds, "renewals"):
            sn, tr = _num(r.get("sn_prev_fy_spend")), _num(r.get("tracker_previous"))
            shown = tr if tr is not None else sn
            r["previous_dollars"] = shown
            r["previous_source"] = None if shown is None else (
                "ServiceNow" if sn is not None and (tr is None or abs(tr - sn) < 1) else "Tracker")
            e = self.by_id.get(r.get("entity_id") or "")
            if e is not None:
                e["annual_previous"] = shown
                e["previous_source"] = r["previous_source"]
            if r.get("fy_dollars") is None and shown:
                r["fy_dollars_est"] = shown
                r["fy_dollars_basis"] = (f"ServiceNow FY{prev_fy % 100:02d} (estimate)" if r["previous_source"] == "ServiceNow"
                                         else "Previous $ (estimate)")

    def apply_contract_terms(self) -> None:
        """Start date of the term and the whole contract's value per tracker row, from the title's ServiceNow parent
        contract (the parent spans the whole term; its yearly children carry the cost). Runs after build_sn_spend.

        term_start: the parent's start when the parent ends with the row's term (within 60 days); else the tracker's
        Start. contract_total: the cost of the central child contracts whose term falls, by its midpoint, inside the
        parent's dates (separate purchases, possible duplicates, and years of an earlier agreement that began before
        the parent are left out); when none does, the cost recorded on the parent itself, if any. A title with no parent
        sums its central children inside the tracker's dates. *_note is a hover note and *_sub a short line shown under
        the value, for the rows that need one (partial years, an earlier term, no parent)."""
        def day(d: _dt.date) -> str:
            return f"{d:%b} {d.day}, {d.year}"

        parents: dict[str, list[dict]] = {}
        for s in _rows(self.ds, "sn"):
            if s.get("entity_id") and _date(s.get("starts")) and _date(s.get("ends")):
                parents.setdefault(s["entity_id"], []).append(s)
        kids: dict[str, list[dict]] = {}
        for k in getattr(self, "sn_spend_rows", None) or []:
            if k.get("entity_id") and k.get("cost") and k.get("stream") in (
                    "Central", "Central (line item)", "Central (earlier agreement)"):
                kids.setdefault(k["entity_id"], []).append(k)
        # the cost ServiceNow records on a parent itself (the "sn" dataset carries none; sn_children has it)
        parent_cost: dict[tuple, float] = {}
        for k in _rows(self.ds, "sn_children"):
            if k.get("is_parent") == "Yes" and (_num(k.get("cost")) or 0) > 0:
                parent_cost[(k.get("number"), k.get("starts"))] = _num(k.get("cost"))

        def plural(n: int, word: str) -> str:
            return f"{n} {word}{'s' if n != 1 else ''}"

        for r in _rows(self.ds, "renewals"):
            eid = r.get("entity_id")
            e = self.by_id.get(eid or "") or {}
            row_end = _date(r.get("end_date"))
            tr_start = _iso(r.get("start_date"))
            ps = parents.get(eid or "", [])
            # several parents can carry the title (an old term and the current one): take the one ending with the row
            p = min(ps, key=lambda s: (abs((_date(s["ends"]) - row_end).days) if row_end else 0,
                                       0 if s.get("number") == e.get("sn_number") else 1)) if ps else None
            r["term_start"] = r["term_start_note"] = r["term_start_sub"] = None
            r["contract_total"] = r["contract_total_note"] = r["contract_total_sub"] = None
            r["contract_number"] = p.get("number") if p else None
            if p is None:
                r["term_start"] = tr_start
                if tr_start:
                    r["term_start_sub"] = "from tracker"
                    r["term_start_note"] = "No ServiceNow parent contract matches this title, so this is the tracker's Start."
                r["contract_total_sub"] = "no SN parent"
                r["contract_total_note"] = "No ServiceNow parent contract matches this title."
                ta = _date(tr_start)
                own = []
                for k in kids.get(eid or "", []) if ta and row_end else []:
                    ka, kb = _date(k.get("starts")), _date(k.get("ends"))
                    if ka and kb and ta <= ka + (kb - ka) / 2 <= row_end:
                        own.append(float(k["cost"]))
                if own:
                    r["contract_total"] = round(sum(own), 2)
                    r["contract_total_note"] = (f"No ServiceNow parent contract matches this title, so this is the sum of "
                                                f"{plural(len(own), 'contract')} in ServiceNow inside the tracker's dates "
                                                f"({day(ta)} to {day(row_end)}).")
                    if e:
                        e["contract_total"] = r["contract_total"]
                continue
            a, b = _date(p["starts"]), _date(p["ends"])
            span = f"{p.get('number')} ({day(a)} to {day(b)})"
            this_term = row_end is None or abs((b - row_end).days) <= 60
            if this_term:
                r["term_start"] = p["starts"]
                if tr_start and tr_start != p["starts"]:
                    r["term_start_note"] = f"From ServiceNow parent {span}. The tracker's Start is {day(_date(tr_start))}."
            else:
                other = "earlier term" if b < row_end else "later term"
                r["term_start"] = tr_start or p["starts"]
                r["term_start_sub"] = "from tracker" if tr_start else other
                r["term_start_note"] = (f"ServiceNow parent {span} ends {abs((b - row_end).days)} days "
                                        f"{'before' if b < row_end else 'after'} this term's end ({day(row_end)}), so "
                                        + ("this is the tracker's Start." if tr_start else f"it may be an {other}."))
            inside, before, across, draft = [], [], [], []
            for k in kids.get(eid or "", []):
                ka, kb = _date(k.get("starts")), _date(k.get("ends"))
                if not (ka and kb):
                    continue
                # a year of the line an early renewal replaced, begun before this parent, is not part of its term
                early = k.get("stream") == "Central (earlier agreement)" and ka < a
                if a <= ka + (kb - ka) / 2 <= b and not early:
                    inside.append((ka, kb, float(k["cost"])))
                    if k.get("state") == "Draft":
                        draft.append(float(k["cost"]))
                elif kb < a + _dt.timedelta(days=31):
                    before.append((ka, kb, float(k["cost"])))
                elif (min(kb, b) - max(ka, a)).days > 30:
                    across.append((ka, kb, float(k["cost"])))
            if not inside:
                own = parent_cost.get((p.get("number"), p.get("starts")))
                if own:
                    r["contract_total"] = round(own, 2)
                    r["contract_total_note"] = (f"ServiceNow has no yearly contracts with a cost inside parent {span}, "
                                                f"so this is the cost recorded on the parent itself.")
                else:
                    r["contract_total_sub"] = "no SN costs"
                    r["contract_total_note"] = (f"ServiceNow has no yearly contracts with a cost inside parent {span}"
                                                + (" yet." if this_term else "."))
                    if before:
                        r["contract_total_note"] += (f" Its earlier yearly contracts ({day(min(x[0] for x in before))} to "
                                                     f"{day(max(x[1] for x in before))}) total {_fmt_money(sum(x[2] for x in before))}.")
                    for ka, kb, c in sorted(across)[:2]:
                        r["contract_total_note"] += (f" A contract running {day(ka)} to {day(kb)} ({_fmt_money(c)}) "
                                                     f"overlaps this parent.")
                if not this_term:
                    r["contract_total_sub"] = "earlier term" if b < row_end else "later term"
                    r["contract_total_note"] += f" That parent does not end with this term ({day(row_end)})."
                if e and r["contract_total"] is not None:
                    e["contract_total"] = r["contract_total"]
                continue
            total = round(sum(c for _, _, c in inside), 2)
            # how much of the parent's term the yearly contracts cover (overlapping line items count once)
            covered, run_a, run_b = 0, None, None
            for ka, kb in sorted((max(ka, a), min(kb, b)) for ka, kb, _ in inside):
                if run_b is not None and ka <= run_b + _dt.timedelta(days=1):
                    run_b = max(run_b, kb)
                    continue
                if run_b is not None:
                    covered += (run_b - run_a).days + 1
                run_a, run_b = ka, kb
            covered += (run_b - run_a).days + 1
            term_days = (b - a).days + 1
            years = max(1, round(term_days / 365.25))
            have = max(1, round(covered / 365.25)) if covered < term_days else years
            r["contract_total"] = total
            n = len(inside)
            r["contract_total_note"] = f"Sum of {plural(n, 'contract')} in ServiceNow under parent {span}."
            if covered < 0.9 * term_days and have < years:
                r["contract_total_sub"] = f"{have} of {years} yrs"
                r["contract_total_note"] = (f"ServiceNow has costs for about {have} of the {years} years of parent {span}, "
                                            f"so this total covers only those years.")
            if draft:
                r["contract_total_note"] += (f" Includes {_fmt_money(sum(draft))} for {plural(len(draft), 'contract')} "
                                             f"still in Draft in ServiceNow (not yet in effect).")
            if not this_term:
                r["contract_total_sub"] = "earlier term" if b < row_end else "later term"
                r["contract_total_note"] += f" That parent does not end with this term ({day(row_end)})."
            if e:
                e["contract_total"] = total

    def build_sn_spend(self) -> dict:
        """Fiscal-year spend from the ServiceNow child contracts (dataset sn_children).

        Each child's cost covers its whole term and is split over the fiscal years by days: a fiscal year gets
        cost x the term's days in that year / the term's days (util.fy_split). Children are matched to tracker titles
        by name (vendor agreement helps), then arranged into contract lines: a child that starts near where an earlier one ended continues that line; one
        that runs alongside it starts a new line. The line that reaches the tracker's term end (else the one with the
        most spend this year) is the central agreement; any other line is flagged as possible separate (department)
        spend, and an exact twin of a central child (same dates and cost) as a possible duplicate entry.
        Returns {"sn_spend": per child, "sn_fy_spend": per child per fiscal year, "sn_title_spend": per title}.
        """
        import difflib
        from math import log as _math_log
        from server.loaders.sn_child_contracts import split_title

        kids_all = _rows(self.ds, "sn_children")
        if not kids_all:
            return {"sn_spend": [], "sn_fy_spend": [], "sn_title_spend": []}
        fy_start = self.fy_start

        def fy_of(d: _dt.date) -> int:
            return d.year + 1 if (fy_start > 1 and d.month >= fy_start) else d.year

        cur = fy_of(self.today)

        def compact(x: Any) -> str:
            return re.sub(r"[^a-z0-9]", "", str(x or "").lower())

        def toks(x: Any) -> set:
            return {t for t in _norm_keep(x).split() if t not in self.sn_stop and len(t) > 1}

        def vnorm(v: Any) -> str:
            # a card payment label in a vendor cell is not a vendor
            return "" if util.is_card_purchase(v, self.card_labels) else compact(v)

        # candidate names per tracker title: its name, aliases, and its ServiceNow parent titles (core form plus the
        # qualifier in parentheses: the tracker keeps a department's own contract as its own row, e.g. "(Facilities)")
        ren_by = {r.get("entity_id"): r for r in _rows(self.ds, "renewals") if r.get("entity_id")}
        ents = [e for e in self.entities if e.get("kind") == "renewal"]
        # the qualifier always comes from the tracker title itself; aliases only widen the name match (and score a
        # little lower than the title, so a title that matches exactly wins over another title's alias)
        cands: list[tuple[dict, str, set, str, float]] = []
        vendors: dict[str, set] = {}
        figure: dict[str, float] = {}
        # an alias several titles share (often the bare vendor name, e.g. "Halden") tells them apart from nothing; skip it
        alias_owners: dict[str, set] = {}
        for e in ents:
            for a in [e.get("name")] + list(e.get("aliases") or []):
                if isinstance(a, str) and a.strip():
                    alias_owners.setdefault(compact(split_title(a)[0]), set()).add(e["id"])
        for e in ents:
            own_q = compact(split_title(e.get("name") or "")[1])
            for n in [e.get("name")] + [a for a in (e.get("aliases") or []) if a != e.get("name")]:
                if n != e.get("name") and isinstance(n, str) and len(alias_owners.get(compact(split_title(n)[0]), ())) > 1:
                    continue
                if isinstance(n, str) and n.strip():
                    core, q = split_title(n)[:2]
                    adj = 0.0 if n == e.get("name") else -0.05
                    if compact(core):
                        cands.append((e, compact(core), toks(core), own_q, adj))
                    if q:
                        full = core + " " + q
                        cands.append((e, compact(full), toks(full), own_q, adj - 0.02))
            r = ren_by.get(e["id"]) or {}
            f = _num(r.get("fy_dollars")) or _num(r.get("previous_dollars"))
            if f and f > 0:
                figure[e["id"]] = f
            vendors.setdefault(e["id"], set()).update(x for x in (vnorm(e.get("sn_vendor")), vnorm(e.get("reseller"))) if x)
        for sp in _rows(self.ds, "sn"):
            if sp.get("entity_id") and vnorm(sp.get("vendor")):
                vendors.setdefault(sp["entity_id"], set()).add(vnorm(sp.get("vendor")))

        def score(core_c: str, core_t: set, kc: str, kt: set) -> float:
            if core_c == kc:
                return 1.0
            lo, hi = sorted((len(core_c), len(kc)))
            if lo >= 5 and (core_c in kc or kc in core_c):
                return 0.85 if lo / hi >= 0.5 else 0.75
            sc = len(core_t & kt) / len(core_t | kt) if core_t and kt else 0.0
            # every word of the shorter name appears (allowing a typo in a word of 7+ letters) in the longer one:
            # "Brightwel Insight" ~ "Brightwell", but not "Marlowe" ~ "Marlow Finch"
            short, long_ = sorted((core_t, kt), key=len)
            if short and all(any(w == x or (min(len(w), len(x)) >= 7 and difflib.SequenceMatcher(None, w, x).ratio() >= 0.85) for x in long_)
                             for w in short):
                sc = max(sc, 0.8)
            if short and long_ and len(short) <= len(long_) and all(
                    any(w == x or (min(len(w), len(x)) >= 7 and difflib.SequenceMatcher(None, w, x).ratio() >= 0.85) for w in long_) for x in short):
                sc = max(sc, 0.8)
            if lo >= 6 and difflib.SequenceMatcher(None, core_c, kc).ratio() >= 0.9:
                sc = max(sc, 0.85)
            return sc

        match_cache: dict[tuple, tuple] = {}

        def match(title: str, qualifier: Any, vendor: Any, annual: float | None) -> tuple[dict | None, str]:
            """Best tracker title for a child. Ties (several titles score the same) go to the one whose tracker
            figure is closest to the child's annual cost, when that is within a factor of 2; otherwise unmatched."""
            key = (compact(title), compact(qualifier), vnorm(vendor), round(annual or 0, -2))
            if key in match_cache:
                return match_cache[key]
            cc, cq, vn = key[0], key[1], key[2]
            ct = toks(title)
            best: dict[str, float] = {}
            qual_of: dict[str, str] = {}
            for e, kc, kt, kq, adj in cands:
                sc = max(score(cc, ct, kc, kt), score(cc + cq, ct | toks(qualifier), kc, kt) if cq else 0)
                if sc <= 0:
                    continue
                sc += adj
                qual_of[e["id"]] = kq
                if vn and vn in vendors.get(e["id"], set()):
                    sc += 0.15
                # a qualifier written into the name without parentheses still counts ("Quillmark Sign Part 11")
                eq = kq and (kq in cc) and not cq
                if eq:
                    sc += 0.1
                elif cq == kq:
                    sc += 0.1 if cq else 0.02
                elif cq and kq and (cq in kq or kq in cq):
                    sc += 0.05
                else:
                    sc -= 0.1  # the qualifiers differ, or only one side has one
                if sc > best.get(e["id"], 0):
                    best[e["id"]] = sc
            ranked = sorted(best.items(), key=lambda kv: -kv[1])
            # a child without a department or unit in its name goes to a tracker title without one when there is such
            # a match (the central agreement); a child that names one goes to the title naming the same one
            # (only among titles that match about as well as the best: a weak name match such as "Marlow" for a
            # "Marlowe" contract must not win just because it carries no tag)
            good = [(i, sc) for i, sc in ranked if sc >= 0.8 and sc >= ranked[0][1] - 0.1]
            if good:
                same = [(i, sc) for i, sc in good if (qual_of.get(i) or "") == cq or (qual_of.get(i) and qual_of[i] in cc)]
                if same:
                    ranked = same
            res: tuple = (None, "no tracker title matches")
            if ranked and ranked[0][1] >= 0.8:
                tied = [i for i, sc in ranked if sc >= ranked[0][1] - 0.001]
                how = "name" + (" and vendor" if vn and vn in vendors.get(tied[0], set()) else "")
                if len(tied) == 1:
                    res = (self.by_id[tied[0]], how)
                else:
                    near = sorted((abs(_math_log(annual / figure[i])), i) for i in tied if annual and figure.get(i))
                    if near and near[0][0] <= _math_log(2) and (len(near) == 1 or near[1][0] - near[0][0] >= 0.2):
                        res = (self.by_id[near[0][1]], how + "; closest tracker $ among " + ", ".join(
                            str(self.by_id[i].get("name")) for i in tied[:4]))
                    else:
                        res = (None, "matches more than one tracker title: " + ", ".join(
                            str(self.by_id[i].get("name")) for i in tied[:4]))
            match_cache[key] = res
            return res

        # a child no title matches by name, but that runs on the dates of a ServiceNow parent whose name it contains
        # ("Tessera Team Licenses" under parent "TESSERA"), goes to that parent's title
        par_names: dict[str, list] = {}
        for sp in _rows(self.ds, "sn"):
            pc = compact(sp.get("title"))
            if sp.get("entity_id") in self.by_id and len(pc) >= 5 and _date(sp.get("starts")) and _date(sp.get("ends")):
                par_names.setdefault(pc, []).append(sp)

        def by_parent_dates(k: dict) -> dict | None:
            kc, ka, kb = compact(k.get("title")), _date(k.get("starts")), _date(k.get("ends"))
            if not (kc and ka and kb):
                return None
            hits = {sp["entity_id"] for pc, sps in par_names.items() if pc in kc for sp in sps
                    if abs((_date(sp["starts"]) - ka).days) <= 3 and abs((_date(sp["ends"]) - kb).days) <= 3}
            return self.by_id[hits.pop()] if len(hits) == 1 else None

        # group the children (and parents that carry a cost) by tracker title, else by their own name
        groups: dict[str, dict] = {}
        for k in kids_all:
            if not k.get("starts") or not k.get("ends") or not k.get("months"):
                continue
            e, how = match(k.get("title") or "", k.get("qualifier"), k.get("vendor"),
                           (k.get("monthly") or 0) * 12 or None)
            if e is None and k.get("is_parent") != "Yes":
                e2 = by_parent_dates(k)
                if e2 is not None:
                    e, how = e2, "name inside its ServiceNow parent's, same dates"
            gid = e["id"] if e else "sn:" + (compact(k.get("title")) or str(k.get("number")))
            g = groups.setdefault(gid, {"entity": e, "name": e.get("name") if e else k.get("title"), "kids": [], "parents": [],
                                        "how": how})
            (g["parents"] if k.get("is_parent") == "Yes" else g["kids"]).append(
                dict(k, match_how=how, fy_alloc=util.fy_split(k["starts"], k["ends"], k.get("cost"), fy_start)))
            if not e and not g.get("vendor"):
                g["vendor"] = k.get("vendor")

        spend: list[dict] = []
        fy_rows: list[dict] = []
        titles: list[dict] = []
        for gid, g in groups.items():
            kids = g["kids"]
            # a parent that carries a cost counts only when nothing under the same title does
            if not kids:
                kids = [dict(p, parent_cost="Yes") for p in g["parents"] if p.get("cost")]
            if not kids:
                continue
            e = g["entity"]
            kids.sort(key=lambda k: (k["starts"], k["ends"]))
            # rows with no cost (often retired) carry no spend and say nothing about separate purchases
            free = [k for k in kids if not k.get("cost")]
            kids = [k for k in kids if k.get("cost")]
            for k in free:
                k["stream"], k["stream_note"], k["line"] = "No cost recorded", None, 0
            chains: list[dict] = []
            for k in kids:
                a, b = _date(k["starts"]), _date(k["ends"])
                best_ch, best_key = None, None
                for ch in chains:
                    gap = (a - ch["end"]).days
                    pkg = k.get("year_of") and any(x.get("year_of") == k.get("year_of") and (x.get("year_n") or 0) < (k.get("year_n") or 0)
                                                   for x in ch["items"])
                    if (gap < -45 and not pkg) or gap > 400:
                        continue
                    same_q = (k.get("qualifier") or "") == (ch["qual"] or "") or (
                        k.get("year_of") and any(x.get("year_of") == k.get("year_of") for x in ch["items"]))
                    last = ch["items"][-1].get("cost") or 0
                    ratio = abs((k.get("cost") or 0) - last) / max(last, k.get("cost") or 0, 1)
                    key = (0 if pkg else 1, 0 if same_q else 1, round(ratio, 1), abs(gap))
                    if best_key is None or key < best_key:
                        best_ch, best_key = ch, key
                if best_ch is None:
                    best_ch = {"items": [], "end": b, "start": a, "qual": k.get("qualifier")}
                    chains.append(best_ch)
                best_ch["items"].append(k)
                best_ch["end"] = max(best_ch["end"], b)

            def fy_spend(items: list, fy: int) -> float:
                return sum(k["fy_alloc"].get(fy, 0.0) for k in items)

            tracker_end = _date(e.get("end_date")) if e else None
            for ch in chains:
                near = tracker_end is not None and abs((ch["end"] - tracker_end).days) <= 60
                ch["rank"] = (0 if near else 1, -fy_spend(ch["items"], cur), -fy_spend(ch["items"], cur - 1),
                              -sum(k.get("cost") or 0 for k in ch["items"]), ch["start"])
            chains.sort(key=lambda ch: ch["rank"])
            main = chains[0] if chains else {"items": [], "start": None, "end": None, "qual": None}
            main_vendors = {vnorm(k.get("vendor")) for k in main["items"]} - {""}
            main_ends = [_date(k["ends"]) for k in main["items"]]
            main_sigs = [(_date(k["starts"]), _date(k["ends"]), k.get("cost") or 0) for k in main["items"]]
            for ch in chains[1:]:
                # a line whose last contract ends with the main line was co-termed into it: an add-on, not a separate buy
                last = max(ch["items"], key=lambda k: k["ends"])
                ch["coterm_line"] = any(abs((_date(last["ends"]) - _date(m["ends"])).days) <= 31 for m in main["items"])
                # a line that began before the main one and has since stopped (it ended at least six months before the
                # main line's last contract) was replaced by it, by an early renewal or a restructure
                ch["replaced"] = (bool(main["items"]) and ch["start"] < main["start"]
                                  and (main["end"] - ch["end"]).days >= 180)

            n_sep = 0
            for ci, ch in enumerate(chains):
                for k in ch["items"]:
                    a, b = _date(k["starts"]), _date(k["ends"])
                    if ci == 0:
                        stream, note = ("Central" if e else "Not on tracker"), None
                    else:
                        c = k.get("cost") or 0
                        twin = any(abs((a - sa).days) <= 3 and abs((b - sb).days) <= 3 and abs(c - sc) <= max(1, 0.01 * sc)
                                   for sa, sb, sc in main_sigs)
                        q = k.get("qualifier")
                        own_q = bool(q) and not compact(q).isdigit() and compact(q) != compact(main["qual"])
                        other_v = bool(vnorm(k.get("vendor"))) and bool(main_vendors) and vnorm(k.get("vendor")) not in main_vendors
                        coterm = ch.get("coterm_line") or any(abs((b - me).days) <= 31 for me in main_ends)
                        if twin:
                            stream = "Possible duplicate"
                            note = "Same dates and cost as a contract on the main line; check whether it was entered twice."
                        elif ch.get("replaced") and not own_q and not other_v:
                            stream = "Central (earlier agreement)" if e else "Not on tracker"
                            note = "Part of an earlier contract line that stopped once the current agreement was in place (an early renewal or a restructure)."
                        elif coterm and not own_q and not other_v:
                            stream = "Central (line item)" if e else "Not on tracker"
                            note = "Ends with the main contract line, so it is read as another line item of the same agreement."
                        else:
                            stream = "Separate (check)"
                            note = (f"Runs alongside the main contract line ({main['start']:%b %Y} to {main['end']:%b %Y}) "
                                    + ("and its name adds \"" + q + "\"" if own_q else
                                       "with a different vendor" if other_v else "on its own term dates")
                                    + ". It may be a department's own purchase or an add-on.")
                            n_sep += 1
                    k["stream"], k["stream_note"], k["line"] = stream, note, ci + 1
            for k in kids + free:
                stream, note = k["stream"], k["stream_note"]
                alloc: dict[int, float] = k["fy_alloc"]
                rec = {
                    "id": k["id"], "number": k.get("number"), "contract": k.get("short_description"),
                    "title": k.get("title"), "entity_id": e["id"] if e else None,
                    "entity_name": g["name"], "on_tracker": "Yes" if e else "No", "vendor": k.get("vendor"),
                    "starts": k["starts"], "ends": k["ends"], "months": k.get("months"), "cost": k.get("cost"),
                    "monthly": k.get("monthly"), "state": k.get("state"), "package": k.get("package"),
                    "qualifier": k.get("qualifier"), "stream": stream, "stream_note": note, "line": k["line"],
                    "parent_cost": k.get("parent_cost") or "No", "match": k.get("match_how"),
                    "sn_prev_fy": round(alloc.get(cur - 1, 0), 2), "sn_cur_fy": round(alloc.get(cur, 0), 2),
                    "sn_next_fy": round(alloc.get(cur + 1, 0), 2),
                    "annotation_key": e["id"] if e else k["id"], "as_of": self.as_of.get("sn_children"),
                }
                spend.append(rec)
                for fy, amt in sorted(alloc.items()):
                    fy_rows.append({
                        "id": f"{k['id']}|FY{fy % 100:02d}", "child_id": k["id"], "fy": f"FY{fy % 100:02d}", "fy_year": fy,
                        "amount": round(amt, 2), "entity_id": rec["entity_id"], "entity_name": g["name"],
                        "on_tracker": rec["on_tracker"], "vendor": k.get("vendor"), "stream": stream,
                        "state": k.get("state"),
                        "timing": "Past" if fy < cur else ("This year" if fy == cur else "Planned"),
                        "annotation_key": rec["annotation_key"],
                    })

            central = [k for k in kids if k["stream"] in ("Central", "Central (line item)", "Central (earlier agreement)",
                                                          "Not on tracker")]
            others = [k for ch in chains[1:] for k in ch["items"] if k["stream"] == "Separate (check)"]
            t = {
                "id": f"snt:{gid}", "entity_id": e["id"] if e else None, "name": g["name"],
                "vendor": (e.get("vendor") or e.get("reseller")) if e else g.get("vendor"),
                "on_tracker": "Yes" if e else "No",
                "sn_prev_fy": round(fy_spend(central, cur - 1), 2), "sn_cur_fy": round(fy_spend(central, cur), 2),
                "sn_next_fy": round(fy_spend(central, cur + 1), 2),
                "separate_prev_fy": round(fy_spend(others, cur - 1), 2), "separate_cur_fy": round(fy_spend(others, cur), 2),
                "children": len(kids) + len(free), "separate_count": n_sep, "lines": len(chains),
                "latest_end": max(k["ends"] for k in kids + free),
                "packages": ", ".join(sorted({f"{k['package'].split(' of ')[1]}-year" for k in central if k.get("package")})) or None,
                "annotation_key": e["id"] if e else f"snt:{gid}", "as_of": self.as_of.get("sn_children"),
            }
            if e:
                r = ren_by.get(e["id"]) or {}
                t["tracker_fy"] = _num(r.get("fy_dollars"))
                prev = t["sn_prev_fy"] or None
                e.update({"sn_spend_prev_fy": t["sn_prev_fy"], "sn_spend_cur_fy": t["sn_cur_fy"],
                          "sn_separate_cur_fy": t["separate_cur_fy"], "sn_separate_count": n_sep, "annual_previous": prev})
                if r:
                    r["sn_prev_fy_spend"], r["sn_cur_fy_spend"] = prev, t["sn_cur_fy"] or None
                    r["sn_separate_spend"] = "Yes" if n_sep else "No"
            if n_sep:
                self.add_quality("low", "Separate ServiceNow spend to review", "sn_children", gid,
                                 f"{g['name']}: {n_sep} child contract(s) run alongside the main line "
                                 f"({_fmt_money(t['separate_prev_fy'] + t['separate_cur_fy'])} over FY{(cur - 1) % 100:02d} and FY{cur % 100:02d}).",
                                 "Confirm whether this is a department's own purchase, an add-on to the central agreement, or a duplicate.",
                                 entity=e, entity_id=None if e else gid, entity_name=None if e else g["name"])
            titles.append(t)
        titles.sort(key=lambda t: -(t["sn_cur_fy"] + t["separate_cur_fy"]))
        spend.sort(key=lambda r: (str(r["entity_name"] or ""), r["line"], r["starts"]))
        self.sn_spend_rows = spend
        return {"sn_spend": spend, "sn_fy_spend": fy_rows, "sn_title_spend": titles}

    # ------------------------------------------------------------ 12. portfolio summary
    def build_summary(self, events: list[dict]) -> list[dict]:
        rows: list[dict] = []
        today = self.today_iso

        def add(metric: str, value: Any, unit: str, note: str, as_of: str | None = None, label: str | None = None):
            if isinstance(value, float) and value.is_integer() and unit == "count":
                value = int(value)
            rows.append({"metric": metric, "label": self.text(label or metric.replace("_", " ")), "value": value, "unit": unit,
                         "note": self.text(note), "as_of": as_of or today})

        ren = _rows(self.ds, "renewals")
        ren_as_of = self.as_of.get("renewals")
        open_rows = [r for r in ren if _yes(r.get("open"))]
        add("open_renewals", len(open_rows), "count", "sheet rows with no PO issued and not marked Not Renewing", ren_as_of, "Open renewals")
        req_rows = [r for r in ren if r.get("po_issued") == "REQ in Progress"]
        add("req_in_progress", len(req_rows), "count", "sheet rows whose REQ is raised and in approvals (no PO yet; still open)",
            ren_as_of, "REQ in progress")
        add("req_in_progress_dollars", round(sum(_num(r.get("fy_dollars_est")) or 0 for r in req_rows), 2), "USD",
            f"FY $ (or the estimate) summed over {len(req_rows)} rows with a REQ in approvals", ren_as_of, "REQ in progress $")
        fy_lbl = self.cur_fy_label
        due_fy = [r for r in open_rows if str(r.get("fy_qtr_due") or "").startswith(fy_lbl)]
        add("open_current_fy_dollars", round(sum(_num(r.get("fy_dollars")) or 0 for r in due_fy), 2), "USD",
            f"FY $ summed over {len(due_fy)} open rows due in {fy_lbl}; rows without a figure count as 0", ren_as_of,
            f"Open {fy_lbl} $")
        due90 = [r for r in open_rows if (lambda d: d is not None and 0 <= d <= 90)(self.days_to(r.get("end_date")))]
        add("open_due_90_days", len(due90), "count", "open rows whose term ends within 90 days of today", ren_as_of, "Open, due within 90 days")

        mt = _rows(self.ds, "matrix.titles")
        incl = [t for t in mt if _yes(t.get("annual_run_rate_included"))]
        add("matrix_annual_run_rate", round(sum(_num(t.get("primary_annual")) or 0 for t in incl), 2), "USD",
            f"sum of primary_annual over {len(incl)} matrix titles with an executed contract covering today", self.as_of.get("matrix"), "Contract-matrix annual run rate")

        add("entities", len(self.entities), "count",
            f"{sum(1 for e in self.entities if e['kind'] == 'renewal')} sheet titles plus matrix-only, brief-only and knowledge-only records", today, "Titles tracked")
        n30 = sum(1 for ev in events if ev.get("days_to") is not None and 0 <= ev["days_to"] <= 30 and ev.get("status") != "Done")
        add("events_next_30_days", n30, "count", "dated obligations due in the next 30 days, all sources", today, "Due within 30 days")
        n_confirm = sum(1 for ev in events if ev["date"] < today and (ev.get("as_of") or "") <= ev["date"] and ev.get("status") != "Done")
        add("events_passed_since_as_of", n_confirm, "count", "dates that passed after their source was last updated; outcome unknown", today, "Passed, confirm")
        add("quality_high", sum(1 for q in self.quality if q["severity"] == "high"), "count", "hygiene findings at high severity", today, "High findings")

        # Seat licensing (live from the Entra group export, else the seat counts entered on the Seats view).
        # Counts need no configuration; every cost row needs dashboard.json "seat_cost" and is skipped without it.
        cp = self.seat_projection()
        if cp:
            c, c_as_of, name = cp["cost"], cp["as_of"], cp["cost"]["product_name"]
            priced = cp["priced"]
            add("seat_seats_total", cp["seats"], "count", f"Primary and Regulated tenants, {cp.get('source') or 'as entered'}",
                c_as_of, f"{name} seats")
            rc = self.seat_reconcile()
            if rc and priced:
                add("seat_committed_monthly_floor", rc["floor_monthly"], "USD",
                    "the larger of live and invoiced seats per license, at today's prices (invoiced seats are prepaid to the term end)",
                    c_as_of, f"{name} monthly spend, committed floor")
            if cp.get("disabled") is not None:
                add("seat_disabled_seats", cp["disabled"], "count", "seats held by accounts disabled in Entra (still billed)",
                    c_as_of, f"{name} seats on disabled accounts")
                add("seat_two_license_people", cp["two_licenses"], "count",
                    "people holding both a Standard and a Premium license in the same tenant", c_as_of,
                    f"{name} people with two licenses")
            if priced and cp["run_rate_proposed"] is not None:
                add("seat_monthly_run_rate_proposed", cp["run_rate_proposed"], "USD",
                    f"the same seats with Standard at {_fmt_money(c['standard_rate_proposed'])} (proposed rate)", c_as_of,
                    f"{name} monthly run rate at the proposed Standard price")
            add("seat_standard_seats", cp["standard"], "count", "Standard seats, both tenants", c_as_of, f"{name} Standard seats")
            add("seat_premium_seats", cp["premium"], "count", "Premium seats, both tenants", c_as_of, f"{name} Premium seats")
            add("seat_primary_seats", cp["primary"], "count", "Primary tenant seats", c_as_of, "Primary tenant seats")
            add("seat_regulated_seats", cp["regulated"], "count", "Regulated tenant seats", c_as_of, "Regulated tenant seats")
            if priced:
                add("seat_monthly_run_rate", cp["run_rate"], "USD",
                    f"{int(cp['standard'])} Standard x {_fmt_money(c['standard_rate'])} + {int(cp['premium'])} Premium x "
                    f"{_fmt_money(c['premium_rate'])} per month (the rates in seat_cost)", c_as_of, f"{name} monthly run rate")
                add("seat_invoiced_to_date", cp["invoiced"], "USD", "invoiced to date (seat_cost, or the figure entered with the seat counts)",
                    c_as_of, f"{name} invoiced to date")
            if cp["projection"] is not None:
                add("seat_projection_to_term_end", cp["projection"], "USD",
                    f"{_fmt_money(cp['invoiced'], True)} invoiced + ({int(cp['new_standard'])} Standard x {_fmt_money(c['standard_rate'])} + "
                    f"{int(cp['new_premium'])} Premium x {_fmt_money(c['premium_rate'])} added since the last invoice) x {cp['months']:.2f} months "
                    f"to {c['term_end']} + {_fmt_money(c['extra_usage'])} extra usage", c_as_of, f"{name} projection to term end")
            if priced and c["nte"] > 0:
                share = round(c["change_order_trigger"] / c["nte"] * 100)
                add("seat_nte", c["nte"], "USD", "the purchase order's not-to-exceed amount", c_as_of, f"{name} NTE")
                add("seat_change_order_trigger", c["change_order_trigger"], "USD", f"change order at {share} percent of the NTE",
                    c_as_of, f"{name} change-order trigger")
                if cp["headroom"] is not None:
                    add("seat_headroom", cp["headroom"], "USD", "NTE minus the projection; negative means over", c_as_of,
                        f"{name} headroom to NTE")
                    add("seat_headroom_trigger", cp["headroom_trigger"], "USD", "change-order trigger minus the projection", c_as_of,
                        f"{name} headroom to the change order")
        return rows

    # ------------------------------------------------------------ info
    def link_stats(self) -> dict:
        ren = [e for e in self.entities if e["kind"] == "renewal"]
        has = lambda f: sum(1 for e in ren if not _blank(e.get(f)))  # noqa: E731
        return {
            "renewals": len(ren),
            "renewals_linked_to_sn": sum(1 for e in ren if e.get("sn_number")),
            "renewals_linked_to_folder": has("vendor_folder"),
            "renewals_linked_to_matrix": has("matrix_title"),
            "renewals_linked_to_brief": has("brief_path"),
            "renewals_linked_to_knowledge": has("knowledge_title"),
            "matrix_only_entities": sum(1 for e in self.entities if e["kind"] == "matrix-only"),
            "brief_only_entities": sum(1 for e in self.entities if e["kind"] == "brief-only"),
            "knowledge_only_entities": sum(1 for e in self.entities if e["kind"] == "knowledge-only"),
            "unlinked_matrix_titles": list(self.unlinked_matrix),
            "unlinked_briefs": list(self.unlinked_briefs),
            "unlinked_knowledge_titles": list(self.unlinked_knowledge),
            "ambiguous_links": list(self.ambiguous),
        }


# ---------------------------------------------------------------- entry point
def build(datasets: dict, source_statuses: list, config: dict, annotations: dict) -> tuple[dict, dict]:
    """Unify the loader datasets. Returns (derived datasets, info)."""
    m = _Model(datasets, source_statuses, config, annotations)
    m.build_renewals()
    m.link_sn()
    m.index_folders()
    m.link_folders()
    m.link_matrix()
    m.link_briefs()
    m.link_knowledge()
    m.link_file_review()
    sn_spend = m.build_sn_spend()
    m.apply_previous()
    m.apply_contract_terms()
    m.propagate_matrix()
    m.finish_entities()
    events = m.build_events()
    quality = m.build_quality(events)
    summary = m.build_summary(events)
    derived = {
        "entities": m.entities,
        "events": events,
        "quality": quality,
        "portfolio_summary": summary,
        "price_history": m.build_price_history(),
        **sn_spend,
    }
    info = {
        "counts": {k: len(v) for k, v in derived.items()},
        "today": m.today_iso,
        "links": m.link_stats(),
        "warnings": m.warnings,
        "overrides_done": getattr(m, "overrides_done", []),
    }
    return derived, info
