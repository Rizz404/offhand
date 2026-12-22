# Implementation Plan

This is the single active plan. It covers build order and open items. Requirements live in the [PRD](PRD.md), and design details in [Architecture](ARCHITECTURE.md).

## M0: Check assumptions on the Mac

Do this before writing the tool, because the answers affect its design.

1. Record the macOS, Python, and LM Studio versions, and the available memory.
2. Read the exact model ID, context length, parallel setting, reasoning options, and model format (GGUF or MLX) from `/api/v1/models`.
3. Turn reasoning off and confirm it from the response, not only from hidden `<think>` text.
4. Request structured output and confirm the JSON arrives in `content`. An [October 2026 report](https://stridenote.net/lm-studio-structured-output-mlx-qwen3-6/) found it empty on one Qwen3.6 MLX build.
5. Confirm LM Studio comes back after a reboot, and whether that requires a login.
6. Confirm a non-interactive SSH command can find Python.

**Done when:** one endpoint is chosen that supports reasoning off, and structured output is marked usable or not.

## M1: Core runner on the Mac

1. Package skeleton and config loading.
2. Job folder, state file, and atomic writes.
3. LM Studio client with timeouts and clear errors.
4. `ask` and `batch` for text, files, and folders.
5. `--edit` with diff generation.
6. Retry, resume, and the final report.

**Done when:** a batch survives being killed mid-run, and its report accounts for every file.

## M2: Delegation from the laptop

1. Upload over SSH into `incoming/`, then rename into `jobs/`.
2. Worker with a single-instance lock, run by launchd.
3. `status`, `pull`, `cancel`, and `retry`.
4. Automatic wait or detach.
5. `--json` output.
6. Cleanup after 7 days.

**Done when:** a job submitted from the laptop finishes with the laptop disconnected, and can be pulled later.

## M3: Large input and archives

1. Safe archive extraction with limits.
2. Automatic splitting on natural boundaries.
3. Joining parts for edits, and combining partial answers for `ask`.

**Done when:** hostile archives in the test suite are rejected, and a file larger than the context completes with the split noted in its report.

## M4: Presets

Add presets one at a time, driven by real use:

1. `lines`, `srt`, and `lrc`
2. `json-kv`, for flat key/value files with control codes preserved
3. A glossary and neighboring lines as optional context

Raw RPG Maker map files are nested event data, so they need their own extractor and injector. `json-kv` only covers text that is already extracted.

## Hermes

Once M2 works, give Hermes the prompt in [the integration guide](integrations/hermes.md).

## Open items

| Item | Resolve in |
|---|---|
| Exact model ID and loaded context length | M0 |
| Endpoint that supports the needed features | M0 |
| Size limit for waiting automatically | M2, from real timings |
| Whether small jobs may run between items of a large job | After M2, if waiting is a problem |
| Whether parallel requests improve total speed | After M2, by measuring |
| Benchmark against the agent route | When the owner chooses |

## Main risks

| Risk | Response |
|---|---|
| The model drops or damages content | Validate in presets, provide a diff, and report failures |
| General prompts have no automatic correctness check | State it clearly, and use a preset or review for important work |
| Splitting harms the answer | Split on natural boundaries, and always disclose it |
| Scope grows into another agent harness | No tools and no loops. Such work stays in an agent |
