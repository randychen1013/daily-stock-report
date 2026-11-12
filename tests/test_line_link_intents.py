"""Private LINE requests stop at signed candidates, never activate identities."""

import base64
from dataclasses import FrozenInstanceError, asdict
from datetime import datetime, timedelta, timezone as dt_timezone
from hashlib import sha256
import hmac
import json
import re
import sqlite3
from uuid import UUID, uuid4

import pytest
from django.apps import apps
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, OperationalError, transaction
from django.http import Http404
from django.utils import timezone

from daily_stock_report.integrations.line import LineWebhookError, binding_message
from daily_stock_report.webapp.models import LineIdentity, LineLinkIntent, LineLinkReceipt
from daily_stock_report.webapp.line_services import (
    cancel_line_link_intent, create_line_link_intent, get_line_link_intent, receive_line_binding_webhook,
)
from daily_stock_report.webapp.services import ServiceConflict


pytestmark = pytest.mark.django_db
SECRET = "dummy-private-intent-secret-for-local-tests"
BOT = "U" + "0" * 32
OTHER_BOT = "U" + "1" * 32
ACTOR = "synthetic_private_line_actor_001"
GROUP = "synthetic_private_group_target_001"


@pytest.fixture(autouse=True)
def line_config(settings):
    settings.LINE_CHANNEL_SECRET = SECRET
    settings.LINE_BOT_USER_ID = BOT


@pytest.fixture
def members():
    users = get_user_model()
    return users.objects.create_user("line-intent-owner"), users.objects.create_user("line-intent-friend")


@pytest.fixture
def clock(monkeypatch):
    current = {"now": datetime(2026, 11, 13, 12, 0, tzinfo=dt_timezone.utc)}
    monkeypatch.setattr("daily_stock_report.webapp.line_services.timezone.now", lambda: current["now"])
    return current


def seed_verified(owner, *, bot=BOT, actor=ACTOR, **fields):
    return LineIdentity.objects.create(owner=owner, bot_user_id=bot, line_user_id=actor,
                                       verified_at=timezone.now(), **fields)


def binding_event(code, *, kind="user", event_id="intent_event_001", actor=ACTOR, target=GROUP, redelivery=False):
    source = {"type": kind, "userId": actor}
    if kind == "group":
        source["groupId"] = target
    return {"type": "message", "mode": "active", "webhookEventId": event_id, "timestamp": 0,
            "deliveryContext": {"isRedelivery": redelivery}, "source": source,
            "message": {"type": "text", "text": binding_message(code)}}


def signed(events, *, bot=BOT):
    body = json.dumps({"destination": bot, "events": events}, ensure_ascii=False).encode("utf-8")
    signature = base64.b64encode(hmac.digest(SECRET.encode("ascii"), body, "sha256")).decode("ascii")
    return body, signature


def receive(events, *, bot=BOT):
    return receive_line_binding_webhook(*signed(events, bot=bot))


def assert_conflict(code, action):
    with pytest.raises(ServiceConflict) as caught:
        action()
    assert caught.value.code == code
    return caught.value


def counts():
    return tuple(model.objects.count() for model in (LineIdentity, LineLinkIntent, LineLinkReceipt))


def test_line_intent_models_are_registered():
    for model in (LineIdentity, LineLinkIntent, LineLinkReceipt):
        assert apps.get_model(model._meta.app_label, model.__name__) is model


def test_given_active_owner_when_creating_then_code_is_returned_once_with_only_its_hash_saved(members, clock, monkeypatch):
    owner, _ = members
    requested_entropy = []
    code = "A" * 32

    def token(nbytes):
        requested_entropy.append(nbytes)
        return code

    monkeypatch.setattr("daily_stock_report.webapp.line_services.secrets.token_urlsafe", token)
    ticket = create_line_link_intent(owner, kind="user")
    assert requested_entropy == [24] and isinstance(ticket.intent_id, UUID)
    assert ticket.code == code and ticket.message == binding_message(code)
    assert re.fullmatch(r"[A-Za-z0-9_-]{32}", ticket.code)
    assert ticket.expires_at == clock["now"] + timedelta(minutes=15)
    intent = LineLinkIntent.objects.get(pk=ticket.intent_id)
    assert intent.owner_id == owner.pk and intent.kind == "user" and intent.identity_id is None
    assert intent.code_digest == sha256(code.encode("ascii")).hexdigest()
    assert intent.created_at == clock["now"] and intent.expires_at == ticket.expires_at
    assert intent.state == "pending" and intent.claimed_at is None
    stored = str(LineLinkIntent.objects.values().get(pk=intent.pk))
    assert code not in stored and ticket.message not in stored
    state = get_line_link_intent(owner, intent.pk)
    assert set(asdict(state)) == {"intent_id", "kind", "state", "expires_at", "claimed_at", "target_suffix"}
    assert state.state == "pending" and not state.target_suffix
    assert ticket.code not in repr(ticket) and ticket.message not in repr(ticket)
    assert ticket.code not in repr(state) and intent.code_digest not in repr(state)
    with pytest.raises(FrozenInstanceError):
        ticket.code = "Z" * 32
    with pytest.raises(FrozenInstanceError):
        state.state = "claimed"


@pytest.mark.parametrize("privileged", [False, True])
@pytest.mark.parametrize("operation", ["get", "cancel"])
def test_given_another_member_when_managing_private_request_then_staff_has_no_override(members, privileged, operation):
    owner, friend = members
    ticket = create_line_link_intent(owner, kind="user")
    friend.is_staff = friend.is_superuser = privileged
    friend.save(update_fields=["is_staff", "is_superuser"])
    action = get_line_link_intent if operation == "get" else cancel_line_link_intent
    before = counts()
    with pytest.raises(PermissionDenied):
        action(friend, ticket.intent_id)
    assert counts() == before and LineLinkIntent.objects.get(pk=ticket.intent_id).state == "pending"


@pytest.mark.parametrize("operation", ["create", "get", "cancel"])
@pytest.mark.parametrize("reader", ["anonymous", "inactive"])
def test_given_unauthorized_member_when_managing_request_then_fresh_membership_is_required(members, operation, reader):
    owner, _ = members
    ticket = create_line_link_intent(owner, kind="user")
    if reader == "anonymous":
        user = AnonymousUser()
    else:
        user = owner
        get_user_model().objects.filter(pk=owner.pk).update(is_active=False)
        assert owner.is_active is True
    actions = {"create": lambda: create_line_link_intent(user, kind="user"),
               "get": lambda: get_line_link_intent(user, ticket.intent_id),
               "cancel": lambda: cancel_line_link_intent(user, ticket.intent_id)}
    before = counts()
    with pytest.raises(PermissionDenied):
        actions[operation]()
    assert counts() == before


@pytest.mark.parametrize("identifier", ["not-a-uuid", None, uuid4()])
@pytest.mark.parametrize("operation", ["get", "cancel"])
def test_given_invalid_identifier_when_managing_request_then_safe_not_found(members, identifier, operation):
    action = get_line_link_intent if operation == "get" else cancel_line_link_intent
    with pytest.raises(Http404):
        action(members[0], identifier)


@pytest.mark.parametrize("kind", [None, True, "", "room", "USER", 1])
def test_given_invalid_kind_when_creating_then_no_request_is_created(members, kind):
    assert_conflict("invalid_line_kind", lambda: create_line_link_intent(members[0], kind=kind))
    assert LineLinkIntent.objects.count() == 0


@pytest.mark.parametrize("operation", ["create", "receive"])
@pytest.mark.parametrize("field,value", [("LINE_CHANNEL_SECRET", None), ("LINE_BOT_USER_ID", None), ("LINE_CHANNEL_SECRET", "short"), ("LINE_BOT_USER_ID", "invalid-bot")])
def test_given_missing_or_invalid_server_configuration_when_operating_then_no_configuration_is_guessed(
        members, settings, operation, field, value):
    owner, _ = members
    ticket = create_line_link_intent(owner, kind="user")
    setattr(settings, field, value)
    actions = {"create": lambda: create_line_link_intent(owner, kind="user"),
               "receive": lambda: receive([binding_event(ticket.code)])}
    before = counts()
    assert_conflict("line_not_configured", actions[operation])
    assert counts() == before


@pytest.mark.parametrize("operation", ["get", "cancel"])
def test_given_channel_disabled_when_owner_reads_or_cancels_then_existing_private_request_remains_manageable(
        members, settings, operation):
    owner, _ = members
    ticket = create_line_link_intent(owner, kind="user")
    settings.LINE_CHANNEL_SECRET = settings.LINE_BOT_USER_ID = None
    before = counts()
    action = get_line_link_intent if operation == "get" else cancel_line_link_intent
    state = action(owner, ticket.intent_id)
    assert state.state == ("pending" if operation == "get" else "cancelled")
    assert counts() == before


def test_given_pending_owner_request_when_cancelling_twice_then_cancellation_is_idempotent(members):
    owner, _ = members
    ticket = create_line_link_intent(owner, kind="user")
    first = cancel_line_link_intent(owner, ticket.intent_id)
    second = cancel_line_link_intent(owner, ticket.intent_id)
    assert first.state == second.state == "cancelled"
    assert first.intent_id == second.intent_id == ticket.intent_id and counts() == (0, 1, 0)


def test_given_same_kind_replacement_when_creating_then_only_unconfirmed_same_kind_requests_are_cancelled(members):
    owner, _ = members
    seed_verified(owner)
    old = create_line_link_intent(owner, kind="user")
    group = create_line_link_intent(owner, kind="group")
    new = create_line_link_intent(owner, kind="user")
    assert LineLinkIntent.objects.get(pk=old.intent_id).state == "cancelled"
    assert LineLinkIntent.objects.get(pk=group.intent_id).state == "pending"
    assert LineLinkIntent.objects.get(pk=new.intent_id).state == "pending"
    assert old.code != new.code


def test_given_channel_changed_when_same_kind_is_replaced_then_old_bot_nonce_is_also_cancelled(members, settings):
    owner, _ = members
    old = create_line_link_intent(owner, kind="user")
    settings.LINE_BOT_USER_ID = OTHER_BOT
    new = create_line_link_intent(owner, kind="user")
    assert LineLinkIntent.objects.get(pk=old.intent_id).state == "cancelled"
    assert LineLinkIntent.objects.get(pk=new.intent_id).bot_user_id == OTHER_BOT


def test_given_five_requests_in_a_minute_when_requesting_sixth_then_limit_is_per_member_across_kinds(members, clock):
    owner, friend = members
    seed_verified(owner)
    for _ in range(5):
        create_line_link_intent(owner, kind="user")
    before = counts()
    assert_conflict("line_request_limited", lambda: create_line_link_intent(owner, kind="group"))
    assert counts() == before
    assert create_line_link_intent(friend, kind="user").intent_id
    clock["now"] += timedelta(seconds=61)
    assert create_line_link_intent(owner, kind="user").intent_id


@pytest.mark.parametrize("evidence", ["missing", "unverified", "revoked", "other_owner", "other_bot"])
def test_given_no_usable_personal_evidence_when_creating_group_request_then_personal_link_is_required(members, evidence):
    owner, friend = members
    if evidence == "unverified":
        identity = LineIdentity.objects.create(owner=owner, bot_user_id=BOT, line_user_id=ACTOR)
        assert identity.verified_at is None
    elif evidence == "revoked":
        seed_verified(owner, revoked_at=timezone.now())
    elif evidence == "other_owner":
        seed_verified(friend)
    elif evidence == "other_bot":
        seed_verified(owner, bot=OTHER_BOT)
    assert_conflict("personal_link_required", lambda: create_line_link_intent(owner, kind="group"))
    assert LineLinkIntent.objects.count() == 0


@pytest.mark.parametrize("kind", ["user", "group"])
def test_given_valid_signed_candidate_when_received_then_only_claim_and_receipt_are_saved(members, clock, kind):
    owner, _ = members
    identity = seed_verified(owner) if kind == "group" else None
    ticket = create_line_link_intent(owner, kind=kind)
    summary = receive([binding_event(ticket.code, kind=kind)])
    assert (summary.claimed, summary.ignored, summary.reused) == (1, 0, 0)
    intent = LineLinkIntent.objects.get(pk=ticket.intent_id)
    assert intent.state == "claimed" and intent.claimed_at == clock["now"]
    assert intent.claimed_actor_id == ACTOR and intent.claimed_target_id == (ACTOR if kind == "user" else GROUP)
    assert intent.identity_id == (identity.pk if identity else None)
    receipt = LineLinkReceipt.objects.get(intent=intent)
    assert receipt.bot_user_id == BOT and receipt.event_id == "intent_event_001" and receipt.event_timestamp_ms == 0
    assert re.fullmatch(r"[0-9a-f]{64}", receipt.fingerprint)
    assert ticket.code not in str(LineLinkReceipt.objects.values().get(pk=receipt.pk))
    assert LineIdentity.objects.count() == (1 if kind == "group" else 0)
    if identity:
        assert ACTOR not in repr(identity)
    state = get_line_link_intent(owner, ticket.intent_id)
    assert state.state == "claimed" and state.target_suffix.endswith(intent.claimed_target_id[-6:])
    for private in (ticket.code, intent.code_digest, ACTOR, GROUP):
        assert private not in repr(state) and private not in repr(intent) and private not in repr(receipt)
    with pytest.raises(FrozenInstanceError):
        summary.claimed = 2


@pytest.mark.parametrize("offset,claimed", [(timedelta(microseconds=-1), True), (timedelta(0), False), (timedelta(microseconds=1), False)])
def test_given_exact_server_ttl_boundary_when_receiving_then_provider_timestamp_cannot_extend_request(
        members, clock, offset, claimed):
    owner, _ = members
    ticket = create_line_link_intent(owner, kind="user")
    clock["now"] = ticket.expires_at + offset
    event = binding_event(ticket.code)
    event["timestamp"] = 2 ** 63 - 1
    summary = receive([event])
    assert summary.claimed == int(claimed) and summary.ignored == int(not claimed)
    assert LineLinkReceipt.objects.count() == int(claimed)
    intent = LineLinkIntent.objects.get(pk=ticket.intent_id)
    assert intent.state == ("claimed" if claimed else "pending")


@pytest.mark.parametrize("claimed", [False, True])
def test_given_expired_unconfirmed_request_when_reading_then_only_dto_changes_without_db_write(members, clock, claimed):
    owner, _ = members
    ticket = create_line_link_intent(owner, kind="user")
    if claimed:
        receive([binding_event(ticket.code)])
    before = LineLinkIntent.objects.values().get(pk=ticket.intent_id)
    clock["now"] = ticket.expires_at
    state = get_line_link_intent(owner, ticket.intent_id)
    assert state.state == "expired"
    assert LineLinkIntent.objects.values().get(pk=ticket.intent_id) == before


@pytest.mark.parametrize("reason", ["wrong_code", "expired", "cancelled", "inactive", "wrong_kind", "other_bot"])
def test_given_unusable_request_when_candidate_arrives_then_nonce_and_receipt_are_not_consumed(members, settings, clock, reason):
    owner, _ = members
    ticket = create_line_link_intent(owner, kind="user")
    event = binding_event(ticket.code)
    bot = BOT
    if reason == "wrong_code":
        event["message"]["text"] = binding_message("Z" * 32)
    elif reason == "expired":
        clock["now"] = ticket.expires_at
    elif reason == "cancelled":
        cancel_line_link_intent(owner, ticket.intent_id)
    elif reason == "inactive":
        get_user_model().objects.filter(pk=owner.pk).update(is_active=False)
    elif reason == "wrong_kind":
        event = binding_event(ticket.code, kind="group")
    else:
        settings.LINE_BOT_USER_ID = bot = OTHER_BOT
    original = LineLinkIntent.objects.values().get(pk=ticket.intent_id)
    summary = receive([event], bot=bot)
    assert (summary.claimed, summary.ignored, summary.reused) == (0, 1, 0)
    assert LineLinkIntent.objects.values().get(pk=ticket.intent_id) == original
    assert LineLinkReceipt.objects.count() == LineIdentity.objects.count() == 0


@pytest.mark.parametrize("change", ["wrong_actor", "revoked", "unverified", "owner", "bot", "identity_actor"])
def test_given_group_evidence_changes_when_candidate_arrives_then_captured_identity_is_revalidated(members, change):
    owner, friend = members
    identity = seed_verified(owner)
    ticket = create_line_link_intent(owner, kind="group")
    event = binding_event(ticket.code, kind="group")
    if change == "wrong_actor":
        event["source"]["userId"] = "another_group_actor"
    else:
        field, value = {
            "revoked": ("revoked_at", timezone.now()), "unverified": ("verified_at", None),
            "owner": ("owner", friend), "bot": ("bot_user_id", OTHER_BOT),
            "identity_actor": ("line_user_id", "changed_identity_actor"),
        }[change]
        LineIdentity.objects.filter(pk=identity.pk).update(**{field: value})
    summary = receive([event])
    intent = LineLinkIntent.objects.get(pk=ticket.intent_id)
    assert (summary.claimed, summary.ignored, summary.reused) == (0, 1, 0)
    assert intent.state == "pending" and intent.claimed_at is None
    assert LineLinkReceipt.objects.count() == 0


def test_given_wrong_group_actor_when_legitimate_actor_later_arrives_then_wrong_attempt_does_not_consume_code(members):
    owner, _ = members
    seed_verified(owner)
    ticket = create_line_link_intent(owner, kind="group")
    wrong = binding_event(ticket.code, kind="group", event_id="wrong_actor_event", actor="someone_else")
    assert receive([wrong]).ignored == 1
    assert receive([binding_event(ticket.code, kind="group", event_id="right_actor_event")]).claimed == 1
    assert LineLinkReceipt.objects.get().event_id == "right_actor_event"


def test_given_group_request_when_personal_message_arrives_then_wrong_kind_does_not_consume_code(members):
    owner, _ = members
    seed_verified(owner)
    ticket = create_line_link_intent(owner, kind="group")
    assert receive([binding_event(ticket.code, event_id="wrong_kind_event")]).ignored == 1
    assert LineLinkReceipt.objects.count() == 0
    assert LineLinkIntent.objects.get(pk=ticket.intent_id).state == "pending"
    assert receive([binding_event(ticket.code, kind="group", event_id="correct_kind_event")]).claimed == 1


def test_given_claimed_nonce_when_new_event_uses_same_code_then_first_candidate_cannot_be_replaced(members):
    owner, _ = members
    ticket = create_line_link_intent(owner, kind="user")
    receive([binding_event(ticket.code)])
    original = LineLinkIntent.objects.values().get(pk=ticket.intent_id)
    summary = receive([binding_event(ticket.code, event_id="new_event", actor="different_actor")])
    assert (summary.claimed, summary.ignored, summary.reused) == (0, 1, 0)
    assert LineLinkIntent.objects.values().get(pk=ticket.intent_id) == original and LineLinkReceipt.objects.count() == 1


def test_given_persisted_receipt_when_provider_redelivers_semantically_same_event_then_it_is_reused(members):
    owner, _ = members
    ticket = create_line_link_intent(owner, kind="user")
    receive([binding_event(ticket.code)])
    before = LineLinkReceipt.objects.values().get()
    event = binding_event(ticket.code, redelivery=True)
    event["irrelevant"] = "different raw payload metadata"
    summary = receive([event])
    assert (summary.claimed, summary.ignored, summary.reused) == (0, 0, 1)
    assert LineLinkReceipt.objects.values().get() == before
    assert LineLinkIntent.objects.get(pk=ticket.intent_id).state == "claimed"


def test_given_same_event_id_on_different_bot_when_receiving_then_receipts_use_bot_namespace(members, settings):
    owner, friend = members
    first = create_line_link_intent(owner, kind="user")
    assert receive([binding_event(first.code)]).claimed == 1
    settings.LINE_BOT_USER_ID = OTHER_BOT
    second = create_line_link_intent(friend, kind="user")
    assert receive([binding_event(second.code)], bot=OTHER_BOT).claimed == 1
    assert LineLinkReceipt.objects.count() == 2
    assert set(LineLinkReceipt.objects.values_list("bot_user_id", flat=True)) == {BOT, OTHER_BOT}


@pytest.mark.parametrize("change", ["actor", "target", "code", "timestamp", "kind"])
def test_given_existing_event_id_when_binding_semantics_change_then_persistent_conflict_is_rejected(members, change):
    owner, _ = members
    kind = "group" if change == "target" else "user"
    if kind == "group":
        seed_verified(owner)
    ticket = create_line_link_intent(owner, kind=kind)
    receive([binding_event(ticket.code, kind=kind)])
    event = binding_event(ticket.code, kind=kind)
    if change == "actor":
        event["source"]["userId"] = "different_actor"
    elif change == "target":
        event["source"]["groupId"] = "different_group"
    elif change == "code":
        event["message"]["text"] = binding_message("Z" * 32)
    elif change == "timestamp":
        event["timestamp"] = 1
    else:
        event["source"] = {"type": "group", "userId": ACTOR, "groupId": ACTOR}
    before = counts()
    assert_conflict("line_event_conflict", lambda: receive([event]))
    assert counts() == before and LineLinkIntent.objects.get(pk=ticket.intent_id).claimed_actor_id == ACTOR


def test_given_conflict_late_in_batch_when_receiving_then_prior_new_claim_and_receipt_roll_back(members):
    owner, friend = members
    first = create_line_link_intent(owner, kind="user")
    second = create_line_link_intent(friend, kind="user")
    receive([binding_event(first.code, event_id="existing_event")])
    new = binding_event(second.code, event_id="new_candidate_event", actor="friends_actor")
    conflict = binding_event(first.code, event_id="existing_event", actor="conflicting_actor")
    assert_conflict("line_event_conflict", lambda: receive([new, conflict]))
    assert LineLinkIntent.objects.get(pk=second.intent_id).state == "pending"
    assert LineLinkReceipt.objects.count() == 1 and not LineLinkReceipt.objects.filter(event_id="new_candidate_event").exists()


def test_given_claimed_request_when_cancelled_then_replay_does_not_reactivate_it(members):
    owner, _ = members
    ticket = create_line_link_intent(owner, kind="user")
    receive([binding_event(ticket.code)])
    assert cancel_line_link_intent(owner, ticket.intent_id).state == "cancelled"
    assert receive([binding_event(ticket.code, redelivery=True)]).reused == 1
    assert LineLinkIntent.objects.get(pk=ticket.intent_id).state == "cancelled"
    assert LineLinkReceipt.objects.count() == 1 and LineIdentity.objects.count() == 0


def test_given_claimed_request_when_same_kind_is_replaced_then_old_candidate_stays_cancelled_with_receipt(members):
    owner, _ = members
    old = create_line_link_intent(owner, kind="user")
    receive([binding_event(old.code)])
    new = create_line_link_intent(owner, kind="user")
    assert LineLinkIntent.objects.get(pk=old.intent_id).state == "cancelled"
    assert LineLinkIntent.objects.get(pk=new.intent_id).state == "pending"
    assert LineLinkReceipt.objects.get().intent_id == old.intent_id


def test_given_confirmed_record_when_cancelling_or_replacing_then_confirmation_is_preserved(members):
    owner, _ = members
    ticket = create_line_link_intent(owner, kind="user")
    receive([binding_event(ticket.code)])
    # This only seeds a future lifecycle state; there is no activation service.
    LineLinkIntent.objects.filter(pk=ticket.intent_id).update(state="confirmed")
    assert_conflict("line_intent_confirmed", lambda: cancel_line_link_intent(owner, ticket.intent_id))
    create_line_link_intent(owner, kind="user")
    assert LineLinkIntent.objects.get(pk=ticket.intent_id).state == "confirmed"


def test_given_generated_code_collision_when_replacing_then_old_nonce_cancellation_rolls_back(members, monkeypatch):
    owner, _ = members
    ticket = create_line_link_intent(owner, kind="user")
    monkeypatch.setattr("daily_stock_report.webapp.line_services.secrets.token_urlsafe", lambda nbytes: ticket.code)
    assert_conflict("line_concurrent_update", lambda: create_line_link_intent(owner, kind="user"))
    assert LineLinkIntent.objects.count() == 1 and LineLinkIntent.objects.get(pk=ticket.intent_id).state == "pending"


@pytest.mark.parametrize("sqlite_code", [sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED, sqlite3.SQLITE_BUSY_SNAPSHOT, sqlite3.SQLITE_LOCKED_SHAREDCACHE])
def test_given_sqlite_extended_contention_when_creating_then_controlled_conflict_and_rollback(members, monkeypatch, sqlite_code):
    owner, _ = members
    old = create_line_link_intent(owner, kind="user")

    def busy(*args, **kwargs):
        cause = sqlite3.OperationalError("synthetic private database contention")
        cause.sqlite_errorcode = sqlite_code
        raise OperationalError("synthetic contention") from cause

    monkeypatch.setattr(LineLinkIntent.objects, "create", busy)
    error = assert_conflict("line_concurrent_update", lambda: create_line_link_intent(owner, kind="user"))
    assert "private database" not in str(error)
    assert LineLinkIntent.objects.count() == 1 and LineLinkIntent.objects.get(pk=old.intent_id).state == "pending"


def test_given_active_identity_constraints_when_duplicates_are_inserted_then_database_rejects_them(members):
    owner, friend = members
    seed_verified(owner)
    with pytest.raises(IntegrityError), transaction.atomic():
        seed_verified(owner, bot=OTHER_BOT, actor="different_actor")
    with pytest.raises(IntegrityError), transaction.atomic():
        seed_verified(friend)
    assert LineIdentity.objects.count() == 1


def test_given_unverified_or_revoked_history_when_new_evidence_is_seeded_then_it_does_not_block_active_owner(members):
    owner, _ = members
    unverified = LineIdentity.objects.create(owner=owner, bot_user_id=BOT, line_user_id="unverified_actor")
    assert unverified.verified_at is None
    seed_verified(owner, actor="revoked_actor", revoked_at=timezone.now())
    active = seed_verified(owner)
    assert active.verified_at is not None and active.revoked_at is None


@pytest.mark.parametrize("change", ["kind", "state", "group_without_identity", "user_with_identity", "pending_with_claim", "claimed_without_claim", "partial_claim"])
def test_given_invalid_request_state_when_bypassing_service_then_database_check_rejects_it(members, change):
    owner, _ = members
    ticket = create_line_link_intent(owner, kind="user")
    changes = {"kind": {"kind": "room"}, "state": {"state": "expired"},
               "group_without_identity": {"kind": "group"},
               "user_with_identity": {"identity": seed_verified(owner)} if change == "user_with_identity" else {},
               "pending_with_claim": {"claimed_at": timezone.now(), "claimed_actor_id": ACTOR, "claimed_target_id": ACTOR},
               "claimed_without_claim": {"state": "claimed"},
               "partial_claim": {"state": "claimed", "claimed_at": timezone.now(), "claimed_actor_id": ACTOR}}
    with pytest.raises(IntegrityError), transaction.atomic():
        LineLinkIntent.objects.filter(pk=ticket.intent_id).update(**changes[change])
    assert LineLinkIntent.objects.get(pk=ticket.intent_id).state == "pending"


def test_given_persisted_receipt_when_duplicate_event_or_second_receipt_is_inserted_then_db_uniqueness_holds(members):
    owner, friend = members
    first = create_line_link_intent(owner, kind="user")
    other = create_line_link_intent(friend, kind="user")
    receive([binding_event(first.code)])
    receipt = LineLinkReceipt.objects.get()
    common = {"bot_user_id": BOT, "fingerprint": receipt.fingerprint, "event_timestamp_ms": 0}
    with pytest.raises(IntegrityError), transaction.atomic():
        LineLinkReceipt.objects.create(intent_id=other.intent_id, event_id=receipt.event_id, **common)
    with pytest.raises(IntegrityError), transaction.atomic():
        LineLinkReceipt.objects.create(intent_id=first.intent_id, event_id="different_event", **common)
    assert LineLinkReceipt.objects.count() == 1


def test_given_bad_signature_when_receiving_then_no_candidate_or_receipt_changes(members):
    ticket = create_line_link_intent(members[0], kind="user")
    body, signature = signed([binding_event(ticket.code)])
    before = counts()
    with pytest.raises(LineWebhookError) as caught:
        receive_line_binding_webhook(body + b" ", signature)
    assert caught.value.code == "invalid_signature" and counts() == before
    assert LineLinkIntent.objects.get(pk=ticket.intent_id).state == "pending"


def test_given_unsigned_event_objects_or_caller_secret_when_receiving_then_no_alternate_trust_boundary_exists():
    with pytest.raises(LineWebhookError) as caught:
        receive_line_binding_webhook([binding_event("A" * 32)], "not_a_signature")
    assert caught.value.code == "invalid_payload"
    body, signature = signed([])
    with pytest.raises(TypeError):
        receive_line_binding_webhook(body, signature, channel_secret=SECRET)
