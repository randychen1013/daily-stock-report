"""Synthetic signed LINE bytes yield bounded, private binding observations."""

import base64
from copy import deepcopy
from dataclasses import FrozenInstanceError
import hashlib
import hmac
import json

import pytest

from daily_stock_report.integrations.line import (
    LineBindingEvent, LineWebhookError, binding_message, verify_binding_events,
)


SECRET = "dummy-local-channel-secret-for-tests-only"
DESTINATION = "U" + "0" * 32
CODE = "AbCd0123_-" * 3 + "Az"
ACTOR = "synthetic_private_actor_01"
GROUP = "synthetic_private_group_01"


def candidate(*, source_type="user", event_id="evt_synthetic_01", redelivery=False):
    source = {"type": source_type, "userId": ACTOR}
    if source_type == "group":
        source["groupId"] = GROUP
    return {"type": "message", "mode": "active", "webhookEventId": event_id,
            "timestamp": 1712345678901, "deliveryContext": {"isRedelivery": redelivery},
            "source": source, "message": {"type": "text", "text": binding_message(CODE)}}


def encoded(events, *, destination=DESTINATION, **metadata):
    return json.dumps({"destination": destination, "events": events, **metadata}, ensure_ascii=False).encode("utf-8")


def signature_for(body, secret=SECRET):
    return base64.b64encode(hmac.new(secret.encode("ascii"), body, hashlib.sha256).digest()).decode("ascii")


def verified(body):
    return verify_binding_events(body, signature_for(body), channel_secret=SECRET, destination=DESTINATION)


def assert_error(code, body, *, signature=None, channel_secret=SECRET, destination=DESTINATION):
    supplied = signature_for(body) if signature is None else signature
    with pytest.raises(LineWebhookError) as caught:
        verify_binding_events(body, supplied, channel_secret=channel_secret, destination=destination)
    assert caught.value.code == code
    return caught.value


def test_given_valid_binding_code_when_formatting_then_command_is_exact():
    assert binding_message("A" * 32) == "綁定選股 " + "A" * 32
    assert binding_message(CODE) == "綁定選股 " + CODE


@pytest.mark.parametrize("code", [None, True, b"A" * 32, "", "A" * 31, "A" * 33, "漢" * 32,
                                 "A" * 31 + "=", "A" * 31 + " ", "A" * 31 + "/", "A" * 31 + "\n"])
def test_given_invalid_code_when_formatting_then_it_cannot_become_a_binding_command(code):
    with pytest.raises(LineWebhookError):
        binding_message(code)


@pytest.mark.parametrize("source_type", ["user", "group"])
def test_given_signed_binding_command_when_verifying_then_actor_target_and_typed_fields_are_preserved(source_type):
    original = candidate(source_type=source_type)
    result = verified(encoded([original]))
    assert isinstance(result, tuple) and len(result) == 1
    event = result[0]
    assert isinstance(event, LineBindingEvent)
    assert event.event_id == original["webhookEventId"] and event.source_type == source_type
    assert event.actor_id == ACTOR and event.target_id == (ACTOR if source_type == "user" else GROUP)
    assert event.binding_code == CODE and event.timestamp_ms == original["timestamp"]
    assert type(event.timestamp_ms) is int and event.is_redelivery is False


def test_given_original_unicode_and_whitespace_bytes_when_signed_then_no_reserialization_changes_the_hmac():
    event = candidate()
    event["message"]["text"] = " \n" + binding_message(CODE) + "\t "
    payload = {"destination": DESTINATION, "events": [event], "irrelevant": "漢字 😀"}
    body = (" \n" + json.dumps(payload, ensure_ascii=False, indent=2) + "\n ").encode("utf-8")
    result = verified(body)
    assert len(result) == 1 and result[0].binding_code == CODE
    compact = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    assert_error("invalid_signature", compact, signature=signature_for(body))


@pytest.mark.parametrize("change", ["body", "secret", "missing", "non_ascii", "bytes", "malformed", "wrong_signature"])
def test_given_invalid_signature_when_verifying_then_json_is_never_parsed(monkeypatch, change):
    body = encoded([candidate()])
    signed = signature_for(body)
    secret = SECRET
    if change == "body":
        body += b" "
    elif change == "secret":
        secret = "different-valid-dummy-channel-secret"
    elif change == "missing":
        signed = ""
    elif change == "non_ascii":
        signed = "非ASCII"
    elif change == "bytes":
        signed = signed.encode("ascii")
    elif change == "malformed":
        signed = "not base64!"
    else:
        signed = signature_for(body + b"different")

    def forbidden(*args, **kwargs):
        pytest.fail("Unverified LINE bytes must not reach the JSON decoder")

    monkeypatch.setattr(json, "loads", forbidden)
    with pytest.raises(LineWebhookError) as caught:
        verify_binding_events(body, signed, channel_secret=secret, destination=DESTINATION)
    assert caught.value.code == "invalid_signature"


def test_given_missing_signature_object_when_verifying_then_it_is_an_invalid_signature():
    with pytest.raises(LineWebhookError) as caught:
        verify_binding_events(encoded([]), None, channel_secret=SECRET, destination=DESTINATION)
    assert caught.value.code == "invalid_signature"


@pytest.mark.parametrize("secret", [None, b"X" * 16, "", "X" * 15, "X" * 513, " " * 16,
                                   "X" * 15 + "\n", "X" * 15 + "\x7f", "漢" * 16])
def test_given_invalid_channel_configuration_when_verifying_then_fixed_not_configured_is_returned(secret):
    assert_error("not_configured", encoded([]), channel_secret=secret)


@pytest.mark.parametrize("destination", [None, "", "U" + "0" * 31, "U" + "0" * 33,
                                        "U" + "A" * 32, "C" + "0" * 32, "U" + "g" * 32])
def test_given_invalid_bot_destination_configuration_when_verifying_then_it_is_not_configured(destination):
    assert_error("not_configured", encoded([]), destination=destination)


@pytest.mark.parametrize("length", [16, 512])
def test_given_visible_ascii_secret_at_each_boundary_when_verifying_then_configuration_is_accepted(length):
    secret = "X" * length
    body = encoded([])
    assert verify_binding_events(body, signature_for(body, secret), channel_secret=secret, destination=DESTINATION) == ()


def test_given_positional_secret_or_destination_when_calling_then_keyword_only_contract_is_enforced():
    body = encoded([])
    with pytest.raises(TypeError):
        verify_binding_events(body, signature_for(body), SECRET, DESTINATION)


@pytest.mark.parametrize("body", [b"", b"{", b"[]", b"null", b'"text"', b"true", b"{}", b'\xff'])
def test_given_signed_non_object_or_invalid_utf8_json_when_verifying_then_payload_is_rejected(body):
    assert_error("invalid_payload", body)


@pytest.mark.parametrize("malformation", ["duplicate_root", "duplicate_nested", "nan", "infinity", "overflow", "surrogate", "surrogate_key"])
def test_given_signed_ambiguous_json_when_verifying_then_every_layer_is_validated(malformation):
    if malformation == "duplicate_root":
        body = ('{"destination":"' + DESTINATION + '","events":[],"events":[]}').encode()
    elif malformation == "duplicate_nested":
        body = encoded([candidate()]).replace(b'"mode": "active"', b'"mode": "active", "mode": "standby"')
    elif malformation in ("nan", "infinity", "overflow"):
        literal = {"nan": "NaN", "infinity": "Infinity", "overflow": "1e10000"}[malformation]
        body = ('{"destination":"' + DESTINATION + '","events":[],"irrelevant":' + literal + '}').encode()
    elif malformation == "surrogate":
        body = ('{"destination":"' + DESTINATION + '","events":[],"irrelevant":"\\ud800"}').encode()
    else:
        body = ('{"destination":"' + DESTINATION + '","events":[],"\\udfff":"irrelevant"}').encode()
    assert_error("invalid_payload", body)


@pytest.mark.parametrize("events", [None, {}, "not an array", True])
def test_given_signed_non_array_events_when_verifying_then_payload_is_rejected(events):
    assert_error("invalid_payload", encoded(events))


def test_given_signed_other_bot_when_verifying_then_destination_must_match_exactly():
    assert_error("wrong_destination", encoded([candidate()], destination="U" + "1" * 32))


def test_given_empty_verification_events_when_verifying_then_empty_tuple_is_valid():
    assert verified(encoded([])) == ()


def test_given_body_at_and_above_limit_when_verifying_then_only_the_bounded_body_is_accepted():
    small = encoded([])
    at_limit = b" " * (262144 - len(small)) + small
    assert len(at_limit) == 262144 and verified(at_limit) == ()
    assert_error("body_too_large", at_limit + b" ")


def test_given_event_count_at_and_above_limit_when_verifying_then_array_limit_applies_even_to_ignored_events():
    ignored = {"type": "follow"}
    assert verified(encoded([ignored] * 100)) == ()
    assert_error("events_too_large", encoded([ignored] * 101))


@pytest.mark.parametrize("kind", ["ordinary", "bad_code_length", "bad_code_character", "wrong_prefix", "double_space", "extra_suffix", "non_text", "non_message", "standby", "room"])
def test_given_non_binding_events_when_verifying_then_no_identity_or_command_is_inferred(kind):
    event = candidate()
    if kind == "ordinary":
        event["message"]["text"] = "請幫我選強勢股，並發送通知"
    elif kind == "bad_code_length":
        event["message"]["text"] = "綁定選股 " + "A" * 31
    elif kind == "bad_code_character":
        event["message"]["text"] = "綁定選股 " + "A" * 31 + "/"
    elif kind == "wrong_prefix":
        event["message"]["text"] = "綁定 " + CODE
    elif kind == "double_space":
        event["message"]["text"] = "綁定選股  " + CODE
    elif kind == "extra_suffix":
        event["message"]["text"] += " please"
    elif kind == "non_text":
        event["message"] = {"type": "image"}
    elif kind == "non_message":
        event = {"type": "follow"}
    elif kind == "standby":
        event["mode"] = "standby"
    else:
        event["source"] = {"type": "room", "roomId": "ignored_room"}
    assert verified(encoded([event])) == ()


def test_given_ordinary_text_with_no_candidate_fields_when_verifying_then_it_is_not_full_schema_validation():
    event = {"type": "message", "message": {"type": "text", "text": "ordinary chat"}}
    assert verified(encoded([event])) == ()


@pytest.mark.parametrize("field", ["source", "webhookEventId", "timestamp", "deliveryContext", "mode"])
def test_given_binding_candidate_missing_required_field_when_verifying_then_invalid_event(field):
    event = candidate()
    event.pop(field)
    assert_error("invalid_event", encoded([event]))


def test_given_group_binding_without_actor_when_verifying_then_it_cannot_identify_an_authorized_member():
    event = candidate(source_type="group")
    event["source"].pop("userId")
    assert_error("missing_actor", encoded([event]))


@pytest.mark.parametrize("field", ["userId", "groupId"])
def test_given_binding_candidate_missing_source_identity_when_verifying_then_invalid_event(field):
    event = candidate(source_type="group" if field == "groupId" else "user")
    event["source"].pop(field)
    assert_error("invalid_event", encoded([event]))


@pytest.mark.parametrize("timestamp", [0, 2 ** 63 - 1])
def test_given_int64_timestamp_boundary_when_verifying_then_exact_integer_is_preserved(timestamp):
    event = candidate()
    event["timestamp"] = timestamp
    assert verified(encoded([event]))[0].timestamp_ms == timestamp


@pytest.mark.parametrize("timestamp", [-1, 2 ** 63, True, False, 1.0, "1712345678901", None])
def test_given_invalid_timestamp_when_verifying_then_bool_or_out_of_range_is_not_coerced(timestamp):
    event = candidate()
    event["timestamp"] = timestamp
    assert_error("invalid_event", encoded([event]))


@pytest.mark.parametrize("value", [None, 0, 1, "false", [], {}])
def test_given_non_boolean_redelivery_when_verifying_then_invalid_event(value):
    event = candidate()
    event["deliveryContext"]["isRedelivery"] = value
    assert_error("invalid_event", encoded([event]))


@pytest.mark.parametrize("value", [None, "", "invalid", True])
def test_given_candidate_with_invalid_binding_mode_when_verifying_then_invalid_event(value):
    event = candidate()
    event["mode"] = value
    assert_error("invalid_event", encoded([event]))


@pytest.mark.parametrize("field", ["actor", "target", "event_id"])
@pytest.mark.parametrize("value", ["", "A" * 129, "contains space", "slash/invalid", "漢字", True])
def test_given_invalid_opaque_identity_when_verifying_then_it_is_not_normalized_or_guessed(field, value):
    event = candidate(source_type="group" if field == "target" else "user")
    if field == "event_id":
        event["webhookEventId"] = value
    else:
        event["source"]["groupId" if field == "target" else "userId"] = value
    assert_error("invalid_event", encoded([event]))


def test_given_maximum_opaque_identities_when_verifying_then_internal_provider_formats_are_not_assumed():
    event = candidate(source_type="group", event_id="E" * 128)
    event["source"].update(userId="A" * 128, groupId="G" * 128)
    observed = verified(encoded([event]))[0]
    assert observed.event_id == "E" * 128 and observed.actor_id == "A" * 128 and observed.target_id == "G" * 128


@pytest.mark.parametrize("flags", [(False, False), (False, True), (True, False), (True, True)])
def test_given_repeated_identical_event_when_verifying_then_duplicate_is_single_and_redelivery_is_or(flags):
    first = candidate(redelivery=flags[0])
    second = candidate(redelivery=flags[1])
    events = verified(encoded([first, second]))
    assert len(events) == 1 and events[0].is_redelivery is any(flags)


@pytest.mark.parametrize("field", ["actor", "target", "code", "timestamp", "source_type"])
def test_given_same_event_id_with_conflicting_observation_when_verifying_then_batch_is_rejected_atomically(field):
    first = candidate(source_type="group")
    second = deepcopy(first)
    if field == "actor":
        second["source"]["userId"] = "different_actor"
    elif field == "target":
        second["source"]["groupId"] = "different_group"
    elif field == "code":
        second["message"]["text"] = binding_message("Z" * 32)
    elif field == "timestamp":
        second["timestamp"] += 1
    else:
        # Preserve the same actor and target to isolate the source-type conflict.
        first["source"]["groupId"] = ACTOR
        second["source"] = {"type": "user", "userId": ACTOR}
    unrelated = candidate(event_id="evt_unrelated_02")
    assert_error("conflicting_event", encoded([unrelated, first, second]))


def test_given_distinct_event_ids_with_same_binding_when_verifying_then_cross_request_or_intent_dedupe_is_not_invented():
    body = encoded([candidate(event_id="first_event"), candidate(event_id="second_event")])
    events = verified(body)
    assert len(events) == 2 and {event.event_id for event in events} == {"first_event", "second_event"}
    assert verified(body) == events


def test_given_verified_event_when_mutating_or_logging_then_it_is_frozen_and_private_fields_are_hidden():
    event = verified(encoded([candidate(source_type="group")]))[0]
    for private in (ACTOR, GROUP, CODE):
        assert private not in repr(event)
    with pytest.raises(FrozenInstanceError):
        event.binding_code = "Z" * 32
    with pytest.raises(FrozenInstanceError):
        event.actor_id = "another_actor"
    with pytest.raises(FrozenInstanceError):
        event.is_redelivery = True


def test_given_private_material_in_rejected_bytes_when_logging_error_then_only_fixed_error_information_is_visible():
    body = encoded([candidate(source_type="group")], private_marker="PRIVATE_PAYLOAD_MARKER")
    supplied = signature_for(body + b"changed")
    error = assert_error("invalid_signature", body, signature=supplied)
    assert str(error) == "invalid_signature"
    for private in (ACTOR, GROUP, CODE, SECRET, supplied, "PRIVATE_PAYLOAD_MARKER", body.decode("utf-8")):
        assert private not in str(error) and private not in repr(error)


def test_given_verified_local_fixture_when_network_is_unavailable_then_pure_verification_still_succeeds(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Signature verification must not make third-party requests")

    monkeypatch.setattr("urllib.request.urlopen", forbidden)
    assert verified(encoded([candidate()]))[0].binding_code == CODE


def test_official_line_signature_reference_vector():
    # Public documentation's dummy vector, not a live channel credential.
    # https://developers.line.biz/en/docs/messaging-api/verify-webhook-signature/
    body = b'{"destination":"U8e742f61d673b39c7fff3cecb7536ef0","events":[]}'
    assert verify_binding_events(body, 'GhRKmvmHys4Pi8DxkF4+EayaH0OqtJtaZxgTD9fMDLs=',
                                 channel_secret='8c570fa6dd201bb328f1c1eac23a96d8',
                                 destination='U8e742f61d673b39c7fff3cecb7536ef0') == ()
