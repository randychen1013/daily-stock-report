"""Thin local JSON interface to the shared screening library."""

import argparse
from dataclasses import asdict
from datetime import date
import json
from pathlib import Path
import sys

from .demo import demo_snapshot
from .market_data.fetch import DataSourceError, fetch_sample
from .market_data.importer import build_research_low_input, build_research_snapshot
from .models import SnapshotValidationError
from .screen import report_to_dict, screen
from .snapshot import load_snapshot, parse_snapshot
from .swings import SwingConfigurationError, compare_swing_lows


def _date_argument(value):
    try:
        result = date.fromisoformat(value)
        if result.isoformat() != value:
            raise ValueError
        return result
    except ValueError:
        raise argparse.ArgumentTypeError("Expected YYYY-MM-DD") from None


def _threshold_argument(value):
    try:
        result = int(value)
        if not 1 <= result <= 99:
            raise ValueError
        return result
    except ValueError:
        raise argparse.ArgumentTypeError("Threshold must be an integer between 1 and 99") from None


def _print_json(value):
    print(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Stock-screening validation with explicit data scope")
    commands = parser.add_subparsers(dest="command", required=True)
    demo = commands.add_parser("demo", help="Run synthetic TW/US example")
    demo.add_argument("--snapshot", action="store_true", help="Print the synthetic input snapshot")
    command = commands.add_parser("screen", help="Read a local snapshot JSON file")
    command.add_argument("path")
    fetch = commands.add_parser("market-fetch", help="Download a fixed local noncommercial FinMind research sample")
    fetch.add_argument("directory", type=Path)
    fetch.add_argument("--start", required=True, type=_date_argument)
    fetch.add_argument("--end", required=True, type=_date_argument)
    normalize = commands.add_parser("market-import", help="Verify local raw data and print a research snapshot")
    normalize.add_argument("directory", type=Path)
    normalize.add_argument("--quality", action="store_true", help="Print quality diagnostics instead of the snapshot")
    normalize.add_argument("--rs-threshold", type=_threshold_argument, default=80)
    normalize.add_argument("--rs-operator", choices=(">", ">="), default=">")
    normalize.add_argument("--no-sma", action="store_true")
    normalize.add_argument("--rs-line", choices=("at_high", "breakout"))
    swing = commands.add_parser("swing-research", help="Compare two daily swing lows with explicit research rules")
    swing.add_argument("directory", type=Path)
    swing.add_argument("--market", choices=("TW", "US"), required=True)
    swing.add_argument("--benchmark", required=True)
    swing.add_argument("--first", type=_date_argument, required=True)
    swing.add_argument("--second", type=_date_argument, required=True)
    swing.add_argument("--left", type=int, required=True)
    swing.add_argument("--right", type=int, required=True)
    swing.add_argument("--radius", type=int, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "swing-research":
            source = build_research_low_input(args.directory, args.market)
            comparison = compare_swing_lows(source.market, source.lows, args.benchmark, args.first, args.second,
                                           left=args.left, right=args.right, radius=args.radius)
            _print_json({**comparison, "mode": "local_research", "scope": "declared_snapshot_universe",
                         "source_snapshot_id": source.snapshot_id, "price_basis": source.quality["price_basis"],
                         "research_warnings": source.quality["limitations"]})
            return 0 if comparison["status"] == "complete" else 1
        if args.command == "market-fetch":
            _print_json(fetch_sample(args.directory, args.start, args.end))
            return 0
        if args.command == "market-import":
            imported = build_research_snapshot(args.directory, {
                "rs_threshold": args.rs_threshold, "rs_operator": args.rs_operator,
                "sma_enabled": not args.no_sma, "rs_line_mode": args.rs_line,
            })
            _print_json(imported.quality if args.quality else imported.snapshot)
            return 0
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
    except SwingConfigurationError as error:
        print(json.dumps({"error": "invalid_swing_request", "code": error.code, "message": str(error)},
                         ensure_ascii=False, sort_keys=True), file=sys.stderr)
        return 2
    except DataSourceError as error:
        print(json.dumps({"error": "market_data_error", "code": error.code, "message": str(error)},
                         ensure_ascii=False, sort_keys=True), file=sys.stderr)
        return 2
    except SnapshotValidationError as error:
        print(json.dumps({"error": "invalid_snapshot", "issues": [asdict(i) for i in error.issues]},
                         ensure_ascii=False, sort_keys=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
