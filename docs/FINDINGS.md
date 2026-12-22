# M0 Findings

Checked on 22 December 2026 against the real worker Mac. These describe one setup and may change with a LM Studio or model update.

## Result

- **Endpoint:** `POST /v1/chat/completions` with `reasoning_effort: "none"`.
- **Structured output:** usable with reasoning off.

## Environment

| Item | Value |
|---|---|
| Hardware | Apple M1 Max, 64 GB memory |
| macOS | 26.6.2 |
| LM Studio | 0.4.32 |
| Python over non-interactive SSH | 3.15.3 (Homebrew) |
| Python shipped with macOS | 3.9.6, too old for Offhand |
| Memory with the model loaded | macOS reported 93% free by memory pressure. Only about 5 GB of pages were unused, and about 28 GB were inactive |

## Model

| Item | Value |
|---|---|
| Model | A community build of Qwen3.6 35B A3B, about 29 GB |
| Format and engine | GGUF, llama.cpp |
| Context length | 131072 loaded, 262144 maximum |
| Parallel setting | 2 |
| Reasoning options | `off` and `on`, default `on` |

The exact model ID belongs in the worker config, not in this repository. The API requires a token.

## Reasoning

Reasoning was judged by the reported reasoning token count and the separate reasoning field. No reply contained `<think>` tags.

| Request | Reasoning tokens |
|---|---|
| `/v1/chat/completions`, `reasoning_effort: "none"` | 0 |
| `/v1/chat/completions`, no setting | 906 |
| `/v1/chat/completions`, `reasoning: "off"` | 906, silently ignored |
| `/v1/chat/completions`, `chat_template_kwargs.enable_thinking: false` | 906, silently ignored |
| `/api/v1/chat`, `reasoning: "off"` | 0 |
| `/api/v1/chat`, no setting | 345 |

LM Studio's Chat Completions page does not list `reasoning_effort`, so check it again after updates. An unknown value returns HTTP 400.

## Structured output

| Request | Result |
|---|---|
| JSON schema, reasoning off | Valid JSON in `content`, 3 of 3 runs on the same input |
| JSON schema, reasoning `medium`, output limit 8000 | Valid JSON in `content` |
| JSON schema, no reasoning setting, output limit 1500 | Empty `content`, `finish_reason: "length"` |
| `/api/v1/chat` with `response_format` | HTTP 400, not supported |

A schema controls the shape, not the content. In a translation test whose prompt did not ask to keep them, the model returned valid JSON but dropped the control codes `\C[2]` and `\C[0]` and a literal `\n`.

Added while building presets:

- Backslash codes inside a JSON reply were unreliable: `\.` was dropped or written as a line break. Listing the codes in the request helped, but only replacing them with markers gave a clean run of 153 texts.
- A request larger than the context returns HTTP 400 with `exceed_context_size_error`, immediately.

## Why not the native endpoint

`/api/v1/chat` returned a truncated reply with no field saying it was cut off. `/v1/chat/completions` returned `finish_reason: "length"`, which Offhand needs to reject cut-off replies. The native endpoint also lacks JSON schema output.

## Mac behavior

- A non-interactive SSH command finds `python3`. The remote command is parsed by the account's login shell, which is not necessarily POSIX. Here it is `fish`.
- `LM_API_TOKEN` is set only in that login shell. A clean `sh` or `zsh` environment and launchd do not have it.
- The model server listens on `localhost` only.
- LM Studio is set to start its server when the app opens. A separate user LaunchAgent on this Mac opens the app and loads the model, at login and every minute after. Offhand does not manage it.
- Just-in-time loading is on. A request for an unloaded model would load it with LM Studio's own settings, which can differ from the profile above.
- Other programs on the Mac use the same model server.
- Test prompts did not appear in LM Studio's server logs with the current log settings.

## Not verified

- **Reboot.** Logs show the server listening 24 seconds after the last boot, following a user login. The running app started after that boot, so this has not been tested with the current LM Studio process. Both the app and the LaunchAgent need a logged-in user.
- **Context under parallel load.** Whether one request can use the full context while another runs.
- **Speed on real batch sizes.** The tests were small.
- **Reasoning-off quality.** On one small puzzle, reasoning off gave a wrong answer and reasoning on gave the right one. This is not a benchmark.
