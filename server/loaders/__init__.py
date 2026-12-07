"""Loader registry.

Every module in this package that defines ``TYPE`` (a string) and ``load(source, ctx)``
is a data source adapter. Drop a new file here to add a source type; reference its
``TYPE`` from ``config/sources.json`` and it is picked up on the next refresh (every
load_all re-runs discover(), which also reloads loader files edited since their import).
A file that fails to import is skipped and reported in LOAD_ERRORS.

``load`` returns a ``LoadResult``:
    datasets: {suffix: [records]}  (suffix "" means "the one dataset of this source")
    meta:     {"as_of": "YYYY-MM-DD" | None, "as_of_basis": str, "paths": [..], "warnings": [..]}

Dataset names seen by the dashboard are ``<source id>`` for a single dataset or
``<source id>.<suffix>`` when a loader returns several.
"""
from __future__ import annotations

import dataclasses
import importlib
import os
import pkgutil
import sys
import threading
import time
import traceback
from typing import Any, Callable

from .. import util


@dataclasses.dataclass
class LoadResult:
    datasets: dict[str, list[dict]]
    meta: dict[str, Any] = dataclasses.field(default_factory=dict)


@dataclasses.dataclass
class LoadContext:
    config: dict
    roots: list[str]
    previous: dict[str, list[dict]]  # cached datasets from the last good load
    today: str


REGISTRY: dict[str, Callable[[dict, LoadContext], LoadResult]] = {}
DESCRIPTIONS: dict[str, str] = {}
LOAD_ERRORS: dict[str, str] = {}  # module name -> import error, shown in status and /api/loaders

_DISCOVER_LOCK = threading.Lock()
_STAMPS: dict[str, tuple] = {}  # module name -> (mtime_ns, size) of the source file last imported


def _stamp(path: str | None) -> tuple | None:
    try:
        st = os.stat(path) if path else None
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size) if st else None


def discover() -> dict[str, Callable]:
    """Import every loader module in this package and register by TYPE. Never raises.

    A module that fails to import is skipped and listed in LOAD_ERRORS. A module already
    imported is reloaded when its file changed, so edits take effect on the next refresh.
    The registry is rebuilt into new dicts and swapped in at the end, so a concurrent
    load_all never sees a half-empty registry.
    """
    global REGISTRY, DESCRIPTIONS, LOAD_ERRORS
    with _DISCOVER_LOCK:
        importlib.invalidate_caches()
        registry: dict[str, Callable] = {}
        descriptions: dict[str, str] = {}
        errors: dict[str, str] = {}
        for info in pkgutil.iter_modules(__path__):
            if info.name.startswith("_"):
                continue
            full = f"{__name__}.{info.name}"
            try:
                path = os.path.join(__path__[0], info.name + ".py")
                stamp = _stamp(path)
                mod = sys.modules.get(full)
                if mod is None:
                    mod = importlib.import_module(full)
                elif full in _STAMPS and (stamp is None or _STAMPS[full] != stamp):
                    mod = importlib.reload(mod)  # the file was edited since it was imported
                _STAMPS[full] = stamp
            except KeyboardInterrupt:
                raise
            except BaseException as exc:  # noqa: BLE001 - a broken drop-in must not take the others down
                _STAMPS[full] = ("failed",)  # forces a reload attempt next time
                errors[info.name] = f"{type(exc).__name__}: {exc}"
                continue
            t = getattr(mod, "TYPE", None)
            fn = getattr(mod, "load", None)
            if t and callable(fn):
                registry[t] = fn
                doc = getattr(mod, "__doc__", None)
                descriptions[t] = (doc or "").strip().splitlines()[0] if doc and doc.strip() else ""
        REGISTRY, DESCRIPTIONS, LOAD_ERRORS = registry, descriptions, errors
        return registry


CACHED_SUFFIX = " (cached copy)"


def dataset_name(source_id: str, suffix: str) -> str:
    return source_id if not suffix else f"{source_id}.{suffix}"


def load_all(sources_cfg: dict, ctx: LoadContext) -> dict[str, Any]:
    """Run every enabled source. Never raises: a failing source falls back to cache."""
    importlib.invalidate_caches()
    registry = discover()  # picks up new or edited loader files on every refresh
    datasets: dict[str, list[dict]] = {}
    statuses: list[dict] = []
    for src in sources_cfg.get("sources", []):
        sid = src.get("id") or util.slug(src.get("label", "source"))
        status = {
            "id": sid,
            "type": src.get("type"),
            "label": src.get("label", sid),
            "short": src.get("short") or src.get("label", sid),
            "enabled": bool(src.get("enabled", True)),
            "group": src.get("group", ""),
            "stale_after_days": src.get("stale_after_days"),  # None: the dashboard thresholds apply
            "alert_when_stale": bool(src.get("alert_when_stale")),  # past stale_after_days: say so in the red bar
            "expected": src.get("expected"),  # how often the file should arrive, in words ("twice a day")
            "status": "disabled",
            "as_of": None,
            "as_of_basis": None,
            "paths": [],
            "counts": {},
            "warnings": [],
            "error": None,
            "cached": False,
            "loaded_at": None,
            "datasets": [],
        }
        if not status["enabled"]:
            statuses.append(status)
            continue
        fn = registry.get(src.get("type"))
        t0 = time.time()
        if fn is None:
            status["status"] = "error"
            status["error"] = f"unknown loader type {src.get('type')!r}; available: {sorted(registry)}"
            if LOAD_ERRORS:
                status["error"] += f"; loader files that failed to import: {dict(LOAD_ERRORS)}"
        else:
            try:
                res = fn(src, ctx)
                for suffix, records in (res.datasets or {}).items():
                    name = dataset_name(sid, suffix)
                    datasets[name] = records or []
                    status["counts"][name] = len(records or [])
                    status["datasets"].append(name)
                status.update({k: v for k, v in (res.meta or {}).items() if k in
                               ("as_of", "as_of_basis", "paths", "warnings", "extra")})
                status["status"] = "ok"
                status["loaded_at"] = time.strftime("%Y-%m-%d %H:%M")
            except Exception as exc:  # noqa: BLE001 - every source must fail soft
                status["status"] = "error"
                status["error"] = f"{type(exc).__name__}: {exc}"
                status["traceback"] = traceback.format_exc(limit=4)
        if status["status"] == "error":
            # fall back to whatever this source produced last time
            cached = {k: v for k, v in ctx.previous.items() if k == sid or k.startswith(sid + ".")}
            if cached:
                datasets.update(cached)
                status["status"] = "cached"
                status["datasets"] = sorted(cached)
                status["counts"] = {k: len(v) for k, v in cached.items()}
                prev_meta = (ctx.previous.get("__meta__") or {}).get(sid) or {}
                status["cached"] = True
                status["as_of"] = prev_meta.get("as_of")
                basis = prev_meta.get("as_of_basis") or ""
                while basis.endswith(CACHED_SUFFIX):
                    basis = basis[: -len(CACHED_SUFFIX)]
                status["as_of_basis"] = (basis + CACHED_SUFFIX).strip()
                status["paths"] = list(prev_meta.get("paths") or [])
                status["warnings"] = list(prev_meta.get("warnings") or [])
                if prev_meta.get("extra") is not None and "extra" not in status:
                    status["extra"] = prev_meta.get("extra")
        status["seconds"] = round(time.time() - t0, 2)
        statuses.append(status)
    return {"datasets": datasets, "sources": statuses}
