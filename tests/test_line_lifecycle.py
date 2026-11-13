"""Signed lifecycle evidence preserves private targets and provider ordering."""

import base64
from copy import deepcopy
from dataclasses import FrozenInstanceError, asdict
import hmac
import json

import pytest

from daily_stock_report.integrations.line import (
    LineLifecycleEvent, LineWebhookError, binding_message, verify_binding_events, verify_lifecycle_events,
)


SECRET = "dummy-lifecycle-local-channel-secret-only"
BOT = "U" + "0" * 32
TARGET = "synthetic_private_lifecycle_target_001"
EVENT_ID = "synthetic_private_lifecycle_event_001"


def lifecycle(*, kind="unfollow", mode="active", event_id=EVENT_ID, timestamp=123, redelivery=False):
    source = {"type": "user", "userId": TARGET} if kind == "unfollow" else {"type": "group", "groupId": TARGET}
    return {"type": kind, "source": source, "mode": mode, "webhookEventId": event_id, "timestamp": timestamp,
            "deliveryContext": {"isRedelivery": redelivery}}


def encoded(events, **extra):
    return json.dumps({"destination": BOT, "events": events, **extra}, ensure_ascii=False).encode("utf-8")


def signature_for(body, secret=SECRET):
    return base64.b64encode(hmac.digest(secret.encode("ascii"), body, "sha256")).decode("ascii")


def verified(body):
    return verify_lifecycle_events(body, signature_for(body), channel_secret=SECRET, destination=BOT)


def assert_error(code, body):
    with pytest.raises(LineWebhookError) as caught:
        verified(body)
    assert caught.value.code == code
    return caught.value


def test_lifecycle_event_and_verifier_are_public():
    assert callable(verify_lifecycle_events)
    assert LineLifecycleEvent.__name__ == "LineLifecycleEvent"


@pytest.mark.parametrize("kind,source_type", [("unfollow", "user"), ("leave", "group")])
@pytest.mark.parametrize("mode", ["active", "standby"])
def test_given_supported_signed_lifecycle_when_verifying_then_private_occurrence_evidence_is_preserved(kind, source_type, mode):
    body = encoded([lifecycle(kind=kind, mode=mode)])
    events = verified(body)
    assert isinstance(events, tuple) and len(events) == 1
    event = events[0]
    assert isinstance(event, LineLifecycleEvent)
    assert (event.event_id, event.event_type, event.source_type, event.target_id, event.timestamp_ms,
            event.mode, event.is_redelivery) == (EVENT_ID, kind, source_type, TARGET, 123, mode, False)
    assert set(asdict(event)) == {"event_id", "event_type", "source_type", "target_id", "timestamp_ms", "mode", "is_redelivery"}
    assert not hasattr(event, "actor_id") and not hasattr(event, "binding_code")
    assert TARGET not in repr(event) and EVENT_ID not in repr(event)
    with pytest.raises(FrozenInstanceError):
        event.target_id = "another_target"
    with pytest.raises(FrozenInstanceError):
        event.mode = "standby"


def test_given_leave_without_actor_or_with_untrusted_actor_when_verifying_then_actor_is_neither_required_nor_returned():
    original = lifecycle(kind="leave")
    no_actor = verified(encoded([original]))[0]
    original["source"]["userId"] = {"untrusted": "DO_NOT_INFER_THIS_ACTOR"}
    extra_actor = verified(encoded([original]))[0]
    assert no_actor == extra_actor and "DO_NOT_INFER_THIS_ACTOR" not in repr(extra_actor)


def test_given_public_positional_constructor_when_building_valid_evidence_then_declared_field_order_is_kept():
    event = LineLifecycleEvent(EVENT_ID, "leave", "group", TARGET, 0, "standby", True)
    assert event == verified(encoded([lifecycle(kind="leave", timestamp=0, mode="standby", redelivery=True)]))[0]


def test_given_positional_configuration_when_calling_verifier_then_secret_and_destination_stay_keyword_only():
    body = encoded([])
    with pytest.raises(TypeError):
        verify_lifecycle_events(body, signature_for(body), SECRET, BOT)


def test_given_original_unicode_and_whitespace_body_when_signed_then_envelope_is_not_reserialized():
    body = (" \n" + json.dumps({"destination": BOT, "events": [lifecycle()], "irrelevant": "漢😀"},
                                 ensure_ascii=False, indent=2) + "\n ").encode("utf-8")
    assert verified(body)[0].target_id == TARGET
    with pytest.raises(LineWebhookError) as caught:
        verify_lifecycle_events(body + b" ", signature_for(body), channel_secret=SECRET, destination=BOT)
    assert caught.value.code == "invalid_signature"


@pytest.mark.parametrize("fault", ["body", "secret", "missing", "none", "bytes", "non_ascii", "wrong"])
def test_given_invalid_signature_when_verifying_then_no_json_decoder_runs(monkeypatch, fault):
    body = encoded([lifecycle()])
    signature = signature_for(body)
    secret = SECRET
    if fault == "body":
        body += b" "
    elif fault == "secret":
        secret = "a-different-valid-local-channel-secret"
    elif fault == "missing":
        signature = ""
    elif fault == "none":
        signature = None
    elif fault == "bytes":
        signature = signature.encode("ascii")
    elif fault == "non_ascii":
        signature = "非ASCII"
    else:
        signature = signature_for(body + b"changed")

    def forbidden(*args, **kwargs):
        pytest.fail("Unverified lifecycle bytes must not be parsed")

    monkeypatch.setattr(json, "loads", forbidden)
    with pytest.raises(LineWebhookError) as caught:
        verify_lifecycle_events(body, signature, channel_secret=secret, destination=BOT)
    assert caught.value.code == "invalid_signature"


@pytest.mark.parametrize("configuration", ["secret", "bot"])
def test_given_invalid_configuration_when_verifying_then_safe_fixed_error(configuration):
    body = encoded([])
    with pytest.raises(LineWebhookError) as caught:
        verify_lifecycle_events(body, signature_for(body), channel_secret=None if configuration == "secret" else SECRET,
                                destination="invalid-bot" if configuration == "bot" else BOT)
    assert caught.value.code == "not_configured"


@pytest.mark.parametrize("body", [b"", b"{", b"[]", b"null", b"true", b'"text"', b"{}", b'\xff'])
def test_given_signed_invalid_envelope_when_verifying_then_invalid_payload(body):
    assert_error("invalid_payload", body)


@pytest.mark.parametrize("fault", ["duplicate_root", "duplicate_nested", "nan", "infinity", "overflow", "surrogate", "surrogate_key"])
def test_given_signed_ambiguous_json_when_verifying_then_all_layers_are_rejected(fault):
    if fault == "duplicate_root":
        body = ('{"destination":"' + BOT + '","events":[],"events":[]}').encode()
    elif fault == "duplicate_nested":
        body = encoded([lifecycle()]).replace(b'"mode": "active"', b'"mode": "active", "mode": "standby"')
    elif fault in ("nan", "infinity", "overflow"):
        literal = {"nan": "NaN", "infinity": "Infinity", "overflow": "1e9999"}[fault]
        body = ('{"destination":"' + BOT + '","events":[],"irrelevant":' + literal + '}').encode()
    elif fault == "surrogate":
        body = ('{"destination":"' + BOT + '","events":[],"irrelevant":"\\ud800"}').encode()
    else:
        body = ('{"destination":"' + BOT + '","events":[],"\\udfff":"ignored"}').encode()
    assert_error("invalid_payload", body)


def test_given_signed_wrong_destination_when_verifying_then_bot_identity_is_exact():
    body = encoded([]).replace(BOT.encode(), ("U" + "1" * 32).encode())
    assert_error("wrong_destination", body)


@pytest.mark.parametrize("events", [None, {}, "not an array", True])
def test_given_non_array_events_when_verifying_then_invalid_payload(events):
    assert_error("invalid_payload", encoded(events))


@pytest.mark.parametrize("event", [None, [], "not an event", True, 1])
def test_given_non_object_raw_event_when_verifying_then_batch_is_not_partially_returned(event):
    assert_error("invalid_payload", encoded([lifecycle(), event]))


def test_given_empty_events_when_verifying_then_verification_request_is_valid():
    assert verified(encoded([])) == ()


def test_given_body_size_boundary_when_verifying_then_256_kib_limit_is_shared():
    body = encoded([])
    body = b" " * (262144 - len(body)) + body
    assert verified(body) == ()
    assert_error("body_too_large", body + b" ")


def test_given_event_count_boundary_when_verifying_then_all_envelope_events_count_toward_limit():
    events = [lifecycle(event_id=f"event_{number}") for number in range(100)]
    assert len(verified(encoded(events))) == 100
    assert_error("events_too_large", encoded([*events, {"type": "follow"}]))


@pytest.mark.parametrize("kind", ["follow", "join", "memberLeft", "message", "unrecognized"])
def test_given_other_event_type_when_verifying_then_it_is_ignored_without_guessing_lifecycle(kind):
    assert verified(encoded([{"type": kind}])) == ()


def test_given_leave_room_without_group_metadata_when_verifying_then_unsupported_room_is_ignored():
    assert verified(encoded([{"type": "leave", "source": {"type": "room"}}])) == ()


@pytest.mark.parametrize("kind,source", [("unfollow", {"type": "group", "groupId": TARGET}),
                                       ("unfollow", {"type": "room", "roomId": TARGET}),
                                       ("leave", {"type": "user", "userId": TARGET}),
                                       ("leave", {"type": "unknown"}), ("unfollow", None), ("leave", [])])
def test_given_supported_type_with_wrong_source_when_verifying_then_invalid_event(kind, source):
    event = lifecycle(kind=kind)
    event["source"] = source
    assert_error("invalid_event", encoded([event]))


@pytest.mark.parametrize("field", ["source", "webhookEventId", "timestamp", "mode", "deliveryContext"])
def test_given_supported_lifecycle_missing_required_metadata_when_verifying_then_invalid_event(field):
    event = lifecycle()
    event.pop(field)
    assert_error("invalid_event", encoded([event]))


@pytest.mark.parametrize("kind,key", [("unfollow", "userId"), ("leave", "groupId")])
def test_given_missing_target_when_verifying_then_no_target_or_actor_is_guessed(kind, key):
    event = lifecycle(kind=kind)
    event["source"].pop(key)
    assert_error("invalid_event", encoded([event]))


@pytest.mark.parametrize("timestamp", [0, 2 ** 63 - 1])
def test_given_valid_int64_timestamp_boundary_when_verifying_then_timestamp_is_preserved(timestamp):
    assert verified(encoded([lifecycle(timestamp=timestamp)]))[0].timestamp_ms == timestamp


@pytest.mark.parametrize("timestamp", [-1, 2 ** 63, True, False, 1.0, "123", None, {}])
def test_given_invalid_timestamp_when_verifying_then_no_numeric_coercion_is_applied(timestamp):
    assert_error("invalid_event", encoded([lifecycle(timestamp=timestamp)]))


@pytest.mark.parametrize("field", ["event_id", "target_id"])
@pytest.mark.parametrize("value", ["", "X" * 129, "contains space", "slash/invalid", "漢字", True, [], {}])
def test_given_invalid_opaque_identifier_when_verifying_then_fixed_invalid_event(field, value):
    event = lifecycle()
    if field == "event_id":
        event["webhookEventId"] = value
    else:
        event["source"]["userId"] = value
    assert_error("invalid_event", encoded([event]))


def test_given_maximum_opaque_ids_when_verifying_then_provider_specific_id_format_is_not_assumed():
    event = lifecycle(event_id="E" * 128)
    event["source"]["userId"] = "T" * 128
    evidence = verified(encoded([event]))[0]
    assert evidence.event_id == "E" * 128 and evidence.target_id == "T" * 128


@pytest.mark.parametrize("value", [None, "unknown", True, [], {}])
def test_given_invalid_mode_when_verifying_then_mode_is_not_defaulted(value):
    event = lifecycle()
    event["mode"] = value
    assert_error("invalid_event", encoded([event]))


@pytest.mark.parametrize("value", [None, 0, 1, "true", [], {}])
def test_given_non_boolean_redelivery_when_verifying_then_fixed_invalid_event(value):
    event = lifecycle()
    event["deliveryContext"]["isRedelivery"] = value
    assert_error("invalid_event", encoded([event]))


@pytest.mark.parametrize("value", [{}, None, [], True, "not an object"])
def test_given_invalid_delivery_context_when_verifying_then_type_error_is_normalized(value):
    event = lifecycle()
    event["deliveryContext"] = value
    assert_error("invalid_event", encoded([event]))


@pytest.mark.parametrize("field,value", [
    ("event_id", None), ("event_id", {}), ("event_type", "follow"), ("event_type", []),
    ("event_type", "leave"), ("source_type", "group"), ("source_type", {}), ("target_id", ""),
    ("target_id", True), ("timestamp_ms", True), ("timestamp_ms", -1), ("timestamp_ms", 2 ** 63),
    ("mode", "unknown"), ("mode", []), ("is_redelivery", 1), ("is_redelivery", None),
])
def test_given_invalid_direct_constructor_input_when_creating_evidence_then_dataclass_validates_its_contract(field, value):
    fields = {"event_id": EVENT_ID, "event_type": "unfollow", "source_type": "user", "target_id": TARGET,
              "timestamp_ms": 0, "mode": "active", "is_redelivery": False}
    fields[field] = value
    with pytest.raises(LineWebhookError) as caught:
        LineLifecycleEvent(**fields)
    assert caught.value.code == "invalid_event"


@pytest.mark.parametrize("flags", [(False, False), (False, True), (True, False), (True, True)])
def test_given_same_semantic_event_id_when_redelivered_then_flag_is_or_and_first_occurrence_order_is_preserved(flags):
    first = lifecycle(redelivery=flags[0], timestamp=100)
    second = lifecycle(event_id="another_event", timestamp=0)
    repeated = lifecycle(redelivery=flags[1], timestamp=100)
    repeated["irrelevant"] = "extra payload is not lifecycle semantics"
    events = verified(encoded([first, second, repeated]))
    assert [event.event_id for event in events] == [EVENT_ID, "another_event"]
    assert events[0].is_redelivery is any(flags) and events[0].timestamp_ms == 100


@pytest.mark.parametrize("field", ["target", "timestamp", "mode", "kind"])
def test_given_conflicting_same_event_id_when_verifying_then_entire_batch_is_rejected(field):
    first = lifecycle()
    conflicting = deepcopy(first)
    if field == "target":
        conflicting["source"]["userId"] = "another_target"
    elif field == "timestamp":
        conflicting["timestamp"] = 456
    elif field == "mode":
        conflicting["mode"] = "standby"
    else:
        conflicting = lifecycle(kind="leave")
    assert_error("conflicting_event", encoded([lifecycle(event_id="unrelated"), first, conflicting]))


def test_given_old_out_of_order_provider_timestamps_when_verifying_then_no_freshness_or_sort_policy_is_invented():
    raw = [lifecycle(event_id="future", timestamp=2 ** 63 - 1), lifecycle(event_id="old", timestamp=0),
           lifecycle(event_id="middle", timestamp=123)]
    body = encoded(raw)
    events = verified(body)
    assert [(event.event_id, event.timestamp_ms) for event in events] == [("future", 2 ** 63 - 1), ("old", 0), ("middle", 123)]
    assert verified(body) == events


def test_given_shared_envelope_with_binding_and_lifecycle_same_id_when_using_each_parser_then_cross_class_ledger_is_not_invented():
    binding = {"type": "message", "mode": "active", "webhookEventId": EVENT_ID, "timestamp": 123,
               "source": {"type": "user", "userId": TARGET}, "deliveryContext": {"isRedelivery": False},
               "message": {"type": "text", "text": binding_message("A" * 32)}}
    body = encoded([lifecycle(), binding])
    evidence = verified(body)
    bindings = verify_binding_events(body, signature_for(body), channel_secret=SECRET, destination=BOT)
    assert len(evidence) == len(bindings) == 1 and evidence[0].event_id == bindings[0].event_id == EVENT_ID
    binding["mode"] = "standby"
    body = encoded([lifecycle(mode="standby"), binding])
    assert verified(body)[0].mode == "standby"
    assert verify_binding_events(body, signature_for(body), channel_secret=SECRET, destination=BOT) == ()


def test_given_private_rejected_payload_when_logging_error_then_only_fixed_code_is_available():
    body = encoded([lifecycle()], private_marker="PRIVATE_LIFECYCLE_PAYLOAD")
    supplied = signature_for(body + b"modified")
    with pytest.raises(LineWebhookError) as caught:
        verify_lifecycle_events(body, supplied, channel_secret=SECRET, destination=BOT)
    error = caught.value
    assert str(error) == "invalid_signature"
    for private in (TARGET, EVENT_ID, SECRET, supplied, "PRIVATE_LIFECYCLE_PAYLOAD", body.decode()):
        assert private not in str(error) and private not in repr(error)


def test_given_offline_runtime_when_verifying_then_no_network_or_persistence_is_needed(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Lifecycle verification must remain a pure local projection")

    monkeypatch.setattr("urllib.request.urlopen", forbidden)
    assert verified(encoded([lifecycle()]))[0].event_type == "unfollow"
