"""Unattended refresh: re-read every source, rebuild the snapshot and, when the config asks for it, publish it.

The same as `python server/app.py build --no-browser`, for a scheduler (Windows Task Scheduler, cron). Run it with
pythonw.exe on Windows so no window appears. Output goes to data/logs/scheduled_build.log (the newest part is
kept, about 200 KB at most).

Nothing in SAM Runway creates a scheduled task for you. To run this on a schedule, add the task yourself and
point it at this file. Publishing happens only when config/dashboard.json has a "publish" block with a "folder"
and "on_refresh": true.
"""
import datetime as dt
import os
import sys
import traceback

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG_DIR = os.path.join(APP, "data", "logs")
LOG = os.path.join(LOG_DIR, "scheduled_build.log")
os.makedirs(LOG_DIR, exist_ok=True)
os.chdir(APP)
sys.path.insert(0, APP)

# keep the log small: drop the older half when it passes 200 KB
try:
    if os.path.getsize(LOG) > 200_000:
        with open(LOG, encoding="utf-8", errors="replace") as fh:
            tail = fh.read()[-100_000:]
        with open(LOG, "w", encoding="utf-8") as fh:
            fh.write(tail)
except OSError:
    pass

with open(LOG, "a", encoding="utf-8") as log:
    sys.stdout = sys.stderr = log
    print(f"\n===== scheduled build {dt.datetime.now():%Y-%m-%d %H:%M:%S} =====", flush=True)
    try:
        from server import app
        code = app.main(["build", "--no-browser"])
        print("publish:", getattr(app.STATE, "publish_info", None), flush=True)
        print("exit", code, flush=True)
    except BaseException:  # noqa: BLE001 - log everything, the task has no console
        traceback.print_exc()
        code = 1
sys.exit(code or 0)
