import argparse
import json
import os
import sys
import time
from pathlib import Path

from offhand import archive, presets, worker
from offhand import config as settings
from offhand.model import Client, Unavailable
from offhand.remote import Remote, RemoteError, serve
from offhand.runner import run_job
from offhand.service import Local
from offhand.store import FINAL_STATES, UsageError, collect, pending_jobs, read_json, runner_lock


def note(message):
    print(message, file=sys.stderr, flush=True)


def emit(value):
    print(json.dumps(value, ensure_ascii=False), flush=True)


def parser():
    top = argparse.ArgumentParser(
        prog="offhand", description="Delegate text tasks to your own local model."
    )
    commands = top.add_subparsers(dest="command", required=True, metavar="command")
    output = argparse.ArgumentParser(add_help=False)
    output.add_argument("--json", action="store_true", help="machine-readable output")

    ask = commands.add_parser("ask", parents=[output], help="one answer from all resources")
    batch = commands.add_parser("batch", parents=[output], help="the same prompt on every file")
    for command, count in ((ask, "*"), (batch, "+")):
        command.add_argument("prompt")
        command.add_argument("paths", nargs=count, help="files or folders; - reads standard input")
        command.add_argument("--thinking", action="store_true", help="allow model reasoning")
        command.add_argument("--glossary", metavar="FILE", help="terms the model must follow")
        waiting = command.add_mutually_exclusive_group()
        waiting.add_argument("--wait", action="store_true", help="stay until the result is ready")
        waiting.add_argument("--detach", action="store_true", help="return as soon as it is queued")
    batch.add_argument("--edit", action="store_true", help="return edited copies and a diff")
    batch.add_argument(
        "--preset",
        choices=presets.NAMES,
        help="edit only the text of a known format and check the result; implies --edit",
    )
    batch.add_argument(
        "--context", type=int, default=3, help="previous texts shown to a preset (default 3)"
    )

    status = commands.add_parser("status", parents=[output], help="queue or job progress")
    status.add_argument("id", nargs="?")
    for name, text in (
        ("pull", "fetch the results"),
        ("cancel", "stop after the current request"),
        ("retry", "run failed items again"),
    ):
        commands.add_parser(name, parents=[output], help=text).add_argument("id")

    run_worker = commands.add_parser("worker", help="run queued jobs on the model's machine")
    mode = run_worker.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true", help="exit when the queue is empty")
    mode.add_argument("--install", action="store_true", help="run it with launchd (macOS)")

    init = commands.add_parser("init", parents=[output], help="write the config of this machine")
    target = init.add_mutually_exclusive_group(required=True)
    target.add_argument("--model", help="on the model's machine: model ID shown by LM Studio")
    target.add_argument("--host", help="on other devices: ssh name of the model's machine")
    init.add_argument("--url", default=settings.DEFAULTS["url"])
    init.add_argument("--force", action="store_true", help="replace an existing config")

    commands.add_parser("serve")  # the other end of --host; not for interactive use
    return top


def init(args):
    if (settings.home() / "config.toml").exists() and not args.force:
        raise UsageError("a config already exists; use --force to replace it")
    if args.host:
        values = {"host": args.host}
        path = settings.save(values)
        note(f"wrote {path}")
        try:
            running = Remote(settings.DEFAULTS | values).status()["worker_active"]
            note("connected; the worker is running" if running else "warning: the worker is not running")
        except (RemoteError, UsageError) as error:
            note(f"warning: {error}")
    else:
        values = {"url": args.url, "model": args.model}
        token = os.environ.get("LM_API_TOKEN", "")
        if token:
            values["token"] = token
        client = Client(settings.DEFAULTS | values)
        path = settings.save(values)
        note(f"wrote {path} ({'with' if token else 'without'} an API token)")
        try:
            note(f"model is loaded, context length {client.ready()}")
        except Unavailable as error:
            note(f"warning: {error}")
    if args.json:
        emit({"config": str(path)})
    return 0


def results_dir(config, job_id):
    return Path(config["results_dir"] or "offhand-results").expanduser().resolve() / job_id


def wait(backend, config, job_id):
    """Block until the job finishes. On the model's machine, run it if nothing else is."""
    local = isinstance(backend, Local)
    client = Client(config) if local else None
    delay, shown, failures = 1.0, None, 0
    while True:
        try:
            job = backend.status(job_id)["jobs"][0]
            failures = 0
        except RemoteError as error:
            failures += 1
            if failures >= 10:
                raise RemoteError(f"{error}; job {job_id} continues without you") from None
            time.sleep(delay)
            continue
        if job["state"] in FINAL_STATES:
            return job
        if local:
            with runner_lock() as acquired:
                if acquired and (jobs := pending_jobs()):
                    run_job(jobs[0], config, client, note)
                    continue
        progress = job["error"] or f"{job['state']} {job['done'] + job['failed']}/{job['total'] or '?'}"
        if job["current"] and not job["error"]:
            progress += f" ({job['current']})"
        if progress != shown:
            shown = progress
            note(progress)
        time.sleep(delay)
        delay = min(delay * 1.5, 10)


def show(args, config, backend, job_id):
    """Fetch a finished job and print it. Return the exit code."""
    destination = results_dir(config, job_id)
    job = backend.pull(job_id, destination)
    report_path = destination / "report.json"
    report = read_json(report_path) if report_path.exists() else {"files": []}
    answer = report.get("answer", {})
    text = None
    if answer.get("output"):
        text = (destination / answer["output"]).read_text("utf-8")
    code = 0 if job["state"] == "done" else 1
    if args.json:
        emit(job | {"results": str(destination), "answer": text, "report": report})
        return code
    for entry in report["files"]:
        if entry["status"] != "done":
            note(f"{entry['status']}: {entry['name']} ({entry['reason']})")
        elif entry.get("parts") and job["mode"] == "batch":
            note(f"split into {entry['parts']} parts: {entry['name']}")
    if answer.get("parts"):
        note(f"the input was split into {answer['parts']} parts; check links between distant parts")
    if answer.get("status") == "failed":
        note(f"failed: {answer['reason']}")
    if job["error"]:
        note(f"error: {job['error']}")
    note(f"{job['state']}: {job['done']} done, {job['failed']} failed, {job['skipped']} skipped")
    if text is None:
        if destination.is_dir():
            print(destination)
    else:
        print(text, end="")
        note(f"saved in {destination}")
    return code


def submit(args, config, backend):
    files, skipped = collect(args.paths, sys.stdin.buffer)
    if args.command == "batch" and not files:
        raise UsageError("no files to process")
    local = isinstance(backend, Local)
    if local:
        Client(config)  # refuse before queueing something that cannot run
    size = sum(len(s) if isinstance(s, bytes) else s.stat().st_size for _, s in files)
    if any(archive.is_archive(name) for name, _ in files):
        size = float("inf")  # the unpacked size is not known yet
    options = {"thinking": args.thinking}
    if args.glossary:
        try:
            options["glossary"] = Path(args.glossary).read_text("utf-8-sig")
        except (OSError, UnicodeDecodeError) as error:
            raise UsageError(f"cannot read the glossary ({type(error).__name__})") from None
    if args.command == "batch":
        options["edit"] = args.edit or bool(args.preset)
        if args.preset:
            options |= {"preset": args.preset, "context": max(0, args.context)}
    created = backend.submit(args.prompt, args.command, files, skipped, **options)
    job_id = created["id"]
    note(f"job {job_id}")
    if args.wait or args.detach:
        stay = args.wait
    elif not created["worker_active"]:
        stay = local  # this process runs it; from another device nothing would
    else:
        small = len(files) <= config["wait_files"] and size <= config["wait_bytes"]
        stay = small and not args.thinking and not created["ahead"]
    if not (created["worker_active"] or local):
        note("warning: no worker is running, so the job stays queued")
    if not stay:
        if args.json:
            emit(backend.status(job_id)["jobs"][0])
        else:
            print(job_id)
            note(f"queued; check with: offhand status {job_id}")
        return 0
    try:
        wait(backend, config, job_id)
    except KeyboardInterrupt:
        note(f"stopped waiting; finished work is saved. Check with: offhand status {job_id}")
        if local:
            note("to continue without a worker: offhand worker --once")
        return 130
    return show(args, config, backend, job_id)


def describe(job):
    line = f"{job['id']}  {job['state']:<9}  {job['done']}/{job['total'] or '?'} done"
    if job["failed"]:
        line += f", {job['failed']} failed"
    if job["cancel_requested"] and job["state"] not in FINAL_STATES:
        line += ", cancelling"
    return f"{line}  {job['error']}" if job["error"] else line


def dispatch(args):
    if args.command == "init":
        return init(args)
    config = settings.load()
    if args.command == "worker":
        if config["host"]:
            raise UsageError("run the worker on the machine that runs the model")
        if args.install:
            return worker.install(note)
        return worker.work(args.once, note)
    backend = Remote(config) if config["host"] else Local()
    if args.command in ("ask", "batch"):
        return submit(args, config, backend)
    if args.command == "status":
        reply = backend.status(args.id)
        if args.json:
            emit(reply["jobs"][0] | {"worker_active": reply["worker_active"]} if args.id else reply)
        else:
            for job in reply["jobs"]:
                print(describe(job))
            if not reply["jobs"]:
                note("no jobs")
            if not reply["worker_active"]:
                note("warning: no worker is running")
        return 0
    if args.command == "pull":
        return show(args, config, backend, args.id)
    job = getattr(backend, args.command)(args.id)
    if args.json:
        emit(job)
    else:
        print(describe(job))
    return 0


def run(argv=None):
    # Job folders, results, and the config are readable only by their owner.
    os.umask(0o077)
    top = parser()
    args, extra = top.parse_known_args(argv)
    # argparse drops files that follow an option, as in: ask "prompt" --json notes.md
    if extra and (args.command not in ("ask", "batch") or any(e.startswith("--") for e in extra)):
        top.error(f"unrecognized arguments: {' '.join(extra)}")
    if extra:
        args.paths += extra
    if args.command == "serve":
        serve(sys.stdin.buffer, sys.stdout.buffer)
        return 0
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        return dispatch(args)
    except (settings.ConfigError, UsageError, RemoteError) as error:
        if getattr(args, "json", False):
            emit({"error": str(error)})
        note(f"error: {error}")
        return 2
    except KeyboardInterrupt:
        note("stopped")
        return 130


def main():
    sys.exit(run())
