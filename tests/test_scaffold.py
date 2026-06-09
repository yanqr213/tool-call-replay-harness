import json
import tempfile
import unittest
from pathlib import Path

from tool_call_replay_harness.config import load_config
from tool_call_replay_harness.engine import ReplayHarness
from tool_call_replay_harness.scaffold import scaffold_from_transcript


class ScaffoldTests(unittest.TestCase):
    def secret(self, label="secret"):
        return "sk-" + label + "_abcdefghijklmnopqrstuvwxyz"

    def test_scaffold_includes_assertions_and_fixtures(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            transcript = root / "transcript.jsonl"
            transcript.write_text(
                "\n".join(
                    [
                        json.dumps({"id": "a1", "tool": "fetch", "input": {"url": "mock://api"}, "error": "timeout", "attempt": 1}),
                        json.dumps({"id": "a2", "tool": "fetch", "input": {"url": "mock://api"}, "output": {"status": 200}, "attempt": 2}),
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            created = scaffold_from_transcript(str(transcript), str(root / "replay"), "retry-contract")
            config = json.loads(Path(created["config"]).read_text(encoding="utf-8"))
            fixtures = json.loads(Path(created["fixtures"]).read_text(encoding="utf-8"))

            self.assertEqual(config["name"], "retry-contract")
            self.assertEqual(config["assertions"]["order"]["sequence"], ["fetch", "fetch"])
            self.assertEqual(config["assertions"]["errors"]["max"], 1)
            self.assertTrue(config["assertions"]["retries"]["require_retry_after_error"])
            self.assertEqual(fixtures["responses"][0]["error"], "timeout")
            self.assertEqual(fixtures["responses"][1]["output"], {"status": 200})

    def test_scaffold_merges_identical_fixture_responses(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            transcript = root / "transcript.json"
            transcript.write_text(
                json.dumps(
                    {
                        "calls": [
                            {"tool": "read", "input": {"path": "README.md"}, "output": {"text": "ok"}},
                            {"tool": "read", "input": {"path": "README.md"}, "output": {"text": "ok"}},
                        ]
                    }
                ),
                encoding="utf-8",
            )

            created = scaffold_from_transcript(str(transcript), str(root / "replay"))
            fixtures = json.loads(Path(created["fixtures"]).read_text(encoding="utf-8"))

            self.assertEqual(len(fixtures["responses"]), 1)
            self.assertEqual(fixtures["responses"][0]["times"], 2)

    def test_scaffold_uses_absolute_transcript_when_outside_output_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            transcript = root / "logs" / "transcript.json"
            transcript.parent.mkdir()
            transcript.write_text(json.dumps({"calls": [{"tool": "read"}]}), encoding="utf-8")

            created = scaffold_from_transcript(str(transcript), str(root / "replay"))
            config = json.loads(Path(created["config"]).read_text(encoding="utf-8"))

            self.assertTrue(Path(config["transcript"]).is_absolute())

    def test_scaffold_redact_generates_safe_runnable_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            transcript = root / "raw.jsonl"
            transcript.write_text(
                json.dumps(
                    {
                        "id": "call-1",
                        "tool": "http.fetch",
                        "input": {
                            "url": "https://internal.corp/data?token=abc",
                            "authorization": "Bearer " + self.secret("input"),
                        },
                        "output": {"email": "alice@company.internal", "status": 200},
                    }
                )
                + "\n",
                encoding="utf-8",
            )

            created = scaffold_from_transcript(str(transcript), str(root / "replay"), "safe-contract", redact=True)
            config = json.loads(Path(created["config"]).read_text(encoding="utf-8"))
            fixtures_text = Path(created["fixtures"]).read_text(encoding="utf-8")
            readme_text = Path(created["readme"]).read_text(encoding="utf-8")
            redacted_text = Path(created["redacted_transcript"]).read_text(encoding="utf-8")
            report = json.loads(Path(created["redaction_report"]).read_text(encoding="utf-8"))

            combined = "\n".join([json.dumps(config), fixtures_text, readme_text, redacted_text])
            self.assertNotIn("sk-input", combined)
            self.assertNotIn("alice@company.internal", combined)
            self.assertNotIn("internal.corp", combined)
            self.assertGreater(report["summary"]["redaction_count"], 0)
            self.assertEqual(Path(config["transcript"]).name, Path(created["redacted_transcript"]).name)
            self.assertTrue(ReplayHarness(load_config(created["config"])).run().passed)


if __name__ == "__main__":
    unittest.main()
