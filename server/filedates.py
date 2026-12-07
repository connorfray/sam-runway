"""Real file dates for the vendor library.

A bulk upload or a library move can leave most files carrying the time of the upload, not the date of the
document. A source that reads file dates names those windows and a file of original dates in its options
(config/sources.json):

    "upload_stamp_windows": [["<ISO start of the upload>", "<ISO end of the upload>"]],
    "original_dates_file": "<path to a JSON file of original dates>"

A modified time inside a window is replaced by the original time when the file is listed there, and is otherwise
unknown (None). An unknown date is left out of the newest, oldest and "newer than the brief" figures rather than
guessed. The dates file maps a path under the library root (lowercase, backslashes) to a local ISO time. With no
windows configured every modified time is taken as it is.
"""
from __future__ import annotations

import os
import time

from . import util


def _epoch(iso: str) -> float:
    return time.mktime(time.strptime(str(iso)[:19], "%Y-%m-%dT%H:%M:%S"))


class FileDates:
    def __init__(self, root: str, opts: dict | None, warnings: list[str] | None = None) -> None:
        opts = opts if isinstance(opts, dict) else {}
        self.root = os.path.normcase(os.path.abspath(root)) if root else ""
        self.windows: list[tuple[float, float]] = []
        self.originals: dict[str, float] = {}
        self.restored = 0  # stamped files given their original date
        self.unknown = 0   # stamped files with no known date
        self._hours: dict[int, set] = {}  # clock hour -> files modified in it that no window covers
        warnings = warnings if warnings is not None else []
        for pair in opts.get("upload_stamp_windows") or []:
            try:
                self.windows.append((_epoch(pair[0]), _epoch(pair[1])))
            except (TypeError, ValueError, IndexError, OverflowError):
                warnings.append(f"upload_stamp_windows entry {pair!r} is not a pair of local ISO times; ignored")
        source = util.expand(str(opts.get("original_dates_file") or ""))
        if self.windows and source:
            doc = util.read_json(source, None)
            files = doc.get("files") if isinstance(doc, dict) else None
            if not isinstance(files, dict):
                warnings.append(f"original_dates_file could not be read ({source}); files with the upload date count as undated")
            else:
                for rel, iso in files.items():
                    try:
                        self.originals[str(rel).lower().replace("/", os.sep)] = _epoch(iso)
                    except (TypeError, ValueError, OverflowError):
                        continue

    @property
    def active(self) -> bool:
        return bool(self.windows)

    def stamped(self, mtime: float | None) -> bool:
        return mtime is not None and any(lo <= mtime <= hi for lo, hi in self.windows)

    def real(self, path: str, mtime: float | None) -> float | None:
        """The file's own modified time, the original time for a file that carries the upload stamp, or None when the
        stamp is all there is."""
        if mtime is None:
            return None
        rel = os.path.normcase(os.path.abspath(path))
        if self.root and rel.startswith(self.root + os.sep):
            rel = rel[len(self.root) + 1:]
        if not self.stamped(mtime):
            self._hours.setdefault(int(mtime // 3600), set()).add(rel)
            return mtime
        hit = self.originals.get(rel.lower())
        if hit is None:
            self.unknown += 1
            return None
        self.restored += 1
        return hit

    def bulk_hours(self, min_files: int = 20, min_folders: int = 8) -> list[dict]:
        """Clock hours in which many files in many top-level folders were modified and no window covers them: the mark
        of a bulk change (an upload, a tool run over the library), not of documents being edited. Newest first."""
        out = []
        for hour, rels in self._hours.items():
            tops = {r.split(os.sep)[0] for r in rels}
            if len(rels) >= min_files and len(tops) >= min_folders:
                out.append({"from": time.strftime("%Y-%m-%d %H:00", time.localtime(hour * 3600)),
                            "files": len(rels), "folders": len(tops)})
        return sorted(out, key=lambda r: r["from"], reverse=True)
