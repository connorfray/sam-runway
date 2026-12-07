"""Shared fixtures: the demo generated once into a temp folder, then loaded and modelled in-process.

Nothing here touches the repo's data/ or demo/ folders. The loaders keep private copies of the workbooks they
open in the system temp folder (util.TMP_DIR), as they always do.
"""
from __future__ import annotations

import copy
import datetime as dt
import os
import sys
import types

import pytest

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (APP_DIR, os.path.join(APP_DIR, "tools", "demo")):
    if p not in sys.path:
        sys.path.insert(0, p)

TODAY = "2027-02-10"   # a fixed day: the demo is generated as of it and everything is computed as of it
SEED = 20240


@pytest.fixture(scope="session")
def today() -> dt.date:
    return dt.date.fromisoformat(TODAY)


@pytest.fixture(scope="session")
def demo(tmp_path_factory, today):
    """The generated demo: .out (folder), .data (snapshot folder), .info (what the generator reported)."""
    import make_demo

    base = tmp_path_factory.mktemp("sam_runway_demo")
    out, data = str(base / "demo"), str(base / "data")
    info = make_demo.generate(out, today, SEED, snapshots=True, data_dir=data)
    return types.SimpleNamespace(out=out, data=data, info=info, base=str(base))


@pytest.fixture(scope="session")
def run(demo):
    """Loaders, model, snapshot diff and privacy pass over the temp demo, the way a refresh assembles them."""
    import make_demo
    from server import model, privacy, snapshots, util
    from server.loaders import LoadContext, load_all

    config = util.read_json(os.path.join(APP_DIR, "config", "dashboard.json"), {})
    annotations = util.read_json(os.path.join(APP_DIR, "config", "annotations.json"), {})
    config["today"] = TODAY
    config["roots"] = [demo.out]
    util.set_fiscal_year_start_month(config.get("fiscal_year_start_month"))
    sources = make_demo.sources_config(demo.out)          # absolute paths into the temp folder
    ctx = LoadContext(config=config, roots=[demo.out], previous={}, today=TODAY)
    result = load_all(sources, ctx)
    raw, statuses = result["datasets"], result["sources"]

    datasets = copy.deepcopy(raw)
    derived, info = model.build(datasets, statuses, config, annotations)
    datasets.update(derived)

    old_dir = snapshots.SNAP_DIR
    snapshots.SNAP_DIR = os.path.join(demo.data, "snapshots")   # never the repo's data/snapshots
    try:
        snapshots.record(raw, statuses, config)
        datasets["changes"], _ = snapshots.diff_latest(config, TODAY)
    finally:
        snapshots.SNAP_DIR = old_dir
    shown = privacy.redact(datasets, config)
    return types.SimpleNamespace(config=config, sources=sources, statuses=statuses, raw=raw, datasets=datasets,
                                 shown=shown, info=info)
