"""Command-line interface."""

import argparse
import json
import sys

from . import __version__
from .config import load_config, validate_config
from .engine import ReplayHarness, config_from_args, run_from_config
from .errors import HarnessError
from .redaction import redact_transcript_file, redact_value
from .reporters import console_summary, write_reports
from .scaffold import scaffold_from_transcript


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tcrh",
        description="Offline replay harness for AI agent tool-call transcripts.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="replay a transcript and evaluate assertions")
    run.add_argument("-c", "--config", help="JSON config file")
    run.add_argument("-t", "--transcript", help="JSON or JSONL transcript file")
    run.add_argument("-f", "--fixtures", help="fixture mock JSON file")
    run.add_argument("-a", "--assertions", help="assertions JSON file when no config is used")
    run.add_argument("--name", default="tool-call-replay", help="run name")
    run.add_argument("--json-out", help="write JSON report")
    run.add_argument("--markdown-out", help="write Markdown report")
    run.add_argument("--junit-out", help="write JUnit XML report")
    run.add_argument("--no-summary", action="store_true", help="do not print console summary")

    validate = sub.add_parser("validate-config", help="validate a config file")
    validate.add_argument("config")

    inspect = sub.add_parser("inspect", help="print normalized transcript JSON")
    inspect.add_argument("transcript")
    inspect.add_argument("--redact", action="store_true", help="redact sensitive values before printing")

    redact = sub.add_parser("redact", help="write a sanitized transcript copy")
    redact.add_argument("transcript", help="JSON or JSONL transcript file")
    redact.add_argument("-o", "--output", help="destination for the redacted transcript")
    redact.add_argument("--summary-out", help="write redaction summary JSON")
    redact.add_argument("--check", action="store_true", help="return 1 when sensitive values were found")

    scaffold = sub.add_parser("scaffold", help="generate replay config and fixtures from a transcript")
    scaffold.add_argument("transcript", help="JSON or JSONL transcript file")
    scaffold.add_argument("-o", "--output-dir", required=True, help="directory for generated replay files")
    scaffold.add_argument("--name", default="tool-call-replay", help="replay contract name")
    scaffold.add_argument("--redact", action="store_true", help="write a redacted transcript and build fixtures from it")
    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "validate-config":
            config = load_config(args.config)
            validate_config(config)
            print("OK")
            return 0
        if args.command == "inspect":
            from .transcript import load_transcript

            calls = [call.to_dict() for call in load_transcript(args.transcript)]
            if args.redact:
                calls, _summary = redact_value(calls)
            print(json.dumps(calls, ensure_ascii=False, indent=2))
            return 0
        if args.command == "redact":
            result = redact_transcript_file(args.transcript, args.output)
            summary = {
                "input": result["input"],
                "output": result["output"],
                **result["summary"],
            }
            if args.summary_out:
                with open(args.summary_out, "w", encoding="utf-8") as handle:
                    json.dump(summary, handle, ensure_ascii=False, indent=2, sort_keys=True)
                    handle.write("\n")
            print(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True))
            if args.check and summary["redaction_count"]:
                return 1
            return 0
        if args.command == "scaffold":
            created = scaffold_from_transcript(args.transcript, args.output_dir, args.name, redact=args.redact)
            print(json.dumps(created, ensure_ascii=False, indent=2))
            return 0
        if args.command == "run":
            result = _run(args)
            if not args.no_summary:
                print(console_summary(result))
            return result.exit_code
    except (HarnessError, ValueError, TypeError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return 2


def _run(args):
    if args.config:
        config = load_config(args.config)
        for key, value in {"transcript": args.transcript, "fixtures": args.fixtures}.items():
            if value is not None:
                config[key] = value
        result = ReplayHarness(config).run()
        configured_outputs = config.get("reports", {})
    else:
        if not args.transcript:
            raise ValueError("--transcript is required when --config is not provided")
        config = config_from_args(args.name, args.transcript, args.fixtures, args.assertions)
        result = ReplayHarness(config).run()
        configured_outputs = {}
    outputs = {
        "json": args.json_out or configured_outputs.get("json"),
        "markdown": args.markdown_out or configured_outputs.get("markdown"),
        "junit": args.junit_out or configured_outputs.get("junit"),
    }
    write_reports(result, outputs)
    return result


if __name__ == "__main__":
    raise SystemExit(main())
