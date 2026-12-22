"""The laptop talks to a second Offhand process, the way ssh would."""

import contextlib
import io
import json
import os
import subprocess
import sys
import tarfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from offhand import cli, config as settings, remote, worker
from offhand.store import read_json, write_json
from tests.support import Case, answer_with_file

SOURCE = str(Path(__file__).resolve().parent.parent / "src")
BOOTSTRAP = (
    "import os, sys; os.environ['OFFHAND_HOME'] = sys.argv[1]; sys.path.insert(0, sys.argv[2]);"
    "from offhand.cli import run; sys.exit(run(sys.argv[3:]))"
)


class RemoteTest(Case):
    def setUp(self):
        super().setUp()
        self.mac = self.root / "mac"
        with self.on_mac():
            settings.save({"url": self.config["url"], "model": "fake", "poll_seconds": 0})
        settings.save({"host": "mac", "results_dir": str(self.root / "results")})
        patcher = mock.patch.object(remote, "ssh_argv", lambda config: self.argv("serve"))
        patcher.start()
        self.addCleanup(patcher.stop)

    def argv(self, *command):
        return [sys.executable, "-c", BOOTSTRAP, str(self.mac), SOURCE, *command]

    def on_mac(self):
        return mock.patch.dict(os.environ, {"OFFHAND_HOME": str(self.mac)})

    def cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        out.reconfigure = err.reconfigure = lambda **options: None
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.run(list(argv))
        return code, out.getvalue(), err.getvalue()

    def json_cli(self, *argv):
        code, out, _ = self.cli(*argv, "--json")
        return code, json.loads(out)

    def run_queue(self):
        with self.on_mac():
            worker.work(True, lambda message: None)

    def test_submit_detach_run_and_pull(self):
        self.file("folder/ノート a.txt", "alpha")
        self.file("folder/sub/b.txt", "beta")
        code, job = self.json_cli("batch", "shout", str(self.root / "source" / "folder"), "--edit", "--detach")
        self.assertEqual((code, job["state"]), (0, "queued"))
        self.assertEqual(self.json_cli("pull", job["id"])[0], 2)

        self.run_queue()
        self.assertEqual(self.json_cli("status", job["id"])[1]["state"], "done")
        code, pulled = self.json_cli("pull", job["id"])
        self.assertEqual(code, 0)
        results = self.root / "results" / job["id"]
        self.assertEqual((results / "files" / "folder" / "ノート a.txt").read_text("utf-8"), "ALPHA")
        self.assertEqual((results / "files" / "folder" / "sub" / "b.txt").read_text(), "BETA")
        self.assertIn("+ALPHA", (results / "changes.diff").read_text("utf-8"))
        self.assertEqual(self.json_cli("pull", job["id"])[0], 0)

    def test_small_job_waits_for_a_running_worker(self):
        process = subprocess.Popen(self.argv("worker"), stderr=subprocess.DEVNULL)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        for _ in range(100):
            if self.json_cli("status")[1]["worker_active"]:
                break
        code, out, _ = self.cli("ask", "say it", str(self.file("a.txt", "hello")))
        self.assertEqual(code, 0)
        self.assertIn("HELLO", out)

        code, out, _ = self.cli("batch", "x", str(self.file("big.txt", "y" * 20000)))
        self.assertEqual(code, 0)
        self.assertRegex(out.strip(), r"^\d{8}-\d{12}-[0-9a-f]{4}$")

    def test_without_a_worker_a_remote_job_is_not_waited_for(self):
        code, out, err = self.cli("ask", "hello")
        self.assertEqual(code, 0)
        self.assertIn("no worker is running", err)

    def test_cancel_and_retry(self):
        job = self.json_cli("batch", "x", str(self.file("a.txt", "a")), "--detach")[1]
        reply = self.json_cli("cancel", job["id"])[1]
        self.assertTrue(reply.get("cancel_requested"), reply)
        self.run_queue()
        self.assertEqual(self.json_cli("status", job["id"])[1]["state"], "cancelled")
        self.assertEqual(self.server.requests, [])

        self.assertEqual(self.json_cli("retry", job["id"])[1]["state"], "queued")
        self.run_queue()
        self.assertEqual(self.json_cli("status", job["id"])[1]["state"], "done")
        self.assertEqual(self.json_cli("retry", job["id"])[0], 2)

    def test_retry_runs_only_failed_items(self):
        paths = [str(self.file("a.txt", "good")), str(self.file("b.txt", "bad"))]
        self.server.answer = lambda payload: (
            (500, {}) if "bad" in payload["messages"][-1]["content"] else answer_with_file(payload)
        )
        job = self.json_cli("batch", "x", *paths, "--detach")[1]
        self.run_queue()
        self.assertEqual(self.json_cli("status", job["id"])[1]["state"], "partial")
        self.server.requests.clear()
        self.server.answer = answer_with_file
        self.json_cli("retry", job["id"])
        self.run_queue()
        self.assertEqual(self.json_cli("status", job["id"])[1]["state"], "done")
        self.assertEqual(len(self.server.requests), 1)

    def test_partial_upload_never_enters_the_queue(self):
        stream = io.BytesIO()
        with tarfile.open(fileobj=stream, mode="w|gz") as tar:
            remote.add_bytes(tar, "input/a.txt", os.urandom(50000))
            remote.add_bytes(tar, "request.json", b'{"op": "submit"}')
        whole = stream.getvalue()
        without_request = io.BytesIO()
        with tarfile.open(fileobj=without_request, mode="w|gz") as tar:
            remote.add_bytes(tar, "input/a.txt", b"a")
        for data in (whole[: len(whole) // 2], without_request.getvalue(), b""):
            result = subprocess.run(self.argv("serve"), input=data, capture_output=True, check=True)
            with tarfile.open(fileobj=io.BytesIO(result.stdout), mode="r|*") as tar:
                for member in tar:
                    self.assertIn("failure", json.load(tar.extractfile(member)))
        self.assertEqual(list((self.mac / "jobs").glob("*")), [])
        self.assertEqual(list((self.mac / "incoming").glob("*")), [])

    def test_upload_cannot_write_outside_its_folder(self):
        stream = io.BytesIO()
        with tarfile.open(fileobj=stream, mode="w|gz") as tar:
            remote.add_bytes(tar, "input/../../../escaped.txt", b"x")
            remote.add_bytes(tar, "request.json", b'{"op": "status"}')
        subprocess.run(self.argv("serve"), input=stream.getvalue(), capture_output=True, check=True)
        self.assertEqual(list(self.root.rglob("escaped.txt")), [])

    def test_job_id_cannot_be_a_path(self):
        code, reply = self.json_cli("status", "../../secret")
        self.assertEqual(code, 2)
        self.assertIn("no such job", reply["error"])

    def test_unreachable_host_is_a_clear_error(self):
        with mock.patch.object(remote, "ssh_argv", lambda config: [sys.executable, "-c", "raise SystemExit(255)"]):
            code, reply = self.json_cli("status")
        self.assertEqual(code, 2)
        self.assertIn("exit code 255", reply["error"])

    def test_old_finished_jobs_are_deleted(self):
        old, new = (self.json_cli("ask", "x", "--detach")[1]["id"] for _ in range(2))
        self.run_queue()
        state_path = self.mac / "jobs" / old / "state.json"
        finished = datetime.now(timezone.utc) - timedelta(days=8)
        write_json(state_path, read_json(state_path) | {"finished": finished.isoformat()})
        self.run_queue()
        self.assertEqual([job["id"] for job in self.json_cli("status")[1]["jobs"]], [new])

    def test_a_broken_job_does_not_block_the_queue(self):
        first, second = (self.json_cli("ask", "x", "--detach")[1]["id"] for _ in range(2))
        (self.mac / "jobs" / first / "job.json").write_text("{}")
        self.run_queue()
        state = read_json(self.mac / "jobs" / first / "state.json")
        self.assertEqual(state["state"], "failed")
        self.assertEqual(read_json(self.mac / "jobs" / second / "state.json")["state"], "done")
        code, reply = self.json_cli("status")
        self.assertEqual([job["id"] for job in reply["jobs"]], [first, second])
