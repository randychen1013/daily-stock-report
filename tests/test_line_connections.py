"""Fresh owner reauthentication confirms private evidence or revokes it."""

import base64
from dataclasses import FrozenInstanceError, asdict
from datetime import datetime, timedelta, timezone as dt_timezone
import hmac
import json
import sqlite3
from uuid import uuid4

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, OperationalError, transaction
from django.db.models.query import QuerySet
from django.http import Http404
from django.utils import timezone

from daily_stock_report.integrations.line import binding_message
from daily_stock_report.webapp.models import LineConnection, LineReauthGuard, LineIdentity, LineLinkIntent, LineLinkReceipt
from daily_stock_report.webapp.line_connection_services import (
    confirm_line_link_intent, list_line_connections, revoke_line_connection,
)
from daily_stock_report.webapp.line_services import create_line_link_intent, receive_line_binding_webhook
from daily_stock_report.webapp.services import ServiceConflict


pytestmark = pytest.mark.django_db
SECRET = "dummy-connection-secret-local-tests-only"
BOT = "U" + "0" * 32
OTHER_BOT = "U" + "1" * 32
ACTOR = "synthetic_private_connection_actor_001"
GROUP = "synthetic_private_connection_group_001"
PASSWORD = "local-member-current-password"


@pytest.fixture(autouse=True)
def line_configuration(settings):
    settings.LINE_CHANNEL_SECRET = SECRET
    settings.LINE_BOT_USER_ID = BOT


@pytest.fixture
def members():
    users = get_user_model()
    return (users.objects.create_user("connection-owner", password=PASSWORD),
            users.objects.create_user("connection-friend", password=PASSWORD))


@pytest.fixture
def clock(monkeypatch):
    current = {"now": datetime(2026, 11, 13, 12, 0, tzinfo=dt_timezone.utc)}
    monkeypatch.setattr("daily_stock_report.webapp.line_connection_services.timezone.now", lambda: current["now"])
    return current


def claimed(owner, *, kind="user", actor=ACTOR, target=GROUP):
    ticket = create_line_link_intent(owner, kind=kind)
    source = {"type": kind, "userId": actor}
    if kind == "group":
        source["groupId"] = target
    event = {"type": "message", "mode": "active", "webhookEventId": "connection_event_" + uuid4().hex,
             "timestamp": 123, "deliveryContext": {"isRedelivery": False}, "source": source,
             "message": {"type": "text", "text": binding_message(ticket.code)}}
    body = json.dumps({"destination": BOT, "events": [event]}, ensure_ascii=False).encode("utf-8")
    signature = base64.b64encode(hmac.digest(SECRET.encode(), body, "sha256")).decode("ascii")
    assert receive_line_binding_webhook(body, signature).claimed == 1
    return ticket


def connected(owner, *, kind="user", actor=ACTOR, target=GROUP):
    ticket = claimed(owner, kind=kind, actor=actor, target=target)
    state = confirm_line_link_intent(owner, ticket.intent_id, password=PASSWORD)
    return ticket, LineConnection.objects.get(pk=state.connection_id)


def assert_conflict(code, action):
    with pytest.raises(ServiceConflict) as caught:
        action()
    assert caught.value.code == code
    return caught.value


def private_counts():
    return tuple(model.objects.count() for model in (LineIdentity, LineConnection, LineLinkReceipt))


def test_connection_and_reauth_models_are_exported():
    assert LineConnection._meta.model_name == "lineconnection"
    assert LineReauthGuard._meta.model_name == "linereauthguard"


def test_given_user_claim_and_current_password_when_confirming_then_identity_connection_and_intent_are_saved(members, clock):
    owner, _ = members
    ticket = claimed(owner)
    assert LineIdentity.objects.count() == LineConnection.objects.count() == 0
    state = confirm_line_link_intent(owner, ticket.intent_id, password=PASSWORD)
    connection = LineConnection.objects.get(pk=state.connection_id)
    identity = LineIdentity.objects.get()
    assert connection.owner_id == identity.owner_id == owner.pk
    assert connection.kind == "user" and connection.target_id == identity.line_user_id == ACTOR
    assert connection.bot_user_id == identity.bot_user_id == BOT
    assert connection.identity_id == identity.pk and connection.confirmed_intent_id == ticket.intent_id
    assert identity.verified_at == clock["now"] and identity.revoked_at is None
    assert LineLinkIntent.objects.get(pk=ticket.intent_id).state == "confirmed"
    assert state.state == "active" and state.revoked_at is None and LineLinkReceipt.objects.count() == 1
    assert set(asdict(state)) == {"connection_id", "kind", "state", "target_suffix", "created_at", "revoked_at"}
    assert state.target_suffix.endswith(ACTOR[-6:])
    for private in (ACTOR, GROUP, SECRET, ticket.code, PASSWORD):
        assert private not in repr(state) and private not in repr(connection) and private not in repr(identity)
    with pytest.raises(FrozenInstanceError):
        state.state = "revoked"


def test_given_group_claim_when_confirming_then_existing_personal_identity_is_reused(members):
    owner, _ = members
    _, personal = connected(owner)
    ticket, group = connected(owner, kind="group")
    assert group.kind == "group" and group.target_id == GROUP
    assert group.identity_id == personal.identity_id and LineIdentity.objects.count() == 1
    assert LineLinkIntent.objects.get(pk=ticket.intent_id).state == "confirmed"
    assert LineConnection.objects.filter(revoked_at__isnull=True).count() == 2


@pytest.mark.parametrize("privileged", [False, True])
@pytest.mark.parametrize("operation", ["confirm", "revoke"])
def test_given_another_members_private_record_when_operating_then_staff_has_no_owner_override(members, privileged, operation, monkeypatch):
    owner, friend = members
    if operation == "confirm":
        ticket = claimed(owner)
        action = lambda: confirm_line_link_intent(friend, ticket.intent_id, password=PASSWORD)
    else:
        _, connection = connected(owner)
        action = lambda: revoke_line_connection(friend, connection.pk, password=PASSWORD)
    friend.is_staff = friend.is_superuser = privileged
    friend.save(update_fields=["is_staff", "is_superuser"])

    def forbidden(*args, **kwargs):
        pytest.fail("Another member must be rejected before checking a password")

    monkeypatch.setattr(get_user_model(), "check_password", forbidden)
    before = private_counts()
    with pytest.raises(PermissionDenied):
        action()
    assert private_counts() == before
    assert list_line_connections(friend) == ()


@pytest.mark.parametrize("operation", ["confirm", "revoke", "list"])
@pytest.mark.parametrize("reader", ["anonymous", "inactive"])
def test_given_stale_or_anonymous_member_when_operating_then_fresh_active_membership_is_required(members, operation, reader):
    owner, _ = members
    ticket, connection = connected(owner)
    if reader == "anonymous":
        user = AnonymousUser()
    else:
        user = owner
        get_user_model().objects.filter(pk=owner.pk).update(is_active=False)
        assert owner.is_active is True
    actions = {"confirm": lambda: confirm_line_link_intent(user, ticket.intent_id, password=PASSWORD),
               "revoke": lambda: revoke_line_connection(user, connection.pk, password=PASSWORD),
               "list": lambda: list_line_connections(user)}
    before = private_counts()
    with pytest.raises(PermissionDenied):
        actions[operation]()
    assert private_counts() == before


@pytest.mark.parametrize("identifier", [None, "not-a-uuid", uuid4()])
@pytest.mark.parametrize("operation", ["confirm", "revoke"])
def test_given_invalid_identifier_when_operating_then_safe_not_found(members, identifier, operation):
    action = confirm_line_link_intent if operation == "confirm" else revoke_line_connection
    with pytest.raises(Http404):
        action(members[0], identifier, password=PASSWORD)


@pytest.mark.parametrize("state,code", [("pending", "line_intent_not_claimed"), ("cancelled", "line_intent_not_claimed"),
                                       ("expired", "line_intent_expired"), ("confirmed", "line_intent_confirmed")])
def test_given_unconfirmable_request_when_confirming_then_no_new_connection_or_identity(members, clock, state, code):
    owner, _ = members
    if state == "pending":
        ticket = create_line_link_intent(owner, kind="user")
    else:
        ticket = claimed(owner)
        if state == "cancelled":
            LineLinkIntent.objects.filter(pk=ticket.intent_id).update(state="cancelled")
        elif state == "expired":
            clock["now"] = ticket.expires_at
        else:
            confirm_line_link_intent(owner, ticket.intent_id, password=PASSWORD)
    before = private_counts()
    assert_conflict(code, lambda: confirm_line_link_intent(owner, ticket.intent_id, password=PASSWORD))
    assert private_counts() == before


@pytest.mark.parametrize("offset,allowed", [(timedelta(microseconds=-1), True), (timedelta(0), False)])
def test_given_claim_expiry_boundary_when_confirming_then_server_time_is_checked_exactly(members, clock, offset, allowed):
    ticket = claimed(members[0])
    clock["now"] = ticket.expires_at + offset
    action = lambda: confirm_line_link_intent(members[0], ticket.intent_id, password=PASSWORD)
    if allowed:
        assert action().state == "active"
    else:
        assert_conflict("line_intent_expired", action)
        assert LineConnection.objects.count() == LineIdentity.objects.count() == 0


def test_given_password_verification_crosses_expiry_when_confirming_then_correct_password_does_not_extend_ttl(members, clock, monkeypatch):
    owner, _ = members
    ticket = claimed(owner)
    clock["now"] = ticket.expires_at - timedelta(microseconds=1)
    original = get_user_model().check_password

    def slow_check(user, raw_password):
        matched = original(user, raw_password)
        clock["now"] = ticket.expires_at
        return matched

    monkeypatch.setattr(get_user_model(), "check_password", slow_check)
    assert_conflict("line_intent_expired", lambda: confirm_line_link_intent(owner, ticket.intent_id, password=PASSWORD))
    assert LineConnection.objects.count() == LineIdentity.objects.count() == 0
    assert LineLinkIntent.objects.get(pk=ticket.intent_id).state == "claimed"


@pytest.mark.parametrize("operation", ["confirm", "revoke"])
def test_given_caller_owned_transaction_when_reauthenticating_then_nested_write_is_refused_to_preserve_failure_durability(members, operation):
    owner, _ = members
    if operation == "confirm":
        ticket = claimed(owner)
        action = lambda: confirm_line_link_intent(owner, ticket.intent_id, password="wrong")
    else:
        _, connection = connected(owner)
        action = lambda: revoke_line_connection(owner, connection.pk, password="wrong")
    before = private_counts()
    before_guards = list(LineReauthGuard.objects.values())
    with transaction.atomic():
        with pytest.raises(RuntimeError):
            action()
    assert private_counts() == before
    assert list(LineReauthGuard.objects.values()) == before_guards
    if operation == "confirm":
        assert LineLinkIntent.objects.get(pk=ticket.intent_id).state == "claimed"
    else:
        assert LineConnection.objects.get(pk=connection.pk).revoked_at is None


@pytest.mark.parametrize("change", ["missing", "hash", "hash_format", "receipt_bot", "event_id", "timestamp", "actor", "target", "code_digest"])
def test_given_corrupted_receipt_or_candidate_when_confirming_then_saved_proof_is_recomputed(members, change):
    owner, _ = members
    ticket = claimed(owner)
    receipt = LineLinkReceipt.objects.get(intent_id=ticket.intent_id)
    if change == "missing":
        receipt.delete()
    elif change in ("hash", "hash_format", "receipt_bot", "event_id", "timestamp"):
        field, value = {"hash": ("fingerprint", "0" * 64), "hash_format": ("fingerprint", "INVALID"),
                        "receipt_bot": ("bot_user_id", OTHER_BOT), "event_id": ("event_id", "altered_event"),
                        "timestamp": ("event_timestamp_ms", 999)}[change]
        LineLinkReceipt.objects.filter(pk=receipt.pk).update(**{field: value})
    else:
        field = {"actor": "claimed_actor_id", "target": "claimed_target_id", "code_digest": "code_digest"}[change]
        LineLinkIntent.objects.filter(pk=ticket.intent_id).update(**{field: "f" * 64 if change == "code_digest" else "altered_private_id"})
    assert_conflict("line_proof_invalid", lambda: confirm_line_link_intent(owner, ticket.intent_id, password=PASSWORD))
    assert LineConnection.objects.count() == LineIdentity.objects.count() == 0
    assert LineLinkIntent.objects.get(pk=ticket.intent_id).state == "claimed"


def test_given_configured_bot_changed_when_confirming_then_old_candidate_is_not_reinterpreted(members, settings):
    ticket = claimed(members[0])
    settings.LINE_BOT_USER_ID = OTHER_BOT
    assert_conflict("line_proof_invalid", lambda: confirm_line_link_intent(members[0], ticket.intent_id, password=PASSWORD))
    assert LineConnection.objects.count() == LineIdentity.objects.count() == 0


@pytest.mark.parametrize("field", ["LINE_CHANNEL_SECRET", "LINE_BOT_USER_ID"])
def test_given_disabled_configuration_when_confirming_then_it_cannot_activate_a_link(members, settings, field):
    ticket = claimed(members[0])
    setattr(settings, field, None)
    assert_conflict("line_not_configured", lambda: confirm_line_link_intent(members[0], ticket.intent_id, password=PASSWORD))
    assert LineConnection.objects.count() == LineIdentity.objects.count() == 0


@pytest.mark.parametrize("change", ["revoked", "unverified", "owner", "bot", "actor"])
def test_given_captured_group_identity_changes_when_confirming_then_evidence_is_checked_again(members, change):
    owner, friend = members
    _, personal = connected(owner)
    ticket = claimed(owner, kind="group")
    field, value = {"revoked": ("revoked_at", timezone.now()), "unverified": ("verified_at", None),
                    "owner": ("owner", friend), "bot": ("bot_user_id", OTHER_BOT),
                    "actor": ("line_user_id", "changed_identity_actor")}[change]
    LineIdentity.objects.filter(pk=personal.identity_id).update(**{field: value})
    assert_conflict("line_proof_invalid", lambda: confirm_line_link_intent(owner, ticket.intent_id, password=PASSWORD))
    assert LineConnection.objects.count() == 1 and LineLinkIntent.objects.get(pk=ticket.intent_id).state == "claimed"


@pytest.mark.parametrize("password", [None, True, b"password", "", "X" * 1025])
def test_given_invalid_password_input_when_confirming_then_it_counts_as_failed_reauthentication(members, password):
    owner, _ = members
    ticket = claimed(owner)
    assert_conflict("line_password_invalid", lambda: confirm_line_link_intent(owner, ticket.intent_id, password=password))
    assert LineReauthGuard.objects.get(owner=owner).failed_attempts == 1
    assert LineIdentity.objects.count() == LineConnection.objects.count() == 0


def test_given_unusable_password_when_confirming_then_reauth_failure_is_durable(members):
    owner, _ = members
    ticket = claimed(owner)
    owner.set_unusable_password()
    owner.save(update_fields=["password"])
    assert_conflict("line_password_invalid", lambda: confirm_line_link_intent(owner, ticket.intent_id, password=PASSWORD))
    assert LineReauthGuard.objects.get(owner=owner).failed_attempts == 1


def test_given_password_changed_in_database_when_confirming_then_stale_user_object_is_not_trusted(members):
    owner, _ = members
    ticket = claimed(owner)
    fresh = get_user_model().objects.get(pk=owner.pk)
    fresh.set_password("new-current-local-password")
    fresh.save(update_fields=["password"])
    assert owner.check_password(PASSWORD) is True
    assert_conflict("line_password_invalid", lambda: confirm_line_link_intent(owner, ticket.intent_id, password=PASSWORD))
    assert confirm_line_link_intent(owner, ticket.intent_id, password="new-current-local-password").state == "active"
    guard = LineReauthGuard.objects.get(owner=owner)
    assert guard.failed_attempts == 0 and guard.locked_until is None


def test_given_wrong_password_errors_when_confirming_then_counter_commits_across_requests_and_intents(members):
    owner, _ = members
    first = claimed(owner)
    assert_conflict("line_password_invalid", lambda: confirm_line_link_intent(owner, first.intent_id, password="wrong-first"))
    assert LineReauthGuard.objects.get(owner=owner).failed_attempts == 1
    second = claimed(owner, actor="new_private_actor")
    fresh_owner = get_user_model().objects.get(pk=owner.pk)
    assert_conflict("line_password_invalid", lambda: confirm_line_link_intent(fresh_owner, second.intent_id, password="wrong-second"))
    guard = LineReauthGuard.objects.get(owner=owner)
    assert guard.failed_attempts == 2 and guard.locked_until is None
    assert "wrong-first" not in str(LineReauthGuard.objects.values().get(owner=owner))
    assert LineConnection.objects.count() == LineIdentity.objects.count() == 0


def test_given_shared_reauth_failures_when_confirming_and_revoking_then_fifth_failure_locks_both_operations(members, clock):
    owner, _ = members
    _, personal = connected(owner)
    group = claimed(owner, kind="group")
    for number in range(1, 6):
        action = (lambda: confirm_line_link_intent(owner, group.intent_id, password="wrong")) if number % 2 else (
            lambda: revoke_line_connection(owner, personal.pk, password="wrong"))
        assert_conflict("line_password_invalid" if number < 5 else "line_reauth_limited", action)
        assert LineReauthGuard.objects.get(owner=owner).failed_attempts == number
    guard = LineReauthGuard.objects.get(owner=owner)
    assert guard.locked_until == clock["now"] + timedelta(minutes=15)
    assert_conflict("line_reauth_limited", lambda: revoke_line_connection(owner, personal.pk, password=PASSWORD))
    assert_conflict("line_reauth_limited", lambda: confirm_line_link_intent(owner, group.intent_id, password=PASSWORD))
    assert LineConnection.objects.get(pk=personal.pk).revoked_at is None
    assert LineLinkIntent.objects.get(pk=group.intent_id).state == "claimed"


def test_given_lock_active_when_retried_then_lock_is_not_extended_and_exact_unlock_allows_current_password(members, clock):
    owner, _ = members
    _, connection = connected(owner)
    for number in range(5):
        assert_conflict("line_password_invalid" if number < 4 else "line_reauth_limited",
                        lambda: revoke_line_connection(owner, connection.pk, password="wrong"))
    locked_until = LineReauthGuard.objects.get(owner=owner).locked_until
    clock["now"] = locked_until - timedelta(microseconds=1)
    assert_conflict("line_reauth_limited", lambda: revoke_line_connection(owner, connection.pk, password=PASSWORD))
    assert LineReauthGuard.objects.get(owner=owner).locked_until == locked_until
    clock["now"] = locked_until
    assert revoke_line_connection(owner, connection.pk, password=PASSWORD).state == "revoked"
    guard = LineReauthGuard.objects.get(owner=owner)
    assert guard.failed_attempts == 0 and guard.locked_until is None


def test_given_failure_window_exactly_fifteen_minutes_old_when_wrong_password_reappears_then_count_restarts(members, clock):
    owner, _ = members
    _, connection = connected(owner)
    assert_conflict("line_password_invalid", lambda: revoke_line_connection(owner, connection.pk, password="wrong"))
    started = LineReauthGuard.objects.get(owner=owner).window_started_at
    clock["now"] = started + timedelta(minutes=15)
    assert_conflict("line_password_invalid", lambda: revoke_line_connection(owner, connection.pk, password="wrong"))
    guard = LineReauthGuard.objects.get(owner=owner)
    assert guard.failed_attempts == 1 and guard.window_started_at == clock["now"]


def test_given_success_after_failed_password_when_confirming_then_failed_counter_resets(members):
    owner, _ = members
    ticket = claimed(owner)
    assert_conflict("line_password_invalid", lambda: confirm_line_link_intent(owner, ticket.intent_id, password="wrong"))
    confirm_line_link_intent(owner, ticket.intent_id, password=PASSWORD)
    guard = LineReauthGuard.objects.get(owner=owner)
    assert guard.failed_attempts == 0 and guard.locked_until is None


@pytest.mark.parametrize("kind", ["user", "group"])
def test_given_existing_active_connection_when_confirming_another_then_no_implicit_relink(members, kind):
    owner, _ = members
    connected(owner)
    if kind == "group":
        connected(owner, kind="group")
    ticket = claimed(owner, kind=kind, actor=ACTOR if kind == "group" else "different_personal_actor", target="different_group")
    before = private_counts()
    assert_conflict("line_already_connected", lambda: confirm_line_link_intent(owner, ticket.intent_id, password=PASSWORD))
    assert private_counts() == before and LineLinkIntent.objects.get(pk=ticket.intent_id).state == "claimed"


def test_given_active_identity_without_connection_when_confirming_then_identity_is_not_silently_replaced(members):
    owner, _ = members
    original = LineIdentity.objects.create(owner=owner, bot_user_id=BOT, line_user_id=ACTOR, verified_at=timezone.now())
    ticket = claimed(owner, actor="different_personal_actor")
    assert_conflict("line_already_connected", lambda: confirm_line_link_intent(owner, ticket.intent_id, password=PASSWORD))
    assert LineIdentity.objects.get().pk == original.pk and LineConnection.objects.count() == 0


def test_given_line_identity_already_owned_elsewhere_when_confirming_then_owner_information_is_not_exposed(members):
    owner, friend = members
    identity = LineIdentity.objects.create(owner=friend, bot_user_id=BOT, line_user_id=ACTOR, verified_at=timezone.now())
    ticket = claimed(owner)
    error = assert_conflict("line_identity_unavailable", lambda: confirm_line_link_intent(owner, ticket.intent_id, password=PASSWORD))
    assert ACTOR not in str(error) and friend.username not in str(error)
    assert LineIdentity.objects.get().pk == identity.pk and LineConnection.objects.count() == 0


def test_given_group_revocation_when_password_is_current_then_personal_identity_and_user_intent_stay_active(members, clock):
    owner, _ = members
    _, personal = connected(owner)
    _, group = connected(owner, kind="group")
    pending_user = create_line_link_intent(owner, kind="user")
    pending_group = create_line_link_intent(owner, kind="group")
    state = revoke_line_connection(owner, group.pk, password=PASSWORD)
    assert state.state == "revoked" and state.revoked_at == clock["now"]
    personal.refresh_from_db()
    identity = LineIdentity.objects.get(pk=personal.identity_id)
    assert personal.revoked_at is None and identity.revoked_at is None
    assert LineLinkIntent.objects.get(pk=pending_group.intent_id).state == "cancelled"
    assert LineLinkIntent.objects.get(pk=pending_user.intent_id).state == "pending"
    assert LineLinkReceipt.objects.count() == 2


def test_given_user_revocation_when_password_is_current_then_identity_groups_and_pending_requests_revoke_atomically(members, clock):
    owner, friend = members
    _, personal = connected(owner)
    _, group = connected(owner, kind="group")
    _, other = connected(friend, actor="friend_private_actor")
    pending_user = create_line_link_intent(owner, kind="user")
    pending_group = create_line_link_intent(owner, kind="group")
    state = revoke_line_connection(owner, personal.pk, password=PASSWORD)
    assert state.state == "revoked"
    personal.refresh_from_db(); group.refresh_from_db(); other.refresh_from_db()
    assert personal.revoked_at == group.revoked_at == clock["now"] and other.revoked_at is None
    assert LineIdentity.objects.get(pk=personal.identity_id).revoked_at == clock["now"]
    assert LineLinkIntent.objects.get(pk=pending_user.intent_id).state == "cancelled"
    assert LineLinkIntent.objects.get(pk=pending_group.intent_id).state == "cancelled"
    assert LineLinkReceipt.objects.count() == 3


def test_given_revoked_connection_when_repeating_revocation_then_state_is_idempotent_but_password_is_still_required(members):
    owner, _ = members
    _, connection = connected(owner)
    first = revoke_line_connection(owner, connection.pk, password=PASSWORD)
    assert_conflict("line_password_invalid", lambda: revoke_line_connection(owner, connection.pk, password="wrong"))
    second = revoke_line_connection(owner, connection.pk, password=PASSWORD)
    assert first == second and LineReauthGuard.objects.get(owner=owner).failed_attempts == 0


def test_given_disabled_channel_when_listing_and_revoking_then_owner_can_still_remove_existing_link(members, settings):
    owner, friend = members
    _, connection = connected(owner)
    settings.LINE_CHANNEL_SECRET = settings.LINE_BOT_USER_ID = None
    listed = list_line_connections(owner)
    assert isinstance(listed, tuple) and len(listed) == 1 and listed[0].connection_id == connection.pk
    assert list_line_connections(friend) == ()
    assert revoke_line_connection(owner, connection.pk, password=PASSWORD).state == "revoked"


def test_given_active_and_revoked_connections_when_listing_then_only_owners_ordered_private_states_are_returned(members):
    owner, friend = members
    _, personal = connected(owner)
    _, group = connected(owner, kind="group")
    revoke_line_connection(owner, group.pk, password=PASSWORD)
    connected(friend, actor="friend_private_actor")
    states = list_line_connections(owner)
    expected_ids = list(LineConnection.objects.filter(owner=owner).order_by("created_at", "id").values_list("pk", flat=True))
    assert [state.connection_id for state in states] == expected_ids
    assert {state.state for state in states} == {"active", "revoked"}
    assert {state.connection_id for state in states} == {personal.pk, group.pk}
    assert all(set(asdict(state)) == {"connection_id", "kind", "state", "target_suffix", "created_at", "revoked_at"} for state in states)
    assert all(ACTOR not in repr(state) and GROUP not in repr(state) for state in states)


def test_given_explicit_revocation_when_fresh_personal_claim_is_confirmed_then_new_identity_can_be_created(members):
    owner, _ = members
    _, old = connected(owner)
    revoke_line_connection(owner, old.pk, password=PASSWORD)
    _, new = connected(owner, actor="replacement_private_actor")
    old.refresh_from_db()
    assert old.revoked_at is not None and new.revoked_at is None and new.identity_id != old.identity_id
    assert LineIdentity.objects.filter(owner=owner, revoked_at__isnull=True, verified_at__isnull=False).count() == 1


def test_given_connection_insert_failure_when_confirming_then_new_identity_and_confirmed_state_roll_back(members, monkeypatch):
    owner, _ = members
    ticket = claimed(owner)

    def fail(*args, **kwargs):
        raise IntegrityError("synthetic connection write failure")

    monkeypatch.setattr(LineConnection, "save", fail)
    assert_conflict("line_concurrent_update", lambda: confirm_line_link_intent(owner, ticket.intent_id, password=PASSWORD))
    assert LineIdentity.objects.count() == LineConnection.objects.count() == 0
    assert LineLinkIntent.objects.get(pk=ticket.intent_id).state == "claimed" and LineLinkReceipt.objects.count() == 1


@pytest.mark.parametrize("sqlite_code", [sqlite3.SQLITE_BUSY_SNAPSHOT, sqlite3.SQLITE_LOCKED_SHAREDCACHE])
@pytest.mark.parametrize("operation", ["confirm", "revoke"])
def test_given_extended_sqlite_contention_after_partial_work_when_operating_then_controlled_error_rolls_every_change_back(
        members, monkeypatch, sqlite_code, operation):
    owner, _ = members

    def busy():
        cause = sqlite3.OperationalError("synthetic private database failure")
        cause.sqlite_errorcode = sqlite_code
        raise OperationalError("synthetic contention") from cause

    if operation == "confirm":
        ticket = claimed(owner)

        def fail_save(*args, **kwargs):
            busy()

        monkeypatch.setattr(LineConnection, "save", fail_save)
        action = lambda: confirm_line_link_intent(owner, ticket.intent_id, password=PASSWORD)
    else:
        _, personal = connected(owner)
        _, group = connected(owner, kind="group")
        pending = create_line_link_intent(owner, kind="user")
        original_update = QuerySet.update

        def fail_identity_revocation(query, **fields):
            if query.model is LineIdentity and fields.get("revoked_at") is not None:
                busy()
            return original_update(query, **fields)

        monkeypatch.setattr(QuerySet, "update", fail_identity_revocation)
        action = lambda: revoke_line_connection(owner, personal.pk, password=PASSWORD)
    before = private_counts()
    error = assert_conflict("line_concurrent_update", action)
    assert "private database" not in str(error) and private_counts() == before
    if operation == "confirm":
        assert LineIdentity.objects.count() == LineConnection.objects.count() == 0
        assert LineLinkIntent.objects.get(pk=ticket.intent_id).state == "claimed"
    else:
        personal.refresh_from_db(); group.refresh_from_db()
        assert personal.revoked_at is None and group.revoked_at is None
        assert LineIdentity.objects.get(pk=personal.identity_id).revoked_at is None
        assert LineLinkIntent.objects.get(pk=pending.intent_id).state == "pending"


def test_given_invalid_connection_kind_or_missing_identity_when_bypassing_service_then_db_constraints_hold(members):
    _, connection = connected(members[0])
    for fields in ({"kind": "room"}, {"identity": None}):
        with pytest.raises(IntegrityError), transaction.atomic():
            LineConnection.objects.filter(pk=connection.pk).update(**fields)
    connection.refresh_from_db()
    assert connection.kind == "user" and connection.identity_id is not None


def test_given_second_active_connection_same_kind_when_bypassing_service_then_database_enforces_uniqueness(members):
    owner, _ = members
    _, connection = connected(owner)
    other = create_line_link_intent(owner, kind="user")
    with pytest.raises(IntegrityError), transaction.atomic():
        LineConnection.objects.create(owner=owner, identity_id=connection.identity_id, bot_user_id=BOT,
                                      kind="user", target_id="other_target", confirmed_intent_id=other.intent_id)
