"""Keeps the live dashboard current: a file signature for every source, and the decision to re-read.

The server reads its source files when it starts and when someone presses Refresh data. Between those, this
module tells it when a file it has read has changed (a tracker edit made by a colleague arriving through OneDrive,
a new ServiceNow export, a new brief), when the date has rolled over (statuses and day counts are as of a day), and
when the data is simply old. The check reads file names, sizes and modified times only; it never opens a file.

Settings (config/dashboard.json "auto_refresh"), all optional:
    enabled          true   false turns the automatic re-read off (the header then shows how far behind the data is)
    check_seconds    30     how often the files are checked
    quiet_seconds    10     a file still being written is read once it has been still for this long
    folders_minutes  10     how often the vendor folder trees are checked (thousands of files)
    max_age_hours    6      re-read anyway when the data is older than this
    retry_minutes    10     how often a source that failed to read is tried again (after two quick tries)
"""
from __future__ import annotations

import fnmatch
import os
import time
import zlib
from typing import Any

from . import util

# sources that read a whole folder tree: their signature is a walk, done every folders_minutes
TREE_TYPES = ("vendor_folders", "vendor_briefs")

DEFAULTS = {"enabled": True, "check_seconds": 30, "quiet_seconds": 10, "folders_minutes": 10, "max_age_hours": 6,
            "retry_minutes": 10}
_LIMITS = {"check_seconds": (10, 3600), "quiet_seconds": (0, 600), "folders_minutes": (1, 1440),
           "max_age_hours": (0.25, 168), "retry_minutes": (1, 1440)}


def settings(config: dict | None) -> dict:
    """The auto_refresh settings with defaults filled in and out-of-range numbers clamped."""
    raw = (config or {}).get("auto_refresh")
    raw = raw if isinstance(raw, dict) else {}
    out = dict(DEFAULTS)
    out["enabled"] = raw.get("enabled", True) is not False
    for key, (low, high) in _LIMITS.items():
        try:
            out[key] = min(high, max(low, float(raw.get(key, DEFAULTS[key]))))
        except (TypeError, ValueError):
            out[key] = DEFAULTS[key]
    return out


def _stat(path: str) -> tuple[int, int] | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return st.st_mtime_ns, st.st_size


def tree_signature(root: str) -> tuple[tuple, float]:
    """(signature, newest modified time) of every file under root: count, total size, newest time and a checksum of the
    relative names, so an added, removed, renamed or rewritten file changes it. Reads the folder listings only."""
    count = size = newest = names = 0
    stack = [root]
    while stack:
        folder = stack.pop()
        try:
            entries = list(os.scandir(folder))
        except OSError:
            continue
        for entry in entries:
            try:
                if entry.is_symlink():
                    continue
                if entry.is_dir(follow_symlinks=False):
                    stack.append(entry.path)
                    continue
                st = entry.stat(follow_symlinks=False)
            except OSError:
                continue
            count += 1
            size += st.st_size
            newest = max(newest, st.st_mtime_ns)
            names = (names + zlib.crc32(os.path.relpath(entry.path, root).lower().encode("utf-8", "replace"))) & 0xFFFFFFFFFFFF
    return ("tree", count, size, newest, names), newest / 1e9


def signature(src: dict, deep: bool = True, tree_cache: dict | None = None) -> tuple[Any, float]:
    """(signature, newest modified time in seconds) of the files one source reads, from its sources.json entry alone.

    A file: its time and size. A folder with a glob: every matching file, so a new export or a second tracker copy
    shows. A folder tree (vendor folders, briefs): a walk, taken when deep is true and otherwise carried over from
    tree_cache. A plain folder: the files its options name (the knowledge notes)."""
    path = util.expand(str(src.get("path") or ""))
    pattern = src.get("glob")
    parts: list = []
    newest = 0.0
    if not path:
        return ("no path",), 0.0
    if os.path.isfile(path):
        st = _stat(path)
        parts.append(("file", os.path.basename(path).lower(), st))
        newest = (st[0] / 1e9) if st else 0.0
    elif os.path.isdir(path):
        if pattern:
            try:
                names = sorted(n for n in os.listdir(path) if fnmatch.fnmatch(n.lower(), str(pattern).lower()))
            except OSError:
                names = []
            for n in names:
                full = os.path.join(path, n)
                if not os.path.isfile(full):
                    continue
                st = _stat(full)
                parts.append(("file", n.lower(), st))
                if st:
                    newest = max(newest, st[0] / 1e9)
        elif src.get("type") in TREE_TYPES:
            key = os.path.normcase(os.path.abspath(path))
            cache = tree_cache if tree_cache is not None else {}
            if deep or key not in cache:
                cache[key] = tree_signature(path)
            sig, newest = cache[key]
            parts.append(sig)
        else:
            opts = src.get("options") if isinstance(src.get("options"), dict) else {}
            for name in sorted(str(v) for v in opts.values() if isinstance(v, str) and v):
                full = name if os.path.isabs(name) else os.path.join(path, name)
                if os.path.isfile(full):
                    st = _stat(full)
                    parts.append(("file", os.path.basename(full).lower(), st))
                    if st:
                        newest = max(newest, st[0] / 1e9)
    else:
        parts.append(("missing", path.lower()))
    return tuple(parts), newest


def collect(sources_cfg: dict | None, deep: bool = True, tree_cache: dict | None = None) -> dict[str, dict]:
    """{source id: {"sig", "newest", "label"}} for every enabled source. One tree walk per folder, shared by the
    sources that read the same folder."""
    out: dict[str, dict] = {}
    shared = tree_cache if tree_cache is not None else {}
    walked: set[str] = set()
    for src in (sources_cfg or {}).get("sources", []) or []:
        if not isinstance(src, dict) or src.get("enabled", True) is False:
            continue
        sid = src.get("id") or util.slug(src.get("label", "source"))
        want_deep = deep
        if src.get("type") in TREE_TYPES:
            key = os.path.normcase(os.path.abspath(util.expand(str(src.get("path") or ""))))
            want_deep = deep and key not in walked
            walked.add(key)
        try:
            sig, newest = signature(src, want_deep, shared)
        except Exception as exc:  # noqa: BLE001 - a source that cannot be checked must not stop the others
            sig, newest = ("unreadable", f"{type(exc).__name__}: {exc}"), 0.0
        out[sid] = {"sig": sig, "newest": newest, "label": src.get("short") or src.get("label") or sid}
    return out


def decide(now: float, today: str, sigs: dict[str, dict], loaded: dict[str, Any], data_today: str | None,
           refreshed_ts: float, opts: dict, mem: dict) -> dict:
    """What one check found and whether to re-read now.

    sigs: collect() now. loaded: the signature of each source as it was last read successfully (a source that failed to
    read is absent). mem: a dict the caller keeps between checks (previous signatures, when a source was first seen
    changed, retry times). Returns {"reason": text or None, "behind": [...], "failed": [...]}."""
    prev = mem.setdefault("prev", {})
    since = mem.setdefault("since", {})
    behind, settled, failed = [], [], []
    for sid, s in sigs.items():
        if sid not in loaded:
            failed.append(sid)
            continue
        if loaded[sid] == s["sig"]:
            since.pop(sid, None)
            continue
        first = since.setdefault(sid, now)
        behind.append({"id": sid, "label": s["label"], "minutes": int((now - first) // 60)})
        still = prev.get(sid) == s["sig"]                          # the same on two checks in a row
        quiet = now - (s["newest"] or 0) >= opts["quiet_seconds"]  # or not written in the last few seconds
        if still or quiet:
            settled.append(s["label"])
    for sid in list(since):
        if sid not in sigs:
            since.pop(sid, None)
    mem["prev"] = {sid: s["sig"] for sid, s in sigs.items()}
    reason = None
    if data_today and today != data_today:
        reason = "new day"
    elif settled:
        reason = ", ".join(settled[:3]) + (" and more" if len(settled) > 3 else "") + " changed"
    elif failed and now >= mem.get("retry_at", 0):
        tries = mem.get("retry_count", 0) + 1
        mem["retry_count"] = tries
        mem["retry_at"] = now + (60 * tries if tries <= 2 else opts["retry_minutes"] * 60)
        reason = "trying again: " + ", ".join(sigs[sid]["label"] for sid in failed[:3])
    elif refreshed_ts and now - refreshed_ts > opts["max_age_hours"] * 3600:
        reason = "routine re-read"
    if not failed:
        mem["retry_count"], mem["retry_at"] = 0, 0
    return {"reason": reason, "behind": behind,
            "failed": [{"id": sid, "label": sigs[sid]["label"]} for sid in failed]}


def process_running(image: str) -> bool | None:
    """True or False when a program with this file name (for example "OneDrive.exe") is running on Windows; None when
    that cannot be told. Uses the process list in memory, so no console window opens."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes as wt

        class Entry(ctypes.Structure):
            _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
                        ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wt.DWORD), ("cntThreads", wt.DWORD),
                        ("th32ParentProcessID", wt.DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", wt.DWORD),
                        ("szExeFile", ctypes.c_wchar * 260)]

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateToolhelp32Snapshot.restype = wt.HANDLE
        k32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
        k32.Process32FirstW.argtypes = [wt.HANDLE, ctypes.POINTER(Entry)]
        k32.Process32NextW.argtypes = [wt.HANDLE, ctypes.POINTER(Entry)]
        k32.CloseHandle.argtypes = [wt.HANDLE]
        snap = k32.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
        if not snap or snap == wt.HANDLE(-1).value:
            return None
        try:
            entry = Entry()
            entry.dwSize = ctypes.sizeof(Entry)
            ok = k32.Process32FirstW(snap, ctypes.byref(entry))
            want = image.lower()
            while ok:
                if entry.szExeFile.lower() == want:
                    return True
                ok = k32.Process32NextW(snap, ctypes.byref(entry))
            return False
        finally:
            k32.CloseHandle(snap)
    except Exception:  # noqa: BLE001 - cannot tell
        return None


def stamp(ts: float | None = None) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts) if ts else time.localtime())
