"""Thin local JSON interface to the shared screening library."""

import argparse
from dataclasses import asdict
import json
import sys

from .demo import demo_snapshot
from .models import SnapshotValidationError
from .screen import report_to_dict, screen
from .snapshot import load_snapshot, parse_snapshot


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Offline stock-screening validation with explicit data scope")
    commands = parser.add_subparsers(dest="command", required=True)
    demo = commands.add_parser("demo", help="Run synthetic TW/US example")
    demo.add_argument("--snapshot", action="store_true", help="Print the synthetic input snapshot")
    command = commands.add_parser("screen", help="Read a local snapshot JSON file")
    command.add_argument("path")
    args = parser.parse_args(argv)
    try:
        if args.command == "demo":
            payload = demo_snapshot()
            if args.snapshot:
                print(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2))
                return 0
            snapshot = parse_snapshot(payload)
        else:
            snapshot = load_snapshot(args.path)
        report = screen(snapshot)
        print(json.dumps(report_to_dict(report), ensure_ascii=False, sort_keys=True, indent=2))
        return 0 if report.status == "complete" else 1
    except SnapshotValidationError as error:
        print(json.dumps({"error": "invalid_snapshot", "issues": [asdict(i) for i in error.issues]},
                         ensure_ascii=False, sort_keys=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
