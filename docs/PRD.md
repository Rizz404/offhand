# Product Requirements

Date: 22 December 2026. Status: draft for review.

## Summary

Offhand delegates self-contained text tasks from the current device to a local AI model on another machine, then brings the results back.

## Users

- **Owner:** submits jobs from a terminal.
- **AI agents:** prepare the resources and prompt, then call the same commands.
- **Hermes:** submits jobs, reports status, and delivers results through Telegram.

All of them act for one owner. Offhand is not a multi-user service.

## Goals

1. Submit a job with only resources and a prompt.
2. Avoid harness context and agent loops on bulk work.
3. Let the client disconnect while a job runs.
4. Never lose finished work or hide a failure.
5. Keep original files safe.

## Main use cases

| Use case | Input | Result |
|---|---|---|
| Summarize | One document or several together | One answer |
| Extract or classify | Many files | One result per file |
| Code help | Source files | Edited copies and a diff, or a review |
| Rewrite or fix text | Text or subtitles | Edited copies and a diff |
| Translate | Large structured files | Same structure, translated text |

## Functional requirements

| ID | Requirement | Milestone |
|---|---|---|
| F1 | Accept pasted text, one file, many files, folders, and archives (`.zip`, `.tar.gz`) | M1; archives in M3 |
| F2 | Process files separately (`batch`) or together (`ask`) | M1 |
| F3 | Return a text answer, or edited files plus a diff with `--edit` | M1 |
| F4 | Split input that exceeds the model context, and say so in the report | M3 |
| F5 | Retry failed items, continue with the rest, and list failures | M1 |
| F6 | Resume after a crash without repeating finished items | M1 |
| F7 | Queue jobs and run them one after another | M2 |
| F8 | Wait for small jobs and detach from large ones, with `--wait` and `--detach` overrides | M2 |
| F9 | Show status, and cancel or retry a job | M2 |
| F10 | Pull results into one folder per job | M2 |
| F11 | Provide stable JSON output for agents and Hermes | M2 |
| F12 | Delete finished jobs from the Mac after 7 days | M2 |
| F13 | Provide optional format presets with validation | M4 |

## Quality requirements

- Submitted files are never executed.
- Model requests stay on the Mac.
- A partial upload never enters the queue.
- Binary and unreadable files are skipped and reported, not guessed at.
- The worker waits if LM Studio is unavailable instead of failing every job.

## Success measures

- A restart in the middle of a job repeats at most the requests that were in progress.
- Every input item ends as done, failed, or skipped in the report.
- Original files are byte-for-byte unchanged after any job.
- On the same input, model, and settings, Offhand finishes faster than the agent route. The target ratio will be set after a benchmark.

## Out of scope

- Tool calling, browsing, and multi-step agent work
- Running or testing submitted code
- Applying results to the original files automatically
- Multi-user access and public exposure
- A web dashboard in the first release
- Image, audio, and video input in the first release
