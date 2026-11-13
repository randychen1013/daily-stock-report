"""Production Django reports redact real LINE service locals after DB failures."""

import base64
import hmac
import json
from pathlib import Path
import sys

import pytest
from django.contrib.auth import get_user_model
from django.db import OperationalError
from django.views.debug import ExceptionReporter

from daily_stock_report.webapp.line_services import create_line_link_intent, receive_line_binding_webhook
from daily_stock_report.webapp.models import LineLinkIntent, LineLinkReceipt


pytestmark = pytest.mark.django_db
SECRET = "dummy-diagnostics-local-channel-secret-only"
BOT = "U" + "0" * 32


@pytest.fixture
def owner(settings):
    settings.DEBUG = False
    settings.LINE_CHANNEL_SECRET = SECRET
    settings.LINE_BOT_USER_ID = BOT
    return get_user_model().objects.create_user("diagnostic-owner")


def fail_database(*args, **kwargs):
    # No SQLite retryable cause: this must remain an unexpected DB exception.
    raise OperationalError("synthetic nonretryable database failure")


def assert_service_report_is_redacted(action, function, required_names):
    try:
        action()
    except OperationalError:
        reporter = ExceptionReporter(None, *sys.exc_info())
        data = reporter.get_traceback_data()
    else:
        pytest.fail("The injected nonretryable database failure must propagate")

    frames = [frame for frame in data["frames"]
              if Path(frame.get("filename", "")).name == "line_services.py"
              and frame.get("function") == function]
    found_expected_service_frame = bool(frames)
    assert found_expected_service_frame, "The real Django report must include the failing service frame"
    names = {name for frame in frames for name, _ in frame["vars"]}
    found_expected_sensitive_locals = required_names <= names
    assert found_expected_sensitive_locals, "The failure must occur after sensitive service locals exist"
    expected_mask = repr(reporter.filter.cleansed_substitute)
    all_service_locals_are_masked = all(value == expected_mask for frame in frames for _, value in frame["vars"])
    # Assert only a boolean so RED diagnostics never print the captured values.
    assert all_service_locals_are_masked, "Django must mask every local in this LINE service frame"


def test_given_create_fails_after_code_generation_when_production_reporter_runs_then_all_service_locals_are_masked(owner, monkeypatch):
    with monkeypatch.context() as scoped:
        scoped.setattr(LineLinkIntent.objects, "create", fail_database)
        assert_service_report_is_redacted(lambda: create_line_link_intent(owner, kind="user"),
                                          "create_line_link_intent", {"code", "message", "_"})
    assert LineLinkIntent.objects.count() == 0


def test_given_signed_receive_fails_after_verification_when_production_reporter_runs_then_body_signature_and_secret_are_masked(owner, monkeypatch):
    ticket = create_line_link_intent(owner, kind="user")
    event = {"type": "message", "mode": "active", "webhookEventId": "diagnostic_event",
             "timestamp": 0, "deliveryContext": {"isRedelivery": False},
             "source": {"type": "user", "userId": "diagnostic_private_actor"},
             "message": {"type": "text", "text": ticket.message}}
    body = json.dumps({"destination": BOT, "events": [event]}, ensure_ascii=False).encode("utf-8")
    signature = base64.b64encode(hmac.digest(SECRET.encode("ascii"), body, "sha256")).decode("ascii")
    with monkeypatch.context() as scoped:
        scoped.setattr(LineLinkIntent.objects, "filter", fail_database)
        assert_service_report_is_redacted(lambda: receive_line_binding_webhook(body, signature),
                                          "receive_line_binding_webhook", {"body", "signature", "secret", "events"})
    assert LineLinkIntent.objects.get(pk=ticket.intent_id).state == "pending"
    assert LineLinkReceipt.objects.count() == 0
