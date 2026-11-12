"""Private link evidence and pending requests, never shared screening data."""

from uuid import uuid4
from django.conf import settings
from django.db import models


class LineIdentity(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='line_identities')
    bot_user_id = models.CharField(max_length=33)
    line_user_id = models.CharField(max_length=128)
    verified_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['owner'], condition=models.Q(verified_at__isnull=False, revoked_at__isnull=True), name='unique_active_line_owner'),
            models.UniqueConstraint(fields=['bot_user_id', 'line_user_id'], condition=models.Q(verified_at__isnull=False, revoked_at__isnull=True), name='unique_active_line_user'),
        ]


class LineLinkIntent(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='line_link_intents')
    bot_user_id = models.CharField(max_length=33)
    kind = models.CharField(max_length=8, choices=[('user', '個人'), ('group', '群組')])
    identity = models.ForeignKey(LineIdentity, on_delete=models.PROTECT, null=True, blank=True, related_name='intents')
    code_digest = models.CharField(max_length=64, unique=True)
    state = models.CharField(max_length=12, default='pending', choices=[('pending', '等待LINE回傳'), ('claimed', '待本人確認'), ('cancelled', '已取消'), ('confirmed', '已確認')])
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    claimed_at = models.DateTimeField(null=True, blank=True)
    claimed_actor_id = models.CharField(max_length=128, blank=True, default='')
    claimed_target_id = models.CharField(max_length=128, blank=True, default='')

    class Meta:
        ordering = ['-created_at', 'id']
        indexes = [models.Index(fields=['owner', 'created_at'], name='line_intent_owner_created')]
        constraints = [
            models.CheckConstraint(condition=(models.Q(kind='user', identity__isnull=True) | models.Q(kind='group', identity__isnull=False)), name='line_intent_kind_identity'),
            models.CheckConstraint(condition=(
                models.Q(state='pending', claimed_at__isnull=True, claimed_actor_id='', claimed_target_id='')
                | (models.Q(state__in=['claimed', 'confirmed'], claimed_at__isnull=False) & ~models.Q(claimed_actor_id='') & ~models.Q(claimed_target_id=''))
                | (models.Q(state='cancelled') & (
                    models.Q(claimed_at__isnull=True, claimed_actor_id='', claimed_target_id='')
                    | (models.Q(claimed_at__isnull=False) & ~models.Q(claimed_actor_id='') & ~models.Q(claimed_target_id=''))))
            ), name='line_intent_claim_state'),
        ]


class LineLinkReceipt(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    bot_user_id = models.CharField(max_length=33)
    event_id = models.CharField(max_length=128)
    fingerprint = models.CharField(max_length=64)
    intent = models.OneToOneField(LineLinkIntent, on_delete=models.PROTECT, related_name='receipt')
    event_timestamp_ms = models.PositiveBigIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['bot_user_id', 'event_id'], name='unique_line_binding_event')]


class LineConnection(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='line_connections')
    identity = models.ForeignKey(LineIdentity, on_delete=models.PROTECT, related_name='connections')
    bot_user_id = models.CharField(max_length=33)
    kind = models.CharField(max_length=8, choices=[('user', '個人'), ('group', '群組')])
    target_id = models.CharField(max_length=128)
    confirmed_intent = models.OneToOneField(LineLinkIntent, on_delete=models.PROTECT, related_name='connection')
    created_at = models.DateTimeField(auto_now_add=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['created_at', 'id']
        constraints = [
            models.UniqueConstraint(fields=['owner', 'kind'], condition=models.Q(revoked_at__isnull=True), name='unique_active_line_connection'),
            models.CheckConstraint(condition=models.Q(kind__in=['user', 'group']), name='line_connection_kind'),
        ]


class LineReauthGuard(models.Model):
    owner = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, primary_key=True, related_name='line_reauth_guard')
    failed_attempts = models.PositiveIntegerField(default=0)
    window_started_at = models.DateTimeField(null=True, blank=True)
    locked_until = models.DateTimeField(null=True, blank=True)
