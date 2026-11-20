"""Prepare a fresh, explicit demo or synthetic-bundle state directory for HTTP smoke checks."""

import argparse
import json
import os
from pathlib import Path
import secrets
import sys


def _write_synthetic_smoke_bundle(output_dir: Path) -> Path:
    from daily_stock_report import parse_snapshot
    from daily_stock_report.demo import demo_snapshot
    from daily_stock_report.sectors import SectorTaxonomy, rank_market_sectors
    from daily_stock_report.verification import build_verification_export, sample_rankings
    from daily_stock_report.web_bundle import WEB_BUNDLE_FILENAME, export_web_bundle

    snapshot = parse_snapshot(demo_snapshot())
    export = build_verification_export(snapshot)
    sample_prs = sample_rankings(export)
    taxonomies = {}
    summaries = []
    metadata = {}
    for m_obj, v_mkt in zip(snapshot.markets, export.markets):
        sec_id = f"{m_obj.market.lower()}_smoke_sector"
        sec_name = f"{m_obj.market} Smoke Sector"
        syms = [row.symbol for row in v_mkt.rows]
        tax = SectorTaxonomy(
            market=m_obj.market,
            version="smoke-v1",
            source="synthetic-smoke",
            symbol_sectors={sym: (sec_id,) for sym in syms},
            sector_names={sec_id: sec_name},
        )
        taxonomies[m_obj.market] = tax
        summaries.append(rank_market_sectors(v_mkt, tax, sample_prs=sample_prs.get(m_obj.market, {}), min_members=1))
        metadata[m_obj.market] = {sym: {"name": sym, "venue": m_obj.market} for sym in syms}
    return export_web_bundle(
        output_dir / WEB_BUNDLE_FILENAME,
        snapshot=snapshot,
        export=export,
        metadata=metadata,
        taxonomies=taxonomies,
        summaries=tuple(summaries),
        sample_prs=sample_prs,
        is_full_market_complete=False,
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--synthetic-bundle",
        action="store_true",
        help="Also generate a synthetic SQLite bundle under STOCK_REPORT_STATE_DIR/outputs for bundle-mode HTTP smoke.",
    )
    args = parser.parse_args(argv)
    state_value = os.environ.get("STOCK_REPORT_STATE_DIR")
    module = os.environ.get("DJANGO_SETTINGS_MODULE")
    source_env = os.environ.get("STOCK_REPORT_SOURCE", "demo")
    allowed_source = "verification-daily" if args.synthetic_bundle else "demo"
    if (not state_value or module not in (None, "daily_stock_report.webapp.settings.dev")
            or source_env != allowed_source):
        print("Use an explicit fresh directory and development demo settings.", file=sys.stderr)
        return 2
    state = Path(state_value)
    if state.is_symlink() or (state.exists() and (not state.is_dir() or any(state.iterdir()))):
        print("Smoke preparation requires a fresh, empty state directory.", file=sys.stderr)
        return 2
    os.environ["DJANGO_SETTINGS_MODULE"] = "daily_stock_report.webapp.settings.dev"
    os.environ["STOCK_REPORT_STATE_DIR"] = str(state.resolve())
    if args.synthetic_bundle:
        bundle_root = (state / "outputs").resolve()
        os.environ["STOCK_REPORT_OUTPUT_DIR"] = str(bundle_root)
    import django
    django.setup()
    from django.contrib.auth import get_user_model
    from django.contrib.auth.password_validation import validate_password
    from django.core.management import call_command
    call_command("migrate", verbosity=0, interactive=False)
    accounts = {}
    for name in ("smoke-owner", "smoke-friend"):
        password = secrets.token_urlsafe(24)
        user = get_user_model()(username=name)
        validate_password(password, user=user)
        user.set_password(password)
        user.save()
        accounts[name] = password
    descriptor = os.open(state / "local-test-accounts.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w") as handle:
        json.dump(accounts, handle)
    if args.synthetic_bundle:
        _write_synthetic_smoke_bundle((state / "outputs").resolve())
    print("Prepared a fresh synthetic development environment; credentials remain private.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
