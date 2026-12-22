import os
from unittest import mock

from offhand.config import ConfigError
from offhand.runner import clean_edit, make_diff, run_job
from offhand.split import estimate_tokens, split
from offhand.store import collect, create_job, read_json, write_json
from tests.support import Case, answer_with_file, reply


class RunnerTest(Case):
    def job(self, paths, mode="batch", **options):
        return create_job("do it", mode, *collect([str(path) for path in paths]), **options)

    def run_job(self, job_dir):
        return run_job(job_dir, self.config, self.client, sleep=lambda seconds: None)

    def test_batch_accounts_for_every_file(self):
        self.file("folder/a.txt", "alpha")
        self.file("folder/b.bin", b"\0\1")
        self.file("folder/c.txt", "")
        self.file("folder/d.txt", b"\xff\xfe")
        self.file("folder/node_modules/x.js", "x")
        job_dir = self.job([self.root / "source" / "folder"])
        state = self.run_job(job_dir)
        self.assertEqual((state["state"], state["done"], state["skipped"]), ("done", 1, 4))
        statuses = {entry["name"]: entry["status"] for entry in self.report(job_dir)["files"]}
        self.assertEqual(statuses.pop("folder/a.txt"), "done")
        self.assertEqual(set(statuses.values()), {"skipped"})
        self.assertEqual(len(statuses), 4)
        self.assertEqual((job_dir / "out" / "answers" / "folder" / "a.txt.md").read_text(), "ALPHA\n")

    def test_resume_does_not_repeat_finished_items(self):
        paths = [self.file(f"{name}.txt", name) for name in ("one", "two", "three")]
        job_dir = self.job(paths)

        def stop_on_second(payload):
            if len(self.server.requests) == 2:
                raise_interrupt.append(True)
            return answer_with_file(payload)

        raise_interrupt = []
        self.server.answer = stop_on_second
        original = self.client.complete

        def complete(*args):
            text = original(*args)
            if raise_interrupt:
                raise KeyboardInterrupt
            return text

        with mock.patch.object(self.client, "complete", complete), self.assertRaises(KeyboardInterrupt):
            self.run_job(job_dir)
        self.assertEqual(read_json(job_dir / "state.json")["state"], "running")

        self.server.requests.clear()
        self.server.answer = answer_with_file
        state = self.run_job(job_dir)
        self.assertEqual((state["state"], state["done"]), ("done", 3))
        self.assertEqual(len(self.server.requests), 2)

    def test_bad_replies_are_retried_then_reported(self):
        for bad in (reply(""), reply("part", finish="length"), (500, {"error": "boom"})):
            with self.subTest(bad=bad):
                self.server.requests.clear()
                self.server.answer = lambda payload, bad=bad: (
                    bad if "bad" in payload["messages"][-1]["content"] else answer_with_file(payload)
                )
                job_dir = self.job([self.file("bad.txt", "bad"), self.file("good.txt", "good")])
                state = self.run_job(job_dir)
                self.assertEqual((state["state"], state["done"], state["failed"]), ("partial", 1, 1))
                self.assertEqual(len(self.server.requests), 4)
                self.assertFalse((job_dir / "out" / "answers" / "bad.txt.md").exists())

    def test_slow_reply_fails_the_item(self):
        import time

        self.config["timeout"] = 0.2
        self.config["attempts"] = 1

        def slow(payload):
            time.sleep(0.6)
            return reply("late")

        self.server.answer = slow
        job_dir = self.job([self.file("a.txt", "a")])
        self.assertEqual(self.run_job(job_dir)["state"], "failed")
        self.assertIn("no reply", self.report(job_dir)["files"][0]["reason"])

    def test_unloaded_model_waits_without_using_attempts(self):
        self.server.loaded = False
        self.config["attempts"] = 1
        waits = []

        def load_after_three(seconds):
            waits.append(seconds)
            if len(waits) == 3:
                self.server.loaded = True

        job_dir = self.job([self.file("a.txt", "a")])
        state = run_job(job_dir, self.config, self.client, sleep=load_after_three)
        self.assertEqual((state["state"], len(waits), len(self.server.requests)), ("done", 3, 1))
        self.assertIsNone(state["error"])

    def test_split_pieces_join_back_exactly(self):
        samples = (
            "# A\n" + "word " * 200 + "\n\n# B\n" + "line\r\n" * 100,
            "一二三。" * 300,
            "x" * 5000,
            "\ufeff\n\n\nstart\n\n\n",
        )
        for text in samples:
            for limit in (25, 100, 1000):
                pieces = split(text, limit)
                self.assertEqual("".join(pieces), text)
                self.assertLessEqual(max(estimate_tokens(piece) for piece in pieces), limit)

    def test_large_edit_is_split_and_joined(self):
        self.server.context = 1000
        text = "".join(f"line number {i}\n\n" for i in range(300))
        job_dir = self.job([self.file("a.txt", text)], edit=True)
        self.assertEqual(self.run_job(job_dir)["state"], "done")
        self.assertEqual((job_dir / "out" / "files" / "a.txt").read_text(), text.upper())
        parts = self.report(job_dir)["files"][0]["parts"]
        self.assertGreater(parts, 1)
        self.assertEqual(len(self.server.requests), parts)

    def test_cut_off_part_is_halved(self):
        def only_short(payload):
            if len(payload["messages"][-1]["content"]) > 900:
                return reply("...", finish="length")
            return answer_with_file(payload)

        self.server.answer = only_short
        text = "".join(f"line number {i}\n" for i in range(200))
        job_dir = self.job([self.file("a.txt", text)], edit=True)
        self.assertEqual(self.run_job(job_dir)["state"], "done")
        self.assertEqual((job_dir / "out" / "files" / "a.txt").read_text(), text.upper())

    def test_large_question_is_answered_in_parts_and_combined(self):
        self.server.context = 1000
        self.server.answer = lambda payload: reply(
            "final" if "partial answers" in payload["messages"][-1]["content"] else "partial"
        )
        job_dir = self.job([self.file("a.txt", "some words here\n" * 300)], mode="ask")
        self.assertEqual(self.run_job(job_dir)["state"], "done")
        self.assertEqual((job_dir / "out" / "answer.md").read_text(), "final\n")
        self.assertGreater(self.report(job_dir)["answer"]["parts"], 1)

    def test_resume_inside_a_split_file(self):
        self.server.context = 1000
        text = "".join(f"line number {i}\n" for i in range(400))
        job_dir = self.job([self.file("a.txt", text)], edit=True)
        original, calls = self.client.complete, []

        def stop_after_two(*args):
            if len(calls) == 2:
                raise KeyboardInterrupt
            calls.append(1)
            return original(*args)

        with mock.patch.object(self.client, "complete", stop_after_two), self.assertRaises(KeyboardInterrupt):
            self.run_job(job_dir)
        self.server.requests.clear()
        self.assertEqual(self.run_job(job_dir)["state"], "done")
        self.assertEqual((job_dir / "out" / "files" / "a.txt").read_text(), text.upper())
        self.assertEqual(len(self.server.requests), self.report(job_dir)["files"][0]["parts"] - 2)

    def test_edit_keeps_input_and_matches_diff(self):
        original = "\ufeffone\r\ntwo\r\n"
        source = self.file("a.txt", original)
        job_dir = self.job([source], edit=True)
        self.run_job(job_dir)
        self.assertEqual(source.read_bytes(), original.encode())
        self.assertEqual((job_dir / "input" / "a.txt").read_bytes(), original.encode())
        edited = (job_dir / "out" / "files" / "a.txt").read_bytes()
        self.assertEqual(edited, "\ufeffONE\r\nTWO\r\n".encode())
        self.assertEqual((job_dir / "work" / "a.txt").read_bytes(), edited)
        diff = (job_dir / "out" / "changes.diff").read_bytes().decode()
        self.assertIn("-two\r\n", diff)
        self.assertIn("+TWO\r\n", diff)

    def test_reply_wrappers_and_final_newline(self):
        self.assertEqual(clean_edit("```py\nx = 2\n```", "x = 1\n"), "x = 2\n")
        self.assertEqual(clean_edit('<file name="a">\nx\n</file>\n', "y"), "x")
        self.assertEqual(clean_edit("```\nx\n```\n", "```\ny\n```\n"), "```\nx\n```\n")
        self.assertIn("\\ No newline at end of file", make_diff("a", "x", "y"))

    def test_ask_reads_files_together(self):
        self.server.answer = lambda payload: reply("the answer")
        job_dir = self.job([self.file("a.txt", "a"), self.file("b.txt", "b")], mode="ask")
        self.assertEqual(self.run_job(job_dir)["total"], 1)
        self.assertEqual(len(self.server.requests), 1)
        self.assertEqual(self.server.requests[0]["reasoning_effort"], "none")
        self.assertEqual((job_dir / "out" / "answer.md").read_text(), "the answer\n")

    def test_reasoning_that_stays_on_is_a_config_error(self):
        self.server.answer = lambda payload: reply("x", reasoning_tokens=10)
        with self.assertRaises(ConfigError):
            self.run_job(self.job([self.file("a.txt", "a")]))

    def test_cancel_file_stops_before_the_next_item(self):
        job_dir = self.job([self.file("a.txt", "a"), self.file("b.txt", "b")])

        def cancel_after_first(payload):
            (job_dir / "cancel").touch()
            return answer_with_file(payload)

        self.server.answer = cancel_after_first
        state = self.run_job(job_dir)
        self.assertEqual((state["state"], state["done"], len(self.server.requests)), ("cancelled", 1, 1))
        self.assertEqual([e["status"] for e in self.report(job_dir)["files"]], ["done", "skipped"])

    def test_interrupted_write_keeps_the_old_file(self):
        path = self.root / "state.json"
        write_json(path, {"state": "old"})
        with mock.patch.object(os, "replace", side_effect=OSError), self.assertRaises(OSError):
            write_json(path, {"state": "new"})
        self.assertEqual(read_json(path), {"state": "old"})
        self.assertEqual([p.name for p in self.root.iterdir() if p.name.startswith(".tmp")], [])

    def test_wildcards_are_expanded(self):
        self.file("a.txt", "a")
        self.file("[b].txt", "b")
        files, _ = collect([str(self.root / "source" / "*.txt")])
        self.assertEqual(sorted(name for name, _ in files), ["[b].txt", "a.txt"])
        files, _ = collect([str(self.root / "source" / "[b].txt")])
        self.assertEqual([name for name, _ in files], ["[b].txt"])

    def test_names_with_spaces_unicode_and_duplicates(self):
        first = self.file("one/ノート file.txt", "a")
        second = self.file("two/ノート file.txt", "b")
        job_dir = self.job([first, second])
        self.assertEqual(self.run_job(job_dir)["done"], 2)
        names = [entry["name"] for entry in self.report(job_dir)["files"]]
        self.assertEqual(sorted(names), ["ノート file-2.txt", "ノート file.txt"])
