import contextlib
import io
from unittest import mock

from offhand import cli, config as settings
from offhand.store import runner_lock
from tests.support import Case, reply


class CliTest(Case):
    def cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        out.reconfigure = err.reconfigure = lambda **options: None
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.run(list(argv))
        return code, out.getvalue(), err.getvalue()

    def init(self):
        with mock.patch.dict("os.environ", {"LM_API_TOKEN": "secret-value"}):
            return self.cli("init", "--model", "fake", "--url", self.config["url"])

    def test_init_stores_the_token_without_printing_it(self):
        code, out, err = self.init()
        self.assertEqual(code, 0)
        self.assertEqual(settings.load()["token"], "secret-value")
        self.assertNotIn("secret-value", out + err)
        self.assertIn("context length 100000", err)
        self.assertEqual(self.init()[0], 2)

    def test_ask_prints_the_answer(self):
        self.init()
        self.server.answer = lambda payload: reply("forty-two")
        code, out, err = self.cli("ask", "what is it")
        self.assertEqual((code, out), (0, "forty-two\n"))
        self.assertNotIn("secret-value", out + err)

    def test_options_may_come_before_files(self):
        self.init()
        path = str(self.file("a.txt", "hello"))
        for argv in (["ask", "p", "--json", path], ["batch", "p", "--edit", path]):
            code, out, err = self.cli(*argv)
            self.assertEqual(code, 0, err)
        self.assertIn("hello", self.server.requests[0]["messages"][-1]["content"])
        with self.assertRaises(SystemExit):
            self.cli("ask", "p", "--nope")

    def test_remote_url_is_refused(self):
        settings.save({"model": "fake", "url": "http://example.com:1234"})
        code, _, err = self.cli("ask", "hello")
        self.assertEqual(code, 2)
        self.assertIn("localhost", err)

    def test_only_one_runner_holds_the_lock(self):
        with runner_lock() as first, runner_lock() as second:
            self.assertEqual((first, second), (True, False))
        with runner_lock() as again:
            self.assertTrue(again)
