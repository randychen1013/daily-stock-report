"""Owner-private screener presets and personal watchlists; credentials stay in Django auth tables."""

from datetime import timedelta
from uuid import uuid4

from django.conf import settings
from django.db import models
from django.utils import timezone


def preview_expiration():
    """Retained for historical migration 0001_initial replay."""
    return timezone.now() + timedelta(minutes=15)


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


class MomentumProfile(models.Model):
    """Owner-selected current rules, split by market and use case."""

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    market = models.CharField(max_length=2)
    profile = models.CharField(max_length=8)
    settings = models.JSONField()
    revision = models.PositiveIntegerField(default=1)
    effective_after = models.DateField(null=True)
    recording = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("owner", "market", "profile"), name="unique_momentum_profile"),
        ]


class MomentumDay(models.Model):
    """Signals evaluated on the day. Revision and parameters survive profile edits."""

    profile = models.ForeignKey(MomentumProfile, on_delete=models.CASCADE)
    revision = models.PositiveIntegerField()
    as_of = models.DateField()
    # For pre-migration rows, the migration itself proves availability by this time.
    confirmed_at = models.DateTimeField(default=timezone.now, editable=False)
    snapshot_id = models.CharField(max_length=200)
    settings = models.JSONField()
    signals = models.JSONField()
    coverage_gap = models.BooleanField()
    evaluated = models.BooleanField(default=False)

    class Meta:
        ordering = ("-as_of", "-revision")
        constraints = [
            models.UniqueConstraint(fields=("profile", "revision", "as_of"), name="unique_momentum_day"),
        ]
        indexes = [models.Index(fields=("profile", "evaluated", "as_of"), name="momentum_pending_idx")]
