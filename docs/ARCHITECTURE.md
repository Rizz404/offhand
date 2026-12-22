# Architecture

Status: implemented. Model and Mac behavior is based on the [M0 findings](FINDINGS.md).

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

One Python package provides both the client and the worker. It targets Python 3.11.4+ and uses only the standard library.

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
  config.toml          model ID and API token, readable only by the owner
  runner.lock          held by whichever process is running jobs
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
4. Binary, empty, non-UTF-8, and unreadable items are marked `skipped` with a reason. So are links, and version control and dependency folders such as `.git` and `node_modules`.
5. Each result is written to `parts/` through a temporary file and rename.
6. The worker builds `out/` and the report, then sets the final state.
7. The client pulls `out/` into `offhand-results/<id>/`, or a folder set in its config.

The transfer uses Python's `tarfile` through `ssh`, because Windows does not include `rsync`. The client runs `offhand serve` on the Mac, sends one compressed tar stream, and reads one back. The JSON message is the last member in both directions, so a stream that was cut off is rejected. The Mac's login shell parses the remote command and may not be POSIX, so the client sends a fixed, simple command and passes everything else through standard input.

After a restart, the worker reuses finished parts. Only requests that were in progress are repeated.

## Writing files

The model has no file access. It returns text, and the runner decides where to write it. With `--edit`, the runner writes the text to the matching path in `work/`, then compares `input/` with `work/` to create the diff. The model cannot choose a path.

## Large input

The runner splits on headings, blank lines, line breaks, or sentences. The pieces always join back into the exact original.

- **Edit:** files are processed in parts of about `part_tokens` and joined in order.
- **Answer:** input up to half of the context goes in one request. Larger input is answered in parts, then combined with another request.

Token counts are estimated from the byte length. If a reply is cut off, or the server reports that the input is too long, the part is halved. Each finished part is saved, so a restart does not repeat it.

Splitting can lose relationships between distant parts, so the report always mentions it.

## Presets

A preset takes a known format apart. Only the text goes to the model, and timestamps, keys, and structure are kept byte for byte.

| Preset | Translatable text |
|---|---|
| `lines` | Each non-empty line |
| `srt` | The text of each cue |
| `lrc` | The text after the timestamps |
| `json-kv` | String values of one flat JSON object |

- Texts are sent in groups of up to 50, with the previous lines as context, and returned as JSON that follows a schema.
- Backslash codes such as `\C[2]` or `\.` are replaced with markers, then restored. In testing, the model could not write them reliably inside JSON.
- Each text is checked: not empty, the same codes, and no broken structure. Only failed texts are requested again.
- A text that still fails keeps its original. The file is reported as failed with the text numbers, the job ends as `partial`, and `retry` asks again for the affected groups.

## Archives

Only archives named in the command are unpacked, on the Mac. The whole job is refused if an archive has an unsafe path, a link or special file, more than 2,000 files, more than 200 MB of content, or a compression ratio above 100. Nested and encrypted entries are skipped.

## Model requests

- The worker calls `localhost` only, with the API token.
- Requests use `/v1/chat/completions`. It reports cut-off replies and supports JSON schema output.
- Reasoning is off by default with `reasoning_effort: "none"`. The native endpoint's `reasoning` field is silently ignored on this one. A job with thinking on needs a much larger output limit.
- With reasoning off, a reply that reports reasoning tokens is treated as a configuration error.
- Before sending work, the worker checks through `/api/v1/models` that the model is loaded. It waits instead of triggering just-in-time loading.
- Requests run one at a time at first. Parallel requests come later if they prove faster.
- An empty or cut-off reply (`finish_reason: "length"`) counts as a failure, never as a result.
- Items are retried up to 3 times by default. Connection failures and an unloaded model pause the worker and do not use up retries.

## Worker service

The worker runs as a launchd agent and holds a lock so only one instance is active. Its settings and API token live in a file that only the owner can read, because launchd does not load shell environment variables.

The launchd job names its Python interpreter by absolute path, so it cannot fall back to the older Python shipped with macOS. A user launchd agent runs only while that user is logged in.

## Command interface

| Command | Purpose |
|---|---|
| `offhand ask <prompt> [files...]` | One answer from all resources |
| `offhand batch <prompt> <files...>` | One result per file |
| `offhand status [id]` | Queue or job progress |
| `offhand pull <id>` | Fetch results |
| `offhand cancel <id>` | Stop after the current request |
| `offhand retry <id>` | Run only failed items again |
| `offhand worker` | Run queued and unfinished jobs on the Mac |
| `offhand init --model <id>` | Write the config of the machine that runs the model |

All commands except `worker` accept `--json`. Every job goes through the queue. Waiting only means the client stays connected and pulls the result when it is ready.

`status --json` includes the ID, state, item counts, timestamps, any error, and whether a worker is running.

A job waits automatically when it has at most 5 files and 8,000 bytes, thinking is off, and nothing is queued before it. Rewriting a 16,000 byte file took 85 seconds in testing.
