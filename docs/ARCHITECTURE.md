# Architecture

Status: proposed. Items marked **M0** depend on checks in the [plan](PLAN.md).

## Overview

```text
Terminal / AI agent / Hermes
            |
       offhand CLI
            |  SSH over Tailscale
            v
incoming/<id> --rename--> jobs/<id> <---- worker (launchd)
                                             |
                                             v
                                   LM Studio on localhost
```

One Python package provides both the client and the worker. It targets Python 3.11+ and uses only the standard library.

## Job model

A job is **resources + prompt + options**.

| Option | Values | Meaning |
|---|---|---|
| Grouping | `ask` or `batch` | Read files together, or run the prompt once per file |
| Result | Answer or `--edit` | Write a text answer, or replace the file in the working copy |
| Preset | None by default | Split and validate a known format |
| Thinking | Off by default | Allow model reasoning for this job |

An archive uses per-file processing by default.

## Folder layout on the Mac

```text
~/.offhand/
  incoming/<id>/       upload in progress, ignored by the worker
  jobs/<id>/
    job.json           prompt and options, never changed after submit
    input/             submitted files, never changed
    work/              copy that edits are written to
    parts/             one saved result per finished request
    out/               answers, edited files, changes.diff, report.json
    state.json         progress, written only by the worker
    cancel             created to request cancellation
    log.txt
```

A job's folder never moves after submission. Its state lives only in `state.json`, so the two cannot disagree. IDs begin with a UTC timestamp, which gives the queue its order.

States: `queued`, `running`, `done`, `partial`, `failed`, `cancelled`. `partial` means some items failed and the rest finished.

## Job flow

1. The client packs the resources and streams them through SSH into `incoming/<id>`.
2. After a complete upload, the folder is renamed into `jobs/`.
3. The worker takes the oldest queued job and lists its items.
4. Binary, unsupported, and unreadable items are marked `skipped` with a reason.
5. Each result is written to `parts/` through a temporary file and rename.
6. The worker builds `out/` and the report, then sets the final state.
7. The client pulls `out/` into `offhand-results/<id>/`, or a folder set in its config.

The transfer uses Python's `tarfile` through `ssh`, because Windows does not include `rsync`.

After a restart, the worker reuses finished parts. Only requests that were in progress are repeated.

## Writing files

The model has no file access. It returns text, and the runner decides where to write it. With `--edit`, the runner writes the text to the matching path in `work/`, then compares `input/` with `work/` to create the diff. The model cannot choose a path.

## Large input

The runner reserves room for the prompt and the output, then splits on headings, blank lines, or line breaks.

- **Edit:** parts are processed and joined in order.
- **Answer:** parts are answered separately, then combined with another request.

Token counts are estimated with a safety margin. If the model still reports that the input is too long, the part is halved and retried.

Splitting can lose relationships between distant parts, so the report always mentions it.

## Model requests

- The worker calls `localhost` only.
- Reasoning is off by default. LM Studio documents a `reasoning` setting on its native `/api/v1/chat` endpoint, and JSON schema output on `/v1/chat/completions`. **M0** decides which to use.
- Requests run one at a time at first. Parallel requests come later if they prove faster.
- An empty or cut-off reply counts as a failure, never as a result.
- Items are retried up to 3 times by default. Connection failures pause the worker and do not use up retries.

## Worker service

The worker runs as a launchd agent and holds a lock so only one instance is active. Its settings and API token live in a file that only the owner can read, because launchd does not load shell environment variables.

## Command interface

| Command | Purpose |
|---|---|
| `offhand ask <prompt> [files...]` | One answer from all resources |
| `offhand batch <prompt> <files...>` | One result per file |
| `offhand status [id]` | Queue or job progress |
| `offhand pull <id>` | Fetch results |
| `offhand cancel <id>` | Stop after the current request |
| `offhand retry <id>` | Run only failed items again |
| `offhand worker` | Run the worker on the Mac |

All commands except `worker` accept `--json`. Every job goes through the queue. Waiting only means the client stays connected and pulls the result when it is ready.

`status --json` includes the ID, state, item counts, timestamps, and any error.
