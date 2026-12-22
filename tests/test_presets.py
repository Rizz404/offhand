import json

from offhand.presets import Document, FormatError, mask, unmask
from offhand.runner import run_job
from offhand.service import Local
from offhand.store import collect, create_job
from tests.support import Case, reply

SRT = (
    "\ufeff1\r\n00:00:01,000 --> 00:00:02,500\r\n<i>おはよう</i>\r\n元気？\r\n\r\n"
    "2\r\n00:00:03,000 --> 00:00:04,000\r\nまたね\r\n"
)
LRC = "[ar:Someone]\n[00:01.00][00:09.00]こんにちは \n[00:02.00]\n\n[00:03.00]さよなら"
KV = '{\n  "Greeting": "\\\\C[2]宝箱\\\\C[0]\\nを開けた",\n  "Count": 3,\n  "Empty": ""\n}\n'


def translate(payload, change=lambda number, text: "EN " + text):
    content = payload["messages"][-1]["content"]
    items = json.loads(content.split("<items>\n")[1].split("\n</items>")[0])
    changed = [{"id": i["id"], "text": change(i["id"], i["text"])} for i in items]
    return reply(json.dumps({"items": [item for item in changed if item["text"] is not None]}))


class PresetTest(Case):
    def run_preset(self, preset, name, content, **options):
        files = collect([str(self.file(name, content))])
        job_dir = create_job("translate", "batch", *files, edit=True, preset=preset, **options)
        state = run_job(job_dir, self.config, self.client, sleep=lambda seconds: None)
        output = job_dir / "out" / "files" / name
        return job_dir, state, output.read_bytes().decode() if output.exists() else None

    def sent(self, number=0):
        return self.server.requests[number]["messages"][-1]["content"]

    def test_only_the_text_is_sent_and_the_rest_is_kept(self):
        self.server.answer = translate
        _, state, output = self.run_preset("srt", "a.srt", SRT)
        self.assertEqual(state["state"], "done")
        expected = SRT.replace("<i>おはよう", "EN <i>おはよう").replace("またね", "EN またね")
        self.assertEqual(output, expected)
        self.assertNotIn("-->", self.sent())
        self.assertEqual(self.server.requests[0]["response_format"]["type"], "json_schema")

        _, _, output = self.run_preset("lrc", "a.lrc", LRC)
        self.assertEqual(output, LRC.replace("こん", "EN こん").replace("さよ", "EN さよ"))
        _, _, output = self.run_preset("lines", "a.txt", "one\r\n\r\n  two  \r\n")
        self.assertEqual(output, "EN one\r\n\r\n  EN two  \r\n")
        _, _, output = self.run_preset("json-kv", "a.json", KV)
        self.assertEqual(output, KV.replace('"\\\\C[2]', '"EN \\\\C[2]'))

    def test_backslash_codes_are_hidden_from_the_model_and_restored(self):
        self.server.answer = translate
        source = "\\C[2]gold\\. %1 {name} ⟦7⟧"
        _, state, output = self.run_preset("lines", "a.txt", source + "\n")
        self.assertEqual((state["state"], output), ("done", f"EN {source}\n"))
        self.assertNotIn("\\", self.sent().split("<items>")[1])
        self.assertIn('"keep": ["⟦0⟧", "⟦1⟧", "%1", "{name}", "⟦2⟧"]', self.sent())
        text, codes = mask(source)
        self.assertEqual(unmask(text, codes), source)

    def test_only_bad_texts_are_requested_again(self):
        def first_try_drops_one(payload):
            drop = len(self.server.requests) == 1
            return translate(payload, lambda i, text: None if drop and i == 1 else "EN " + text)

        self.server.answer = first_try_drops_one
        _, state, output = self.run_preset("lines", "a.txt", "a\nb\nc\n")
        self.assertEqual((state["state"], output), ("done", "EN a\nEN b\nEN c\n"))
        self.assertIn('[{"id": 1, "text": "b"}]', self.sent(1))

    def test_damaged_control_codes_keep_the_original_and_can_be_retried(self):
        self.server.answer = lambda payload: translate(
            payload, lambda i, text: "EN lost" if "⟦0⟧" in text else "EN " + text
        )
        job_dir, state, output = self.run_preset("lines", "a.txt", "plain\n\\C[2]gold\n")
        self.assertEqual((state["state"], state["failed"]), ("partial", 1))
        self.assertEqual(output, "EN plain\n\\C[2]gold\n")
        self.assertIn("1 of 2 texts kept the original: 2", self.report(job_dir)["files"][0]["reason"])

        self.server.answer = translate
        self.server.requests.clear()
        Local().retry(job_dir.name)
        self.assertEqual(run_job(job_dir, self.config, self.client)["state"], "done")
        self.assertEqual((job_dir / "out" / "files" / "a.txt").read_text(), "EN plain\nEN \\C[2]gold\n")

    def test_groups_context_and_glossary(self):
        self.server.answer = translate
        self.config["batch_units"] = 2
        content = "".join(f"line {i}\n" for i in range(5))
        _, state, output = self.run_preset("lines", "a.txt", content, context=1, glossary="line = baris")
        self.assertEqual((state["state"], len(self.server.requests)), ("done", 3))
        self.assertEqual(output, "".join(f"EN line {i}\n" for i in range(5)))
        self.assertIn('["line 1"]', self.sent(1))
        self.assertIn("line = baris", self.sent(1))

    def test_wrong_format_fails_with_a_reason(self):
        for preset, text in (("srt", "no cues"), ("json-kv", '{"a": {"b": 1}}'), ("json-kv", "[1]")):
            with self.assertRaises(FormatError):
                Document(preset, text)
        job_dir, state, output = self.run_preset("srt", "a.srt", "no cues")
        self.assertEqual((state["state"], output, self.server.requests), ("failed", None, []))
