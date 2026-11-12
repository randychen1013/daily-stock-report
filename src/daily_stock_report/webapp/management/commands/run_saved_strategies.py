"""Trusted one-shot batch entry point; this command does not install schedules."""

import json
from django.core.exceptions import PermissionDenied
from django.core.management.base import BaseCommand, CommandError
from daily_stock_report.webapp.models import Strategy
from daily_stock_report.webapp.run_services import run_strategy
from daily_stock_report.webapp.services import ServiceConflict


class Command(BaseCommand):
    help = "Calculate active members' saved settings once; preserve unavailable states and send nothing."

    def handle(self, *args, **options):
        counts = {"processed": 0, "created": 0, "reused": 0, "not_ready": 0, "conflicts": 0}
        for strategy in Strategy.objects.filter(owner__is_active=True).select_related("owner").iterator():
            counts["processed"] += 1
            try:
                receipt = run_strategy(strategy.owner, strategy.pk, expected_revision=strategy.revision, trigger="batch")
            except (ServiceConflict, PermissionDenied):
                counts["conflicts"] += 1
                continue
            counts["created" if receipt.created else "reused"] += 1
            counts["not_ready"] += receipt.run.status != "complete"
        self.stdout.write(json.dumps(counts, sort_keys=True))
        if counts["not_ready"] or counts["conflicts"]:
            raise CommandError("Some settings could not produce a ready result; no delivery was attempted.")
