# Roadmap

Milestones are ordered by dependency and have no dates. Tasks and completion checks are in the [plan](PLAN.md).

| Milestone | Outcome | Status |
|---|---|---|
| M0: Check assumptions | Model, API, and Mac behavior are known | Done, except the reboot check |
| M1: Core runner | Prompts run directly on the Mac, with resume and reports | Done |
| M2: Delegation | Submit, disconnect, and pull from the laptop | Done |
| **v0.1 release** | M0–M2 complete, plus a [setup guide](SETUP.md) | Ready after merge |
| Hermes connection | Submit, status, notifications, and results in Telegram | Ready to set up |
| M3: Large input | Archives and automatic splitting | Next |
| M4: Presets | Reliable subtitles, lyrics, and key/value files | Planned |

## Later, if needed

- Parallel requests within a job
- A fast lane for small jobs
- A published benchmark against an agent harness
- Other OpenAI-compatible servers and Linux workers
- CSV, JSONL, and Markdown presets
- Game formats: Ren'Py, Wolf RPG, Kirikiri/TyranoScript, and Unity text exports
- A private web dashboard

## Not planned

- An agent loop or tool calling
- Execution of submitted files
- A hosted or multi-user service
