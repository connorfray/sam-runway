"""Write values into the renewals tracker workbook safely (used only when tracker write-back is turned on).

The tracker carries an Excel table, formulas (Renewal Status, FY Qtr Due), color rules, dropdowns, threaded comments
and SharePoint parts. openpyxl drops some of those on save, and formatting changes made through Excel automation can
be undone by SharePoint's co-authoring merge. So this module never round-trips the workbook: it patches the cells
inside the Renewals sheet XML and copies every other part of the file byte for byte, apart from the workbook's recalculation flag and its "last modified" stamp.
It can also append rows right after the table's last row: a new row gets the status and quarter formulas, and the
table, color rules, dropdowns and sheet dimension are extended to it.

Every write: refuse when desktop Excel has the file open (its ~$ owner file, while Excel is running) -> refuse
while OneDrive has not taken up this PC's copy (sync_wait_reason; the dashboard's own write, for its first 3 minutes of
uploading, is the one exception; newer SharePoint edits that OneDrive has not downloaded yet cannot be seen) -> compare
each target cell with the value the change was based on and refuse the ones that changed since (TrackerConflict) ->
local backup -> patch -> write -> re-read and compare -> restore the original on any mismatch or failed copy. Cached
values of the status and quarter formulas are updated for touched rows, and Excel recalculates when it next opens
the file.
"""
from __future__ import annotations

import datetime as _dt
import glob
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import zipfile
from collections import Counter
from typing import Any
from xml.sax.saxutils import escape

from server import util

SHEET = "Renewals"
EXCEL_EPOCH = _dt.date(1899, 12, 30)
FY_MONEY_RX = re.compile(r"^FY\s?\d{2} \$$")
DATES = {"Start Date", "End Date", "Non-renewal Notice By"}
FIXED_WRITABLE = {"Title", "Reseller", "Service Owner", "PO", "Previous PO", "PO Issued?", "Start Date", "End Date", "Previous $",
                  "Notes / Next Steps", "Non-renewal Notice By", "Notice Required for Non-renewal?"}
BACKUP_KEEP = 60
WRITE_LOCK = threading.Lock()   # one write at a time from this process
_seq = [0]


class TrackerError(RuntimeError):
    """A write could not be done safely; nothing was changed (or the original was restored)."""


class TrackerBusy(TrackerError):
    """Desktop Excel has the tracker open, or the file is locked; nothing was written."""


class TrackerAmbiguous(TrackerError):
    """More than one file in the folder looks like the tracker (for example a OneDrive conflict copy); nothing written."""


class TrackerConflict(TrackerError):
    """Some target cells changed since the change was prepared; nothing was written. .indices lists those edits."""

    def __init__(self, msg: str, indices: list[int], current: dict[int, Any]):
        super().__init__(msg)
        self.indices = indices
        self.current = current


def is_money(column: str) -> bool:
    return column == "Previous $" or bool(FY_MONEY_RX.match(column or ""))


def writable(column: str) -> bool:
    return column in FIXED_WRITABLE or is_money(column)


# ---------------------------------------------------------------- OneDrive sync state
OWN_WRITE_GRACE = 3 * 60    # seconds the dashboard's own unsent write may take to upload (the tracker uploads in seconds)
STUCK_AFTER = 10 * 60       # seconds out of sync before the dashboard warns
CONFIRM_AFTER = 60          # a reading must stay "not in sync" this long before it counts toward the warning
_own_last: tuple = ()       # (path key, size, mtime_ns, first unsent write) of the last write; replaced whole, never edited
_seen_out: dict = {}        # path key -> when the file was first seen out of sync (cleared when seen in sync)
_cf: dict = {}


def onedrive_in_sync(path: str) -> bool | None:
    """True when OneDrive reports the file in sync. False when this PC's copy has changes OneDrive has not taken up (an
    upload pending or blocked), or when the file sits in a OneDrive folder but is not one of its placeholders yet (just
    created or swapped in by another program). None when the file is not under OneDrive or the state cannot be read.
    It cannot see newer SharePoint edits that OneDrive has not downloaded yet. Reads attributes only, through a handle
    that never reads, downloads or locks the content."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes as wt
        if not _cf:
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            cld = ctypes.WinDLL("cldapi")
            k32.CreateFileW.restype = wt.HANDLE
            k32.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.c_void_p, wt.DWORD, wt.DWORD, wt.HANDLE]
            k32.CloseHandle.argtypes = [wt.HANDLE]
            cld.CfGetPlaceholderInfo.argtypes = [wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD)]
            cld.CfGetPlaceholderInfo.restype = ctypes.c_long
            cld.CfGetSyncRootInfoByPath.argtypes = [wt.LPCWSTR, ctypes.c_int, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD)]
            cld.CfGetSyncRootInfoByPath.restype = ctypes.c_long
            _cf.update(k32=k32, cld=cld, wt=wt, ctypes=ctypes)
        k32, cld, wt, ct = _cf["k32"], _cf["cld"], _cf["wt"], _cf["ctypes"]
        # FILE_READ_ATTRIBUTES, share read/write/delete, OPEN_EXISTING, BACKUP_SEMANTICS | OPEN_REPARSE_POINT
        h = k32.CreateFileW(path, 0x80, 7, None, 3, 0x02000000 | 0x00200000, None)
        if not h or h == wt.HANDLE(-1).value:
            return None
        try:
            buf = ct.create_string_buffer(8192)
            got = wt.DWORD(0)
            hr = cld.CfGetPlaceholderInfo(h, 0, buf, len(buf), ct.byref(got)) & 0xFFFFFFFF
        finally:
            k32.CloseHandle(h)
        if hr == 0 and got.value >= 8:
            return int.from_bytes(buf.raw[4:8], "little") == 1  # CF_PLACEHOLDER_BASIC_INFO.InSyncState
        if hr == 0x80070178:  # not a placeholder: inside a OneDrive folder (not taken up yet), or not OneDrive at all
            rb = ct.create_string_buffer(512)
            rgot = wt.DWORD(0)
            if (cld.CfGetSyncRootInfoByPath(path, 0, rb, len(rb), ct.byref(rgot)) & 0xFFFFFFFF) in (0, 0x800700EA):
                return False
        return None
    except Exception:  # noqa: BLE001 - cannot tell: do not block on it
        return None


def _key(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


def _fmt_time(ts: float) -> str:
    return _dt.datetime.fromtimestamp(ts).strftime("%b %d %H:%M").replace(" 0", " ")


def sync_wait_reason(path: str) -> str | None:
    """Why a write to the tracker must wait for OneDrive, or None. Writing on top of changes OneDrive has not taken up
    splits the tracker into two versions that Excel cannot merge (a change written here then cannot upload, and
    teammates' edits stop arriving). The one exception is the dashboard's own write still uploading, for
    at most OWN_WRITE_GRACE from the first write that had not uploaded; it ends as soon as OneDrive shows it in sync."""
    global _own_last
    state = onedrive_in_sync(path)
    k = _key(path)
    if state is not False:
        _seen_out.pop(k, None)
        own = _own_last
        if state is True and own and own[0] == k:
            _own_last = ()  # uploaded: the exception ends with it
        return None
    try:
        st = os.stat(path)
    except OSError:
        return None
    _seen_out.setdefault(k, time.time())
    own = _own_last
    if (own and own[0] == k and own[1] == st.st_size and own[2] == st.st_mtime_ns
            and time.time() - own[3] < OWN_WRITE_GRACE):
        return None
    return ("OneDrive has not finished syncing the tracker on this PC (last changed here " + _fmt_time(st.st_mtime) + "). "
            "Writing now could split it into two versions, so writes wait until OneDrive shows it in sync")


def stuck_note(path: str) -> str | None:
    """A warning once the tracker has been out of sync for STUCK_AFTER, whatever its cause (the dashboard's own write
    included), else None. The reading must hold for CONFIRM_AFTER, so a quick download does not count; the time is then
    counted from the earlier of the first reading and the file's last change on this PC, so a copy stuck since yesterday
    is reported within about two minutes of the server starting. Call it about once a minute."""
    sync_wait_reason(path)
    first = _seen_out.get(_key(path))
    if first is None or time.time() - first < CONFIRM_AFTER:
        return None
    try:
        st = os.stat(path)
    except OSError:
        return None
    if time.time() - min(first, st.st_mtime) < STUCK_AFTER:
        return None
    return ("OneDrive has not finished syncing the tracker on this PC since " + _fmt_time(min(first, st.st_mtime)) +
            ". SharePoint and this PC may now hold different versions: the dashboard may show old tracker data, and "
            "tracker edits from the dashboard wait. Click the OneDrive icon in the taskbar, or open the tracker in desktop "
            "Excel, to resolve it")


def _write_chain_start(path: str) -> float:
    """When the current run of unsent dashboard writes began: the earlier write's time if it has not uploaded yet."""
    own = _own_last
    if own and own[0] == _key(path) and onedrive_in_sync(path) is False:
        return own[3]
    return time.time()


def _remember_own_write(path: str, chain_start: float) -> None:
    global _own_last
    try:
        st = os.stat(path)
    except OSError:
        return
    _own_last = (_key(path), st.st_size, st.st_mtime_ns, chain_start)
    _seen_out.setdefault(_key(path), chain_start)  # the warning clock starts with the write


# ---------------------------------------------------------------- locate and read
def _excel_running() -> bool:
    if os.name != "nt":
        return True
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq EXCEL.EXE", "/NH"], capture_output=True, text=True,
                             timeout=10).stdout
        return "excel.exe" in out.lower()
    except Exception:  # noqa: BLE001
        return True   # cannot tell: assume it is


def lock_holder(path: str) -> str | None:
    """Who has the workbook open in desktop Excel on this PC (its ~$ owner file), or None. An owner file left behind
    while Excel is not running (after a crash) is stale and ignored."""
    folder, name = os.path.split(path)
    for cand in {os.path.join(folder, "~$" + name[2:]), os.path.join(folder, "~$" + name)}:
        if os.path.exists(cand):
            if not _excel_running():
                return None
            try:
                raw = open(cand, "rb").read(120)
                who = raw[1:1 + raw[0]].decode("latin-1").strip() if raw else ""
            except OSError:
                who = ""
            return who or "someone"
    return None


def read_table(path: str) -> tuple[list[str], dict[int, dict[str, Any]], int]:
    """Header names of the Renewals sheet, every data row {row: {header: value}}, and the table's last row.
    Reads a fresh private copy every time (no cache), so a read right after a write sees the write."""
    import openpyxl
    tmpdir = tempfile.mkdtemp(prefix="tracker_read_")
    try:
        src = os.path.join(tmpdir, "t.xlsx")
        try:
            shutil.copyfile(path, src)
        except PermissionError:
            data = util._read_shared(path)
            if data is None:
                raise TrackerBusy("the tracker is locked; try again in a minute")
            open(src, "wb").write(data)
        with zipfile.ZipFile(src) as z:
            spart = _part_for_sheet(z, SHEET)
            tpart = _table_part(z, spart)
            table_last = None
            if tpart:
                m = re.search(r'\bref="[A-Z]+\d+:[A-Z]+(\d+)"', z.read(tpart).decode("utf-8"))
                table_last = int(m.group(1)) if m else None
        wb = openpyxl.load_workbook(src, data_only=False, read_only=True)
        try:
            rows = util.sheet_rows(wb[SHEET])
        finally:
            wb.close()
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    header = [str(h).strip() if h is not None else "" for h in rows[0]]
    data: dict[int, dict[str, Any]] = {}
    for i, r in enumerate(rows[1:], start=2):
        if any(v not in (None, "") for v in r):
            data[i] = {h: (r[j] if j < len(r) else None) for j, h in enumerate(header) if h}
    return header, data, (table_last or (max(data) if data else 1))


def _letter(index: int) -> str:
    s, n = "", index + 1
    while n:
        n, rem = divmod(n - 1, 26)
        s = chr(65 + rem) + s
    return s


def _col_index(letters: str) -> int:
    n = 0
    for ch in letters:
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def norm_title(t: Any) -> str:
    return re.sub(r"\s+", " ", str(t or "")).strip().lower()


def coerce(column: str, value: Any) -> Any:
    """The value as it should sit in the cell: a float for money, a date for date columns, else text or None."""
    if value in (None, ""):
        return None
    if is_money(column):
        n = util.to_number(value)
        if n is None or n < 0:
            raise TrackerError(f"{column}: {value!r} is not an amount")
        return round(float(n), 2)
    if column in DATES:
        if isinstance(value, _dt.datetime):
            value = value.date()
        iso = value.isoformat() if isinstance(value, _dt.date) else util.to_iso_date(value)
        if not iso or not ("2000-01-01" <= iso <= "2100-12-31"):
            raise TrackerError(f"{column}: {value!r} is not a date between 2000 and 2100")
        return _dt.date.fromisoformat(iso)
    return str(value).strip()


def same(column: str, a: Any, b: Any) -> bool:
    """Whether two cell values are the same for this column (money to the cent, dates by day, text trimmed)."""
    if is_money(column):
        x, y = util.to_number(a), util.to_number(b)
        return (x is None and y is None) or (x is not None and y is not None and abs(x - y) < 0.006)
    if column in DATES:
        da = util.to_iso_date(a) if a not in (None, "") else None
        db = util.to_iso_date(b) if b not in (None, "") else None
        return da == db
    return (str(a).strip() if a not in (None, "") else None) == (str(b).strip() if b not in (None, "") else None)


# ---------------------------------------------------------------- XML helpers
def _cell_xml(ref: str, style: str | None, value: Any) -> str:
    s = f' s="{style}"' if style else ""
    if value is None:
        return f'<c r="{ref}"{s}/>'
    if isinstance(value, _dt.date):
        return f'<c r="{ref}"{s}><v>{(value - EXCEL_EPOCH).days}</v></c>'
    if isinstance(value, float):
        return f'<c r="{ref}"{s}><v>{value:.2f}</v></c>'
    if isinstance(value, int):
        return f'<c r="{ref}"{s}><v>{value}</v></c>'
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", escape(str(value)))
    return f'<c r="{ref}"{s} t="inlineStr"><is><t xml:space="preserve">{text}</t></is></c>'


def _style_of(cell_xml: str) -> str | None:
    m = re.search(r'\ss="(\d+)"', cell_xml.split(">", 1)[0])
    return m.group(1) if m else None


def _style_above(sheet_xml: str, letter: str, row: int) -> str | None:
    """Style of the same column in the nearest row above, so a new cell keeps the column's date or money format."""
    for r in range(row - 1, 1, -1):
        m = re.search(rf'<c r="{letter}{r}"[^>]*?\ss="(\d+)"', sheet_xml)
        if m:
            return m.group(1)
    return None


def _set_cached(row_xml: str, ref: str, text: str | None) -> str:
    """Replace the cached value of a formula cell, keeping its formula."""
    m = re.search(rf'<c r="{ref}"(?:\s[^>]*)?>.*?</c>', row_xml, re.DOTALL)
    if not m or "<f" not in m.group(0):
        return row_xml
    cell = m.group(0)
    v = f"<v>{escape(text)}</v>" if text else ""
    cell2 = re.sub(r"<v>.*?</v>", v, cell, flags=re.DOTALL) if "<v>" in cell else cell.replace("</c>", v + "</c>")
    return row_xml[:m.start()] + cell2 + row_xml[m.end():]


def _patch_row(sheet_xml: str, row: int, edits: dict[str, Any], cached: dict[str, str | None]) -> str:
    m = re.search(rf'<row r="{row}"(?:\s[^>]*)?(?:/>|>.*?</row>)', sheet_xml, re.DOTALL)
    if not m:
        raise TrackerError(f"row {row} not found in the sheet (nothing written)")
    row_xml = m.group(0)
    if row_xml.endswith("/>"):
        row_xml = row_xml[:-2] + "></row>"
    for letter, value in edits.items():
        ref = f"{letter}{row}"
        ex = re.search(rf'<c r="{ref}"(?:\s[^>]*?)?(?:/>|>.*?</c>)', row_xml, re.DOTALL)
        if ex:
            if "<f" in ex.group(0):
                raise TrackerError(f"{ref} holds a formula; it is not overwritten")
            row_xml = row_xml[:ex.start()] + _cell_xml(ref, _style_of(ex.group(0)), value) + row_xml[ex.end():]
            continue
        later = [c for c in re.finditer(r'<c r="([A-Z]+)\d+"', row_xml) if _col_index(c.group(1)) > _col_index(letter)]
        at = later[0].start() if later else row_xml.rindex("</row>")
        row_xml = row_xml[:at] + _cell_xml(ref, _style_above(sheet_xml, letter, row), value) + row_xml[at:]
    for letter, text in cached.items():
        row_xml = _set_cached(row_xml, f"{letter}{row}", text)
    return sheet_xml[:m.start()] + row_xml + sheet_xml[m.end():]


def _bump_ranges(text: str, attr: str, last: int, new_last: int) -> str:
    """In every attr="..." value, move range ends on row `last` to `new_last` (A2:A227 -> A2:A228)."""
    def fix(m: re.Match) -> str:
        val = re.sub(rf"(:\$?[A-Z]+\$?){last}(?!\d)", rf"\g<1>{new_last}", m.group(2))
        return f'{m.group(1)}"{val}"'
    return re.sub(rf'(\b{attr}=)"([^"]*)"', fix, text)


def _formula_for_row(formula: str, row: int) -> str:
    """Row-2 formula text with its row-2 cell references moved to `row`."""
    return re.sub(r"(?<![A-Za-z$])(\$?[A-Z]{1,3})2(?!\d)", rf"\g<1>{row}", formula)


def _force_recalc(workbook_xml: str) -> str:
    if "fullCalcOnLoad" in workbook_xml:
        return workbook_xml
    if "<calcPr" in workbook_xml:
        return re.sub(r"<calcPr\b", '<calcPr fullCalcOnLoad="1"', workbook_xml, count=1)
    return workbook_xml.replace("</workbook>", '<calcPr fullCalcOnLoad="1"/></workbook>')


def _touch_modified(core_xml: str) -> str:
    """docProps/core.xml: set the "last modified" stamp to now, so the dashboard's as-of moves with the write."""
    now = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return re.sub(r"(<dcterms:modified[^>]*>)[^<]*(</dcterms:modified>)", rf"\g<1>{now}\g<2>", core_xml, count=1)


def _part_for_sheet(z: zipfile.ZipFile, sheet: str) -> str:
    wb = z.read("xl/workbook.xml").decode("utf-8")
    m = re.search(rf'<sheet\b[^>]*\bname="{re.escape(sheet)}"[^>]*\br:id="([^"]+)"', wb)
    if not m:
        raise TrackerError(f"sheet {sheet!r} not found")
    rels = z.read("xl/_rels/workbook.xml.rels").decode("utf-8")
    t = re.search(rf'<Relationship\b[^>]*\bId="{m.group(1)}"[^>]*\bTarget="([^"]+)"', rels) or \
        re.search(rf'<Relationship\b[^>]*\bTarget="([^"]+)"[^>]*\bId="{m.group(1)}"', rels)
    target = t.group(1).lstrip("/")
    return target if target.startswith("xl/") else "xl/" + target


def _table_part(z: zipfile.ZipFile, sheet_part: str) -> str | None:
    rel = sheet_part.replace("worksheets/", "worksheets/_rels/") + ".rels"
    if rel not in z.namelist():
        return None
    m = re.search(r'Target="\.\./tables/([^"]+)"', z.read(rel).decode("utf-8"))
    return f"xl/tables/{m.group(1)}" if m else None


# ---------------------------------------------------------------- the write
def _status_and_quarter(values: dict[str, Any], today: _dt.date) -> tuple[str, str | None]:
    from server.loaders.renewals_sheet import _po_issued, status_for
    end = values.get("End Date")
    if isinstance(end, _dt.datetime):
        end = end.date()
    end_iso = end.isoformat() if isinstance(end, _dt.date) else util.to_iso_date(end)
    return status_for(_po_issued(values.get("PO Issued?")), end_iso, today), util.fiscal_quarter(end_iso)


def backup(path: str, backup_dir: str, reason: str) -> str:
    os.makedirs(backup_dir, exist_ok=True)
    _seq[0] += 1
    stamp = time.strftime("%Y-%m-%d %H%M%S")
    dest = os.path.join(backup_dir, f"{stamp}-{_seq[0] % 1000:03d} {util.slug(reason)[:40]} - {os.path.basename(path)}")
    shutil.copyfile(path, dest)
    old = sorted(glob.glob(os.path.join(backup_dir, "20??-??-?? ??????-??? *.xlsx")))
    for p in old[:-BACKUP_KEEP]:
        try:
            os.remove(p)
        except OSError:
            pass
    return dest


def write(path: str, edits: list[dict], new_rows: list[dict] | None = None, *, backup_dir: str, reason: str,
          today: _dt.date | None = None, make_backup: bool = True) -> dict:
    """Apply edits [{"title", "row" (hint), "column" (header name), "value", optional "expect"}] and append new_rows
    [{header: value}] after the table's last row.

    "expect" is the value the change was based on; if the cell now holds something else the edit is refused
    (TrackerConflict, nothing written). A new row whose title is already on the tracker is refused (TrackerError).
    Returns {"written": [{title, row, column, old, new}], "rows_added": [{row, title}], "backup": path or None}.
    """
    new_rows = new_rows or []
    today = today or _dt.date.today()
    with WRITE_LOCK:
        who = lock_holder(path)
        if who:
            raise TrackerBusy(f"the tracker is open in Excel ({who}); close it there and try again")
        wait = sync_wait_reason(path)
        if wait:
            raise TrackerBusy(wait)
        chain_start = _write_chain_start(path)
        header, data, table_last = read_table(path)
        letter = {h: _letter(i) for i, h in enumerate(header) if h}
        for need in ("Title", "End Date", "PO Issued?"):
            if need not in letter:
                raise TrackerError(f"the Renewals sheet has no {need!r} column")
        by_title: dict[str, list[int]] = {}
        for rn, vals in data.items():
            by_title.setdefault(norm_title(vals.get("Title")), []).append(rn)

        per_row: dict[int, dict[str, Any]] = {}
        written, conflicts, current = [], [], {}
        for k, ed in enumerate(edits):
            col = ed["column"]
            if not writable(col) or col not in letter:
                raise TrackerError(f"column {col!r} cannot be written")
            rn = ed.get("row")
            if not rn or rn not in data or norm_title(data[rn].get("Title")) != norm_title(ed["title"]):
                hits = by_title.get(norm_title(ed["title"]), [])
                if len(hits) != 1:
                    raise TrackerError(f"{ed['title']!r}: {'no row' if not hits else 'more than one row'} with that title")
                rn = hits[0]
            if "expect" in ed and not same(col, data[rn].get(col), ed["expect"]):
                conflicts.append(k)
                current[k] = data[rn].get(col)
                continue
            val = coerce(col, ed["value"])
            per_row.setdefault(rn, {})[col] = val
            written.append({"title": data[rn].get("Title"), "row": rn, "column": col, "old": data[rn].get(col), "new": val})
        if conflicts:
            names = ", ".join(f"{edits[k]['title']} {edits[k]['column']}" for k in conflicts[:5])
            raise TrackerConflict(f"changed in the tracker since this change was prepared: {names}", conflicts, current)
        clean_rows = []
        for vals in new_rows:
            clean = {}
            for h, v in vals.items():
                if not writable(h) or h not in letter:
                    raise TrackerError(f"new row: column {h!r} cannot be written")
                clean[h] = coerce(h, v)
            if not clean.get("Title"):
                raise TrackerError("new row has no Title")
            if by_title.get(norm_title(clean["Title"])):
                raise TrackerError(f"{clean['Title']!r} is already on the tracker")
            by_title[norm_title(clean["Title"])] = [-1]   # no duplicates within this write either
            clean_rows.append(clean)

        backup_path = backup(path, backup_dir, reason) if make_backup else None
        original = open(path, "rb").read()
        tmpdir = tempfile.mkdtemp(prefix="tracker_write_")
        tmp = os.path.join(tmpdir, os.path.basename(path))
        added = []
        try:
            with zipfile.ZipFile(path) as src:
                spart = _part_for_sheet(src, SHEET)
                tpart = _table_part(src, spart)
                with zipfile.ZipFile(tmp, "w") as dst:
                    for info in src.infolist():
                        raw = src.read(info.filename)
                        if info.filename == spart:
                            sx = raw.decode("utf-8")
                            for rn, cols in sorted(per_row.items()):
                                merged = dict(data[rn])
                                merged.update(cols)
                                cached = {}
                                if {"End Date", "PO Issued?"} & set(cols):
                                    st, qtr = _status_and_quarter(merged, today)
                                    if "Renewal Status" in letter:
                                        cached[letter["Renewal Status"]] = st
                                    if "FY Qtr Due" in letter:
                                        cached[letter["FY Qtr Due"]] = qtr
                                sx = _patch_row(sx, rn, {letter[c]: v for c, v in cols.items()}, cached)
                            if clean_rows:
                                sx, added = _append_rows(sx, src.read(tpart).decode("utf-8") if tpart else "", header, letter,
                                                         table_last, clean_rows, today)
                            raw = sx.encode("utf-8")
                        elif tpart and info.filename == tpart and clean_rows:
                            raw = _bump_ranges(raw.decode("utf-8"), "ref", table_last, table_last + len(clean_rows)).encode("utf-8")
                        elif info.filename == "xl/workbook.xml":
                            raw = _force_recalc(raw.decode("utf-8")).encode("utf-8")
                        elif info.filename == "docProps/core.xml":
                            raw = _touch_modified(raw.decode("utf-8")).encode("utf-8")
                        dst.writestr(info, raw, compress_type=info.compress_type)
            if open(path, "rb").read() != original:
                raise TrackerError("the tracker changed while writing; nothing written, try again")
            try:
                _copy_with_retry(tmp, path)
            except Exception:
                try:
                    if open(path, "rb").read() != original:   # a partial copy: put the original back
                        _write_bytes_with_retry(original, path)
                except OSError:
                    pass
                raise
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

        # re-read and compare; put the original back on any mismatch
        try:
            _h2, data2, _l2 = read_table(path)
            for w in written:
                got = data2.get(w["row"], {}).get(w["column"])
                if not same(w["column"], got, w["new"]):
                    raise TrackerError(f"{w['title']} {w['column']}: wrote {w['new']!r} but read back {got!r}")
            for a in added:
                if norm_title(data2.get(a["row"], {}).get("Title")) != norm_title(a["title"]):
                    raise TrackerError(f"new row {a['row']} ({a['title']}) did not read back")
        except Exception:
            _write_bytes_with_retry(original, path)
            raise
        _remember_own_write(path, chain_start)
        for w in written:
            for k in ("old", "new"):
                if isinstance(w[k], (_dt.date, _dt.datetime)):
                    w[k] = w[k].isoformat()[:10]
        return {"written": written, "rows_added": added, "backup": backup_path}


def _copy_with_retry(src: str, dst: str, tries: int = 6) -> None:
    """Overwrite in place (the synced file keeps its identity, so OneDrive uploads a new version)."""
    for i in range(tries):
        try:
            shutil.copyfile(src, dst)
            return
        except PermissionError:
            if i == tries - 1:
                raise TrackerBusy("the tracker is locked (OneDrive or Excel); try again in a minute")
            time.sleep(1.5)


def _write_bytes_with_retry(data: bytes, dst: str, tries: int = 10) -> None:
    for i in range(tries):
        try:
            with open(dst, "wb") as fh:
                fh.write(data)
            return
        except PermissionError:
            if i == tries - 1:
                raise
            time.sleep(1.5)


def _append_rows(sx: str, table_xml: str, header: list[str], letter: dict[str, str], table_last: int,
                 new_rows: list[dict], today: _dt.date) -> tuple[str, list[dict]]:
    """Add rows right after the table's last row, with the status and quarter formulas and each column's usual style."""
    # anything already sitting below the table would collide with the new rows: refuse rather than guess
    below = [int(n) for n in re.findall(r'<row r="(\d+)"', sx) if int(n) > table_last]
    if below:
        raise TrackerError(f"the Renewals sheet has rows below the table (row {min(below)}); add the title by hand "
                           "or clear those rows")
    styles: dict[str, str | None] = {}
    for L in letter.values():
        found = Counter(re.findall(rf'<c r="{L}\d+"[^>]*?\ss="(\d+)"', sx))
        styles[L] = found.most_common(1)[0][0] if found else None
    m_last = re.search(rf'<row r="{table_last}"([^>]*)>', sx)
    attrs = m_last.group(1) if m_last else ' spans="1:18"'
    attrs = re.sub(r'\s(?:r|hidden|collapsed|outlineLevel)="[^"]*"', "", attrs).rstrip("/")
    f_status = None
    m = re.search(r"<calculatedColumnFormula>(.*?)</calculatedColumnFormula>", table_xml, re.DOTALL)
    if m:
        f_status = m.group(1)
    if f_status is None:
        m3 = re.search(rf'<c r="{letter.get("Renewal Status", "A")}2"[^>]*>\s*<f[^>]*>(.*?)</f>', sx, re.DOTALL)
        f_status = m3.group(1) if m3 else None
    qtr_letter = letter.get("FY Qtr Due")
    f_qtr = None
    if qtr_letter:
        m2 = re.search(rf'<c r="{qtr_letter}2"[^>]*>\s*<f[^>]*>(.*?)</f>', sx, re.DOTALL)
        f_qtr = m2.group(1) if m2 else None
    xml_rows, added = [], []
    for i, clean in enumerate(new_rows):
        rn = table_last + 1 + i
        st, qtr = _status_and_quarter(clean, today)
        cells = []
        for h in header:
            if not h:
                continue
            L = letter[h]
            ref = f"{L}{rn}"
            sty = styles.get(L)
            s = f' s="{sty}"' if sty else ""
            if h == "Renewal Status" and f_status:
                cells.append(f'<c r="{ref}"{s} t="str"><f ca="1">{_formula_for_row(f_status, rn)}</f><v>{escape(st)}</v></c>')
            elif h == "FY Qtr Due" and f_qtr:
                cells.append(f'<c r="{ref}"{s} t="str"><f>{_formula_for_row(f_qtr, rn)}</f><v>{escape(qtr or "")}</v></c>')
            else:
                cells.append(_cell_xml(ref, sty, clean.get(h)))
        xml_rows.append(f'<row r="{rn}"{attrs}>' + "".join(cells) + "</row>")
        added.append({"row": rn, "title": clean["Title"]})
    new_last = table_last + len(new_rows)
    end = re.search(rf'<row r="{table_last}"(?:\s[^>]*)?(?:/>|>.*?</row>)', sx, re.DOTALL)
    at = end.end() if end else sx.index("</sheetData>")
    sx = sx[:at] + "".join(xml_rows) + sx[at:]
    sx = re.sub(r"<dimension\b[^>]*/>", lambda mm: _bump_ranges(mm.group(0), "ref", table_last, new_last), sx, count=1)
    sx = _bump_ranges(sx, "sqref", table_last, new_last)     # color rules and dropdowns
    return sx, added
