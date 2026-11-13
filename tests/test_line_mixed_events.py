"""A mixed signed batch is verified once before either typed evidence escapes."""

import base64
from dataclasses import FrozenInstanceError
import hmac
import json

import pytest

from daily_stock_report.integrations.line import (
    LineBindingEvent, LineLifecycleEvent, LineWebhookError, binding_message,
    verify_binding_events, verify_lifecycle_events, verify_line_events,
)


SECRET = "dummy-mixed-evidence-local-channel-secret"
BOT = "U" + "0" * 32
ACTOR = "private_mixed_actor_001"
GROUP = "private_mixed_group_001"
CODE = "AbCd0123_-" * 3 + "Az"


def binding(*, event_id="mixed_binding", kind="user", timestamp=123, redelivery=False):
    source = {"type": kind, "userId": ACTOR}
    if kind == "group":
        source["groupId"] = GROUP
    return {"type": "message", "mode": "active", "webhookEventId": event_id, "timestamp": timestamp,
            "source": source, "deliveryContext": {"isRedelivery": redelivery},
            "message": {"type": "text", "text": binding_message(CODE)}}


def lifecycle(*, event_id="mixed_lifecycle", kind="unfollow", timestamp=0, mode="active", redelivery=False):
    source = {"type": "user", "userId": ACTOR} if kind == "unfollow" else {"type": "group", "groupId": GROUP}
    return {"type": kind, "mode": mode, "webhookEventId": event_id, "timestamp": timestamp,
            "source": source, "deliveryContext": {"isRedelivery": redelivery}}


def encoded(events):
    return json.dumps({"destination": BOT, "events": events}, ensure_ascii=False).encode("utf-8")


def signature_for(body):
    return base64.b64encode(hmac.digest(SECRET.encode("ascii"), body, "sha256")).decode("ascii")


def verified(body, verifier=verify_line_events):
    return verifier(body, signature_for(body), channel_secret=SECRET, destination=BOT)


def assert_error(code, body):
    with pytest.raises(LineWebhookError) as caught:
        verified(body)
    assert caught.value.code == code
    return caught.value


def test_mixed_line_evidence_verifier_is_public():
    assert callable(verify_line_events)


def test_given_mixed_supported_events_when_verifying_then_typed_union_preserves_arrival_order_and_occurrence_timestamps():
    body = encoded([binding(event_id="binding_group", kind="group", timestamp=300),
                    lifecycle(event_id="unfollow_user", timestamp=0), {"type": "follow"},
                    binding(event_id="binding_user", timestamp=200),
                    lifecycle(event_id="leave_group", kind="leave", timestamp=100, mode="standby")])
    events = verified(body)
    assert isinstance(events, tuple)
    assert [event.event_id for event in events] == ["binding_group", "unfollow_user", "binding_user", "leave_group"]
    assert [type(event) for event in events] == [LineBindingEvent, LineLifecycleEvent, LineBindingEvent, LineLifecycleEvent]
    assert [event.timestamp_ms for event in events] == [300, 0, 200, 100]
    assert events[-1].mode == "standby" and not hasattr(events[-1], "actor_id")
    assert verified(body) == events


def test_given_redeliveries_interleaved_across_classes_when_verifying_then_or_flags_merge_at_first_id_position():
    body = encoded([binding(redelivery=False), lifecycle(redelivery=True),
                    binding(redelivery=True), lifecycle(redelivery=False)])
    events = verified(body)
    assert len(events) == 2 and all(event.is_redelivery is True for event in events)
    assert [event.event_id for event in events] == ["mixed_binding", "mixed_lifecycle"]


@pytest.mark.parametrize("binding_first", [False, True])
def test_given_same_event_id_in_both_evidence_classes_when_verifying_then_entire_mixed_batch_conflicts(binding_first):
    bind = binding(event_id="same_private_event", timestamp=0)
    life = lifecycle(event_id="same_private_event", timestamp=0)
    raw = [bind, life] if binding_first else [life, bind]
    body = encoded([binding(event_id="unrelated_prefix"), *raw])
    error = assert_error("conflicting_event", body)
    assert str(error) == "conflicting_event"
    for private in ("same_private_event", ACTOR, CODE, SECRET, body.decode()):
        assert private not in repr(error) and private not in str(error)
    # Existing subset parsers deliberately do not become a global event ledger.
    assert len(verified(body, verify_binding_events)) == 2
    assert len(verified(body, verify_lifecycle_events)) == 1


@pytest.mark.parametrize("bad", ["lifecycle", "binding", "not_object"])
def test_given_valid_prefix_followed_by_bad_supported_event_when_verifying_then_no_partial_tuple_escapes(bad):
    if bad == "lifecycle":
        malformed = lifecycle(kind="leave")
        malformed.pop("timestamp")
        code = "invalid_event"
    elif bad == "binding":
        malformed = binding(kind="group")
        malformed["source"].pop("userId")
        code = "missing_actor"
    else:
        malformed = None
        code = "invalid_payload"
    assert_error(code, encoded([binding(), lifecycle(), malformed]))


@pytest.mark.parametrize("bad_class", ["binding", "lifecycle"])
def test_given_malformed_other_class_when_legacy_subset_is_used_then_legacy_behavior_stays_isolated(bad_class):
    if bad_class == "binding":
        bad = binding()
        bad.pop("timestamp")
        body = encoded([lifecycle(), bad])
        preserved = verified(body, verify_lifecycle_events)
        assert len(preserved) == 1 and isinstance(preserved[0], LineLifecycleEvent)
        failing = verify_binding_events
    else:
        bad = lifecycle()
        bad.pop("mode")
        body = encoded([binding(), bad])
        preserved = verified(body, verify_binding_events)
        assert len(preserved) == 1 and isinstance(preserved[0], LineBindingEvent)
        failing = verify_lifecycle_events
    with pytest.raises(LineWebhookError) as caught:
        verified(body, failing)
    assert caught.value.code == "invalid_event"
    assert_error("invalid_event", body)


def test_given_modes_rooms_and_unrelated_events_when_selecting_then_only_current_supported_classes_are_returned():
    standby_binding = binding(event_id="ignored_standby_binding")
    standby_binding["mode"] = "standby"
    room_binding = binding(event_id="ignored_room_binding")
    room_binding["source"] = {"type": "room", "roomId": "ignored_room"}
    ordinary = {"type": "message", "message": {"type": "text", "text": "ordinary chat"}}
    body = encoded([standby_binding, room_binding, {"type": "leave", "source": {"type": "room"}}, ordinary,
                    {"type": "follow"}, {"type": "join"}, {"type": "memberLeft"},
                    lifecycle(event_id="active_evidence"), lifecycle(event_id="standby_evidence", mode="standby")])
    events = verified(body)
    assert [event.event_id for event in events] == ["active_evidence", "standby_evidence"]
    assert [event.mode for event in events] == ["active", "standby"]


@pytest.mark.parametrize("event", [[], "not an event", True])
def test_given_non_dict_raw_event_when_dispatching_then_invalid_payload_is_fixed(event):
    assert_error("invalid_payload", encoded([event]))


def test_given_mixed_batch_when_verified_then_hmac_and_json_parse_happen_exactly_once_in_that_order(monkeypatch):
    body = encoded([binding(), lifecycle()])
    signature = signature_for(body)
    original_hmac, original_parse = hmac.digest, json.loads
    calls = []

    def counted_hmac(*args, **kwargs):
        calls.append("hmac")
        return original_hmac(*args, **kwargs)

    def counted_parse(*args, **kwargs):
        calls.append("parse")
        return original_parse(*args, **kwargs)

    monkeypatch.setattr(hmac, "digest", counted_hmac)
    monkeypatch.setattr(json, "loads", counted_parse)
    events = verify_line_events(body, signature, channel_secret=SECRET, destination=BOT)
    assert len(events) == 2 and calls == ["hmac", "parse"]


def test_given_invalid_signature_when_verifying_mixed_bytes_then_no_dispatch_or_json_processing_occurs(monkeypatch):
    body = encoded([binding(), lifecycle()])
    signature = signature_for(body + b"modified")

    def forbidden(*args, **kwargs):
        pytest.fail("Unverified bytes cannot reach a JSON decoder or evidence parser")

    monkeypatch.setattr(json, "loads", forbidden)
    with pytest.raises(LineWebhookError) as caught:
        verify_line_events(body, signature, channel_secret=SECRET, destination=BOT)
    assert caught.value.code == "invalid_signature"


def test_given_signed_duplicate_json_keys_when_using_mixed_api_then_shared_envelope_strictness_is_preserved():
    body = ('{"destination":"' + BOT + '","events":[],"events":[]}').encode()
    assert_error("invalid_payload", body)


def test_given_empty_or_all_ignored_events_when_verifying_then_no_raw_objects_are_returned():
    assert verified(encoded([])) == ()
    assert verified(encoded([{"type": "follow"}, {"type": "join"}])) == ()


def test_given_private_typed_union_when_logging_or_mutating_then_existing_dto_privacy_and_frozen_contracts_hold():
    events = verified(encoded([binding(), lifecycle(kind="leave")]))
    assert all(isinstance(event, (LineBindingEvent, LineLifecycleEvent)) for event in events)
    for private in (ACTOR, GROUP, CODE, "mixed_binding", "mixed_lifecycle"):
        assert private not in repr(events)
    for event in events:
        with pytest.raises(FrozenInstanceError):
            event.event_id = "changed"


def test_given_positional_configuration_when_using_mixed_api_then_secret_and_destination_stay_keyword_only():
    body = encoded([])
    with pytest.raises(TypeError):
        verify_line_events(body, signature_for(body), SECRET, BOT)
