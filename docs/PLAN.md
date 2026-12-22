# Implementation Plan

This is the single active plan. It covers build order and open items. Requirements live in the [PRD](PRD.md), and design details in [Architecture](ARCHITECTURE.md).

## M0: Check assumptions on the Mac (done)

Results are in [M0 findings](FINDINGS.md). The chosen endpoint is `/v1/chat/completions` with reasoning off, and structured output is usable. The reboot check is still open.

## M1: Core runner on the Mac (done)

`ask`, `batch`, `--edit`, retry, resume, and the report. Checked on the real Mac: a batch killed after 3 of 8 items resumed without repeating them, and its report listed all 10 files.

## M2: Delegation from the laptop (done)

Upload over SSH, a launchd worker, `status`, `pull`, `cancel`, `retry`, automatic wait or detach, `--json`, and cleanup. Checked from a Windows laptop: a detached job finished with no client connected and was pulled later, and a worker killed mid-job was restarted by launchd and finished without repeating items. See the [setup guide](SETUP.md).

## M3: Large input and archives (done)

Safe extraction of `.zip` and `.tar.gz`, splitting on headings, blank lines, lines, and sentences, joining edited parts, and combining partial answers. Hostile archives in the test suite are rejected. Checked with the real model: a 31 KB edit in 3 parts matched the expected file exactly, and a 247 KB question in 2 parts found the one relevant line.

## M4: Presets

Add presets one at a time, driven by real use:

1. `lines`, `srt`, and `lrc`
2. `json-kv`, for flat key/value files with control codes preserved
3. A glossary and neighboring lines as optional context

A JSON schema does not stop the model from dropping control codes, so presets must check them.

Raw RPG Maker map files are nested event data, so they need their own extractor and injector. `json-kv` only covers text that is already extracted.

## Hermes

Once M2 works, give Hermes the prompt in [the integration guide](integrations/hermes.md).

## Open items

| Item | Resolve in |
|---|---|
| LM Studio, the model, and the worker come back after a reboot | When the owner reboots |
| Usable context per request while another request runs | M3 |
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
