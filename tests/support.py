"""A fake LM Studio server and a temporary OFFHAND_HOME."""

import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from offhand import config as settings
from offhand.model import Client
from offhand.store import read_json


def reply(content, finish="stop", reasoning_tokens=0):
    return 200, {
        "choices": [{"finish_reason": finish, "message": {"content": content}}],
        "usage": {"completion_tokens_details": {"reasoning_tokens": reasoning_tokens}},
    }


class FakeModel(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        fake = self.server
        instances = [{"id": "fake", "config": {"context_length": fake.context}}] if fake.loaded else []
        self.send(200, {"models": [{"key": "fake", "loaded_instances": instances}]})

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.requests.append(payload)
        self.send(*self.server.answer(payload))


def answer_with_file(payload):
    """Return the file from the request, upper-cased."""
    content = payload["messages"][-1]["content"]
    body = content.split('">\n', 1)[-1].rsplit("\n</file>", 1)[0]
    return reply(body.upper())


class Case(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        patcher = mock.patch.dict(os.environ, {"OFFHAND_HOME": str(self.root / "home")})
        patcher.start()
        self.addCleanup(patcher.stop)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeModel)
        self.server.requests, self.server.loaded, self.server.context = [], True, 100000
        self.server.answer = answer_with_file
        threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

        self.config = settings.DEFAULTS | {
            "url": f"http://127.0.0.1:{self.server.server_port}",
            "model": "fake",
            "poll_seconds": 0,
        }
        self.client = Client(self.config)

    def file(self, name, content):
        path = self.root / "source" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.encode() if isinstance(content, str) else content)
        return path

    def report(self, job_dir):
        return read_json(job_dir / "out" / "report.json")
