"""Settings and confirmation history; credentials stay in Django's auth tables."""

from datetime import timedelta
from uuid import uuid4
from django.conf import settings
from django.db import models
from django.utils import timezone


def preview_expiration():
    return timezone.now() + timedelta(minutes=15)


class Strategy(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="screening_strategies")
    name = models.CharField(max_length=80)
    config = models.JSONField()
    revision = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at", "id"]
        constraints = [models.CheckConstraint(condition=models.Q(revision__gte=1), name="strategy_revision_positive")]


class SettingPreview(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="settings_previews")
    strategy = models.ForeignKey(Strategy, on_delete=models.PROTECT, null=True, related_name="previews")
    expected_revision = models.PositiveIntegerField(default=0)
    name = models.CharField(max_length=80)
    config = models.JSONField()
    config_digest = models.CharField(max_length=64)
    result = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(default=preview_expiration, db_index=True)
    consumed_at = models.DateTimeField(null=True)
    confirmed_strategy = models.ForeignKey(Strategy, on_delete=models.PROTECT, null=True, related_name="+")


class StrategyRevision(models.Model):
    strategy = models.ForeignKey(Strategy, on_delete=models.PROTECT, related_name="history")
    revision = models.PositiveIntegerField()
    name = models.CharField(max_length=80)
    config = models.JSONField()
    preview = models.OneToOneField(SettingPreview, on_delete=models.PROTECT, related_name="confirmed_revision")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["revision"]
        constraints = [models.UniqueConstraint(fields=["strategy", "revision"], name="unique_strategy_revision"),
                       models.CheckConstraint(condition=models.Q(revision__gte=1), name="history_revision_positive")]


class ScreeningRun(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    revision = models.ForeignKey(StrategyRevision, on_delete=models.PROTECT, related_name="runs")
    run_day = models.DateField()
    config_digest = models.CharField(max_length=64)
    result_digest = models.CharField(max_length=64)
    source_snapshot_id = models.CharField(max_length=512, blank=True)
    status = models.CharField(max_length=24, choices=[("complete", "已完成"), ("incomplete", "等待確認"),
                                                     ("data_unavailable", "資料未就緒")])
    trigger = models.CharField(max_length=12, choices=[("manual", "本人更新"), ("batch", "批次執行")])
    build_ref = models.CharField(max_length=64)
    result = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "id"]
        constraints = [models.UniqueConstraint(fields=["revision", "run_day", "result_digest"],
                                               name="unique_screening_run_result")]


class ScreenerPreset(models.Model):
    """Owner-private saved quick-screener filters and chart workspace preferences."""

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="screener_presets")
    market = models.CharField(max_length=3, choices=[("ALL", "台美共用"), ("TW", "台股"), ("US", "美股")])
    name = models.CharField(max_length=80)
    config = models.JSONField()
    is_default = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_default", "-updated_at", "id"]
        constraints = [
            models.UniqueConstraint(fields=["owner", "market", "name"], name="unique_owner_market_preset_name"),
        ]


class Watchlist(models.Model):
    """Owner-private market watchlist for bookmarking and maintaining candidate symbols."""

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="watchlists")
    market = models.CharField(max_length=2, choices=[("TW", "台股"), ("US", "美股")])
    name = models.CharField(max_length=80)
    is_default = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_default", "-updated_at", "id"]
        constraints = [
            models.UniqueConstraint(fields=["owner", "market", "name"], name="unique_owner_market_watchlist_name"),
        ]


class WatchlistItem(models.Model):
    """Saved ticker symbol and optional user memo inside an owner-private Watchlist."""

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    watchlist = models.ForeignKey(Watchlist, on_delete=models.CASCADE, related_name="items")
    symbol = models.CharField(max_length=40)
    note = models.CharField(max_length=240, blank=True, default="")
    added_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-added_at", "symbol", "id"]
        constraints = [
            models.UniqueConstraint(fields=["watchlist", "symbol"], name="unique_watchlist_symbol"),
        ]


# Register provider-specific private models with this app.
from .line_models import LineConnection, LineIdentity, LineLinkIntent, LineLinkReceipt, LineReauthGuard
