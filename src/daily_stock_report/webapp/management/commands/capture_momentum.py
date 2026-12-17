"""Capture prospective signals after the market snapshot is atomically published."""
from django.core.management.base import BaseCommand, CommandError
from django.conf import settings

from daily_stock_report.market_data import DataSourceError
from daily_stock_report.web_bundle import BundleSourceChangedError, resolve_bundle_path
from daily_stock_report.webapp.chart_source import bundle_mode_enabled
from daily_stock_report.webapp.momentum_tracking import capture_market


class Command(BaseCommand):
    help = "Record eligible TW and US momentum signals for the current published bundle."

    def add_arguments(self, parser):
        parser.add_argument("--market", choices=("TW", "US"))

    def handle(self, *args, **options):
        if not bundle_mode_enabled():
            return
        try:
            path = resolve_bundle_path(settings.STOCK_REPORT_OUTPUT_DIR)
            markets = (options["market"],) if options["market"] else ("TW", "US")
            for market in markets:
                count = capture_market(path, market)
                self.stdout.write(f"{market} momentum records: {count}")
        except (DataSourceError, BundleSourceChangedError) as error:
            raise CommandError("Verified momentum inputs unavailable.") from error
