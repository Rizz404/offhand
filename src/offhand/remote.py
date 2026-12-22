"""Run job operations on another machine through ssh.

Both directions are a gzipped tar stream. The JSON message is always the last
member, so a stream that was cut off is never mistaken for a complete one.
"""

import contextlib
import io
import json
import shutil
import subprocess
import tarfile
import tempfile
import zlib
from pathlib import Path

from offhand.config import home
from offhand.service import Local
from offhand.store import UsageError

STREAM_ERRORS = (tarfile.TarError, zlib.error, OSError, EOFError, ValueError)


class RemoteError(Exception):
    pass


def ssh_argv(config):
    # The remote command is fixed: the login shell there may not be POSIX.
    return [
        "ssh",
        "-T",
        "-o",
        "BatchMode=yes",
        "-o",
        "ConnectTimeout=10",
        "-o",
        "ServerAliveInterval=15",
        "--",
        config["host"],
        config["remote_command"] + " serve",
    ]


def add_bytes(tar, name, data):
    info = tarfile.TarInfo(name)
    info.size = len(data)
    tar.addfile(info, io.BytesIO(data))


class Remote:
    def __init__(self, config):
        self.config = config

    def _call(self, request, files=(), extract_to=None):
        try:
            process = subprocess.Popen(
                ssh_argv(self.config), stdin=subprocess.PIPE, stdout=subprocess.PIPE
            )
        except FileNotFoundError:
            raise RemoteError("ssh is not installed or not on PATH") from None
        # An early exit on the other side shows up as a missing reply below.
        with contextlib.suppress(OSError):
            with tarfile.open(fileobj=process.stdin, mode="w|gz") as tar:
                for name, source in files:
                    try:
                        data = source if isinstance(source, bytes) else source.read_bytes()
                    except OSError:
                        request["skipped"].append({"name": name, "reason": "cannot read the file"})
                        continue
                    add_bytes(tar, f"input/{name}", data)
                add_bytes(tar, "request.json", json.dumps(request).encode())
        with contextlib.suppress(OSError):
            process.stdin.close()
        reply = None
        with contextlib.suppress(*STREAM_ERRORS):
            with tarfile.open(fileobj=process.stdout, mode="r|*") as tar:
                for member in tar:
                    if member.name == "reply.json":
                        reply = json.load(tar.extractfile(member))
                    elif extract_to and member.isfile() and member.name.startswith("out/"):
                        tar.extract(member, extract_to, filter="data")
        process.stdout.close()
        code = process.wait()
        if reply is None:
            raise RemoteError(f"no complete reply from {self.config['host']} (exit code {code})")
        # Not "error": a job summary has a field of that name.
        if "failure" in reply:
            raise UsageError(reply["failure"])
        return reply

    def submit(self, prompt, mode, files, skipped, edit=False, thinking=False):
        request = {
            "op": "submit",
            "prompt": prompt,
            "mode": mode,
            "edit": edit,
            "thinking": thinking,
            "skipped": list(skipped),
        }
        return self._call(request, files)

    def status(self, job_id=None):
        return self._call({"op": "status", "id": job_id})

    def cancel(self, job_id):
        return self._call({"op": "cancel", "id": job_id})

    def retry(self, job_id):
        return self._call({"op": "retry", "id": job_id})

    def pull(self, job_id, destination):
        with tempfile.TemporaryDirectory() as temporary:
            reply = self._call({"op": "pull", "id": job_id}, extract_to=temporary)
            out = Path(temporary, "out")
            if out.is_dir():
                shutil.copytree(out, destination, dirs_exist_ok=True)
        return reply["job"]


def _handle(request, upload):
    """Return the reply and, for a pull, the folder to send back."""
    local, op = Local(), request.get("op")
    if op == "submit":
        if request["mode"] not in ("ask", "batch"):
            raise UsageError("unknown mode")
        root = upload / "input"
        files = [(p.relative_to(root).as_posix(), p) for p in sorted(root.rglob("*")) if p.is_file()]
        return local.submit(
            str(request["prompt"]),
            request["mode"],
            files,
            request["skipped"],
            bool(request["edit"]),
            bool(request["thinking"]),
        ), None
    if op == "status":
        return local.status(request.get("id")), None
    if op in ("cancel", "retry"):
        return getattr(local, op)(request.get("id")), None
    if op == "pull":
        job, out = local.results(request.get("id"))
        return {"job": job}, out
    raise UsageError("unknown request; update Offhand on both machines")


def serve(stdin, stdout):
    """Answer one request. A partial upload is deleted and never enters the queue."""
    out = None
    try:
        incoming = home() / "incoming"
        incoming.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="upload-", dir=incoming) as upload:
            request = None
            with tarfile.open(fileobj=stdin, mode="r|*") as tar:
                for member in tar:
                    if member.name == "request.json":
                        request = json.load(tar.extractfile(member))
                    elif member.isfile() and member.name.startswith("input/"):
                        tar.extract(member, upload, filter="data")
                    else:
                        raise UsageError(f"unexpected entry in the upload: {member.name}")
            if request is None:
                raise UsageError("the request arrived incomplete")
            reply, out = _handle(request, Path(upload))
    except UsageError as error:
        reply = {"failure": str(error)}
    except Exception as error:
        reply = {"failure": f"{type(error).__name__}: {error}"}
    with tarfile.open(fileobj=stdout, mode="w|gz") as tar:
        if out and out.is_dir():
            tar.add(out, arcname="out")
        add_bytes(tar, "reply.json", json.dumps(reply).encode())
    stdout.flush()
