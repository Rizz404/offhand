import json
import os
import tomllib
from pathlib import Path

DEFAULTS = {
    # Set on devices that send jobs elsewhere.
    "host": "",
    "remote_command": "~/.offhand/venv/bin/offhand",
    "results_dir": "",
    "wait_files": 5,
    "wait_bytes": 8000,
    # Set on the machine that runs the model.
    "keep_days": 7,
    "url": "http://127.0.0.1:1234",
    "model": "",
    "token": "",
    "temperature": 0.2,
    "max_output_tokens": 32768,
    "part_tokens": 4000,
    "batch_units": 50,
    "timeout": 1200,
    "attempts": 3,
    "poll_seconds": 15,
}


class ConfigError(Exception):
    pass


def home():
    return Path(os.environ.get("OFFHAND_HOME") or Path.home() / ".offhand")


def load():
    path = home() / "config.toml"
    try:
        data = tomllib.loads(path.read_text("utf-8-sig")) if path.exists() else {}
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"{path} is not valid TOML: {error}") from None
    unknown = sorted(set(data) - set(DEFAULTS))
    if unknown:
        raise ConfigError(f"unknown settings in {path}: {', '.join(unknown)}")
    config = DEFAULTS | data
    config["token"] = config["token"] or os.environ.get("LM_API_TOKEN", "")
    return config


def save(values):
    path = home() / "config.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)  # it may already exist, for example from creating the venv
    # A JSON string or number is also a valid TOML value.
    text = "".join(f"{key} = {json.dumps(value)}\n" for key, value in values.items())
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with open(descriptor, "w", encoding="utf-8") as file:
        file.write(text)
    os.chmod(path, 0o600)
    return path
