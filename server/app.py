#!/usr/bin/env python3
"""SAM Runway: local server, data refresh, and standalone snapshot builder.

Usage (Python 3.10 or newer; "Start Dashboard.bat" finds an interpreter for you on Windows):
    python server/app.py serve [--port 8765] [--no-browser] [--verbose]
    python server/app.py refresh          reload every source and print a status table
    python server/app.py build            refresh, then write snapshot/SAM_Runway_<date>.html
    python server/app.py check            validate config files, paths and loader availability
    python server/app.py title <name>     print what the dashboard knows about one title (from the saved cache)
    python server/app.py titles           print one compact row per title (from the saved cache)

serve binds 127.0.0.1:<port>; when that port is taken it tries the next nine and prints the one it used.

Everything is read from config/dashboard.json and config/sources.json. Paths there may be relative to the app
folder. Two features write outside the app folder and are off until the config turns them on: publishing a snapshot
to a shared folder ("publish": {"folder": ..., "on_refresh": true}) and tracker write-back
("tracker_write": {"enabled": true}). Nothing here creates scheduled tasks, startup entries or shortcuts.
"""
from __future__ import annotations

import argparse
import base64
import contextlib
import copy
import json
import mimetypes
import os
import re
import socket
import sys
import threading
import time
import traceback
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))  # make "server" importable as a package

from server import util  # noqa: E402
from server import snapshots  # noqa: E402
from server import privacy  # noqa: E402
from server import tracker_sync  # noqa: E402
from server import tracker_write  # noqa: E402
from server import title_facts  # noqa: E402
from server import watcher  # noqa: E402
from server import loaders as _loaders  # noqa: E402
from server.loaders import LoadContext, discover, load_all  # noqa: E402

# fonts are not in every Windows mimetypes registry; the pixel style serves its own .woff
mimetypes.add_type("font/woff", ".woff")
mimetypes.add_type("font/ttf", ".ttf")

try:
    from server import model  # noqa: E402
except Exception as _exc:  # pragma: no cover - model is optional while developing
    model = None
    _MODEL_IMPORT_ERROR = repr(_exc)
else:
    _MODEL_IMPORT_ERROR = None

CONFIG_FILES = {
    "config": os.path.join(util.CONFIG_DIR, "dashboard.json"),
    "sources": os.path.join(util.CONFIG_DIR, "sources.json"),
    "annotations": os.path.join(util.CONFIG_DIR, "annotations.json"),
}
CONFIG_DEFAULTS = {"config": {}, "sources": {"sources": []}, "annotations": {}}
BACKUP_DIR = os.path.join(util.CONFIG_DIR, "backups")  # rotating timestamped copies of config docs
BACKUPS_KEPT = 20
CACHE_FILE = os.path.join(util.CACHE_DIR, "datasets.json")
STATUS_FILE = os.path.join(util.CACHE_DIR, "last_refresh.json")
PUBLISH_STATUS_FILE = os.path.join(util.CACHE_DIR, "publish_status.json")  # the last publish, from any process
VERSION = "1.0.0"
APP_ID = "sam-runway"  # what /api/ping answers in "app", so a sibling tool can tell which program holds the port
DEMO_DIR = os.path.join(util.APP_DIR, "demo")  # where tools/demo/make_demo.py writes the made-up sources
_STARTED = str(int(time.time()))  # tells one server run from the next in status "data_version"
_WATCH_MEM: dict = {}  # the file watcher's memory between checks (server/watcher.py)

# datasets the model derives; kept from the last good run when the model fails
DERIVED_KEYS = ("entities", "events", "quality", "portfolio_summary", "price_history", "changes",
                "sn_spend", "sn_fy_spend", "sn_title_spend")
# keys the model stamps onto loader records; stripped before records are reused as a cached copy
MODEL_STAMP_KEYS = ("entity_id", "entity_ids", "annotation_key")
BOOTSTRAP_WAIT_SECONDS = 120

# /api/open launches only folders and these document types
OPEN_EXTENSIONS = {".pdf", ".docx", ".doc", ".xlsx", ".xlsm", ".xls", ".csv", ".msg", ".eml", ".md", ".txt",
                   ".pptx", ".png", ".jpg", ".tif", ".zip", ".html"}
CSP = ("default-src 'self'; connect-src 'self'; img-src 'self' data:; "
       "style-src 'self' 'unsafe-inline'; script-src 'self'")

TRACKER_WRITE_OFF = tracker_sync.WRITE_OFF  # the answer (HTTP 403) of every write route while write-back is off
NO_PUBLISH_ENV = "SAM_RUNWAY_NO_PUBLISH"  # set (to anything) and this process never publishes

# one lock across load, patch and atomic save of the config documents (dashboard, sources, annotations)
DOC_LOCK = threading.RLock()


class _Flight:
    """One in-flight refresh; later callers wait on it and share its result."""

    def __init__(self) -> None:
        self.event = threading.Event()
        self.result: dict | None = None
        self.error: BaseException | None = None
        self.publish = True  # false for an automatic re-read: the team copy keeps its own schedule


def tracker_write_enabled(config: dict | None) -> bool:
    """True only when dashboard.json has "tracker_write": {"enabled": true}. Everything that edits the tracker
    workbook, writes sync results into it, or saves an uploaded ServiceNow export next to the sources asks this."""
    return tracker_sync.write_enabled(config)


def source_profile(sources_doc: dict | None) -> str:
    """"demo" when every configured source path (path and also_paths, enabled or not) sits inside the app's demo
    folder, else "real". A config with no source path at all is "real": nothing says it is the demo."""
    paths: list[str] = []
    for src in (sources_doc or {}).get("sources") or []:
        if not isinstance(src, dict):
            continue
        extra = src.get("also_paths") or []
        extra = [extra] if isinstance(extra, str) else list(extra)
        paths += [str(p) for p in [src.get("path")] + extra if p]
    if not paths:
        return "real"
    return "demo" if all(util.is_under(p, [DEMO_DIR]) for p in paths) else "real"


def ping_payload() -> dict:
    """GET /api/ping: which program this is and which data it reads. No file is read and no refresh starts."""
    with STATE.lock:
        sources = STATE.sources
    return {"app": APP_ID, "version": VERSION, "profile": source_profile(sources)}


def _norm_roots(roots) -> list[str]:
    return [os.path.normcase(os.path.normpath(util.expand(str(r)))) for r in (roots or []) if r]


# ---------------------------------------------------------------- state
class State:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.config: dict = {}
        self.sources: dict = {}
        self.annotations: dict = {}
        self.config_errors: list[dict] = []  # [{file, error, line, column}] for docs that failed to parse
        self._good: set[str] = set()  # docs parsed successfully at least once
        self.datasets: dict = {}
        self.raw_datasets: dict | None = None  # loader output before the model ran (for cheap rebuilds)
        self.source_status: list = []
        self.model_info: dict = {}
        self.refreshed_at: str | None = None
        self.refreshing = False
        self.generation = 0  # bumped by every refresh; a rebuild that sees it change drops its result
        self.freeze_roots = False  # serve: roots are read once from sources.json at startup
        self.frozen_roots: list | None = None
        self._flight: _Flight | None = None
        self._docs_version = 0  # bumped by every API save of a config doc
        self._model_docs_version = 0  # _docs_version the current model output was built from
        self._rebuild_lock = threading.Lock()
        self._rebuild_pending = False
        self._rebuild_worker_alive = False
        self._cache_lock = threading.Lock()
        self.data_seq = 0  # bumped whenever self.datasets is replaced (refresh or model rebuild); the page reloads on a change
        self.data_today: str | None = None  # the day the data was read for: statuses and day counts are as of it
        self.loaded_sigs: dict = {}  # source id -> file signature taken just before its last good read (server/watcher.py)
        self.refreshed_ts = 0.0
        self.refresh_reason: str | None = None  # why the last refresh ran: startup, Refresh data, a changed file ...
        self.currency: dict = {}  # what the file watcher last saw (status "currency")

    # ---- config
    def load_configs(self) -> list[dict]:
        """Re-read the config docs. A doc that fails to parse keeps its last good copy in memory
        and is listed in config_errors (file, line, column)."""
        errors: list[dict] = []
        docs: dict = {}
        with DOC_LOCK:
            for which, path in CONFIG_FILES.items():
                try:
                    doc = util.read_json_strict(path, default=copy.deepcopy(CONFIG_DEFAULTS[which]))
                    if not isinstance(doc, dict):
                        raise util.ConfigError(path, "the top level must be a JSON object { ... }")
                except util.ConfigError as exc:
                    e = exc.as_dict()
                    e["error"] += ("; the dashboard keeps using the last good copy until the file is fixed"
                                   if which in self._good else "; the dashboard uses empty defaults until the file is fixed")
                    errors.append(e)
                    continue
                docs[which] = doc
        with self.lock:
            for which, doc in docs.items():
                setattr(self, which, doc)
                self._good.add(which)
                if which == "sources" and self.freeze_roots and self.frozen_roots is None:
                    self.frozen_roots = list(doc.get("roots") or [])
            self.config_errors = errors
            # every fiscal helper (loaders included) follows the configured first month
            util.set_fiscal_year_start_month(self.config.get("fiscal_year_start_month"))
        return errors

    def config_error(self, which: str) -> dict | None:
        name = os.path.basename(CONFIG_FILES[which])
        with self.lock:
            return next((e for e in self.config_errors if e.get("file") == name), None)

    def roots(self) -> list[str]:
        """The folders files may be opened, viewed or listed in: the "roots" of sources.json as absolute paths
        (a relative root is resolved against the app folder, see util.expand), plus the app folder itself."""
        with self.lock:
            roots = list(self.frozen_roots if self.frozen_roots is not None else (self.sources.get("roots", []) or []))
        out = [util.expand(r) for r in roots if isinstance(r, str) and r.strip()]
        out.append(util.APP_DIR)
        return out

    # ---- data
    def load_cache(self) -> None:
        cached = util.read_json(CACHE_FILE, None)
        if isinstance(cached, dict) and isinstance(cached.get("datasets"), dict):
            with self.lock:
                self.datasets = cached["datasets"]
                self.raw_datasets = cached.get("raw_datasets")
                self.source_status = cached.get("sources", [])
                self.model_info = cached.get("model", {})
                self.refreshed_at = cached.get("refreshed_at")
                self.data_today = cached.get("data_today") or str(self.refreshed_at or "")[:10] or None
                self.refresh_reason = cached.get("refresh_reason")
                try:
                    self.refreshed_ts = time.mktime(time.strptime(str(self.refreshed_at), "%Y-%m-%d %H:%M:%S"))
                except (TypeError, ValueError, OverflowError):
                    self.refreshed_ts = 0.0

    def refresh(self, wait_timeout: float | None = None, publish: bool = True, reason: str | None = None) -> dict:
        """Reload every source; sources that fail keep their cached copy.

        Only one refresh runs at a time. A caller that arrives while one is running waits for it
        (up to wait_timeout seconds, None = no limit) and returns that refresh's result.
        publish False (the automatic re-read) leaves the team copy alone: it is published by Refresh data, by a
        tracker edit and by the scheduled build. reason says why the refresh ran (shown with the data's age).
        """
        with self.lock:
            flight = self._flight
            leader = flight is None
            if leader:
                flight = self._flight = _Flight()
                flight.publish = bool(publish)
                self.refreshing = True
                self.generation += 1
        if not leader:
            if not flight.event.wait(wait_timeout):
                return self.status_payload()  # still running; "refreshing": true tells the UI to poll
            if flight.error is not None:
                raise flight.error
            if publish and not flight.publish and _publish_wanted(self):
                # joined an automatic re-read, which does not publish: publish its result for this caller
                self._publish_now()
                return self.status_payload()
            return flight.result if flight.result is not None else self.status_payload()
        extra = None
        try:
            extra = self._refresh_once(reason)
        except BaseException as exc:
            flight.error = exc
            raise
        finally:
            with self.lock:
                self.refreshing = False
                self._flight = None
            if flight.error is None:
                if publish and _publish_wanted(self):
                    self._publish_now()
            elif publish and _publish_wanted(self):
                _record_publish(self, {"error": f"the refresh failed, so nothing was published ({type(flight.error).__name__}: {flight.error})",
                                       "at": time.strftime("%Y-%m-%d %H:%M")})
            with self.lock:
                if flight.error is None:
                    flight.result = dict(self.status_payload(), **(extra or {}))
            flight.event.set()
        return flight.result

    def _publish_now(self) -> None:
        try:
            build_snapshot(self)
        except Exception as exc:  # noqa: BLE001
            _record_publish(self, {"error": f"{type(exc).__name__}: {exc}", "at": time.strftime("%Y-%m-%d %H:%M")})

    def refresh_fresh(self, publish: bool = True, reason: str | None = None) -> dict:
        """A refresh that reads the files as they are now: waits for one already running (it may have read them
        before a change) and then runs, or joins, a new one."""
        with self.lock:
            running = self._flight
        if running is not None:
            running.event.wait()
        return self.refresh(publish=publish, reason=reason)

    def _refresh_once(self, reason: str | None = None) -> dict | None:
        with self.lock:
            docs_version = self._docs_version
        self.load_configs()
        err = self.config_error("sources")
        if err:
            # never run the loaders (or overwrite the cache) with a sources list that came from a parse failure
            return {"refresh_skipped": "sources.json could not be read, so no source was re-read and the cached data "
                                       "was kept: " + err["error"]}
        with self.lock:
            raw_prev = self.raw_datasets
            ds_prev = self.datasets
            meta_prev = {s["id"]: s for s in self.source_status if isinstance(s, dict) and s.get("id")}
        if raw_prev is not None:
            previous = copy.deepcopy(raw_prev)  # loader output before the model stamped it
        else:
            previous = copy.deepcopy(ds_prev)
            for recs in previous.values():
                if isinstance(recs, list):
                    for r in recs:
                        if isinstance(r, dict):
                            for k in MODEL_STAMP_KEYS:
                                r.pop(k, None)
        previous["__meta__"] = meta_prev
        ctx = LoadContext(config=self.config, roots=self.roots(), previous=previous, today=util.today_iso())
        try:
            # taken before the read: a file that changes while it is being read then still counts as changed
            sig_before = watcher.collect(self.sources, deep=True, tree_cache=_WATCH_MEM.setdefault("tree", {}))
        except Exception:  # noqa: BLE001 - the watcher then sees every source as unread and reads again
            sig_before = {}
        result = load_all(self.sources, ctx)
        try:
            util.prune_temp_copies()
        except Exception as exc:  # noqa: BLE001
            print("temp copies not pruned:", exc)
        raw = result["datasets"]
        statuses = result["sources"]
        try:
            snapshots.record(raw, statuses, self.config)
        except Exception as exc:  # noqa: BLE001
            print("snapshot not written:", exc)
        datasets, info = self._run_model(raw, statuses)
        with self.lock:
            self.raw_datasets = raw
            self.datasets = datasets
            self.source_status = statuses
            self.model_info = info
            self.refreshed_at = time.strftime("%Y-%m-%d %H:%M:%S")
            self.refreshed_ts = time.time()
            self.refresh_reason = reason or "requested"
            self.data_today = ctx.today
            ok_ids = {s.get("id") for s in statuses if isinstance(s, dict) and s.get("status") == "ok"}
            self.loaded_sigs = {sid: s["sig"] for sid, s in sig_before.items() if sid in ok_ids}
            self.generation += 1
            self.data_seq += 1
            self._model_docs_version = docs_version
        self._write_cache()
        return None

    def _run_model(self, raw: dict, statuses: list) -> tuple[dict, dict]:
        """Run the unification model on a private copy of the loader output.

        When the model cannot be imported or raises, the derived datasets of the last good run
        are kept (marked stale_derived) so the views do not go blank.
        """
        datasets = copy.deepcopy(raw)
        info: dict = {}
        error = None
        tb = None
        if model is not None:
            t0 = time.time()
            try:
                derived, info = model.build(datasets, statuses, self.config, self.annotations)
                datasets.update(derived)
                info = dict(info or {})
                info["seconds"] = round(time.time() - t0, 2)
                if info.get("overrides_done") and _SERVING[0]:
                    threading.Thread(target=_clear_overrides, args=(list(info["overrides_done"]),), daemon=True).start()
            except Exception as exc:  # noqa: BLE001
                error = f"{type(exc).__name__}: {exc}"
                tb = traceback.format_exc(limit=6)
        else:
            error = f"model not importable: {_MODEL_IMPORT_ERROR}"
        if error:
            with self.lock:
                prev = self.datasets
            kept = [k for k in DERIVED_KEYS if k in prev and k not in raw]
            for k in kept:
                datasets[k] = prev[k]
            info = {"error": error, "stale_derived": True, "stale_keys": kept}
            if tb:
                info["traceback"] = tb
        try:
            changes, snap_info = snapshots.diff_latest(self.config)
            datasets["changes"] = changes
            info["snapshots"] = snap_info
        except Exception as exc:  # noqa: BLE001
            info["snapshots"] = {"error": f"{type(exc).__name__}: {exc}"}
        try:
            # people's names out of everything shown (dashboard.json "redact_names", default on)
            datasets = privacy.redact(datasets, self.config)
        except Exception as exc:  # noqa: BLE001
            info["privacy"] = {"error": f"{type(exc).__name__}: {exc}"}
        return datasets, info

    def rebuild_model(self) -> dict:
        """Re-run the model without re-reading files (after an annotation or config change).

        Skipped while a refresh runs (the refresh re-reads notes and settings itself); the result is
        dropped when a refresh finished while the model ran.
        """
        with self._rebuild_lock:
            with self.lock:
                if self.refreshing:
                    return dict(self.status_payload(), rebuild="skipped: a refresh is running and re-reads notes and settings")
                raw = self.raw_datasets
                statuses = self.source_status
                gen = self.generation
                docs_version = self._docs_version
            if raw is None:
                return self.refresh()
            self.load_configs()
            datasets, info = self._run_model(raw, statuses)
            with self.lock:
                if self.generation != gen or self.raw_datasets is not raw:
                    return dict(self.status_payload(), rebuild="discarded: the data was refreshed while the model ran")
                self.datasets = datasets
                self.model_info = info
                self._model_docs_version = docs_version
                self.data_seq += 1
            if self.behind_files():
                # a source file changed after this server read it: do not save this older data over what another
                # process (the scheduled build) may have saved; read again, and that refresh saves its result
                _refresh_soon(publish=False, reason="files changed since the last read")
            else:
                self._write_cache()
            return self.status_payload()

    def behind_files(self) -> bool:
        """True when a source file changed after this server last read it, or the data was read for an earlier day."""
        with self.lock:
            loaded, read_for = dict(self.loaded_sigs), self.data_today
        if read_for and read_for != util.today_iso():
            return True
        if not loaded:
            return False  # nothing read by this process yet (it started from the saved data): cannot tell
        try:
            now = watcher.collect(self.sources, deep=False, tree_cache=_WATCH_MEM.setdefault("tree", {}))
        except Exception:  # noqa: BLE001
            return False
        return any(sid in loaded and loaded[sid] != s["sig"] for sid, s in now.items())

    def queue_rebuild(self) -> None:
        """Ask the background worker for a model rebuild. Requests coalesce: one worker, at most one pending."""
        with self.lock:
            self._rebuild_pending = True
            if self._rebuild_worker_alive:
                return
            self._rebuild_worker_alive = True
        threading.Thread(target=self._rebuild_worker, name="rebuild_model", daemon=True).start()

    def _rebuild_worker(self) -> None:
        try:
            while True:
                with self.lock:
                    if not self._rebuild_pending:
                        self._rebuild_worker_alive = False
                        return
                    self._rebuild_pending = False
                    flight = self._flight
                if flight is not None:
                    flight.event.wait()
                    with self.lock:
                        if self._docs_version == self._model_docs_version:
                            continue  # the refresh already used the saved notes and settings
                try:
                    self.rebuild_model()
                except Exception:  # noqa: BLE001
                    print("model rebuild failed:")
                    traceback.print_exc()
        except BaseException:
            with self.lock:
                self._rebuild_worker_alive = False
            raise

    def _write_cache(self) -> None:
        # payload and write under one lock, so the last file written always holds the newest state
        with self._cache_lock:
            with self.lock:
                payload = {
                    "refreshed_at": self.refreshed_at,
                    "data_today": self.data_today,
                    "refresh_reason": self.refresh_reason,
                    "sources": self.source_status,
                    "model": self.model_info,
                    "datasets": self.datasets,
                    "raw_datasets": self.raw_datasets,
                }
                status = {"refreshed_at": self.refreshed_at, "data_today": self.data_today,
                          "refresh_reason": self.refresh_reason, "sources": self.source_status, "model": self.model_info}
            util.atomic_write_json(CACHE_FILE, payload, keep_backup=False)
            util.atomic_write_json(STATUS_FILE, status, keep_backup=False)

    # ---- payloads
    def status_payload(self) -> dict:
        with self.lock:
            return {
                "publish": _latest_publish(getattr(self, "publish_info", None)) if _publish_wanted(self) else None,
                "tracker_onedrive": _TRACKER_NOTE[0],
                "tracker_write_enabled": tracker_write_enabled(self.config),
                "refreshed_at": self.refreshed_at,
                "refresh_reason": self.refresh_reason,
                "data_today": self.data_today,
                "data_version": f"{_STARTED}-{self.data_seq}",
                "currency": dict(self.currency),
                "server_time": time.strftime("%Y-%m-%d %H:%M:%S"),
                "today": util.today_iso(),
                "refreshing": self.refreshing,
                "sources": self.source_status,
                "model": self.model_info,
                "config_errors": list(self.config_errors),
                "loader_errors": dict(_loaders.LOAD_ERRORS),
                "dataset_counts": {k: len(v) for k, v in self.datasets.items() if isinstance(v, list)},
                "version": VERSION,
            }

    def bootstrap_payload(self, static: bool = False) -> dict:
        types = sorted(discover().keys())
        with self.lock:
            datasets = self.datasets
            status = self.status_payload()
            if static:
                status = dict(status)
                status.pop("publish", None)  # local folder paths and file names; the team copy never shows them
                status.pop("tracker_onedrive", None)  # about this PC's copy of the tracker
                for k in ("currency", "server_time", "data_version"):  # about the live server, not the copy
                    status.pop(k, None)
            payload = {
                "static": static,
                "generated_at": time.strftime("%Y-%m-%d %H:%M"),
                "today": util.today_iso(),
                "version": VERSION,
                "config": self.config,
                "sources_config": self.sources,
                "annotations": self.annotations,
                "config_errors": list(self.config_errors),
                "status": status,
                "datasets": datasets,
                "loader_types": types,
            }
            return scrub_local_paths(payload) if static else payload

    def save_doc(self, which: str, doc: dict) -> None:
        """Atomically save a config doc (with .bak and rotating timestamped backups in config/backups)."""
        path = CONFIG_FILES[which]
        with DOC_LOCK:
            util.atomic_write_json(path, doc, keep_backup=True, backup_dir=BACKUP_DIR, keep_backups=BACKUPS_KEPT)
            with self.lock:
                setattr(self, which, doc)
                self._good.add(which)
                self._docs_version += 1
                name = os.path.basename(path)
                self.config_errors = [e for e in self.config_errors if e.get("file") != name]

    def check_parseable(self, which: str) -> dict:
        """Current on-disk doc; raises util.ConfigError when it cannot be parsed (saves are then refused)."""
        path = CONFIG_FILES[which]
        doc = util.read_json_strict(path, default=copy.deepcopy(CONFIG_DEFAULTS[which]))
        if not isinstance(doc, dict):
            raise util.ConfigError(path, "the top level must be a JSON object { ... }")
        return doc

    def patch_annotation(self, key: str, value) -> dict:
        """Merge one annotation: items[key] = {**old, **value}; keys sent as null are removed; value null deletes."""
        with DOC_LOCK:
            ann = dict(self.check_parseable("annotations"))
            items = ann.get("items", {})
            if items is None:
                items = {}
            if not isinstance(items, dict):
                raise util.ConfigError(CONFIG_FILES["annotations"], "'items' must be a JSON object")
            items = dict(items)
            if value is None:
                items.pop(key, None)
            elif isinstance(value, dict):
                old = items.get(key)
                merged = dict(old) if isinstance(old, dict) else {}
                for k, v in value.items():
                    if v is None:
                        merged.pop(k, None)
                    else:
                        merged[k] = v
                if merged:
                    items[key] = merged
                else:
                    items.pop(key, None)
            else:
                items[key] = value
            ann["items"] = items
            self.save_doc("annotations", ann)
            return ann

    def save_sources(self, body: dict) -> dict:
        """Save sources.json from the API. The roots list is never changed here: roots come from the file on disk."""
        with DOC_LOCK:
            try:
                disk = self.check_parseable("sources")
                has_roots = "roots" in disk
                disk_roots = disk.get("roots")
            except util.ConfigError:
                with self.lock:
                    if "sources" not in self._good:
                        raise
                    has_roots = "roots" in self.sources
                    disk_roots = self.sources.get("roots")
            if "roots" in body:
                if not isinstance(body["roots"], list) or _norm_roots(body["roots"]) != _norm_roots(disk_roots):
                    raise ValueError("roots can only be changed by editing config/sources.json while the server is stopped")
            doc = {k: v for k, v in body.items() if k != "roots"}
            if has_roots:
                doc = {"roots": disk_roots, **doc}
            self.save_doc("sources", doc)
            return doc


STATE = State()


def _profile_pattern() -> tuple[re.Pattern | None, str]:
    """This account's user folder (C:/Users/<name>, either slash, any case) and the lowercased folder name."""
    parent, name = os.path.split(os.path.normpath(os.path.expanduser("~")))
    parts = [re.escape(p) for p in re.split(r"[\\/]+", parent) if p]
    if not name or not parts:
        return None, ""
    rx = re.compile("(" + r"[\\/]+".join(parts) + r"[\\/]+)" + re.escape(name) + r"(?![\w.$-])", re.IGNORECASE)
    return rx, name.lower()


def _scrub_text(value, rx: re.Pattern, needle: str):
    if isinstance(value, str):
        return rx.sub(lambda m: m.group(1) + "%USERNAME%", value) if needle in value.lower() else value
    if isinstance(value, list):
        return [_scrub_text(v, rx, needle) for v in value]
    if isinstance(value, dict):
        return {_scrub_text(k, rx, needle): _scrub_text(v, rx, needle) for k, v in value.items()}
    return value


def scrub_local_paths(payload: dict) -> dict:
    """Bootstrap payload for the team copy without the local user name in local paths (snapshot only).

    Settings that only point at this PC are dropped: the publish folders (publish keeps team_link) and the sources roots.
    Everywhere else, keys included, the user folder becomes C:/Users/%USERNAME% (with the path's own slashes). Paths keep
    their drive letter, so the dashboard still shows them as paths with Copy path buttons, the same path still matches
    across datasets and settings, and one pasted into File Explorer opens under the reader's own user folder (a synced
    SharePoint library is then found).
    """
    out = dict(payload)
    cfg = out.get("config")
    if isinstance(cfg, dict) and "publish" in cfg:
        cfg = dict(cfg)
        pub = cfg.get("publish") if isinstance(cfg.get("publish"), dict) else {}
        if pub.get("team_link"):
            cfg["publish"] = {"team_link": pub["team_link"]}
        else:
            cfg.pop("publish")
        out["config"] = cfg
    src = out.get("sources_config")
    if isinstance(src, dict) and "roots" in src:
        out["sources_config"] = {k: v for k, v in src.items() if k != "roots"}
    out = _relative_app_paths(out)
    rx, needle = _profile_pattern()
    return _scrub_text(out, rx, needle) if rx is not None else out


def _relative_app_paths(value):
    """Paths inside the app folder (the bundled demo, registers) become relative, so a snapshot built from the demo
    carries no trace of where the app folder sits on the machine that built it."""
    parts = [re.escape(p) for p in re.split(r"[\\/]+", os.path.normpath(util.APP_DIR)) if p]
    if not parts:
        return value
    rx = re.compile(r"[\\/]+".join(parts) + r"[\\/]+", re.IGNORECASE)
    needle = os.path.basename(os.path.normpath(util.APP_DIR)).lower()

    def walk(v):
        if isinstance(v, str):
            return rx.sub("", v) if needle in v.lower() else v
        if isinstance(v, list):
            return [walk(x) for x in v]
        if isinstance(v, dict):
            return {walk(k): walk(x) for k, x in v.items()}
        return v
    return walk(value)


# ---------------------------------------------------------------- snapshot
def inline_css_urls(css: str, base_dir: str) -> str:
    """Turn url(...) references to files beside a stylesheet (fonts, images) into data: URIs, so an inlined
    stylesheet still finds them when the snapshot opens from disk. data:, #fragment and absolute URLs are left
    alone, and so is a missing file or one outside the web folder."""
    web = os.path.normpath(util.WEB_DIR)

    def repl(m: re.Match) -> str:
        ref = m.group(2).strip()
        if not ref or ref.startswith(("data:", "#", "http:", "https:", "//", "/")):
            return m.group(0)
        rel = urllib.parse.unquote(ref.split("#")[0].split("?")[0])
        path = os.path.normpath(os.path.join(base_dir, rel))
        if not path.startswith(web) or not os.path.isfile(path):
            return m.group(0)
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        with open(path, "rb") as fh:
            data = base64.b64encode(fh.read()).decode("ascii")
        return 'url("data:' + ctype + ';base64,' + data + '")'

    return re.sub(r"""url\(\s*(["']?)([^"')]+)\1\s*\)""", repl, css)


def build_snapshot(state: State, out_dir: str | None = None, publish: bool | None = None) -> str:
    """Inline the web app and embed the data so the file opens from disk without a server. Also publishes it to the team
    folder (dashboard.json "publish"): publish None follows the config (a "folder" and "on_refresh": true),
    True or False decides. Without a configured folder nothing is ever published."""
    out_dir = out_dir or util.SNAPSHOT_DIR
    os.makedirs(out_dir, exist_ok=True)
    html_path = os.path.join(util.WEB_DIR, "index.html")
    with open(html_path, "r", encoding="utf-8") as fh:
        html = fh.read()

    def inline_css(m: re.Match) -> str:
        href = m.group(1)
        p = os.path.join(util.WEB_DIR, href)
        with open(p, "r", encoding="utf-8") as f:
            return "<style>\n" + inline_css_urls(f.read(), os.path.dirname(p)) + "\n</style>"

    def inline_js(m: re.Match) -> str:
        src = m.group(1)
        p = os.path.join(util.WEB_DIR, src)
        with open(p, "r", encoding="utf-8") as f:
            return "<script>\n" + f.read().replace("</script", "<\\/script") + "\n</script>"

    html = re.sub(r'<link[^>]+rel="stylesheet"[^>]+href="([^"]+)"[^>]*>', inline_css, html)
    html = re.sub(r'<script[^>]+src="([^"]+)"[^>]*>\s*</script>', inline_js, html)
    payload = json.dumps(state.bootstrap_payload(static=True), ensure_ascii=False, default=util._json_default)
    payload = payload.replace("</", "<\\/").replace("<!--", "<\\!--")
    boot = f"<script>window.__SAM_BOOTSTRAP__ = {payload};</script>\n"
    html = html.replace("</head>", boot + "</head>", 1)
    stamp = util.today_iso()
    data = html.encode("utf-8")  # the same bytes locally and in the team folder
    out = os.path.join(out_dir, f"{util.SNAPSHOT_STEM}_{stamp}.html")
    with open(out, "wb") as fh:
        fh.write(data)
    latest = os.path.join(out_dir, f"{util.SNAPSHOT_STEM}_latest.html")
    with open(latest, "wb") as fh:
        fh.write(data)
    state.last_snapshot = out
    if publish is None:
        publish = _publish_wanted(state)
    if not publish:
        return out
    try:
        with _publish_lock():
            try:
                publish_snapshot(state, html, stamp)
            except Exception as exc:  # noqa: BLE001 - recorded under the lock, so no other publish writes the status meanwhile
                _record_publish(state, {"error": f"{type(exc).__name__}: {exc}", "at": time.strftime("%Y-%m-%d %H:%M")})
    except Exception as exc:  # noqa: BLE001 - the lock itself (another publish running); never breaks the local build
        _record_publish(state, {"error": f"{type(exc).__name__}: {exc}", "at": time.strftime("%Y-%m-%d %H:%M")})
    return out


def _publish_wanted(state: State) -> bool:
    """Publishing is off by default: it needs a "publish" block with a "folder" and "on_refresh": true."""
    if os.environ.get(NO_PUBLISH_ENV):
        return False  # a test copy of the dashboard never writes the team copy
    pub = state.config.get("publish") if isinstance(state.config.get("publish"), dict) else {}
    return bool(pub.get("folder")) and pub.get("on_refresh") is True


def _record_publish(state: State, info: dict) -> None:
    """Keep a publish result where every process sees it: in memory and in data/cache/publish_status.json (the scheduled
    task and the server publish from different processes, and the dashboard shows the newer of the two). Two problems
    stay for 5 days, because later runs the same day would otherwise hide them: a live file that had to be created again
    (created_new_file_at), and a previous build that could not be archived (archive_error, until a later run archives)."""
    prev = _read_publish_status()
    if prev is None:  # unreadable: keep what this process knows rather than drop the notes
        prev = getattr(state, "publish_info", None)
    prev = prev if isinstance(prev, dict) else {}
    cutoff = time.strftime("%Y-%m-%d %H:%M", time.localtime(time.time() - 5 * 86400))
    if info.get("created_new_file"):
        info["created_new_file_at"] = info.get("at")
    elif str(prev.get("created_new_file_at") or "") > cutoff and _same_file(info.get("path"), prev.get("created_file_id")):
        # the note clears by itself once latest.html is another file (the old one restored from the recycle bin)
        info["created_new_file_at"] = prev["created_new_file_at"]
        info["created_file_id"] = prev.get("created_file_id")
    if info.get("archive_error"):
        info["archive_error_at"] = info.get("at")
    elif not info.get("archived") and prev.get("archive_error") and str(prev.get("archive_error_at") or "") > cutoff:
        info["archive_error"], info["archive_error_at"] = prev["archive_error"], prev["archive_error_at"]
    state.publish_info = info
    try:
        util.atomic_write_json(PUBLISH_STATUS_FILE, info, keep_backup=False)
    except OSError:
        pass


def _read_publish_status() -> dict | None:
    """data/cache/publish_status.json, retried briefly while another process is replacing it. {} when there is none,
    None when it cannot be read."""
    for _ in range(5):
        try:
            with open(PUBLISH_STATUS_FILE, "r", encoding="utf-8") as fh:
                doc = json.load(fh)
            return doc if isinstance(doc, dict) else {}
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            time.sleep(0.1)
    return None


def _same_file(path: str | None, file_id) -> bool:
    """Whether path is still the file that was created (by file id), or there is nothing to compare."""
    if not path or not file_id or not os.path.exists(path):
        return True
    try:
        return os.stat(path).st_ino == file_id
    except OSError:
        return True


def _latest_publish(mem: dict | None) -> dict | None:
    """The newer of this process's last publish and the one in data/cache/publish_status.json."""
    disk = _read_publish_status()
    if not isinstance(disk, dict) or not disk:  # none yet, or unreadable
        return mem
    if not isinstance(mem, dict):
        return disk
    return disk if str(disk.get("at") or "") >= str(mem.get("at") or "") else mem


@contextlib.contextmanager
def _publish_lock():
    """Cross-process lock (data/cache/publish.lock) so the server's refresh and the scheduled build never publish at the
    same moment. Waits up to about 2 minutes, then raises (that run's publish is skipped; the next one catches up)."""
    os.makedirs(util.CACHE_DIR, exist_ok=True)
    try:
        import msvcrt
    except ImportError:  # not Windows: one publisher per machine is assumed
        yield
        return
    with open(os.path.join(util.CACHE_DIR, "publish.lock"), "a+b") as fh:
        for _ in range(12):
            try:
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_LOCK, 1)  # itself retries for about 10 seconds
                break
            except OSError:
                continue
        else:
            raise TimeoutError("another publish has been running for 2 minutes")
        try:
            yield
        finally:
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)


def publish_snapshot(state: State, html: str, stamp: str) -> str | None:
    """Write the snapshot into the team folder (dashboard.json "publish") under one fixed name.

    "publish": {"folder": "<a folder a sync client keeps in step with the team site>",
                "name": "SAM Runway - latest.html", "archive_name": "SAM Runway - {date}.html",
                "archive_folder": "Dashboard Snapshot Archive", "on_refresh": true, "team_link": "<the link people use>"}
    The name never changes, and neither does the file: it is never moved, renamed or swapped for another file. When it
    holds an earlier day's build, a COPY goes to the archive folder under a dated name (" (2)", " (3)"... when taken, so
    nothing is overwritten), and the new build is then written into the same file, which a sync client such as OneDrive
    uploads as a new version of the same SharePoint item. So every kind of link keeps opening the newest build: a path
    link, a sharing link, Teams, Recent. (Moving the old file to the archive instead would carry the item, and the
    links people had, along with it.)
    "link_file" (optional) is the team's link item, a .url file: after each good publish it is rewritten in place with
    the same URL line and the build time, so the library shows it as just modified (see _refresh_link_file). Nothing
    else is touched. Any other .html there (a sync conflict copy) is listed in publish_info["unexpected"] and shown in
    the dashboard, never moved. A failed archive copy is recorded and does not hold up the new build. If the live file
    was missing and had to be created, publish_info says so: links made before then point at the old item (restore it
    from the site recycle bin instead).
    """
    pub = state.config.get("publish") if isinstance(state.config.get("publish"), dict) else None
    if not pub or not pub.get("folder") or os.environ.get(NO_PUBLISH_ENV):
        return None  # no team folder configured, or a test instance that must never touch it
    folder = util.expand(str(pub["folder"]))
    if not os.path.isdir(folder):
        raise FileNotFoundError(f"publish folder not found: {folder}")
    name = str(pub.get("name") or f"{util.APP_NAME} - latest.html")
    arch_tpl = str(pub.get("archive_name") or (util.APP_NAME + " - {date}.html"))
    archive = os.path.join(folder, str(pub.get("archive_folder") or "Dashboard Snapshot Archive"))
    names = os.listdir(folder)
    same = [fn for fn in names if os.path.normcase(fn) == os.path.normcase(name)]  # Windows names ignore case
    live = os.path.join(folder, same[0] if same else name)
    info: dict = {"path": live, "at": time.strftime("%Y-%m-%d %H:%M"), "archived": []}
    others = sorted(fn for fn in names if fn.lower().endswith(".html") and os.path.normcase(fn) != os.path.normcase(name))
    if others:
        info["unexpected"] = others
    if os.path.isfile(live):
        built = time.strftime("%Y-%m-%d", time.localtime(os.path.getmtime(live)))
        if built != stamp:
            try:
                dest = _archive_copy(live, archive, arch_tpl.replace("{date}", built))
                if dest:
                    info["archived"].append(os.path.basename(dest))
            except Exception as exc:  # noqa: BLE001 - the team still gets today's build; the old one stays in version history
                info["archive_error"] = f"{type(exc).__name__}: {exc}"
    existed = os.path.isfile(live)
    try:
        _write_in_place(live, html.encode("utf-8"))
    except OSError as exc:  # the team keeps the previous build; recorded with this run's archive result
        info["error"] = f"{type(exc).__name__}: {exc}"
    if not existed and os.path.exists(live):  # created by this run, even if it could not be filled
        info["created_new_file"] = True
        try:
            info["created_file_id"] = os.stat(live).st_ino
        except OSError:
            pass
    if pub.get("link_file") and "error" not in info:
        try:
            note = _refresh_link_file(util.expand(str(pub["link_file"])), info["at"], str(pub.get("team_link") or ""))
            if note:
                info["link_note"] = note
        except Exception as exc:  # noqa: BLE001 - the build itself is published; only the link's date is behind
            info["link_error"] = f"{type(exc).__name__}: {exc}"
    _record_publish(state, info)
    return None if "error" in info else live


def _refresh_link_file(path: str, at: str, expect_url: str) -> str | None:
    """Rewrite the team's .url link item in place so the library lists it as modified now. The [InternetShortcut] section and
    its URL line are kept byte for byte; only a trailing [SAM Runway] section with the build time is replaced. The file
    must already exist (it is never created), and the URL is never changed: if it no longer points at expect_url (the
    team_link), the returned note says so."""
    with open(path, "rb") as fh:
        raw = fh.read()
    text = raw.decode("utf-8-sig")
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.replace("\r\n", "\n").split("\n")
    section = "[" + util.APP_NAME + "]"
    cut = next((i for i, ln in enumerate(lines) if ln.strip().lower() == section.lower()), len(lines))
    head = [ln for ln in lines[:cut]]
    while head and not head[-1].strip():
        head.pop()
    urls = [ln[4:].strip() for ln in head if ln.strip().lower().startswith("url=")]
    if not urls:
        raise ValueError(f"no URL= line in {path}")
    out = nl.join(head + [section, "LatestBuild=" + at, ""])
    data = out.encode("utf-8")
    if raw.startswith(b"\xef\xbb\xbf"):
        data = b"\xef\xbb\xbf" + data
    _write_in_place(path, data)
    with open(path, "rb") as fh:
        back = fh.read().decode("utf-8-sig")
    if [ln for ln in back.replace("\r\n", "\n").split("\n") if ln.strip().lower().startswith("url=")] != \
            [ln for ln in head if ln.strip().lower().startswith("url=")]:
        _write_in_place(path, raw)  # put the original back
        raise OSError(f"the URL line changed while rewriting {path}; the original was restored")
    if expect_url and urls[0] != expect_url:
        return "the team's link file does not point at the latest snapshot (team_link)"
    return None


def _archive_copy(src: str, archive: str, dest_name: str) -> str | None:
    """Copy the live file into the archive as dest_name, or dest_name with " (2)", " (3)"... when that is taken. Returns
    None when an archive file of that date already holds this very build (same size and modified time), so a publish
    that failed after its copy never archives the same build twice. Waits while the live file is briefly in use."""
    os.makedirs(archive, exist_ok=True)
    st = os.stat(src)
    b, ext = os.path.splitext(dest_name)
    key_b, key_ext = os.path.normcase(b), os.path.normcase(ext)
    for fn in os.listdir(archive):
        k = os.path.normcase(fn)
        if k.endswith(key_ext) and (k == key_b + key_ext or (k.startswith(key_b + " (") and k[len(key_b) + 2:-len(key_ext) - 1].isdigit())):
            s2 = os.stat(os.path.join(archive, fn))
            if s2.st_size == st.st_size and s2.st_mtime_ns == st.st_mtime_ns:
                return None
    n, busy = 1, 0
    while True:
        dest = os.path.join(archive, dest_name if n == 1 else f"{b} ({n}){ext}")
        try:
            _copy_new(src, dest)
            return dest
        except FileExistsError:
            n += 1  # taken, perhaps by a file OneDrive created a moment ago: the next number
        except PermissionError:
            busy += 1
            if busy >= 10:
                raise
            time.sleep(2)


def _copy_new(src: str, dest: str) -> None:
    """Copy src to a NEW file dest (never over an existing one) and keep src's modified time. A copy that fails part way
    is removed; a file this call did not create is never touched."""
    import shutil
    created = False
    try:
        with open(src, "rb") as fi:
            with open(dest, "xb") as fo:
                created = True
                shutil.copyfileobj(fi, fo, 1024 * 1024)
    except BaseException:
        if created:
            try:
                os.remove(dest)
            except OSError:
                pass
        raise
    try:
        st = os.stat(src)
        os.utime(dest, ns=(st.st_atime_ns, st.st_mtime_ns))
    except OSError:
        pass  # the date in the name is what matters


def _write_in_place(path: str, data: bytes) -> bool:
    """Write data INTO path without replacing the file, so OneDrive keeps the same SharePoint item and adds a version.
    Each try first takes a byte-range lock on the whole file through its own handle, then resizes, then writes: if any
    other program holds a lock on the file or has it mapped, the lock or the resize is refused before a byte changes, so
    the file is either the whole new build or untouched. Retries for about 20 seconds. Returns True when the file did
    not exist and had to be created (a new SharePoint item)."""
    import shutil
    try:
        import msvcrt
    except ImportError:  # not Windows: no byte-range lock; the file is still rewritten in place
        msvcrt = None
    last: Exception | None = None
    created = False
    for _ in range(10):
        try:
            new = not os.path.exists(path)
            with open(path, "xb" if new else "r+b") as fh:
                created = created or new
                size = os.fstat(fh.fileno()).st_size
                if shutil.disk_usage(os.path.dirname(os.path.abspath(path))).free < len(data) - size + 1024 * 1024:
                    raise OSError(f"not enough free disk space to write {path}")
                span = max(size, len(data), 1)
                fh.seek(0)
                if msvcrt is not None:
                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, span)
                try:
                    fh.truncate(len(data))
                    fh.seek(0)
                    fh.write(data)
                    fh.flush()
                    os.fsync(fh.fileno())
                finally:
                    if msvcrt is not None:
                        fh.seek(0)
                        msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, span)
            if os.path.getsize(path) == len(data):
                return created
            last = OSError(f"published file is {os.path.getsize(path)} bytes, expected {len(data)}: {path}")
        except OSError as exc:  # in use, locked, mapped, or created/removed a moment ago
            last = exc
        time.sleep(2)
    raise last if last else OSError(f"could not write {path}")


# ---------------------------------------------------------------- http
class Handler(BaseHTTPRequestHandler):
    server_version = "RenewalRunway/" + VERSION
    verbose = False

    # ---- helpers
    def end_headers(self) -> None:
        # every response, including errors sent by the base class
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()

    def _send_json(self, obj, code: int = 200) -> None:
        body = json.dumps(obj, ensure_ascii=False, default=util._json_default).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_text(self, text: str, ctype: str = "text/plain; charset=utf-8", code: int = 200) -> None:
        body = text.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b""
        if not raw:
            return None
        return json.loads(raw.decode("utf-8"))

    def _own_hosts(self) -> set[str]:
        port = self.server.server_address[1]
        return {f"127.0.0.1:{port}", f"localhost:{port}"}

    def _request_allowed(self, method: str) -> bool:
        """Block DNS rebinding (Host check) and cross-site writes (Origin and Content-Type checks)."""
        hosts = self._own_hosts()
        host = (self.headers.get("Host") or "").strip().lower()
        if host not in hosts:
            self._send_json({"error": "forbidden: requests must be addressed to 127.0.0.1 or localhost on this port"}, 403)
            return False
        if method in ("POST", "PUT"):
            origin = self.headers.get("Origin")
            if origin is not None and origin.strip().lower().rstrip("/") not in {"http://" + h for h in hosts}:
                self._send_json({"error": "forbidden: cross-site request"}, 403)
                return False
            ctype = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
            if ctype != "application/json":
                self._send_json({"error": "Content-Type must be application/json"}, 415)
                return False
        return True

    def _serve_static(self, rel: str) -> None:
        rel = rel.lstrip("/") or "index.html"
        path = os.path.normpath(os.path.join(util.WEB_DIR, rel))
        if not path.startswith(os.path.normpath(util.WEB_DIR)) or not os.path.isfile(path):
            self._send_text("not found", code=404)
            return
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        with open(path, "rb") as fh:
            body = fh.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):  # quiet by default
        if self.verbose:
            super().log_message(fmt, *args)

    # ---- routes
    def do_GET(self):  # noqa: N802
        if not self._request_allowed("GET"):
            return None
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        try:
            if u.path == "/api/bootstrap":
                if q.get("refresh", ["0"])[0] == "1":
                    STATE.refresh(reason="Refresh data")
                elif not STATE.datasets:
                    # first run with no cache: wait for the startup refresh instead of showing an empty page
                    STATE.refresh(wait_timeout=BOOTSTRAP_WAIT_SECONDS)
                else:
                    # config files are cheap to re-read; hand edits show up on a page reload
                    STATE.load_configs()
                return self._send_json(STATE.bootstrap_payload())
            if u.path == "/api/data":
                if q.get("refresh", ["0"])[0] == "1":
                    STATE.refresh()
                with STATE.lock:
                    return self._send_json({"status": STATE.status_payload(), "datasets": STATE.datasets})
            if u.path == "/api/status":
                return self._send_json(STATE.status_payload())
            if u.path == "/api/ping":
                return self._send_json(ping_payload())
            if u.path in ("/api/title", "/api/titles"):
                # read-only lookups for questions about titles; see server/title_facts.py
                with STATE.lock:
                    datasets, status = STATE.datasets, STATE.status_payload()
                arg = lambda k: (q.get(k, [""])[0] or "").strip()  # noqa: E731
                if u.path == "/api/titles":
                    try:
                        min_annual = float(arg("min_annual")) if arg("min_annual") else None
                    except ValueError:
                        return self._send_json({"error": "min_annual must be a number"}, 400)
                    return self._send_json(title_facts.titles(
                        datasets, status, vendor=arg("vendor") or None, kind=arg("kind") or None,
                        status_is=arg("status") or None, ends_from=arg("ends_from") or None, ends_to=arg("ends_to") or None,
                        min_annual=min_annual, open_only=arg("open") in ("1", "true", "yes")))
                eid, query = arg("id"), arg("q")
                if not eid and not query:
                    return self._send_json({"error": "send ?q=<title or vendor> or ?id=<title id>"}, 400)
                out = title_facts.lookup(datasets, query=query or None, eid=eid or None, status=status,
                                         annotations=STATE.annotations,
                                         level="full" if "full" in (arg("level"), arg("detail")) else "overview",
                                         section=arg("section") or None, owners=arg("owners") in ("1", "true", "yes"),
                                         snapshot_dir=os.path.join(util.DATA_DIR, "snapshots", "renewals"))
                return self._send_json(out, 404 if out.get("error") else 200)
            if u.path == "/api/tracker_sync":
                return self._send_json(_sync_payload())
            if u.path in ("/api/config", "/api/sources", "/api/annotations"):
                which = u.path.rsplit("/", 1)[1]
                STATE.load_configs()
                return self._send_json(getattr(STATE, which))
            if u.path == "/api/loaders":
                types = sorted(discover().keys())
                return self._send_json({"types": types, "errors": dict(_loaders.LOAD_ERRORS)})
            if u.path == "/api/file":
                path = util.expand(q.get("path", [""])[0])
                if not path or not util.is_under(path, STATE.roots()):
                    return self._send_json({"error": "path is outside the allowed roots"}, 403)
                if not os.path.isfile(path):
                    return self._send_json({"error": "file not found"}, 404)
                ext = os.path.splitext(path)[1].lower()
                if ext not in (".md", ".txt", ".csv", ".json", ".html", ".log"):
                    return self._send_json({"error": "only text files can be viewed here; use Open to launch it"}, 415)
                with open(path, "r", encoding="utf-8", errors="replace") as fh:
                    return self._send_json({"path": path, "text": fh.read(), "mtime": util.file_mtime_iso(path)})
            if u.path == "/api/listdir":
                path = util.expand(q.get("path", [""])[0])
                if not path or not util.is_under(path, STATE.roots()) or not os.path.isdir(path):
                    return self._send_json({"error": "folder is outside the allowed roots or missing"}, 403)
                items = []
                for name in sorted(os.listdir(path)):
                    p = os.path.join(path, name)
                    try:
                        st = os.stat(p)
                    except OSError:
                        continue
                    items.append({"name": name, "dir": os.path.isdir(p), "size": st.st_size,
                                  "mtime": time.strftime("%Y-%m-%d", time.localtime(st.st_mtime)), "path": p})
                return self._send_json({"path": path, "items": items})
            if u.path.startswith("/api/"):
                return self._send_json({"error": "unknown endpoint"}, 404)
            return self._serve_static(u.path)
        except Exception as exc:  # noqa: BLE001
            return self._send_json({"error": f"{type(exc).__name__}: {exc}"}, 500)

    def do_POST(self):  # noqa: N802
        if not self._request_allowed("POST"):
            return None
        u = urllib.parse.urlparse(self.path)
        try:
            body = self._read_json()
            if u.path == "/api/refresh":
                # {"publish": false} re-reads the files without publishing the team copy (the title lookup uses it)
                pub = not (isinstance(body, dict) and body.get("publish") is False)
                return self._send_json(STATE.refresh(publish=pub, reason="Refresh data" if pub else "asked for by a lookup"))
            if u.path == "/api/open":
                path = util.expand((body or {}).get("path", "")) if isinstance(body, dict) else ""
                if not path or not util.is_under(path, STATE.roots()):
                    return self._send_json({"error": "path is outside the allowed roots"}, 403)
                if not os.path.exists(path):
                    return self._send_json({"error": "path does not exist"}, 404)
                if not os.path.isdir(path):
                    ext = os.path.splitext(path)[1].lower()
                    if ext not in OPEN_EXTENSIONS:
                        return self._send_json({"error": f"opening {ext or 'files without an extension'} files is not allowed; "
                                                         "only folders and document types ("
                                                         + " ".join(sorted(OPEN_EXTENSIONS)) + ") can be opened"}, 415)
                if hasattr(os, "startfile"):
                    os.startfile(path)  # type: ignore[attr-defined]
                else:
                    import subprocess
                    subprocess.Popen(["xdg-open", path])
                return self._send_json({"ok": True})
            if u.path == "/api/snapshot":
                out = build_snapshot(STATE)
                return self._send_json({"ok": True, "path": out})
            if u.path in ("/api/config", "/api/sources", "/api/annotations"):
                which = u.path.rsplit("/", 1)[1]
                if not isinstance(body, dict):
                    return self._send_json({"error": "body must be a JSON object"}, 400)
                if which == "sources" and not isinstance(body.get("sources"), list):
                    return self._send_json({"error": "sources.json needs a 'sources' list"}, 400)
                if which == "config" and not isinstance(body.get("views"), list):
                    return self._send_json({"error": "dashboard.json needs a 'views' list"}, 400)
                if which == "sources":
                    try:
                        STATE.save_sources(body)
                    except ValueError as exc:
                        return self._send_json({"error": str(exc)}, 400)
                    except util.ConfigError as exc:
                        STATE.load_configs()
                        return self._send_json({"error": f"{exc}. Fix config/sources.json by hand first."}, 409)
                elif which == "annotations":
                    with DOC_LOCK:
                        try:
                            STATE.check_parseable("annotations")
                        except util.ConfigError as exc:
                            STATE.load_configs()  # lists the parse error in status.config_errors
                            return self._send_json({"error": f"notes not saved: {exc}. Fix config/annotations.json by hand "
                                                             "(earlier copies are in config/backups) and try again."}, 409)
                        STATE.save_doc("annotations", body)
                else:
                    STATE.save_doc(which, body)
                if which in ("annotations", "config"):
                    # notes and thresholds feed the model; rebuild it without re-reading files
                    STATE.queue_rebuild()
                return self._send_json({"ok": True, "saved": CONFIG_FILES[which]})
            if u.path == "/api/annotation":
                # patch one key: {"key": "...", "value": {...}} ; value null deletes, fields sent as null are removed
                if not isinstance(body, dict) or "key" not in body:
                    return self._send_json({"error": "need key and value"}, 400)
                try:
                    ann = STATE.patch_annotation(body["key"], body.get("value"))
                except util.ConfigError as exc:
                    STATE.load_configs()  # lists the parse error in status.config_errors
                    return self._send_json({"error": f"note not saved: {exc}. Fix config/annotations.json by hand "
                                                     "(earlier copies are in config/backups) and try again."}, 409)
                # notes feed the model (next-action events), so rebuild without re-reading files
                STATE.queue_rebuild()
                return self._send_json({"ok": True, "annotations": ann})
            if u.path == "/api/rebuild":
                return self._send_json(STATE.rebuild_model())
            if u.path in TRACKER_WRITE_ROUTES and not tracker_write_enabled(STATE.config):
                # off by default: nothing below may touch the tracker workbook or the source folders
                return self._send_json({"error": TRACKER_WRITE_OFF, "tracker_write": False}, 403)
            if u.path == "/api/tracker_sync/upload":
                if not isinstance(body, dict) or not isinstance(body.get("text"), str):
                    return self._send_json({"error": "send {filename, text} with the CSV text"}, 400)
                if len(body["text"]) > 20_000_000:
                    return self._send_json({"error": "the file is too large (over 20 MB)"}, 413)
                problems = tracker_sync.validate_csv(body["text"])
                if problems:
                    return self._send_json({"error": "; ".join(problems)}, 400)
                if not body.get("force"):
                    warn = tracker_sync.compare_with_loaded(body["text"], STATE.datasets, tracker_sync.thresholds(STATE.config))
                    if warn:
                        return self._send_json({"error": "this export looks partial (a filtered list view?): " + "; ".join(warn),
                                                "needs_confirm": True}, 409)
                out = _start_sync(body["text"], body.get("filename"))
                return self._send_json(out, 409 if out.get("error") else 200)
            if u.path == "/api/tracker_sync/run":
                out = _start_sync(None, None)
                return self._send_json(out, 409 if out.get("error") else 200)
            if u.path == "/api/tracker_sync/decide":
                if not isinstance(body, dict) or body.get("decision") not in ("approve", "reject") or not isinstance(body.get("ids"), list):
                    return self._send_json({"error": "send {ids: [...], decision: approve|reject}"}, 400)
                with tracker_sync.LOCK:
                    st = tracker_sync.load()
                    n = tracker_sync.decide(st, [str(x) for x in body["ids"]], body["decision"])
                    res = tracker_sync.apply_ready(st, STATE, "approved changes") if body["decision"] == "approve" else {}
                    tracker_sync.save(st)
                if res.get("written"):
                    _refresh_soon()
                return self._send_json({"ok": True, "decided": n, "result": res, "state": _sync_payload()})
            if u.path == "/api/tracker_sync/retry":
                with tracker_sync.LOCK:
                    st = tracker_sync.load()
                    res = tracker_sync.apply_ready(st, STATE, "retry")
                    tracker_sync.save(st)
                if res.get("written"):
                    _refresh_soon()
                return self._send_json({"ok": True, "result": res, "state": _sync_payload()})
            if u.path == "/api/tracker_edit":
                # {"entity_id", "title", "row", "changes": {column: value or null}, "expect": {column: value the edit was based on}}
                if not isinstance(body, dict) or not body.get("title") or not isinstance(body.get("changes"), dict) or not body["changes"]:
                    return self._send_json({"error": "send {entity_id, title, row, changes, expect}"}, 400)
                fy_col = tracker_sync.fy_money_column(STATE.datasets)
                allowed = ("Start Date", "End Date", "Previous $") + ((fy_col,) if fy_col else ())
                bad = [k for k in body["changes"] if k not in allowed]
                if bad:
                    return self._send_json({"error": f"these fields cannot be edited here: {', '.join(bad)}"}, 400)
                expect = body.get("expect") if isinstance(body.get("expect"), dict) else {}
                edits = []
                for k, v in body["changes"].items():
                    e = {"title": body["title"], "row": body.get("row"), "column": k, "value": v}
                    if k in expect:
                        e["expect"] = expect[k]
                    edits.append(e)
                try:
                    res = tracker_write.write(tracker_sync.tracker_path(STATE), edits, [], backup_dir=tracker_sync.BACKUP_DIR,
                                              reason="dashboard edit " + str(body["title"])[:30])
                except tracker_write.TrackerBusy as exc:
                    return self._send_json({"error": str(exc), "busy": True}, 409)
                except tracker_write.TrackerConflict as exc:
                    return self._send_json({"error": f"not saved: {exc}. Refresh the page to see the tracker's current values.",
                                            "conflict": True}, 409)
                except tracker_write.TrackerError as exc:
                    return self._send_json({"error": str(exc)}, 400)
                with tracker_sync.LOCK:
                    st = tracker_sync.load()
                    tracker_sync.record_edit(st, body.get("entity_id"), body["title"], res["written"], tracker_sync.sheet_fy(STATE.datasets))
                    tracker_sync.save(st)
                # a term end written to the tracker replaces a term-end override set earlier in the notes
                eid = body.get("entity_id")
                if "End Date" in body["changes"] and eid:
                    items = (STATE.annotations or {}).get("items") or {}
                    if isinstance(items.get(eid), dict) and items[eid].get("end_date_update"):
                        try:
                            STATE.patch_annotation(eid, {"end_date_update": None})
                        except Exception:  # noqa: BLE001
                            pass
                _refresh_soon()
                return self._send_json({"ok": True, "written": res["written"]})
            return self._send_json({"error": "unknown endpoint"}, 404)
        except json.JSONDecodeError as exc:
            return self._send_json({"error": f"invalid JSON: {exc}"}, 400)
        except Exception as exc:  # noqa: BLE001
            return self._send_json({"error": f"{type(exc).__name__}: {exc}"}, 500)

    def do_PUT(self):  # noqa: N802
        return self.do_POST()


# ---------------------------------------------------------------- tracker sync (ServiceNow export, approvals, edits)
# every route that edits the tracker workbook, writes sync results into it, or saves an uploaded export into a
# source folder; all of them answer 403 unless dashboard.json has "tracker_write": {"enabled": true}
TRACKER_WRITE_ROUTES = ("/api/tracker_sync/upload", "/api/tracker_sync/run", "/api/tracker_sync/decide",
                        "/api/tracker_sync/retry", "/api/tracker_edit")
SYNC_JOB = {"running": False}
SYNC_GUARD = threading.Lock()


def _sn_folder() -> str:
    src = next((x for x in STATE.sources.get("sources", []) if x.get("id") == "sn_children"), None)
    if not src or not src.get("path"):
        raise tracker_write.TrackerError("no ServiceNow child contracts source (sn_children) is configured")
    return util.expand(src["path"])


def _loaded_path(source_id: str) -> tuple[str | None, str | None]:
    st = next((x for x in STATE.source_status if isinstance(x, dict) and x.get("id") == source_id), None) or {}
    paths = st.get("paths") or []
    return (paths[0] if paths else None), st.get("error")


def _finish_batch(batch_id: str, **fields) -> None:
    with tracker_sync.LOCK:
        st = tracker_sync.load()
        for b in st["batches"]:
            if b["id"] == batch_id:
                b.update(fields)
                b.setdefault("finished", tracker_sync._now())
        tracker_sync.save(st)


def _sync_job(batch_id: str, text: str | None) -> None:
    """Upload (optional) -> a fresh refresh -> check the new file is the one loaded -> proposals -> write what needs
    no approval -> refresh again when anything was written."""
    try:
        with tracker_sync.LOCK:
            st = tracker_sync.load()
            if st.get("sn_seen") is None and STATE.datasets.get("sn_title_spend"):
                st["sn_seen"] = tracker_sync.sn_title_keys(STATE.datasets)   # baseline: the export loaded before this one
            previous_seen = dict(st["sn_seen"] or {}) if text else None
            dest = None
            if text:
                dest, is_new = tracker_sync.save_export(text, _sn_folder())
                for b in st["batches"]:
                    if b["id"] == batch_id:
                        b["file"] = os.path.basename(dest) + ("" if is_new else " (same as an export already in the folder)")
            tracker_sync.save(st)
        STATE.refresh_fresh()
        if dest:
            for sid in ("sn_children", "sn"):
                got, err = _loaded_path(sid)
                if err or not got or os.path.normcase(got) != os.path.normcase(dest):
                    raise tracker_write.TrackerError(
                        f"the dashboard did not load the uploaded export for {sid} ({err or os.path.basename(got or '?')}); "
                        "nothing was written. Check the file and try again.")
        with tracker_sync.LOCK:
            st = tracker_sync.load()
            items = tracker_sync.propose(STATE.datasets, STATE.config, st, batch_id, previous_seen)
            st["items"].extend(items)
            if text and STATE.datasets.get("sn_title_spend"):
                st["sn_seen"] = tracker_sync.sn_title_keys(STATE.datasets)
            res = tracker_sync.apply_ready(st, STATE, "ServiceNow sync")
            tracker_sync.save(st)
        _finish_batch(batch_id, status="done", finished=tracker_sync._now(), message=res.get("error"), counts={
            "written": res.get("written", 0), "waiting_approval": sum(1 for i in items if i["status"] == "pending"),
            "new_titles": sum(1 for i in items if i["kind"] == "new_row"), "info": sum(1 for i in items if i["kind"] == "info"),
            "tracker_busy": res.get("waiting", 0), "failed": res.get("failed", 0), "stale": res.get("stale", 0)})
        if res.get("written"):
            STATE.refresh_fresh()
    except Exception as exc:  # noqa: BLE001
        _finish_batch(batch_id, status="failed", finished=tracker_sync._now(), message=f"{exc}")
    finally:
        SYNC_JOB["running"] = False


def _start_sync(text: str | None, filename: str | None) -> dict:
    if not tracker_write_enabled(STATE.config):
        return {"error": TRACKER_WRITE_OFF, "tracker_write": False}
    with SYNC_GUARD:
        if SYNC_JOB["running"]:
            return {"error": "a ServiceNow sync is already running; wait for it to finish"}
        SYNC_JOB["running"] = True
    batch = {"id": "sn-" + time.strftime("%Y%m%d-%H%M%S"), "kind": "sn_upload" if text else "sn_sync", "file": filename,
             "status": "processing", "started": tracker_sync._now()}
    with tracker_sync.LOCK:
        st = tracker_sync.load()
        st["batches"].append(batch)
        tracker_sync.save(st)
    threading.Thread(target=_sync_job, args=(batch["id"], text), daemon=True).start()
    return {"ok": True, "batch": batch["id"]}


_TRACKER_NOTE: list = [None]   # the latest sync-client warning for the tracker, set by _watch_tracker_sync


def _tracker_stuck_note(state: State) -> dict | None:
    """{"kind": "stuck" | "extra_copy", "text"} when the tracker on this PC has been out of sync for 10 minutes or more,
    or a second tracker-like file (a OneDrive conflict copy) sits next to it; else None."""
    try:
        text = tracker_write.stuck_note(tracker_sync.tracker_path(state))
        return {"kind": "stuck", "text": text} if text else None
    except tracker_write.TrackerAmbiguous as exc:
        return {"kind": "extra_copy", "text": str(exc)}
    except Exception:  # noqa: BLE001 - not loaded yet, or cannot tell
        return None


def _watch_tracker_sync() -> None:
    """Background check, once a minute, so a tracker stuck in OneDrive is reported even when nobody is saving."""
    while True:
        _TRACKER_NOTE[0] = _tracker_stuck_note(STATE)
        time.sleep(60)


def _sync_payload() -> dict:
    with tracker_sync.LOCK:
        st = tracker_sync.load()
    busy, problem, wait = None, None, None
    try:
        path = tracker_sync.tracker_path(STATE)
        busy = tracker_write.lock_holder(path)
        wait = tracker_write.sync_wait_reason(path)
    except tracker_write.TrackerError as exc:
        problem = str(exc)
    except Exception:  # noqa: BLE001
        pass
    return {"write_enabled": tracker_write_enabled(STATE.config), "write_off_note": None if tracker_write_enabled(STATE.config)
            else TRACKER_WRITE_OFF,
            "items": st["items"], "batches": st["batches"][-10:], "running": SYNC_JOB["running"], "tracker_open_by": busy,
            "tracker_sync_wait": wait, "tracker_problem": problem, "baseline": bool(st.get("sn_seen")),
            "fy_column": tracker_sync.fy_money_column(STATE.datasets)}


def _refresh_soon(publish: bool = True, reason: str | None = None) -> None:
    threading.Thread(target=lambda: STATE.refresh_fresh(publish=publish, reason=reason or "tracker edit"),
                     daemon=True).start()


_SERVING = [False]  # True in the live server only: the scheduled build never edits the notes file


def _clear_overrides(done: list) -> None:
    """Remove term-end and PO overrides the tracker has caught up with (model info "overrides_done"). The output does
    not change (the model already ignored them), so no rebuild is needed."""
    for d in done:
        f = d.get("field")
        if f not in ("end_date", "po_issued") or not d.get("key"):
            continue
        try:
            STATE.patch_annotation(d["key"], {f + "_update": None, f + "_base": None})
        except Exception:  # noqa: BLE001
            pass  # tried again after the next read


def _watch_once(mem: dict) -> dict:
    """One check of the source files (server/watcher.py): re-read them when one changed, when the day rolled over,
    when a failed source is due another try or when the data is old. Returns what it saw, for status "currency"."""
    opts = watcher.settings(STATE.config)
    now = time.time()
    with STATE.lock:
        busy = STATE.refreshing or not STATE.refreshed_at
        loaded, read_for, read_ts = dict(STATE.loaded_sigs), STATE.data_today, STATE.refreshed_ts
        sources = STATE.sources
        last = dict(STATE.currency)
    cur = {"auto": opts["enabled"], "checked_at": watcher.stamp(now), "behind": last.get("behind") or [],
           "failed": last.get("failed") or [], "error": None, "last_auto": last.get("last_auto"),
           "onedrive_running": last.get("onedrive_running")}
    if now - mem.get("onedrive_at", 0) >= 300:
        mem["onedrive_at"] = now
        cur["onedrive_running"] = watcher.process_running("OneDrive.exe")
    if busy:
        return cur  # the startup refresh or another one is running: look again next time
    deep = now - mem.get("tree_at", 0) >= opts["folders_minutes"] * 60
    sigs = watcher.collect(sources, deep=deep, tree_cache=mem.setdefault("tree", {}))
    if deep:
        mem["tree_at"] = now
    seen = watcher.decide(now, util.today_iso(), sigs, loaded, read_for, read_ts, opts, mem)
    cur["behind"], cur["failed"] = seen["behind"], seen["failed"]
    if seen["reason"] and opts["enabled"]:
        STATE.refresh(publish=False, reason=seen["reason"])
        cur["last_auto"] = {"at": watcher.stamp(), "reason": seen["reason"]}
        with STATE.lock:
            loaded = dict(STATE.loaded_sigs)
        cur["behind"] = [b for b in cur["behind"] if loaded.get(b["id"]) != sigs[b["id"]]["sig"]]
        cur["failed"] = [f for f in cur["failed"] if f["id"] not in loaded]
    return cur


def _watch_sources() -> None:
    """Background loop that keeps the live data current. A failure is kept in status "currency" and shown in the
    header and the red bar; the loop itself never stops."""
    mem = _WATCH_MEM
    while True:
        try:
            time.sleep(watcher.settings(STATE.config)["check_seconds"])
            STATE.currency = _watch_once(mem)
        except Exception as exc:  # noqa: BLE001
            STATE.currency = dict(STATE.currency, checked_at=watcher.stamp(), error=f"{type(exc).__name__}: {exc}")
            time.sleep(30)


class DashboardServer(ThreadingHTTPServer):
    daemon_threads = True
    # on Windows SO_REUSEADDR lets a second server bind a port that is already in use; ask for exclusive use
    allow_reuse_address = os.name != "nt"

    def server_bind(self) -> None:
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def bind_server(host: str, port: int, tries: int = 10) -> tuple[DashboardServer, int]:
    """Bind the first port from port .. port+tries-1 that accepts the bind. Raises OSError when none does."""
    last: OSError | None = None
    for p in range(port, port + tries):
        # A program listening on 0.0.0.0:<p> would not block a bind to 127.0.0.1:<p> on every platform,
        # so probe first: if anything answers on the port, treat it as taken.
        try:
            with socket.create_connection(("127.0.0.1", p), timeout=0.3):
                last = OSError(f"port {p} already has a listener")
                continue
        except OSError:
            pass
        try:
            return DashboardServer((host, p), Handler), p
        except OSError as exc:
            last = exc
    raise OSError(f"no usable port in {port}-{port + tries - 1} on {host}: {last}")


# ---------------------------------------------------------------- cli
def _missing_configs() -> list[str]:
    """The config documents the dashboard cannot do without and that are not there (annotations.json is optional:
    it is created by the first note saved)."""
    return [which for which in ("config", "sources") if not os.path.isfile(CONFIG_FILES[which])]


def _say_missing(missing: list[str]) -> None:
    for which in missing:
        what = ("the views and settings" if which == "config" else "the list of data sources")
        print(f"MISSING: {os.path.relpath(CONFIG_FILES[which], util.APP_DIR)} ({what}) was not found.")
    if missing:
        print("  Create it (see the README for the format and the shipped demo config), then run "
              "\"python server/app.py check\".")


def cmd_serve(args) -> int:
    util.ensure_dirs()
    _SERVING[0] = True
    STATE.freeze_roots = True
    STATE.load_configs()
    STATE.load_cache()
    missing = _missing_configs()
    _say_missing(missing)
    if missing:
        print("  The server starts anyway and shows an empty dashboard until the files exist.")
    for e in STATE.config_errors:
        print("CONFIG ERROR:", e.get("error"))
    try:
        httpd, port = bind_server(args.host, args.port)
    except OSError as exc:
        print("could not start the server:", exc)
        return 1
    Handler.verbose = args.verbose
    url = f"http://{args.host}:{port}/"
    if port != args.port:
        print(f"NOTE: port {args.port} is in use, so the dashboard runs on port {port} instead: {url}")
    print(f"{util.APP_NAME} {VERSION} serving {url}  (Ctrl+C stops it)")
    print("  publish to a shared folder:", "on" if _publish_wanted(STATE) else "off",
          "| tracker write-back:", "on" if tracker_write_enabled(STATE.config) else "off")
    print("Refreshing data sources ...")

    def _initial():
        try:
            _print_status(STATE.refresh(reason="server start"))
        except Exception as exc:  # noqa: BLE001
            print("refresh failed:", exc)

    threading.Thread(target=_initial, daemon=True).start()
    threading.Thread(target=_watch_tracker_sync, daemon=True).start()
    threading.Thread(target=_watch_sources, name="watch_sources", daemon=True).start()
    if not args.no_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")
    return 0


def _print_status(status: dict) -> None:
    print(f"\nrefreshed {status.get('refreshed_at')}")
    if status.get("refresh_skipped"):
        print("  REFRESH SKIPPED:", status["refresh_skipped"])
    for e in status.get("config_errors") or []:
        print("  CONFIG ERROR:", e.get("error"))
    for name, err in (status.get("loader_errors") or {}).items():
        print(f"  LOADER ERROR: {name}: {err}")
    for s in status.get("sources", []):
        flag = {"ok": "OK ", "cached": "CAC", "error": "ERR", "disabled": "off"}.get(s.get("status"), "?")
        counts = ", ".join(f"{k.split('.')[-1]}={v}" for k, v in (s.get("counts") or {}).items())
        line = f"  [{flag}] {s.get('label')}  as of {s.get('as_of') or '?'}  {counts}"
        print(line)
        if s.get("error"):
            print("        ", s["error"])
        for w in (s.get("warnings") or [])[:5]:
            print("         warn:", w)
    m = status.get("model") or {}
    if m:
        print("  model:", {k: v for k, v in m.items() if k not in ("notes", "traceback")})


def cmd_title(args) -> int:
    """Print what the dashboard knows about one title (or the candidates), from the saved cache; the server may be off."""
    try:
        datasets, status, ann = title_facts.load_cache(util.APP_DIR)
    except (OSError, ValueError):
        print(json.dumps({"error": "no saved data yet: run \"python server/app.py refresh\" first"}))
        return 1
    if args.cmd == "titles":
        out = title_facts.titles(datasets, status, vendor=args.vendor, kind=args.kind, status_is=args.status,
                                 ends_from=args.ends_from, ends_to=args.ends_to, min_annual=args.min_annual,
                                 open_only=args.open)
    else:
        out = title_facts.lookup(datasets, query=" ".join(args.query) or None, eid=args.id, status=status, annotations=ann,
                                 level="full" if args.full else "overview", section=args.section, owners=args.owners,
                                 snapshot_dir=os.path.join(util.DATA_DIR, "snapshots", "renewals"))
    print(json.dumps(out, ensure_ascii=False, default=util._json_default))
    return 0 if not out.get("error") else 1


def cmd_refresh(args) -> int:
    missing = _missing_configs()
    if "sources" in missing:
        _say_missing(missing)
        print("Nothing to refresh: there is no list of data sources.")
        return 1
    _say_missing(missing)
    util.ensure_dirs()
    STATE.load_configs()
    STATE.load_cache()
    _print_status(STATE.refresh(reason="command line"))
    return 0


def cmd_build(args) -> int:
    missing = _missing_configs()
    if missing:
        _say_missing(missing)
        print("No snapshot was built: the dashboard needs both files.")
        return 1
    util.ensure_dirs()
    STATE.load_configs()
    STATE.load_cache()
    before = getattr(STATE, "publish_info", None)
    _print_status(STATE.refresh(reason="scheduled build"))
    # the refresh already built and published (publish.on_refresh): reuse that build, so the local file is the same as
    # the team's and SharePoint gets one version per run, not two
    published = getattr(STATE, "publish_info", None)
    done = published is not before and isinstance(published, dict) and "error" not in published
    if done and not args.out and getattr(STATE, "last_snapshot", None):
        out = STATE.last_snapshot
    else:
        out = build_snapshot(STATE, args.out, publish=_publish_wanted(STATE) and not done)
    print("snapshot written:", out)
    if not args.no_browser:
        webbrowser.open("file:///" + out.replace("\\", "/"))
    return 0


def cmd_check(args) -> int:
    """Validate the config documents, every configured path and the loaders. Reads only; creates nothing."""
    ok = True
    docs: dict = {}
    for which, path in CONFIG_FILES.items():
        rel = os.path.relpath(path, util.APP_DIR)
        try:
            doc = util.read_json_strict(path)
        except FileNotFoundError:
            if which == "annotations":
                print(f"  {which}: not there yet ({rel}); it is created by the first note you save")
            else:
                print(f"  {which}: MISSING ({rel})  <-- needed")
                ok = False
            continue
        except util.ConfigError as exc:
            print(f"  {which}: {exc}  <-- fix this")
            ok = False
            continue
        if not isinstance(doc, dict):
            print(f"  {which}: the top level must be a JSON object ({rel})  <-- fix this")
            ok = False
            continue
        docs[which] = doc
        print(f"  {which}: ok ({rel})")
    types = discover()
    print("  loader types:", ", ".join(sorted(types)) or "(none)")
    for name, err in _loaders.LOAD_ERRORS.items():
        print(f"  loader file {name}.py failed to import: {err}")
        ok = False
    src = docs.get("sources") or {}
    for r in src.get("roots") or []:
        p = util.expand(r) if isinstance(r, str) else None
        if not p or not os.path.isdir(p):
            print(f"  root {r!r}: folder not found: {p}")
    if "sources" in docs and not isinstance(src.get("sources"), list):
        print("  sources: sources.json needs a 'sources' list  <-- fix this")
        ok = False
    for s in src.get("sources") if isinstance(src.get("sources"), list) else []:
        if not isinstance(s, dict):
            print(f"  source entry {s!r}: must be a JSON object  <-- fix this")
            ok = False
            continue
        if s.get("enabled", True) is False:
            continue
        if s.get("type") not in types:
            print(f"  source {s.get('id')}: unknown type {s.get('type')!r}")
            ok = False
        p = util.expand(s.get("path", "")) if isinstance(s.get("path", ""), str) else ""
        if p and not os.path.exists(p):
            print(f"  source {s.get('id')}: path not found: {p}")
    cfg = docs.get("config") or {}
    if "config" in docs and not isinstance(cfg.get("views"), list):
        print("  config: dashboard.json has no 'views' list, so the dashboard has nothing to show")
    pub = cfg.get("publish") if isinstance(cfg.get("publish"), dict) else {}
    if pub.get("folder") and pub.get("on_refresh") is True:
        folder = util.expand(str(pub["folder"]))
        print(f"  publish: ON, to {folder}" + ("" if os.path.isdir(folder) else "  <-- folder not found"))
    else:
        print("  publish: off (needs publish.folder and publish.on_refresh true)")
    print("  tracker write-back:", "ON" if tracker_write_enabled(cfg) else "off (needs tracker_write.enabled true)")
    if model is not None:
        print("  model: importable")
    else:
        print(f"  model: NOT importable ({_MODEL_IMPORT_ERROR})")
        ok = False
    print("OK" if ok else "problems found")
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    s = sub.add_parser("serve", help="start the local server (default)")
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--no-browser", action="store_true")
    s.add_argument("--verbose", action="store_true")
    sub.add_parser("refresh", help="reload all sources and print status")
    b = sub.add_parser("build", help="refresh and write a standalone HTML snapshot")
    b.add_argument("--out", default=None)
    b.add_argument("--no-browser", action="store_true")
    sub.add_parser("check", help="validate configuration")
    t = sub.add_parser("title", help="print everything known about one title (read only, from the saved cache)")
    t.add_argument("query", nargs="*", help="title or vendor name")
    t.add_argument("--id", default=None, help="a title id from an earlier candidates list, for example r:brightwell_insight")
    t.add_argument("--full", action="store_true", help="every section at full detail, not the overview")
    t.add_argument("--section", default=None, help="one section at full detail: " + ", ".join(title_facts.SECTIONS))
    t.add_argument("--owners", action="store_true", help="include the owner columns and other colleague names")
    ts = sub.add_parser("titles", help="print one compact row per title (read only, from the saved cache)")
    ts.add_argument("--vendor", default=None, help="name, vendor or reseller contains this")
    ts.add_argument("--kind", default=None, help="renewal, untracked, matrix-only, knowledge-only or servicenow-only")
    ts.add_argument("--status", default=None, help="status contains this, for example 'PO Issued' or 'Within 90'")
    ts.add_argument("--ends-from", dest="ends_from", default=None, help="end date on or after YYYY-MM-DD")
    ts.add_argument("--ends-to", dest="ends_to", default=None, help="end date on or before YYYY-MM-DD")
    ts.add_argument("--min-annual", dest="min_annual", type=float, default=None, help="annual_current at least this")
    ts.add_argument("--open", action="store_true", help="only titles still open on the tracker")
    args = ap.parse_args(argv)
    if args.cmd is None:
        args = ap.parse_args(["serve"] + (argv or []))
    return {"serve": cmd_serve, "refresh": cmd_refresh, "build": cmd_build, "check": cmd_check,
            "title": cmd_title, "titles": cmd_title}[args.cmd](args)


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001
        pass
    raise SystemExit(main())
