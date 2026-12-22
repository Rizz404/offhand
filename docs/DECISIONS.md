# Decisions

All decisions date from 22 December 2026. "Owner" means chosen by the project owner. "Proposed" means a design choice awaiting review.

| # | Decision | Reason | Source |
|---|---|---|---|
| 1 | General prompt + resources core, with optional presets | Translation is only one use case | Owner |
| 2 | No agent loop or tools | Keeps bulk work direct and predictable | Owner |
| 3 | Never execute submitted files | Files are data | Owner |
| 4 | Edit a copy on the Mac | Protects the originals | Owner |
| 5 | Return complete files and a diff | Ready to use and easy to review | Owner |
| 6 | Process archive contents per file by default | Predictable and less limited by context size | Owner |
| 7 | Split oversized input automatically | Large files should work without preparation | Owner |
| 8 | Continue after item failures and report them | One bad item should not waste a job | Owner |
| 9 | Wait for small jobs and detach from large ones | Fits both quick questions and bulk work | Owner |
| 10 | Keep finished jobs for 7 days | Allows results to be pulled again | Owner |
| 11 | Run jobs one after another | Simple, and avoids competition for the model | Owner |
| 12 | Hermes handles Telegram | Offhand does not need its own bot | Owner |
| 13 | Public repository under Apache 2.0, with English docs | Portfolio and reuse | Owner |
| 14 | Support Windows, macOS, and LM Studio first | Matches the setup that can be tested | Owner |
| 15 | Python standard library only | Easy to install on both machines | Owner |
| 16 | Transfer with `tarfile` over SSH, not `rsync` | Windows does not include `rsync` | Proposed |
| 17 | Keep job state in one file, not in folder names | Avoids conflicting states | Proposed |
| 18 | Keep an untouched `input/` beside `work/` | Needed for diffs and clean retries | Proposed |
| 19 | Hermes polls JSON status | Works wherever Hermes runs | Proposed |
| 20 | Use `/v1/chat/completions` with `reasoning_effort: "none"` | Turns reasoning off, reports cut-off replies, and supports JSON schema ([findings](FINDINGS.md)) | Owner |
| 21 | Wait when the model is not loaded, instead of loading it | Loading could change the settings other programs rely on | Owner |
| 22 | Keep the model ID in the worker config | It is specific to one machine and can change | Owner |
| 23 | Edit large files in parts of about 4,000 tokens | A reply about as long as its input stays well inside the limits, and a retry is cheap | Proposed |
| 24 | Skip version control and dependency folders in submitted folders | They are rarely the task, and they are large | Proposed |
| 25 | Wait automatically up to 5 files and 8,000 bytes | Keeps the wait under about a minute on the tested setup | Proposed |
| 26 | Send presets only the text, with backslash codes replaced by markers | The model damaged codes it had to write inside JSON | Proposed |
| 27 | Keep the original for a text that fails its checks | A file stays usable, and the report names what to redo | Proposed |
