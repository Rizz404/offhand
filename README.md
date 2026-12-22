# Offhand

Hand a task to the AI on your own machine, walk away, and pick up the result.

> **Status: early.** Submitting, running, and pulling jobs works, including archives, large files, and format presets. It has been tested on one setup only. See the [setup guide](docs/SETUP.md).

## The problem

AI coding agents are great at open-ended work, but slow at bulk work. Translating thousands of lines, summarizing a folder of notes, or writing docstrings for every file does not need an agent that plans, calls tools, and carries a large context into every step.

I noticed this while translating about 2,880 lines of text with a model running on my own Mac Studio:

| Route | Observed speed |
|---|---|
| Agent harness → internet → local model | About 1–5 minutes per 60 lines |
| Small script on the Mac → same machine's model | Under 1 minute per 60 lines |

These are observations from one real job, not a controlled benchmark. The likely causes are harness context, multiple turns per batch, model reasoning, and the network hop.

## The solution

Offhand sends **resources + a prompt** to a queue on the machine that hosts the model. A small worker calls the model directly, checks and saves each result, and keeps going after you close your laptop.

```text
Laptop                         Mac Studio
files + prompt  -- SSH -->     queue -> worker -> LM Studio (localhost)
results + diff  <-- SSH --     finished job
```

The network is used to send the job and fetch the result, not for every model request.

## Usage

```sh
# Ask about one or more files
offhand ask "Summarize the key decisions" notes.md

# Run the same prompt on every file, and return edited copies with a diff
offhand batch "Add missing docstrings" src/ --edit

# Presets keep timestamps, keys, and control codes intact
offhand batch "Translate to English" episode.srt --preset srt

# Archives work too
offhand batch "Classify this document" documents.zip

# Check and collect
offhand status
offhand pull <job-id>
```

## Design principles

- **Just resources and a prompt.** Presets for formats such as subtitles are optional.
- **No agent loop.** The model receives text and returns text. It has no tools.
- **Submitted files are never executed.** They are only read as data.
- **Originals stay untouched.** Edits happen on a copy, and results land in a separate folder.
- **Interruptions are normal.** Finished work is saved and is not repeated after a restart.
- **Failures are visible.** Failed and skipped items are always listed in a report.

## When not to use it

Use an agent for work that needs browsing, running code, exploring a repository, or deciding the next step from the previous result.

## Initial support

Windows client, macOS worker, and LM Studio, connected with SSH over Tailscale.

## Documentation

- [Setup](docs/SETUP.md)
- [Product requirements](docs/PRD.md)
- [Implementation plan](docs/PLAN.md)
- [Architecture](docs/ARCHITECTURE.md)
- [M0 findings](docs/FINDINGS.md)
- [Roadmap](docs/ROADMAP.md)
- [Decisions](docs/DECISIONS.md)
- [Security](docs/SECURITY.md)
- [Testing](docs/TESTING.md)
- [Hermes integration](docs/integrations/hermes.md)

## License

[Apache License 2.0](LICENSE)
