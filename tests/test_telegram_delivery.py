"""TDD tests for Telegram Bot daily report delivery, chat discovery, security, and idempotency."""

import json
from pathlib import Path

import pytest

from daily_stock_report.market_data.acquisition_io import save_private_json
from daily_stock_report.notifications.telegram_delivery import (
    deliver_telegram_report,
    discover_telegram_chat_ids,
    load_telegram_credentials,
    register_channel_in_daily_config,
)


def _sample_result(tmp_path: Path, body_text: str = "每日報告重點\n" + "台" * 4500) -> dict[str, object]:
    body = tmp_path / "daily-report-body.txt"
    body.write_text(body_text, encoding="utf-8")
    body.chmod(0o600)
    xlsx = tmp_path / "daily-report.xlsx"
    xlsx.write_bytes(b"PK-fixture-xlsx-bytes")
    xlsx.chmod(0o600)
    return {
        "snapshot_id": "snap-tg-1",
        "body_path": str(body),
        "xlsx_path": str(xlsx),
        "markets": {"TW": {"as_of": "2026-11-16"}, "US": {"as_of": "2026-11-13"}},
    }


def test_telegram_delivery_sends_chunked_text_and_xlsx_document_and_deduplicates(tmp_path):
    state = tmp_path / "state"
    state.mkdir(mode=0o700)
    creds = tmp_path / "telegram.json"
    token = "123456:AAFakeSecretTokenValueForTests"
    save_private_json(creds, {"bot_token": token, "chat_ids": ["987654321", "@my_channel"]})

    calls: list[tuple[str, str, dict[str, str], bytes]] = []

    def transport(method: str, url: str, headers: dict[str, str], body: bytes) -> tuple[int, bytes]:
        assert url.startswith(f"https://api.telegram.org/bot{token}/")
        calls.append((method, url, dict(headers), body))
        return 200, json.dumps({"ok": True, "result": {"message_id": len(calls)}}).encode("utf-8")

    result = _sample_result(tmp_path)
    status = deliver_telegram_report(creds, result, state, transport=transport)
    assert status["status"] == "provider_accepted"
    assert status["snapshot_id"] == "snap-tg-1"
    assert token not in json.dumps(status)

    # 2 chat_ids * (2 chunked messages + 1 xlsx document) = 6 API calls
    msg_calls = [c for c in calls if c[1].endswith("/sendMessage")]
    doc_calls = [c for c in calls if c[1].endswith("/sendDocument")]
    assert len(msg_calls) == 4
    assert len(doc_calls) == 2
    assert all(len(json.loads(c[3])["text"]) <= 4000 for c in msg_calls)
    assert all(b"PK-fixture-xlsx-bytes" in c[3] and b"daily-report.xlsx" in c[3] for c in doc_calls)

    # Repeat run for same snapshot/credentials is deduplicated and makes zero network requests.
    repeat = deliver_telegram_report(
        creds,
        result,
        state,
        transport=lambda *_: pytest.fail("duplicate snapshot must not resend"),
    )
    assert repeat["status"] == "already_accepted"


def test_telegram_delivery_isolates_failure_and_never_leaks_token_or_retries_ambiguously(tmp_path):
    state = tmp_path / "state"
    state.mkdir(mode=0o700)
    creds = tmp_path / "telegram.json"
    token = "999999:BBTopSecretTelegramTokenDoNotLeak"
    save_private_json(creds, {"bot_token": token, "chat_ids": ["111222333"]})

    attempts = 0

    def failing_transport(method: str, url: str, headers: dict[str, str], body: bytes):
        nonlocal attempts
        attempts += 1
        raise TimeoutError(f"failed hitting {url} with {token}")

    result = _sample_result(tmp_path, "short summary")
    status = deliver_telegram_report(creds, result, state, transport=failing_transport)
    assert status["status"] == "delivery_unknown"
    assert token not in json.dumps(status)
    assert "111222333" not in json.dumps(status)

    # Second run must not blindly retry after ambiguous failure.
    repeat = deliver_telegram_report(
        creds,
        result,
        state,
        transport=lambda *_: pytest.fail("ambiguous failure must not retry automatically"),
    )
    assert repeat["status"] == "delivery_unknown"
    assert attempts == 1


def test_telegram_credentials_validation_rejects_bad_permissions_symlinks_and_tokens(tmp_path):
    bad_perms = tmp_path / "public.json"
    bad_perms.write_text(json.dumps({"bot_token": "123:abc", "chat_ids": ["12345"]}), encoding="utf-8")
    bad_perms.chmod(0o644)
    with pytest.raises(ValueError):
        load_telegram_credentials(bad_perms)

    good = tmp_path / "good.json"
    save_private_json(good, {"bot_token": "12345:validToken_XYZ", "chat_ids": [12345]})
    loaded = load_telegram_credentials(good)
    assert loaded.chat_ids == ("12345",)
    assert "validToken_XYZ" not in repr(loaded)

    link = tmp_path / "link.json"
    link.symlink_to(good)
    with pytest.raises(ValueError):
        load_telegram_credentials(link)

    bad_chat = tmp_path / "bad-chat.json"
    save_private_json(bad_chat, {"bot_token": "12345:validToken_XYZ", "chat_ids": ["not valid!"]})
    with pytest.raises(ValueError):
        load_telegram_credentials(bad_chat)


def test_discover_telegram_chat_ids_and_register_daily_config(tmp_path):
    token = "55555:CCDiscoveryTokenXYZ"

    def fake_get(method: str, url: str, headers: dict[str, str], body: bytes):
        assert method == "GET" and url == f"https://api.telegram.org/bot{token}/getUpdates"
        return 200, json.dumps(
            {
                "ok": True,
                "result": [
                    {"update_id": 1, "message": {"chat": {"id": 424242, "type": "private", "username": "alice"}}},
                    {"update_id": 2, "my_chat_member": {"chat": {"id": -1009988, "type": "supergroup", "title": "Desk"}}},
                ],
            }
        ).encode("utf-8")

    found = discover_telegram_chat_ids(token, transport=fake_get)
    assert [row["chat_id"] for row in found] == ["424242", "-1009988"]

    cfg_path = tmp_path / "daily-update.json"
    save_private_json(
        cfg_path,
        {
            "schema": "daily-update-v1",
            "gmail_credentials": "data/local/gmail-credentials.json",
            "line_credentials": "data/local/line-delivery-credentials.json",
            "notion_credentials": "data/local/notion-delivery-credentials.json",
            "sources": {},
            "output_root": "out",
            "state_dir": "state",
        },
    )
    register_channel_in_daily_config(cfg_path, "telegram_credentials", "data/local/telegram-delivery-credentials.json")
    updated = json.loads(cfg_path.read_text(encoding="utf-8"))
    assert updated["telegram_credentials"] == "data/local/telegram-delivery-credentials.json"
    # Uncreated placeholder files should not leave broken missing_credentials blockers unless present
    assert updated["gmail_credentials"] is None
    assert updated["line_credentials"] is None
    assert updated["notion_credentials"] is None
