import json
import tempfile
import unittest
from pathlib import Path

from tool_call_replay_harness.errors import TranscriptError
from tool_call_replay_harness.transcript import load_transcript


class TranscriptTests(unittest.TestCase):
    def write(self, suffix, text):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        path = Path(d.name) / ("transcript" + suffix)
        path.write_text(text, encoding="utf-8")
        return str(path)

    def test_load_json_array(self):
        path = self.write(".json", json.dumps([{"tool": "search", "input": {"q": "x"}, "output": {"ok": True}}]))
        calls = load_transcript(path)
        self.assertEqual(calls[0].tool, "search")
        self.assertEqual(calls[0].input["q"], "x")

    def test_load_json_object_calls(self):
        path = self.write(".json", json.dumps({"calls": [{"name": "read", "args": {"path": "a"}}]}))
        self.assertEqual(load_transcript(path)[0].tool, "read")

    def test_load_json_object_tool_calls(self):
        path = self.write(".json", json.dumps({"tool_calls": [{"tool_name": "mcp.list"}]}))
        self.assertEqual(load_transcript(path)[0].tool, "mcp.list")

    def test_load_single_record(self):
        path = self.write(".json", json.dumps({"tool": "write", "parameters": {"path": "x"}}))
        self.assertEqual(load_transcript(path)[0].input, {"path": "x"})

    def test_load_jsonl(self):
        path = self.write(".jsonl", '{"tool":"a"}\n{"tool":"b"}\n')
        self.assertEqual([c.tool for c in load_transcript(path)], ["a", "b"])

    def test_skips_non_tool_events(self):
        path = self.write(".json", json.dumps({"events": [{"type": "message"}, {"tool": "run"}]}))
        self.assertEqual(len(load_transcript(path)), 1)

    def test_nested_tool_call(self):
        path = self.write(".json", json.dumps({"events": [{"tool_call": {"tool": "nested", "input": {"x": 1}}, "id": "outer"}]}))
        call = load_transcript(path)[0]
        self.assertEqual(call.id, "outer")
        self.assertEqual(call.tool, "nested")

    def test_string_arguments_are_json_decoded(self):
        path = self.write(".json", json.dumps([{"tool": "fn", "arguments": "{\"x\": 2}"}]))
        self.assertEqual(load_transcript(path)[0].input, {"x": 2})

    def test_string_arguments_fallback_to_value(self):
        path = self.write(".json", json.dumps([{"tool": "fn", "arguments": "raw"}]))
        self.assertEqual(load_transcript(path)[0].input, {"value": "raw"})

    def test_non_object_input_wrapped(self):
        path = self.write(".json", json.dumps([{"tool": "fn", "input": ["x"]}]))
        self.assertEqual(load_transcript(path)[0].input, {"value": ["x"]})

    def test_duration_ms_used(self):
        path = self.write(".json", json.dumps([{"tool": "fn", "duration_ms": 12}]))
        self.assertEqual(load_transcript(path)[0].duration_ms, 12)

    def test_duration_seconds_converted(self):
        path = self.write(".json", json.dumps([{"tool": "fn", "duration": 1.5}]))
        self.assertEqual(load_transcript(path)[0].duration_ms, 1500)

    def test_duration_from_iso_times(self):
        path = self.write(".json", json.dumps([{"tool": "fn", "started_at": "2026-01-01T00:00:00Z", "ended_at": "2026-01-01T00:00:01Z"}]))
        self.assertEqual(load_transcript(path)[0].duration_ms, 1000)

    def test_attempt_normalized(self):
        path = self.write(".json", json.dumps([{"tool": "fn", "retry": 3}]))
        self.assertEqual(load_transcript(path)[0].attempt, 3)

    def test_empty_transcript_errors(self):
        with self.assertRaises(TranscriptError):
            load_transcript(self.write(".json", " "))

    def test_missing_file_errors(self):
        with self.assertRaises(TranscriptError):
            load_transcript("missing.json")

    def test_invalid_jsonl_errors(self):
        with self.assertRaises(TranscriptError):
            load_transcript(self.write(".jsonl", "{bad}\n"))

    def test_jsonl_non_object_errors(self):
        with self.assertRaises(TranscriptError):
            load_transcript(self.write(".jsonl", "[]\n"))

    def test_no_tool_calls_errors(self):
        with self.assertRaises(TranscriptError):
            load_transcript(self.write(".json", json.dumps({"events": [{"type": "message"}]})))

    def test_bad_root_errors(self):
        with self.assertRaises(TranscriptError):
            load_transcript(self.write(".json", json.dumps("x")))


if __name__ == "__main__":
    unittest.main()
