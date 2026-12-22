# Setup

Offhand runs on two machines: the one with the model (the **worker**, macOS) and the one you work on (the **client**). The client reaches the worker with SSH.

## Before you start

- On the worker: LM Studio with its server enabled, a model loaded, and Python 3.11.4 or newer.
- On the client: Python 3.11.4 or newer, and `ssh <name>` logs in to the worker without a password prompt.

## Worker

Download this repository on the worker, then run these from its folder:

```sh
python3 -m venv ~/.offhand/venv
~/.offhand/venv/bin/pip install .
~/.offhand/venv/bin/offhand init --model <model ID>
~/.offhand/venv/bin/offhand worker --install
```

- `lms ps` lists the ID of the loaded model.
- If the server requires a token, set `LM_API_TOKEN` in the shell that runs `init`. It is stored in `~/.offhand/config.toml`, readable only by you.
- `worker --install` adds a launchd agent that starts at login and restarts after a crash. It runs only while you are logged in.
- The worker never loads a model itself. It waits until the configured model is loaded.

## Client

```sh
pip install .
offhand init --host <ssh name of the worker>
offhand status
```

`status` warns if the worker is not running.

## Use

```sh
offhand ask "Summarize the key decisions" notes.md
offhand batch "Add missing docstrings" src --edit
offhand batch "Classify this document" documents.zip
offhand status
offhand pull <job-id>
```

Small jobs wait for the result. Larger ones return a job ID; use `--wait` or `--detach` to choose. Results are saved in `offhand-results/<job-id>/`.

## Settings

Edit `~/.offhand/config.toml`. Set `OFFHAND_HOME` to use a different folder.

| Setting | Default | Meaning |
|---|---|---|
| `host` | empty | Client: SSH name of the worker |
| `remote_command` | `~/.offhand/venv/bin/offhand` | Client: where Offhand is installed on the worker |
| `results_dir` | `offhand-results` | Client: where pulled results go |
| `wait_files`, `wait_bytes` | 5, 8000 | Client: the largest job that waits automatically |
| `model` | none | Worker: model ID |
| `url` | `http://127.0.0.1:1234` | Worker: LM Studio on this machine |
| `token` | `LM_API_TOKEN` | Worker: API token |
| `keep_days` | 7 | Worker: how long finished jobs are kept |
| `temperature` | 0.2 | Worker |
| `max_output_tokens` | 32768 | Worker: output limit of one request |
| `part_tokens` | 4000 | Worker: size of the parts a large file is edited in |
| `timeout` | 1200 | Worker: seconds to wait for one reply |
| `attempts` | 3 | Worker: tries per item |
| `poll_seconds` | 15 | Worker: pause while the model is unavailable |

## Update and remove

To update, run `pip install .` again on both machines, then `offhand worker --install` on the worker.

To remove the worker:

```sh
launchctl bootout gui/$(id -u)/io.github.offhand.worker
rm ~/Library/LaunchAgents/io.github.offhand.worker.plist
rm -rf ~/.offhand
```
