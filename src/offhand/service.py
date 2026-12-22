"""Job operations on the machine that holds the queue."""

import shutil
from pathlib import Path

from offhand.config import home
from offhand.store import (
    FINAL_STATES,
    JOB_ID,
    UsageError,
    create_job,
    now,
    pending_jobs,
    read_json,
    runner_lock,
    write_json,
)


def job_dir(job_id):
    path = home() / "jobs" / str(job_id)
    if not JOB_ID.fullmatch(str(job_id)) or not path.is_dir():
        raise UsageError(f"no such job: {job_id} (finished jobs are deleted after a few days)")
    return path


def summary(path):
    job, state = read_json(path / "job.json"), read_json(path / "state.json")
    # A damaged job must still be listed, or one bad folder hides the whole queue.
    return {
        "id": path.name,
        "mode": job.get("mode"),
        "state": state["state"],
        **{key: state.get(key, 0) for key in ("total", "done", "failed", "skipped")},
        "created": job.get("created"),
        "started": state.get("started"),
        "finished": state.get("finished"),
        "current": state.get("current"),
        "error": state.get("error"),
        "cancel_requested": (path / "cancel").exists(),
    }


def worker_active():
    with runner_lock() as acquired:
        return not acquired


class Local:
    def submit(self, prompt, mode, files, skipped, edit=False, thinking=False):
        path = create_job(prompt, mode, files, skipped, edit, thinking)
        ahead = sum(other.name < path.name for other in pending_jobs())
        return {"id": path.name, "ahead": ahead, "worker_active": worker_active()}

    def status(self, job_id=None):
        if job_id:
            paths = [job_dir(job_id)]
        else:
            jobs = home() / "jobs"
            paths = sorted(p for p in jobs.glob("*") if JOB_ID.fullmatch(p.name))
        return {"jobs": [summary(path) for path in paths], "worker_active": worker_active()}

    def cancel(self, job_id):
        path = job_dir(job_id)
        if read_json(path / "state.json")["state"] in FINAL_STATES:
            raise UsageError("the job has already finished")
        (path / "cancel").touch()
        return summary(path)

    def retry(self, job_id):
        path = job_dir(job_id)
        state = read_json(path / "state.json")["state"]
        if state not in ("partial", "failed", "cancelled"):
            raise UsageError(f"the job is {state}; only failed or cancelled items can be retried")
        for part in (path / "parts").glob("*.json"):
            if not read_json(part)["ok"]:
                part.unlink()
        (path / "cancel").unlink(missing_ok=True)
        shutil.rmtree(path / "out", ignore_errors=True)
        write_json(path / "state.json", {"state": "queued", "created": now()})
        return summary(path)

    def results(self, job_id):
        path = job_dir(job_id)
        job = summary(path)
        if job["state"] not in FINAL_STATES:
            raise UsageError(f"the job is still {job['state']}")
        return job, path / "out"

    def pull(self, job_id, destination):
        job, out = self.results(job_id)
        if out.is_dir():
            shutil.copytree(out, Path(destination), dirs_exist_ok=True)
        return job
