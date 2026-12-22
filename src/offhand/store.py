"""Job folders, atomic writes, and the single-runner lock."""

import contextlib
import glob
import json
import os
import re
import secrets
import shutil
from datetime import datetime, timezone
from pathlib import Path

from offhand import archive
from offhand.config import home

SKIP_DIRS = {".git", ".hg", ".svn", "node_modules", "__pycache__", "offhand-results"}
FINAL_STATES = {"done", "partial", "failed", "cancelled"}
JOB_ID = re.compile(r"\d{8}-\d{12}-[0-9a-f]{4}")


class UsageError(Exception):
    pass


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def write_atomic(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".tmp-{secrets.token_hex(4)}")
    try:
        with open(temporary, "w", encoding="utf-8", newline="") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def write_json(path, value):
    write_atomic(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def read_json(path):
    return json.loads(path.read_text("utf-8"))


def collect(paths, stdin=None):
    """Turn command line paths into (name, source) pairs and a list of skipped entries."""
    files, skipped, taken = [], [], set()

    def unique(name):
        stem, extension = os.path.splitext(name)
        candidate, number = name, 1
        while candidate.lower() in taken:
            number += 1
            candidate = f"{stem}-{number}{extension}"
        taken.add(candidate.lower())
        return candidate

    expanded = []
    for raw in paths:
        # PowerShell and cmd pass wildcards through unexpanded.
        matches = [] if os.path.exists(raw) else sorted(glob.glob(raw, recursive=True))
        expanded += matches or [raw]

    for raw in expanded:
        path = Path(raw)
        if raw == "-":
            files.append((unique("stdin.txt"), stdin.read()))
        elif path.is_dir():
            top = unique(path.resolve().name or "folder")
            for folder, folders, names in os.walk(path):
                relative = Path(top, os.path.relpath(folder, path))
                for name in sorted(folders):
                    if name in SKIP_DIRS or Path(folder, name).is_symlink():
                        folders.remove(name)
                        skipped.append({"name": (relative / name).as_posix(), "reason": "ignored folder"})
                folders.sort()
                for name in sorted(names):
                    entry = (relative / name).as_posix()
                    source = Path(folder, name)
                    if source.is_symlink() or not source.is_file():
                        skipped.append({"name": entry, "reason": "link or special file"})
                    else:
                        files.append((entry, source))
        elif path.is_file():
            files.append((unique(path.name), path))
        else:
            raise UsageError(f"no such file or folder: {raw}")
    return files, skipped


OPTIONS = {"edit": False, "thinking": False, "preset": "", "glossary": "", "context": 0}


def create_job(prompt, mode, files, skipped, **options):
    """Build the job under incoming/ and rename it into jobs/ once it is complete."""
    if set(options) - set(OPTIONS):
        raise UsageError("unknown option; update Offhand on both machines")
    job_id = f"{datetime.now(timezone.utc):%Y%m%d-%H%M%S%f}-{secrets.token_hex(2)}"
    staging = home() / "incoming" / job_id
    (staging / "input").mkdir(parents=True)
    skipped, archives = list(skipped), []
    for name, source in files:
        # Only files named on the command line are unpacked, not ones found in folders.
        if "/" not in name and not isinstance(source, bytes) and archive.is_archive(name):
            archives.append((name, source))
            continue
        target = staging / "input" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            if isinstance(source, bytes):
                target.write_bytes(source)
            else:
                shutil.copyfile(source, target)
        except OSError:
            target.unlink(missing_ok=True)
            skipped.append({"name": name, "reason": "cannot read the file"})
    for name, source in archives:
        top = folder = archive.stem(name)
        number = 1
        while (staging / "input" / folder).exists():
            number += 1
            folder = f"{top}-{number}"
        try:
            skipped += archive.extract(source, name, staging / "input" / folder, SKIP_DIRS)
        except archive.Rejected as error:
            shutil.rmtree(staging, ignore_errors=True)
            raise UsageError(f"rejected {name}: it {error}") from None
    write_json(
        staging / "job.json",
        {
            "id": job_id,
            "created": now(),
            "prompt": prompt,
            "mode": mode,
            **(OPTIONS | options),
            "skipped": skipped,
        },
    )
    write_json(staging / "state.json", {"state": "queued", "created": now()})
    jobs = home() / "jobs"
    jobs.mkdir(parents=True, exist_ok=True)
    os.rename(staging, jobs / job_id)
    return jobs / job_id


def pending_jobs():
    jobs = home() / "jobs"
    if not jobs.is_dir():
        return []
    return [
        path
        for path in sorted(jobs.iterdir())
        if JOB_ID.fullmatch(path.name) and read_json(path / "state.json")["state"] not in FINAL_STATES
    ]


@contextlib.contextmanager
def runner_lock():
    """Yield True if this process may run jobs, False if another one is running."""
    home().mkdir(parents=True, exist_ok=True)
    with open(home() / "runner.lock", "a+b") as file:
        file.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
            return
        try:
            yield True
        finally:
            if os.name == "nt":
                file.seek(0)
                msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, 1)
