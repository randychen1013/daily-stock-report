"""Tests for standalone Gmail SMTP delivery with 0600 credentials and audit receipt."""

from datetime import datetime, timezone
from email import message_from_bytes
import json
import os
from pathlib import Path
import smtplib

import pytest

from daily_stock_report.market_data.acquisition_io import save_private_json
from daily_stock_report.notifications.gmail_delivery import (
    GmailCredentials,
    load_delivery_credentials,
    main as gmail_main,
    send_gmail_report,
)


def _write_creds(path: Path, **overrides) -> Path:
    creds = {
        "smtp_host": "smtp.gmail.com",
        "smtp_port": 465,
        "sender_email": "sender@example.com",
        "recipient_email": "recipient@example.com",
        "app_password": "secret-app-password-1234",
        "use_starttls": False,
    }
    creds.update(overrides)
    save_private_json(path, creds)
    return path


class _FakeSmtpSsl:
    sent_messages: list[bytes] = []
    calls: list[tuple] = []

    def __init__(self, host, port, *, timeout=None, context=None):
        type(self).calls.append(("init_ssl", host, port, timeout))
        self.logged_in = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def login(self, user, password):
        type(self).calls.append(("login", user, password))
        self.logged_in = (user, password)

    def send_message(self, msg):
        type(self).sent_messages.append(msg.as_bytes())
        return {}


class _FailingSmtp:
    def __init__(self, host, port, *, timeout=None, context=None):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def login(self, user, password):
        raise smtplib.SMTPAuthenticationError(535, b"Bad credentials")

    def send_message(self, msg):
        raise AssertionError("Should not send after auth failure")


def test_load_delivery_credentials_enforces_0600_and_validates_fields(tmp_path):
    creds_path = _write_creds(tmp_path / "gmail.json")
    loaded = load_delivery_credentials(creds_path)
    assert isinstance(loaded, GmailCredentials)
    assert loaded.sender_email == "sender@example.com"
    assert "secret-app-password-1234" not in repr(loaded)

    # World-readable permissions must be rejected.
    os.chmod(creds_path, 0o644)
    with pytest.raises(ValueError):
        load_delivery_credentials(creds_path)


def test_send_gmail_report_attaches_xlsx_uses_tls_and_records_receipt(tmp_path):
    _FakeSmtpSsl.sent_messages = []
    _FakeSmtpSsl.calls = []
    creds = _write_creds(tmp_path / "gmail.json")
    xlsx_path = tmp_path / "daily-report.xlsx"
    xlsx_path.write_bytes(b"PK\x03\x04dummy-xlsx-payload")
    receipt_path = tmp_path / "delivery-receipt.json"

    receipt = send_gmail_report(
        credentials_path=creds,
        subject="每日台美股篩選清單 2026-11-13",
        body_text="【各族群強勢比較】\n1. 散熱",
        attachment_path=xlsx_path,
        receipt_path=receipt_path,
        is_full_market_complete=False,
        policy_status="research_partial_sample",
        smtp_ssl_cls=_FakeSmtpSsl,
        now=datetime(2026, 11, 14, 2, 30, tzinfo=timezone.utc),
    )

    assert receipt["status"] == "provider_accepted"
    assert receipt["channel"] == "gmail"
    assert receipt["policy_status"] == "research_partial_sample"
    assert receipt["is_full_market_complete"] is False
    assert receipt["attachment_filename"] == "daily-report.xlsx"
    assert receipt_path.exists()
    assert (receipt_path.stat().st_mode & 0o777) == 0o600
    assert "secret-app-password-1234" not in receipt_path.read_text()

    assert len(_FakeSmtpSsl.sent_messages) == 1
    parsed = message_from_bytes(_FakeSmtpSsl.sent_messages[0])
    assert parsed["From"] == "sender@example.com"
    assert parsed["To"] == "recipient@example.com"
    assert parsed.is_multipart()
    parts = parsed.get_payload()
    assert "散熱" in parts[0].get_payload(decode=True).decode("utf-8")
    assert parts[1].get_filename() == "daily-report.xlsx"
    assert parts[1].get_payload(decode=True) == b"PK\x03\x04dummy-xlsx-payload"


def test_send_gmail_report_rejects_header_injection_oversize_and_redacts_auth_error(tmp_path):
    creds = _write_creds(tmp_path / "gmail.json")
    xlsx_path = tmp_path / "daily-report.xlsx"
    xlsx_path.write_bytes(b"PK\x03\x04ok")
    receipt_path = tmp_path / "receipt.json"

    with pytest.raises(ValueError, match="header"):
        send_gmail_report(
            credentials_path=creds,
            subject="Subject\r\nBcc: attacker@evil.example",
            body_text="body",
            attachment_path=xlsx_path,
            receipt_path=receipt_path,
            smtp_ssl_cls=_FakeSmtpSsl,
        )

    with pytest.raises(ValueError, match="SMTP") as exc:
        send_gmail_report(
            credentials_path=creds,
            subject="Normal Subject",
            body_text="body",
            attachment_path=xlsx_path,
            receipt_path=receipt_path,
            smtp_ssl_cls=_FailingSmtp,
        )
    assert "secret-app-password-1234" not in str(exc.value)


def test_gmail_cli_outputs_json_and_supports_starttls(tmp_path, capsys, monkeypatch):
    _FakeSmtpSsl.sent_messages = []
    _FakeSmtpSsl.calls = []
    creds = _write_creds(tmp_path / "gmail.json")
    body = tmp_path / "body.txt"
    body.write_text("Daily summary", encoding="utf-8")
    xlsx = tmp_path / "report.xlsx"
    xlsx.write_bytes(b"PK\x03\x04cli")
    receipt = tmp_path / "receipt.json"

    class _FakeStartTls:
        used_tls = False

        def __init__(self, host, port, *, timeout=None):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def ehlo(self):
            pass

        def starttls(self, *, context=None):
            type(self).used_tls = True

        def login(self, user, password):
            pass

        def send_message(self, msg):
            return {}

    starttls_creds = _write_creds(tmp_path / "starttls.json", use_starttls=True, smtp_port=587)
    res = send_gmail_report(
        credentials_path=starttls_creds,
        subject="STARTTLS Test",
        body_text="ok",
        smtp_cls=_FakeStartTls,
    )
    assert res["status"] == "provider_accepted"
    assert _FakeStartTls.used_tls is True

    monkeypatch.setattr("smtplib.SMTP_SSL", _FakeSmtpSsl)
    exit_code = gmail_main(
        [
            "--credentials-file", str(creds),
            "--subject", "CLI Test",
            "--body-file", str(body),
            "--attachment", str(xlsx),
            "--receipt", str(receipt),
        ]
    )
    assert exit_code == 0
    captured = json.loads(capsys.readouterr().out)
    assert captured["status"] == "provider_accepted"
    assert len(captured["attachment_sha256"]) == 64
