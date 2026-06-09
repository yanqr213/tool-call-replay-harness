import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from tool_call_replay_harness.cli import main
from tool_call_replay_harness.config import load_config, validate_config
from tool_call_replay_harness.engine import ReplayHarness, compute_stats
from tool_call_replay_harness.errors import ConfigError, FixtureError
from tool_call_replay_harness.fixtures import FixtureSet, load_fixtures
from tool_call_replay_harness.models import ToolCall
from tool_call_replay_harness.reporters import render_junit, render_json, render_markdown
from tool_call_replay_harness.scaffold import scaffold_from_transcript


class ProjectTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def write_json(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")
        return str(path)

    def sample_transcript(self):
        return self.write_json(
            "transcript.json",
            {
                "calls": [
                    {"id": "1", "tool": "search", "input": {"q": "weather"}, "output": {"items": [{"title": "ok"}]}, "duration_ms": 25},
                    {"id": "2", "tool": "fetch", "input": {"url": "mock://fixture/api"}, "output": {"status": 200}, "duration_ms": 10},
                ]
            },
        )

    def secret(self, label="secret"):
        return "sk-" + label + "_abcdefghijklmnopqrstuvwxyz"

    def test_fixture_exact_match_passes(self):
        fixtures = self.write_json("fixtures.json", {"responses": [{"tool": "search", "input": {"q": "weather"}, "output": {"ok": True}}]})
        fs = load_fixtures(fixtures)
        findings = fs.validate_call(ToolCall(id="1", tool="search", input={"q": "weather"}, output={"ok": True}))
        self.assertEqual(findings, [])

    def test_fixture_input_contains_passes(self):
        fixtures = self.write_json("fixtures.json", {"responses": [{"tool": "search", "input_contains": {"q": "weather"}}]})
        fs = load_fixtures(fixtures)
        self.assertEqual(fs.validate_call(ToolCall(id="1", tool="search", input={"q": "weather", "n": 1})), [])

    def test_fixture_missing_strict_fails(self):
        fs = FixtureSet(strict=True)
        self.assertEqual(fs.validate_call(ToolCall(id="1", tool="search"))[0].code, "fixture.missing")

    def test_fixture_missing_non_strict_passes(self):
        fs = FixtureSet(strict=False)
        self.assertEqual(fs.validate_call(ToolCall(id="1", tool="search")), [])

    def test_fixture_output_mismatch(self):
        fixtures = self.write_json("fixtures.json", {"responses": [{"tool": "search", "output": {"ok": True}}]})
        fs = load_fixtures(fixtures)
        self.assertEqual(fs.validate_call(ToolCall(id="1", tool="search", output={"ok": False}))[0].code, "fixture.output")

    def test_fixture_output_contains_mismatch(self):
        fixtures = self.write_json("fixtures.json", {"responses": [{"tool": "search", "output_contains": {"ok": True}}]})
        fs = load_fixtures(fixtures)
        self.assertEqual(fs.validate_call(ToolCall(id="1", tool="search", output={"ok": False}))[0].code, "fixture.output_contains")

    def test_fixture_error_mismatch(self):
        fixtures = self.write_json("fixtures.json", {"responses": [{"tool": "search", "error": "timeout"}]})
        fs = load_fixtures(fixtures)
        self.assertEqual(fs.validate_call(ToolCall(id="1", tool="search", error="other"))[0].code, "fixture.error")

    def test_fixture_unexpected_error(self):
        fixtures = self.write_json("fixtures.json", {"responses": [{"tool": "search"}]})
        fs = load_fixtures(fixtures)
        self.assertEqual(fs.validate_call(ToolCall(id="1", tool="search", error="timeout"))[0].code, "fixture.unexpected_error")

    def test_fixture_unused(self):
        fixtures = self.write_json("fixtures.json", {"responses": [{"tool": "search", "times": 2}]})
        fs = load_fixtures(fixtures)
        fs.validate_call(ToolCall(id="1", tool="search"))
        self.assertEqual(fs.unused_findings()[0].code, "fixture.unused")

    def test_bad_fixture_root(self):
        path = self.write_json("fixtures.json", [])
        with self.assertRaises(FixtureError):
            load_fixtures(path)

    def test_bad_fixture_response(self):
        path = self.write_json("fixtures.json", {"responses": ["x"]})
        with self.assertRaises(FixtureError):
            load_fixtures(path)

    def test_engine_passes(self):
        transcript = self.sample_transcript()
        fixtures = self.write_json(
            "fixtures.json",
            {"responses": [{"tool": "search", "output_contains": {"items": [{"title": "ok"}]}}, {"tool": "fetch", "output": {"status": 200}}]},
        )
        result = ReplayHarness({"name": "ok", "transcript": transcript, "fixtures": fixtures, "assertions": {"order": ["search", "fetch"]}}).run()
        self.assertTrue(result.passed)
        self.assertEqual(result.exit_code, 0)

    def test_engine_fails(self):
        transcript = self.sample_transcript()
        result = ReplayHarness({"name": "bad", "transcript": transcript, "assertions": {"forbidden_tools": ["fetch"]}}).run()
        self.assertFalse(result.passed)
        self.assertEqual(result.exit_code, 1)

    def test_compute_stats(self):
        stats = compute_stats([ToolCall(id="1", tool="a", duration_ms=5), ToolCall(id="1", tool="a", attempt=2, error="e", duration_ms=5)])
        self.assertEqual(stats.total_calls, 2)
        self.assertEqual(stats.failed_calls, 1)
        self.assertEqual(stats.retries_by_tool["a"], 1)

    def test_render_json(self):
        transcript = self.sample_transcript()
        result = ReplayHarness({"transcript": transcript}).run()
        data = json.loads(render_json(result))
        self.assertIn("stats", data)

    def test_render_markdown(self):
        transcript = self.sample_transcript()
        result = ReplayHarness({"transcript": transcript}).run()
        self.assertIn("# Tool Call Replay Report", render_markdown(result))

    def test_render_junit(self):
        transcript = self.sample_transcript()
        result = ReplayHarness({"transcript": transcript, "assertions": {"forbidden_tools": ["fetch"]}}).run()
        self.assertIn("<testsuite", render_junit(result))
        self.assertIn("failures=\"1\"", render_junit(result))

    def test_config_relative_paths(self):
        self.write_json("sub/t.json", {"calls": [{"tool": "a"}]})
        config_path = self.write_json("sub/config.json", {"transcript": "t.json", "reports": {"json": "out/report.json"}})
        config = load_config(config_path)
        self.assertTrue(Path(config["transcript"]).is_absolute())
        self.assertTrue(Path(config["reports"]["json"]).is_absolute())

    def test_config_validation_errors(self):
        with self.assertRaises(ConfigError):
            validate_config({"name": 1, "assertions": {}})

    def test_config_order_validation_errors(self):
        with self.assertRaises(ConfigError):
            validate_config({"name": "x", "assertions": {"order": "bad"}})

    def test_cli_validate_config(self):
        config = self.write_json("config.json", {"transcript": self.sample_transcript()})
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["validate-config", config])
        self.assertEqual(code, 0)
        self.assertIn("OK", out.getvalue())

    def test_cli_run_pass_exit_zero_and_writes_reports(self):
        transcript = self.sample_transcript()
        json_out = str(self.root / "report.json")
        md_out = str(self.root / "report.md")
        junit_out = str(self.root / "junit.xml")
        code = main(["run", "-t", transcript, "--json-out", json_out, "--markdown-out", md_out, "--junit-out", junit_out, "--no-summary"])
        self.assertEqual(code, 0)
        self.assertTrue(Path(json_out).exists())
        self.assertTrue(Path(md_out).exists())
        self.assertTrue(Path(junit_out).exists())

    def test_cli_run_fail_exit_one(self):
        transcript = self.sample_transcript()
        assertions = self.write_json("assertions.json", {"forbidden_tools": ["fetch"]})
        code = main(["run", "-t", transcript, "-a", assertions, "--no-summary"])
        self.assertEqual(code, 1)

    def test_cli_run_config_reports(self):
        transcript = self.sample_transcript()
        config = self.write_json("config.json", {"transcript": transcript, "reports": {"json": str(self.root / "configured.json")}})
        code = main(["run", "-c", config, "--no-summary"])
        self.assertEqual(code, 0)
        self.assertTrue((self.root / "configured.json").exists())

    def test_cli_inspect(self):
        transcript = self.sample_transcript()
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["inspect", transcript])
        self.assertEqual(code, 0)
        self.assertIn("search", out.getvalue())

    def test_cli_inspect_redact(self):
        transcript = self.write_json(
            "secret-transcript.json",
            {"calls": [{"tool": "http.fetch", "input": {"authorization": "Bearer " + self.secret("secret")}}]},
        )
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["inspect", transcript, "--redact"])

        self.assertEqual(code, 0)
        self.assertIn("http.fetch", out.getvalue())
        self.assertNotIn("sk-secret", out.getvalue())

    def test_cli_redact_writes_output_and_check_fails_on_sensitive_values(self):
        transcript = self.write_json(
            "raw.json",
            {"calls": [{"tool": "http.fetch", "input": {"url": "https://api.example.com?api_key=abc123"}}]},
        )
        output = str(self.root / "safe.json")
        summary = str(self.root / "summary.json")
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["redact", transcript, "--output", output, "--summary-out", summary, "--check"])

        self.assertEqual(code, 1)
        self.assertTrue(Path(output).exists())
        self.assertTrue(Path(summary).exists())
        self.assertNotIn("api_key=abc123", Path(output).read_text(encoding="utf-8"))
        payload = json.loads(out.getvalue())
        self.assertGreater(payload["redaction_count"], 0)

    def test_cli_redact_check_passes_when_clean(self):
        transcript = self.write_json("clean.json", {"calls": [{"tool": "read", "input": {"path": "README.md"}}]})
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["redact", transcript, "--check"])

        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.getvalue())["redaction_count"], 0)

    def test_scaffold_generates_runnable_contract(self):
        transcript = self.sample_transcript()
        created = scaffold_from_transcript(transcript, str(self.root / "replay"), "sample-contract")

        self.assertTrue(Path(created["config"]).exists())
        self.assertTrue(Path(created["fixtures"]).exists())
        self.assertTrue(Path(created["readme"]).exists())
        result = ReplayHarness(load_config(created["config"])).run()
        self.assertTrue(result.passed)

    def test_cli_scaffold_generates_json_response(self):
        transcript = self.sample_transcript()
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["scaffold", transcript, "--output-dir", str(self.root / "generated"), "--name", "cli-contract"])

        self.assertEqual(code, 0)
        payload = json.loads(out.getvalue())
        self.assertTrue(Path(payload["config"]).exists())
        self.assertEqual(main(["run", "-c", payload["config"], "--no-summary"]), 0)

    def test_cli_scaffold_redact_generates_safe_contract(self):
        transcript = self.write_json(
            "raw-secret.json",
            {"calls": [{"tool": "http.fetch", "input": {"authorization": "Bearer " + self.secret("safe")}, "output": {"status": 200}}]},
        )
        out = io.StringIO()
        with redirect_stdout(out):
            code = main(["scaffold", transcript, "--output-dir", str(self.root / "safe-generated"), "--name", "safe-contract", "--redact"])

        self.assertEqual(code, 0)
        payload = json.loads(out.getvalue())
        self.assertTrue(Path(payload["redacted_transcript"]).exists())
        self.assertTrue(Path(payload["redaction_report"]).exists())
        self.assertNotIn("sk-safe", Path(payload["fixtures"]).read_text(encoding="utf-8"))
        self.assertEqual(main(["run", "-c", payload["config"], "--no-summary"]), 0)

    def test_cli_missing_transcript_exit_two(self):
        self.assertEqual(main(["run", "--no-summary"]), 2)


if __name__ == "__main__":
    unittest.main()
