import json
import tempfile
import unittest
from pathlib import Path

from tool_call_replay_harness.redaction import redact_transcript_file, redact_value


class RedactionTests(unittest.TestCase):
    def secret(self, label="secret"):
        return "sk-" + label + "_abcdefghijklmnopqrstuvwxyz"

    def test_redact_value_recurses_and_preserves_safe_counters(self):
        raw = {
            "api_key": self.secret("live"),
            "token_count": 12,
            "password_required": False,
            "nested": [
                {"authorization": "Bearer " + self.secret("nested")},
                {"message": "contact alice@company.internal for help"},
            ],
        }

        redacted, summary = redact_value(raw)

        self.assertNotIn("sk-live", json.dumps(redacted))
        self.assertNotIn("alice@company.internal", json.dumps(redacted))
        self.assertEqual(redacted["token_count"], 12)
        self.assertFalse(redacted["password_required"])
        self.assertGreaterEqual(summary["redaction_count"], 3)

    def test_redact_urls_private_and_public_query(self):
        raw = {
            "input": {
                "public": "https://docs.python.org/3/library/json.html",
                "signed": "https://api.example.com/download?signature=abc123&file=report",
                "private": "http://user:pass@10.0.0.7/admin?token=abc",
            }
        }

        redacted, summary = redact_value(raw)
        payload = json.dumps(redacted)

        self.assertIn("https://docs.python.org/3/library/json.html", payload)
        self.assertNotIn("signature=abc123", payload)
        self.assertNotIn("user:pass@10.0.0.7", payload)
        self.assertGreaterEqual(summary["by_type"]["url_query"], 1)
        self.assertGreaterEqual(summary["by_type"]["private_url"], 1)

    def test_same_secret_gets_stable_placeholder(self):
        secret = self.secret("same")
        raw = {"calls": [{"tool": "a", "input": {"api_key": secret}}, {"tool": "b", "input": {"api_key": secret}}]}

        redacted, _summary = redact_value(raw)

        first = redacted["calls"][0]["input"]["api_key"]
        second = redacted["calls"][1]["input"]["api_key"]
        self.assertEqual(first, second)

    def test_redact_jsonl_file_writes_safe_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "raw.jsonl"
            output = root / "safe.jsonl"
            source.write_text(
                json.dumps({"tool": "http.fetch", "input": {"url": "https://internal.corp/data", "authorization": "Bearer " + self.secret("raw")}})
                + "\n",
                encoding="utf-8",
            )

            result = redact_transcript_file(str(source), str(output))

            text = output.read_text(encoding="utf-8")
            self.assertNotIn("internal.corp", text)
            self.assertNotIn("sk-raw", text)
            self.assertGreaterEqual(result["summary"]["redaction_count"], 2)


if __name__ == "__main__":
    unittest.main()
