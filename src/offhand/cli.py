import argparse
import os
import sys
import time

from offhand import config as settings
from offhand.model import Client, Unavailable
from offhand.runner import run_job
from offhand.store import (
    FINAL_STATES,
    UsageError,
    collect,
    create_job,
    pending_jobs,
    read_json,
    runner_lock,
)


def note(message):
    print(message, file=sys.stderr, flush=True)


def parser():
    top = argparse.ArgumentParser(
        prog="offhand", description="Delegate text tasks to your own local model."
    )
    commands = top.add_subparsers(dest="command", required=True)
    ask = commands.add_parser("ask", help="one answer from all resources")
    batch = commands.add_parser("batch", help="the same prompt on every file")
    for command, count in ((ask, "*"), (batch, "+")):
        command.add_argument("prompt")
        command.add_argument("paths", nargs=count, help="files or folders; - reads standard input")
        command.add_argument("--thinking", action="store_true", help="allow model reasoning")
    batch.add_argument("--edit", action="store_true", help="return edited copies and a diff")
    worker = commands.add_parser("worker", help="run queued and unfinished jobs")
    worker.add_argument("--once", action="store_true", help="exit when the queue is empty")
    init = commands.add_parser("init", help="write the config of the machine that runs the model")
    init.add_argument("--model", required=True, help="model ID shown by LM Studio")
    init.add_argument("--url", default=settings.DEFAULTS["url"])
    init.add_argument("--force", action="store_true", help="replace an existing config")
    return top


def submit(args, config, client):
    files, skipped = collect(args.paths, sys.stdin.buffer)
    if args.command == "batch" and not files:
        raise UsageError("no files to process")
    job_dir = create_job(
        args.prompt, args.command, files, skipped, getattr(args, "edit", False), args.thinking
    )
    note(f"job {job_dir.name}")
    while read_json(job_dir / "state.json")["state"] not in FINAL_STATES:
        with runner_lock() as acquired:
            if acquired:
                run_job(job_dir, config, client, note)
                continue
        time.sleep(1)
    return show(job_dir)


def show(job_dir):
    state = read_json(job_dir / "state.json")
    report = read_json(job_dir / "out" / "report.json")
    for entry in report["files"]:
        if entry["status"] != "done":
            note(f"{entry['status']}: {entry['name']} ({entry['reason']})")
    answer = report.get("answer", {})
    if answer.get("status") == "failed":
        note(f"failed: {answer['reason']}")
    note(
        f"{state['state']}: {state['done']} done, {state['failed']} failed, "
        f"{state['skipped']} skipped"
    )
    if answer.get("output"):
        print((job_dir / "out" / answer["output"]).read_text("utf-8"), end="")
        note(f"saved in {job_dir / 'out'}")
    else:
        print(job_dir / "out")
    return 0 if state["state"] == "done" else 1


def work(args, config, client):
    while True:
        jobs = pending_jobs()
        if jobs:
            with runner_lock() as acquired:
                if acquired:
                    try:
                        run_job(jobs[0], config, client, note)
                        continue
                    except settings.ConfigError as error:
                        if args.once:
                            raise
                        note(f"error: {error}")
        elif args.once:
            return 0
        time.sleep(config["poll_seconds"])


def init(args):
    if (settings.home() / "config.toml").exists() and not args.force:
        raise UsageError("a config already exists; use --force to replace it")
    values = {"url": args.url, "model": args.model}
    token = os.environ.get("LM_API_TOKEN", "")
    if token:
        values["token"] = token
    client = Client(settings.DEFAULTS | {"token": ""} | values)
    path = settings.save(values)
    note(f"wrote {path} ({'with' if token else 'without'} an API token)")
    try:
        note(f"model is loaded, context length {client.ready()}")
    except Unavailable as error:
        note(f"warning: {error}")
    return 0


def run(argv=None):
    # Job folders, results, and the config are readable only by their owner.
    os.umask(0o077)
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    args = parser().parse_args(argv)
    try:
        if args.command == "init":
            return init(args)
        config = settings.load()
        client = Client(config)
        if args.command == "worker":
            return work(args, config, client)
        return submit(args, config, client)
    except (settings.ConfigError, UsageError) as error:
        note(f"error: {error}")
        return 2
    except KeyboardInterrupt:
        note("stopped; finished work is saved, resume with: offhand worker --once")
        return 130


def main():
    sys.exit(run())
