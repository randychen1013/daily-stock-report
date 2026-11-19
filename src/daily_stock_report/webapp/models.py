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
