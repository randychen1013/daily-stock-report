from django.core.management.base import BaseCommand
from django.utils import timezone
from daily_stock_report.webapp.models import SettingPreview


class Command(BaseCommand):
    help = "Remove expired, unconfirmed drafts; preserve confirmed revision history."

    def handle(self, *args, **options):
        count, _ = SettingPreview.objects.filter(consumed_at__isnull=True, expires_at__lte=timezone.now()).delete()
        self.stdout.write(f"Removed {count} expired draft records.")
