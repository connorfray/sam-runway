"""Shared helpers for the SAM Runway server: safe file access, paths, dates, fiscal years, names, JSON."""
from __future__ import annotations

import datetime as _dt
import glob as _glob
import json
import os
import re
import shutil
import tempfile
from typing import Any, Iterable

APP_NAME = "SAM Runway"
APP_SLUG = "sam_runway"
SNAPSHOT_STEM = "SAM_Runway"  # snapshot files: <stem>_<date>.html and <stem>_latest.html

# the app folder: the one that holds server/ and web/
APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_DIR = os.path.join(APP_DIR, "config")
DATA_DIR = os.path.join(APP_DIR, "data")
CACHE_DIR = os.path.join(DATA_DIR, "cache")
WEB_DIR = os.path.join(APP_DIR, "web")
SNAPSHOT_DIR = os.path.join(APP_DIR, "snapshot")
TMP_DIR = os.path.join(tempfile.gettempdir(), APP_SLUG)

FISCAL_YEAR_START_MONTH = 7  # default first month of the fiscal year; dashboard.json "fiscal_year_start_month" replaces it
DEFAULT_PAYMENT_METHOD_LABELS = ("Purchasing card", "P-Card", "Credit card")


# ---------------------------------------------------------------- files
def ensure_dirs() -> None:
    for d in (CONFIG_DIR, DATA_DIR, CACHE_DIR, SNAPSHOT_DIR, TMP_DIR):
        os.makedirs(d, exist_ok=True)


def expand(path: str) -> str:
    """An absolute path for a path read from config or sent by the page.

    Environment variables and a leading ~ are expanded first. A relative path ("demo/tracker") is then resolved
    against the app folder (the folder that holds server/ and web/), never against the current working directory,
    so the same config works wherever the server is started from. Empty values come back unchanged.
    """
    if not path or not isinstance(path, str):
        return path
    p = os.path.expandvars(os.path.expanduser(path.strip()))
    if not p:
        return p
    if not os.path.isabs(p):
        p = os.path.join(APP_DIR, p)
    return os.path.normpath(p)


def newest_file(directory: str, pattern: str) -> str | None:
    """Newest file (by modification time) matching a glob pattern inside directory."""
    directory = expand(directory)
    if not directory or not os.path.isdir(directory):
        return None
    hits = [p for p in _glob.glob(os.path.join(directory, pattern)) if os.path.isfile(p)]
    if not hits:
        return None
    hits.sort(key=lambda p: os.path.getmtime(p), reverse=True)
    return hits[0]


def copy_for_read(path: str) -> str:
    """Copy a file into the temp folder and return the copy's path.

    Sync clients and Excel lock workbooks; reading a private copy avoids PermissionError
    and never touches the original.
    """
    os.makedirs(TMP_DIR, exist_ok=True)
    base = re.sub(r"[^A-Za-z0-9._-]+", "_", os.path.basename(path))
    dest = os.path.join(TMP_DIR, f"{int(os.path.getmtime(path))}_{base}")
    if not os.path.exists(dest) or os.path.getsize(dest) != os.path.getsize(path):
        try:
            shutil.copyfile(path, dest)
        except PermissionError:
            # Excel holds an open workbook with a lock that Python's open() cannot share; a read with every share
            # flag (read, write, delete) still succeeds on Windows, as Explorer's copy does
            data = _read_shared(path)
            if data is None:
                raise
            with open(dest, "wb") as fh:
                fh.write(data)
    return dest


def _read_shared(path: str) -> bytes | None:
    """Read a whole file with FILE_SHARE_READ | WRITE | DELETE (Windows only); None when that is not possible."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                                wintypes.DWORD, wintypes.HANDLE]
    k32.ReadFile.argtypes = [wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
                             wintypes.LPVOID]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    GENERIC_READ, OPEN_EXISTING, SHARE_ALL = 0x80000000, 3, 0x1 | 0x2 | 0x4
    h = k32.CreateFileW(path, GENERIC_READ, SHARE_ALL, None, OPEN_EXISTING, 0x80, None)
    if h in (None, wintypes.HANDLE(-1).value):
        return None
    try:
        chunks, buf, got = [], ctypes.create_string_buffer(1 << 20), wintypes.DWORD(0)
        while True:
            if not k32.ReadFile(h, buf, len(buf), ctypes.byref(got), None):
                return None
            if got.value == 0:
                break
            chunks.append(buf.raw[:got.value])
        return b"".join(chunks)
    finally:
        k32.CloseHandle(h)


def open_workbook(path: str, data_only: bool = True, read_only: bool = True):
    """openpyxl workbook opened from a private copy (see copy_for_read)."""
    import openpyxl  # local import keeps util importable without openpyxl

    src = path
    try:
        src = copy_for_read(path)
    except PermissionError:
        pass  # fall through and try the original
    return openpyxl.load_workbook(src, data_only=data_only, read_only=read_only)


def sheet_rows(ws) -> list[tuple]:
    return [tuple(r) for r in ws.iter_rows(values_only=True)]


def file_mtime_iso(path: str) -> str | None:
    try:
        return _dt.datetime.fromtimestamp(os.path.getmtime(path)).strftime("%Y-%m-%d")
    except OSError:
        return None


def prune_temp_copies(tmp_dir: str | None = None) -> int:
    """Delete older private copies in TMP_DIR, keeping the newest copy per source file name.

    copy_for_read names copies "<source mtime>_<file name>"; every refresh adds one per changed
    workbook. Files still open elsewhere are skipped. Returns the number of files removed.
    """
    tmp_dir = tmp_dir or TMP_DIR
    if not os.path.isdir(tmp_dir):
        return 0
    groups: dict[str, list[tuple[int, float, str]]] = {}
    for name in os.listdir(tmp_dir):
        p = os.path.join(tmp_dir, name)
        m = re.match(r"^(\d+)_(.+)$", name)
        if not m or not os.path.isfile(p):
            continue
        try:
            groups.setdefault(m.group(2).lower(), []).append((int(m.group(1)), os.path.getmtime(p), p))
        except OSError:
            continue
    removed = 0
    for items in groups.values():
        items.sort(reverse=True)
        for _, _, p in items[1:]:
            try:
                os.remove(p)
                removed += 1
            except OSError:
                pass  # still open (or locked); try again next refresh
    return removed


def read_json(path: str, default: Any = None) -> Any:
    """Lenient reader for caches and snapshots: any problem returns default.

    Do not use for config documents; see read_json_strict.
    """
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


class ConfigError(Exception):
    """A config document exists but cannot be read or parsed."""

    def __init__(self, path: str, message: str, line: int | None = None, column: int | None = None):
        self.path = path
        self.file = os.path.basename(path)
        self.line = line
        self.column = column
        self.message = message
        where = f" (line {line}, column {column})" if line is not None else ""
        super().__init__(f"{self.file}: {message}{where}")

    def as_dict(self) -> dict:
        return {"file": self.file, "path": self.path, "error": str(self), "line": self.line, "column": self.column}


_MISSING = object()


def read_json_strict(path: str, default: Any = _MISSING, retries: int = 5, delay: float = 0.2) -> Any:
    """Read a JSON document and never mistake an unreadable file for an empty one.

    A missing file returns default (or raises FileNotFoundError when no default is given).
    A locked file (PermissionError, typical with a sync client or an editor) is retried a few times.
    Invalid JSON raises ConfigError with the file, line and column of the problem.
    """
    import time as _time

    last: Exception | None = None
    for attempt in range(max(1, retries)):
        try:
            with open(path, "r", encoding="utf-8-sig") as fh:
                text = fh.read()
        except FileNotFoundError:
            if default is _MISSING:
                raise
            return default
        except PermissionError as exc:
            last = exc
            _time.sleep(delay)
            continue
        except UnicodeDecodeError as exc:
            raise ConfigError(path, f"not UTF-8 text: {exc}") from exc
        except OSError as exc:
            raise ConfigError(path, f"cannot be read: {exc}") from exc
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise ConfigError(path, f"invalid JSON: {exc.msg}", exc.lineno, exc.colno) from exc
    raise ConfigError(path, f"file is locked by another program and could not be read ({last})")


def _replace_with_retry(src: str, dst: str, tries: int = 10, delay: float = 0.1) -> None:
    import time as _time

    for i in range(tries):
        try:
            os.replace(src, dst)
            return
        except PermissionError:  # WinError 5 / 32: a reader or a sync client holds the target briefly
            if i == tries - 1:
                raise
            _time.sleep(delay)


DAILY_DAYS = 180  # rotate_backup also keeps one copy per day for this many days


def rotate_backup(path: str, backup_dir: str, keep: int = 20) -> str | None:
    """Copy path to backup_dir/<name>.<YYYYmmdd-HHMMSS>.json and keep only the newest `keep` per file."""
    if not os.path.isfile(path):
        return None
    os.makedirs(backup_dir, exist_ok=True)
    stem = os.path.splitext(os.path.basename(path))[0]
    stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = os.path.join(backup_dir, f"{stem}.{stamp}.json")
    n = 2
    while os.path.exists(dest):  # two saves in the same second
        dest = os.path.join(backup_dir, f"{stem}.{stamp}-{n}.json")
        n += 1
    shutil.copyfile(path, dest)
    rx = re.compile(r"^" + re.escape(stem) + r"\.\d{8}-\d{6}(?:-\d+)?\.json$")
    olds = []
    for name in os.listdir(backup_dir):
        if rx.match(name):
            p = os.path.join(backup_dir, name)
            try:
                olds.append((os.path.getmtime(p), name, p))
            except OSError:
                continue
    olds.sort(reverse=True)
    # keep the newest `keep` saves, plus the last save of each day for DAILY_DAYS days (a busy day of clicks cannot
    # push yesterday's notes out of the backups)
    keep_names = {name for _, name, _ in olds[:keep]}
    cutoff = (_dt.date.today() - _dt.timedelta(days=DAILY_DAYS)).strftime("%Y%m%d")
    seen_days = set()
    for _, name, _ in olds:
        day = name[len(stem) + 1:len(stem) + 9]
        if day >= cutoff and day not in seen_days:
            seen_days.add(day)
            keep_names.add(name)
    for _, name, p in olds:
        if name in keep_names:
            continue
        try:
            os.remove(p)
        except OSError:
            pass
    return dest


def atomic_write_json(path: str, obj: Any, keep_backup: bool = True,
                      backup_dir: str | None = None, keep_backups: int = 20) -> None:
    """Write JSON through a unique temp file in the same folder, then os.replace it into place.

    keep_backup copies the current file to <path>.bak first; backup_dir also keeps rotating
    timestamped copies (<backup_dir>/<name>.<YYYYmmdd-HHMMSS>.json, newest keep_backups per file).
    """
    folder = os.path.dirname(path) or "."
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix="." + os.path.basename(path) + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(obj, fh, ensure_ascii=False, indent=2, default=_json_default)
            fh.flush()
            os.fsync(fh.fileno())
        if os.path.exists(path):
            if backup_dir:
                rotate_backup(path, backup_dir, keep_backups)
            if keep_backup:
                shutil.copyfile(path, path + ".bak")
        _replace_with_retry(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def _json_default(o: Any) -> Any:
    if isinstance(o, (_dt.datetime, _dt.date)):
        return o.isoformat()[:10]
    if isinstance(o, set):
        return sorted(o)
    return str(o)


def is_under(path: str, roots: Iterable[str]) -> bool:
    """True when path sits inside one of the allowed root folders. The path and the roots may be relative: both are
    resolved the same way (see expand)."""
    if not path or not isinstance(path, str):
        return False
    try:
        real = os.path.normcase(os.path.realpath(expand(path)))
    except OSError:
        return False
    for r in roots:
        if not r or not isinstance(r, str):
            continue
        rr = os.path.normcase(os.path.realpath(expand(r)))
        if real == rr or real.startswith(rr.rstrip("\\/") + os.sep):
            return True
    return False


# ---------------------------------------------------------------- dates
_MONTHS = {m.lower(): i for i, m in enumerate(
    ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)}

_DATE_PATTERNS = [
    (re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})"), lambda m: (int(m[1]), int(m[2]), int(m[3]))),
    (re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})"), lambda m: (int(m[3]), int(m[1]), int(m[2]))),
    (re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{2})(?!\d)"), lambda m: (2000 + int(m[3]), int(m[1]), int(m[2]))),
    (re.compile(r"^(\d{1,2})\.(\d{1,2})\.(\d{4})"), lambda m: (int(m[3]), int(m[1]), int(m[2]))),
    (re.compile(r"^(\d{1,2})\.(\d{1,2})\.(\d{2})(?!\d)"), lambda m: (2000 + int(m[3]), int(m[1]), int(m[2]))),
    (re.compile(r"^(\d{4})(\d{2})(\d{2})(?!\d)"), lambda m: (int(m[1]), int(m[2]), int(m[3]))),
]
_TEXT_DATE = re.compile(r"\b([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2}),?\s+(\d{4})\b")


def to_iso_date(value: Any) -> str | None:
    """Best-effort conversion of a cell value to 'YYYY-MM-DD'. Returns None when unreadable."""
    if value is None or value == "":
        return None
    if isinstance(value, _dt.datetime):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, _dt.date):
        return value.isoformat()
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        # Excel serial date
        if 20000 < float(value) < 80000:
            base = _dt.date(1899, 12, 30)
            return (base + _dt.timedelta(days=int(value))).isoformat()
        return None
    s = str(value).strip()
    for rx, fn in _DATE_PATTERNS:
        m = rx.match(s)
        if m:
            try:
                y, mo, d = fn(m)
                return _dt.date(y, mo, d).isoformat()
            except ValueError:
                return None
    m = _TEXT_DATE.search(s)
    if m and m[1].lower() in _MONTHS:
        try:
            return _dt.date(int(m[3]), _MONTHS[m[1].lower()], int(m[2])).isoformat()
        except ValueError:
            return None
    return None


def dates_in_text(text: str) -> list[str]:
    """All ISO dates found in free text (M/D/YY, M/D/YYYY, YYYY-MM-DD, 'Mon D, YYYY')."""
    out: list[str] = []
    for rx in (re.compile(r"\b\d{1,2}/\d{1,2}/\d{2,4}\b"), re.compile(r"\b\d{4}-\d{2}-\d{2}\b"), _TEXT_DATE):
        for m in rx.finditer(text or ""):
            iso = to_iso_date(m.group(0))
            if iso and iso not in out:
                out.append(iso)
    return out


def date_from_filename(name: str) -> str | None:
    """Date encoded in a file name: M.D.YY, YYYY-MM-DD, YYYYMMDD, M_D_YY."""
    base = os.path.basename(name)
    for rx in (
        re.compile(r"(\d{4}-\d{2}-\d{2})"),
        re.compile(r"(?<!\d)(\d{1,2}[._]\d{1,2}[._]\d{2,4})(?!\d)"),
        re.compile(r"(?<!\d)(20\d{6})(?!\d)"),
    ):
        m = rx.search(base)
        if m:
            iso = to_iso_date(m.group(1).replace("_", "."))
            if iso:
                return iso
    return None


def today_iso() -> str:
    return _dt.date.today().isoformat()


_FY_START = [FISCAL_YEAR_START_MONTH]  # the month in use; set once per config load (set_fiscal_year_start_month)


def set_fiscal_year_start_month(month: Any) -> int:
    """Use dashboard.json "fiscal_year_start_month" (1 to 12) for every fiscal helper called without a month.
    Anything else keeps the default. Returns the month now in use."""
    try:
        m = int(month)
    except (TypeError, ValueError):
        m = FISCAL_YEAR_START_MONTH
    _FY_START[0] = m if 1 <= m <= 12 else FISCAL_YEAR_START_MONTH
    return _FY_START[0]


def fiscal_year_start_month() -> int:
    return _FY_START[0]


def fiscal_year(iso: str | None, start_month: int | None = None) -> int | None:
    """Fiscal year number for an ISO date, named for the calendar year it ends in (a year that starts in July 2026
    is 2027). With a January start the fiscal year is the calendar year."""
    if not iso:
        return None
    sm = start_month or _FY_START[0]
    y, m = int(iso[:4]), int(iso[5:7])
    return y + 1 if (sm > 1 and m >= sm) else y


def fy_label(year: int | None) -> str | None:
    """'FY27' for 2027."""
    return None if year is None else f"FY{int(year) % 100:02d}"


def current_fiscal_year(today: str | None = None, start_month: int | None = None) -> int:
    """Fiscal year number of today (or of the ISO date given)."""
    return fiscal_year(today or today_iso(), start_month) or _dt.date.today().year


_FY_DATE_TOKEN = re.compile(r"^\{FY_(START|END)(?:\s*([+-])\s*(\d{1,2}))?\}$")


def fy_date_token(value: Any, today: str | None = None, start_month: int | None = None) -> Any:
    """Resolve a fiscal-year date token to an ISO date: "{FY_START}" is the first day and "{FY_END}" the last day
    of the fiscal year today falls in, "{FY_END+1}" or "{FY_START-1}" the same day a number of fiscal years later
    or earlier. Anything else (an ISO date, None, a number) is returned unchanged."""
    m = _FY_DATE_TOKEN.match(value.strip()) if isinstance(value, str) else None
    if not m:
        return value
    sm = start_month or _FY_START[0]
    fy = current_fiscal_year(today, sm) + (int(m.group(3)) * (-1 if m.group(2) == "-" else 1) if m.group(2) else 0)
    first_year = fy - 1 if sm > 1 else fy   # a fiscal year is named for the calendar year it ends in
    if m.group(1) == "START":
        return _dt.date(first_year, sm, 1).isoformat()
    return (_dt.date(first_year + 1, sm, 1) - _dt.timedelta(days=1)).isoformat()


def fiscal_quarter(iso: str | None, start_month: int | None = None) -> str | None:
    """'FY27 Q2' style label for an ISO date."""
    if not iso:
        return None
    sm = start_month or _FY_START[0]
    fy = fiscal_year(iso, sm)
    m = int(iso[5:7])
    q = ((m - sm) % 12) // 3 + 1
    return f"{fy_label(fy)} Q{q}"


def fy_split(starts: Any, ends: Any, cost: float | None, start_month: int | None = None) -> dict[int, float]:
    """Spread a term's cost over the fiscal years it covers, by days (both dates count): {2027: 1234.56, ...}.

    With a July start, 36,500 for a 365-day term that begins on August 31 is 30,400 in the fiscal year it starts in
    (304 days) and 6,100 in the next one (61 days).
    Each year's share is rounded to the cent so the shares add up to the cost exactly. Empty when the dates are
    missing or reversed or there is no cost.
    """
    a, b = to_iso_date(starts), to_iso_date(ends)
    if not a or not b or not cost:
        return {}
    a, b = _dt.date.fromisoformat(a), _dt.date.fromisoformat(b)
    if b < a:
        return {}
    start_month = start_month or _FY_START[0]
    days = (b - a).days + 1
    out: dict[int, float] = {}
    d, counted, shared = a, 0, 0.0
    while d <= b:
        fy = d.year + 1 if (start_month > 1 and d.month >= start_month) else d.year
        nxt = _dt.date(fy if start_month > 1 else fy + 1, start_month, 1)
        last = min(b, nxt - _dt.timedelta(days=1))
        counted += (last - d).days + 1
        upto = round(cost * counted / days, 2)
        out[fy] = round(upto - shared, 2)
        shared = upto
        d = last + _dt.timedelta(days=1)
    return out


# ---------------------------------------------------------------- numbers and names
_NUM_RX = re.compile(r"-?\d[\d,]*\.?\d*")


def to_number(value: Any) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).replace("$", "").replace(",", "").strip()
    neg = s.startswith("(") and s.endswith(")")
    m = _NUM_RX.search(s)
    if not m:
        return None
    try:
        n = float(m.group(0).replace(",", ""))
    except ValueError:
        return None
    return -n if neg else n


_STOP = {"inc", "llc", "corp", "corporation", "ltd", "co", "company", "the", "parent", "group",
         "plc", "pbc", "limited", "dba", "renewal", "software", "technologies", "technology", "us", "usa"}


def norm_name(s: str | None) -> str:
    """Normalize a vendor or title string for fuzzy matching."""
    if not s:
        return ""
    t = str(s).lower()
    t = re.sub(r"\(.*?\)", " ", t)
    t = t.replace("&", " and ")
    t = re.sub(r"\s-\s*parent\b", " ", t)
    t = re.sub(r"[^a-z0-9]+", " ", t)
    words = [w for w in t.split() if w not in _STOP]
    return " ".join(words)


def tokens(s: str | None) -> set[str]:
    return set(norm_name(s).split())


def _letters(text: Any) -> str:
    return re.sub(r"[^a-z]", "", str(text or "").lower())


def is_card_purchase(text: Any, labels: Iterable[str] | None = None, contains: bool = False) -> bool:
    """True when text names a card payment method (dashboard.json "payment_method_labels") instead of a vendor,
    reseller or PO.

    Both sides are compared on their letters only, lower case, so "P-Card", "p card" and "P CARD" are the same label.
    The default is equality with one label (a Reseller or vendor cell that holds nothing else). contains=True also
    accepts a label inside a longer text, for a PO cell such as "P-Card 10/14".
    """
    t = _letters(text)
    if not t:
        return False
    for lab in (DEFAULT_PAYMENT_METHOD_LABELS if labels is None else labels):
        n = _letters(lab)
        if n and (t == n or (contains and n in t)):
            return True
    return False


def payment_method_labels(config: Any) -> list[str]:
    """The card payment labels from a dashboard config dict ("payment_method_labels"), else the defaults."""
    v = config.get("payment_method_labels") if isinstance(config, dict) else None
    if isinstance(v, list):
        return [str(x) for x in v if isinstance(x, str) and x.strip()]
    return list(DEFAULT_PAYMENT_METHOD_LABELS)


def slug(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "_", (s or "").strip()).strip("_") or "item"


def clean(value: Any) -> Any:
    """Cell value to a JSON-friendly scalar; strings trimmed, blanks to None."""
    if value is None:
        return None
    if isinstance(value, (_dt.datetime, _dt.date)):
        return to_iso_date(value)
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str):
        v = value.strip()
        return v if v != "" else None
    return value


def header_index(header_row: tuple, required: Iterable[str] = ()) -> dict[str, int]:
    idx = {}
    for i, h in enumerate(header_row):
        if h is None:
            continue
        key = str(h).strip()
        if key and key not in idx:
            idx[key] = i
    missing = [r for r in required if r not in idx]
    if missing:
        raise ValueError(f"missing columns: {missing}")
    return idx


def rows_to_records(rows: list[tuple], header_row_index: int = 0, keep_blank: bool = False) -> list[dict]:
    """Turn sheet rows into dicts keyed by header text; drops fully blank rows."""
    if len(rows) <= header_row_index:
        return []
    idx = header_index(rows[header_row_index])
    out = []
    for r in rows[header_row_index + 1:]:
        rec = {k: clean(r[i]) if i < len(r) else None for k, i in idx.items()}
        if keep_blank or any(v is not None for v in rec.values()):
            out.append(rec)
    return out
