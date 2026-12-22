"""The queue worker, its cleanup, and its launchd service."""

import os
import plistlib
import shutil
import subprocess
import sys
import time
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path

from offhand import config as settings
from offhand.model import Client
from offhand.runner import log, run_job
from offhand.store import (
    FINAL_STATES,
    JOB_ID,
    UsageError,
    now,
    pending_jobs,
    read_json,
    runner_lock,
    write_json,
)

LABEL = "io.github.offhand.worker"
IDLE_SECONDS = 1


def cleanup(keep_days):
    """Delete old finished jobs and abandoned uploads."""
    limit = datetime.now(timezone.utc) - timedelta(days=keep_days)
    for path in (settings.home() / "jobs").glob("*"):
        if not JOB_ID.fullmatch(path.name):
            continue
        state = read_json(path / "state.json")
        if state["state"] in FINAL_STATES and datetime.fromisoformat(state["finished"]) < limit:
            shutil.rmtree(path, ignore_errors=True)
    for path in (settings.home() / "incoming").glob("*"):
        if path.stat().st_mtime < limit.timestamp():
            shutil.rmtree(path, ignore_errors=True)


def _update(job_dir, **changes):
    state = read_json(job_dir / "state.json")
    write_json(job_dir / "state.json", state | changes)


def work(once, note):
    """Run queued and unfinished jobs, oldest first."""
    blocked = None
    while True:
        with runner_lock() as acquired:
            while acquired:
                config = settings.load()  # reread, so a fixed config needs no restart
                cleanup(config["keep_days"])
                jobs = pending_jobs()
                if not jobs:
                    if once:
                        return 0
                    time.sleep(IDLE_SECONDS)
                    continue
                try:
                    run_job(jobs[0], config, Client(config), note)
                except settings.ConfigError as error:
                    if once:
                        raise
                    _update(jobs[0], error=f"waiting: {error}")
                    if str(error) != blocked:
                        blocked = str(error)
                        note(f"waiting: {error}")
                    time.sleep(config["poll_seconds"])
                except Exception as error:
                    # One broken job must not block the queue.
                    log(jobs[0], traceback.format_exc())
                    _update(jobs[0], state="failed", finished=now(), error=f"{type(error).__name__}: {error}")
                    note(f"job {jobs[0].name} failed: {type(error).__name__}")
        if once:
            note("another process is already running jobs")
            return 0
        time.sleep(IDLE_SECONDS)


def install(note):
    """Run the worker with launchd, at login and after a crash."""
    if sys.platform != "darwin":
        raise UsageError("worker --install works on macOS only")
    Client(settings.load())  # fail now rather than in a restart loop
    home = settings.home()
    home.mkdir(parents=True, exist_ok=True)
    output = str(home / "worker.log")
    service = {
        "Label": LABEL,
        "ProgramArguments": [sys.executable, "-m", "offhand", "worker"],
        "RunAtLoad": True,
        "KeepAlive": True,
        "Umask": 0o077,  # launchd creates the log before Offhand can set its own
        "StandardOutPath": output,
        "StandardErrorPath": output,
    }
    if os.environ.get("OFFHAND_HOME"):
        service["EnvironmentVariables"] = {"OFFHAND_HOME": str(home)}
    path = Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(plistlib.dumps(service))
    domain = f"gui/{os.getuid()}"
    subprocess.run(["launchctl", "bootout", f"{domain}/{LABEL}"], capture_output=True)
    for _ in range(10):  # bootout finishes in the background
        result = subprocess.run(["launchctl", "bootstrap", domain, str(path)], capture_output=True, text=True)
        if result.returncode == 0:
            note(f"the worker is installed: {path}")
            return 0
        time.sleep(1)
    raise UsageError(f"launchctl could not start the worker: {result.stderr.strip()}")
