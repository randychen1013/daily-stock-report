"""Private Telegram Bot delivery (sendMessage summary + sendDocument .xlsx) with 0600 receipts."""

from argparse import ArgumentParser
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
import getpass
import hashlib
import json
from pathlib import Path
import re
import secrets
from urllib.error import HTTPError
from urllib.request import Request, build_opener

from ..market_data.acquisition_io import _NoRedirect, load_private, save_private_json, strict_json
from .formats import _chunks

_TELEGRAM_TOKEN_RE = re.compile(r"^\d{3,20}:[A-Za-z0-9_-]{3,200}$")
_TELEGRAM_URL_RE = re.compile(
    r"^https://api\.telegram\.org/bot\d{3,20}:[A-Za-z0-9_-]{3,200}/(sendMessage|sendDocument|getUpdates)$"
)
_NUMERIC_CHAT_ID_RE = re.compile(r"^-?\d{1,20}$")
_USERNAME_CHAT_ID_RE = re.compile(r"^@[A-Za-z0-9_]{5,64}$")
_MAX_DOCUMENT_BYTES = 45 * 1024 * 1024
_XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@dataclass(frozen=True)
class TelegramCredentials:
    """Private 0600 Telegram Bot configuration; bot_token is redacted from repr."""

    chat_ids: tuple[str, ...]
    bot_token: str = field(repr=False)


def validate_telegram_token(value: object) -> str:
    """Validate Telegram BotFather token shape without control characters or whitespace."""
    if not isinstance(value, str):
        raise ValueError("Invalid Telegram bot token")
    cleaned = value.strip()
    if not _TELEGRAM_TOKEN_RE.fullmatch(cleaned):
        raise ValueError("Invalid Telegram bot token")
    return cleaned


def validate_telegram_chat_id(value: object) -> str:
    """Validate numeric Telegram user/group/channel ID or public @channel username."""
    if isinstance(value, bool):
        raise ValueError("Invalid Telegram chat_id")
    if isinstance(value, int):
        text = str(value)
    elif isinstance(value, str):
        text = value.strip()
    else:
        raise ValueError("Invalid Telegram chat_id")
    if not (_NUMERIC_CHAT_ID_RE.fullmatch(text) or _USERNAME_CHAT_ID_RE.fullmatch(text)):
        raise ValueError("Invalid Telegram chat_id")
    return text


def load_telegram_credentials(path: str | Path) -> TelegramCredentials:
    """Read 0600 non-symlink Telegram Bot credentials safely."""
    raw = strict_json(load_private(Path(path)))
    if not isinstance(raw, Mapping):
        raise ValueError("Telegram credentials JSON must be an object")
    bot_token = validate_telegram_token(raw.get("bot_token"))
    raw_chats = raw.get("chat_ids")
    if not isinstance(raw_chats, list) or not raw_chats:
        raise ValueError("Telegram chat_ids must be a non-empty list")
    normalized = tuple(validate_telegram_chat_id(item) for item in raw_chats)
    if len(set(normalized)) != len(normalized):
        raise ValueError("Duplicate Telegram chat_id values")
    return TelegramCredentials(chat_ids=normalized, bot_token=bot_token)


def _telegram_request(
    method: str,
    url: str,
    headers: Mapping[str, str],
    body: bytes | None,
    *,
    transport=None,
) -> dict[str, object]:
    if not _TELEGRAM_URL_RE.fullmatch(url):
        raise ValueError("Telegram endpoint URL is not allowed")
    try:
        if transport is None:
            request = Request(url, data=body, headers=dict(headers), method=method)
            with build_opener(_NoRedirect()).open(request, timeout=30) as response:
                status = response.status
                raw = response.read(1024 * 1024 + 1)
        else:
            status, raw = transport(method, url, dict(headers), body or b"")
        if not 200 <= status < 300 or not isinstance(raw, bytes) or len(raw) > 1024 * 1024:
            raise ValueError
        parsed = strict_json(raw)
        if not isinstance(parsed, dict) or parsed.get("ok") is not True:
            raise ValueError
        return parsed
    except (HTTPError, Exception):
        # Never re-raise transport exceptions directly because URLs contain bot<token>.
        raise ValueError("Telegram provider acceptance is unconfirmed") from None


def _encode_multipart_document(
    *,
    chat_id: str,
    caption: str,
    filename: str,
    file_bytes: bytes,
) -> tuple[bytes, str]:
    boundary = f"dsr-{secrets.token_hex(16)}"
    safe_name = filename.replace('"', "").replace("\r", "").replace("\n", "") or "daily-report.xlsx"
    parts = [
        (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="chat_id"\r\n\r\n{chat_id}\r\n'
        ).encode("utf-8"),
        (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="caption"\r\n\r\n{caption}\r\n'
        ).encode("utf-8"),
        (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="document"; filename="{safe_name}"\r\n'
            f"Content-Type: {_XLSX_MIME}\r\n\r\n"
        ).encode("utf-8")
        + file_bytes
        + f"\r\n--{boundary}--\r\n".encode("utf-8"),
    ]
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def send_telegram_report(
    creds: TelegramCredentials,
    result: Mapping[str, object],
    *,
    transport=None,
) -> dict[str, object]:
    """Send chunked report text and optional .xlsx workbook via Telegram Bot API."""
    body_path = Path(str(result["body_path"]))
    if body_path.is_symlink() or not body_path.is_file():
        raise ValueError("Report body file is unavailable")
    body_text = body_path.read_text(encoding="utf-8")

    xlsx_bytes: bytes | None = None
    xlsx_name = "daily-report.xlsx"
    xlsx_raw = result.get("xlsx_path")
    if xlsx_raw:
        xlsx_path = Path(str(xlsx_raw))
        if xlsx_path.is_symlink() or not xlsx_path.is_file():
            raise ValueError("Report attachment file is unavailable")
        if xlsx_path.stat().st_size > _MAX_DOCUMENT_BYTES:
            raise ValueError("Report attachment exceeds Telegram 45 MB limit")
        xlsx_bytes = xlsx_path.read_bytes()
        xlsx_name = xlsx_path.name

    markets = result.get("markets") if isinstance(result.get("markets"), Mapping) else {}
    tw_date = (markets.get("TW") or {}).get("as_of", "") if isinstance(markets.get("TW"), Mapping) else ""
    us_date = (markets.get("US") or {}).get("as_of", "") if isinstance(markets.get("US"), Mapping) else ""
    caption = f"台美股每日篩選報表 ({tw_date} / {us_date})" if tw_date or us_date else "台美股每日篩選報表"

    msg_url = f"https://api.telegram.org/bot{creds.bot_token}/sendMessage"
    doc_url = f"https://api.telegram.org/bot{creds.bot_token}/sendDocument"

    msg_count = 0
    doc_count = 0
    for chat_id in creds.chat_ids:
        for chunk in _chunks(body_text, 4000):
            payload = json.dumps(
                {"chat_id": chat_id, "text": chunk, "disable_web_page_preview": True},
                ensure_ascii=False,
            ).encode("utf-8")
            _telegram_request(
                "POST",
                msg_url,
                {"Content-Type": "application/json"},
                payload,
                transport=transport,
            )
            msg_count += 1
        if xlsx_bytes is not None:
            multi_body, content_type = _encode_multipart_document(
                chat_id=chat_id,
                caption=caption,
                filename=xlsx_name,
                file_bytes=xlsx_bytes,
            )
            _telegram_request(
                "POST",
                doc_url,
                {"Content-Type": content_type},
                multi_body,
                transport=transport,
            )
            doc_count += 1

    return {
        "status": "provider_accepted",
        "chat_count": len(creds.chat_ids),
        "message_count": msg_count,
        "document_count": doc_count,
    }


def deliver_telegram_report(
    credentials_path: str | Path | None,
    result: Mapping[str, object],
    state_dir: str | Path,
    *,
    transport=None,
) -> dict[str, object]:
    """Deliver Telegram report idempotently with 0600 receipt tracking."""
    if not credentials_path:
        return {"status": "not_configured"}
    path = Path(credentials_path)
    if path.is_symlink():
        return {"status": "invalid_credentials"}
    if not path.is_file():
        return {"status": "missing_credentials"}
    try:
        creds = load_telegram_credentials(path)
    except Exception:
        return {"status": "invalid_credentials"}

    snapshot_id = str(result["snapshot_id"])
    identity = hashlib.sha256(
        (snapshot_id + ":telegram").encode("utf-8")
        + json.dumps({"chat_ids": list(creds.chat_ids)}, sort_keys=True).encode("utf-8")
    ).hexdigest()
    receipt_path = Path(state_dir) / f"telegram-{identity}.json"
    if receipt_path.exists():
        previous = strict_json(load_private(receipt_path))
        return {
            "status": "already_accepted" if previous.get("status") == "provider_accepted" else "delivery_unknown",
            "snapshot_id": snapshot_id,
        }

    save_private_json(receipt_path, {"status": "sending", "snapshot_id": snapshot_id})
    try:
        accepted = send_telegram_report(creds, result, transport=transport)
        save_private_json(receipt_path, {**accepted, "snapshot_id": snapshot_id}, replace=True)
        return {"status": "provider_accepted", "snapshot_id": snapshot_id}
    except Exception:
        save_private_json(
            receipt_path,
            {"status": "delivery_unknown", "snapshot_id": snapshot_id, "error_code": "telegram_delivery_unconfirmed"},
            replace=True,
        )
        return {"status": "delivery_unknown", "snapshot_id": snapshot_id}


def discover_telegram_chat_ids(bot_token: str, *, transport=None) -> list[dict[str, str]]:
    """Query Telegram getUpdates to list unique recent chats that messaged the bot."""
    token = validate_telegram_token(bot_token)
    url = f"https://api.telegram.org/bot{token}/getUpdates"
    payload = _telegram_request("GET", url, {}, None, transport=transport)
    updates = payload.get("result")
    if not isinstance(updates, list):
        return []
    seen: set[str] = set()
    chats: list[dict[str, str]] = []
    for item in updates:
        if not isinstance(item, Mapping):
            continue
        chat_obj = None
        for wrapper in ("message", "edited_message", "channel_post", "my_chat_member", "chat_member"):
            sub = item.get(wrapper)
            if isinstance(sub, Mapping) and isinstance(sub.get("chat"), Mapping):
                chat_obj = sub["chat"]
                break
        if chat_obj is None or "id" not in chat_obj:
            continue
        cid = validate_telegram_chat_id(chat_obj["id"])
        if cid in seen:
            continue
        seen.add(cid)
        label = str(chat_obj.get("title") or chat_obj.get("username") or chat_obj.get("first_name") or cid)
        chats.append({"chat_id": cid, "type": str(chat_obj.get("type") or ""), "label": label})
    return chats


def register_channel_in_daily_config(
    config_path: str | Path,
    channel_key: str,
    credentials_value: str,
) -> Path:
    """Set configured channel path in daily-update.json and null unused missing placeholders."""
    path = Path(config_path)
    cfg = dict(strict_json(load_private(path)))
    cfg[channel_key] = credentials_value
    for key in ("gmail_credentials", "telegram_credentials", "line_credentials", "notion_credentials"):
        if key == channel_key:
            continue
        val = cfg.get(key)
        if isinstance(val, str) and val and not Path(val).is_file():
            cfg[key] = None
    save_private_json(path, cfg, replace=True)
    return path


def main(argv: Sequence[str] | None = None) -> int:
    parser = ArgumentParser(description="Configure Telegram Bot delivery securely (0600)")
    parser.add_argument("--init", action="store_true", help="Prompt for Bot token, discover chat_id, and save credentials")
    parser.add_argument(
        "--credentials-out",
        type=Path,
        default=Path("data/local/telegram-delivery-credentials.json"),
    )
    parser.add_argument("--register-config", type=Path, help="Optional daily-update.json path to register channel")
    args = parser.parse_args(argv)
    if not args.init:
        parser.print_help()
        return 1

    token = validate_telegram_token(getpass.getpass("請貼上 @BotFather 的 Bot Token（輸入不回顯）："))
    chats = discover_telegram_chat_ids(token)
    if not chats:
        raise SystemExit(
            "找不到最近對話的 chat_id。請先在 Telegram 點開你的 Bot 按「Start」並傳一句 hi，再重新執行一次。"
        )
    print("偵測到以下對話：")
    for idx, ch in enumerate(chats, start=1):
        print(f"  {idx}. {ch['label']} ({ch['type']}, chat_id={ch['chat_id']})")
    if len(chats) == 1:
        chosen = chats[0]["chat_id"]
    else:
        raw_choice = input(f"請選擇接收通知的對話編號 [1-{len(chats)}]（預設 1）：").strip() or "1"
        chosen = chats[int(raw_choice) - 1]["chat_id"]

    save_private_json(args.credentials_out, {"bot_token": token, "chat_ids": [chosen]}, replace=True)
    print(f"已將 Telegram 憑證安全寫入（0600）：{args.credentials_out}")
    if args.register_config is not None:
        register_channel_in_daily_config(args.register_config, "telegram_credentials", str(args.credentials_out))
        print(f"已同步更新排程設定檔：{args.register_config}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
