"""Standalone, secure Gmail/SMTP report delivery without printing secrets or guessing recipients."""

from argparse import ArgumentParser
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.message import EmailMessage
import hashlib
import json
import os
from pathlib import Path
import re
import smtplib
import ssl
import stat
from urllib.parse import quote

from ..market_data.acquisition_io import load_private, save_private_json, strict_json
from .policy import retry_plan

_MAX_ATTACHMENT_BYTES = 20 * 1024 * 1024
_EMAIL_RE = re.compile(r"^[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+$")
_XLSX_MIME = ("application", "vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@dataclass(frozen=True)
class GmailCredentials:
    """Private 0600 SMTP configuration; app_password is redacted from repr."""

    smtp_host: str
    smtp_port: int
    sender_email: str
    recipient_email: str | None
    app_password: str = field(repr=False)
    use_starttls: bool = False


def _validate_header_str(value: object, name: str, *, max_len: int = 200) -> str:
    if (
        not isinstance(value, str)
        or not value.strip()
        or len(value) > max_len
        or any(ord(ch) < 32 or 127 <= ord(ch) <= 159 for ch in value)
    ):
        raise ValueError(f"Unsafe email header field: {name}")
    return value.strip()


def _validate_email_addr(value: object, name: str) -> str:
    cleaned = _validate_header_str(value, name, max_len=254)
    if not _EMAIL_RE.fullmatch(cleaned):
        raise ValueError(f"Invalid email address for {name}")
    return cleaned


def load_gmail_credentials(path: str | Path) -> GmailCredentials:
    """Read 0600 non-symlink Gmail SMTP credentials without leaking secrets."""
    raw = strict_json(load_private(Path(path)))
    if not isinstance(raw, Mapping):
        raise ValueError("Credentials JSON must be an object")
    smtp_host = _validate_header_str(raw.get("smtp_host", "smtp.gmail.com"), "smtp_host", max_len=253)
    if not smtp_host.isascii():
        raise ValueError("SMTP host must be ASCII")
    use_starttls = raw.get("use_starttls", False)
    if type(use_starttls) is not bool:
        raise ValueError("use_starttls must be a boolean")
    default_port = 587 if use_starttls else 465
    smtp_port = raw.get("smtp_port", default_port)
    if type(smtp_port) is not int or not 1 <= smtp_port <= 65535:
        raise ValueError("Invalid SMTP port")
    sender_email = _validate_email_addr(raw.get("sender_email"), "sender_email")
    recipient_raw = raw.get("recipient_email")
    recipient_email = _validate_email_addr(recipient_raw, "recipient_email") if recipient_raw else None
    app_password = raw.get("app_password")
    if not isinstance(app_password, str) or not app_password.strip() or any(ord(c) < 32 for c in app_password):
        raise ValueError("Invalid SMTP app password")
    return GmailCredentials(
        smtp_host=smtp_host,
        smtp_port=smtp_port,
        sender_email=sender_email,
        recipient_email=recipient_email,
        app_password=app_password,
        use_starttls=use_starttls,
    )


def _read_attachment(path: Path) -> tuple[bytes, str, str]:
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as handle:
            info = os.fstat(handle.fileno())
            if not stat.S_ISREG(info.st_mode):
                raise ValueError("Attachment must be a regular file")
            data = handle.read(_MAX_ATTACHMENT_BYTES + 1)
    except OSError:
        raise ValueError("Attachment file is unavailable") from None
    if len(data) > _MAX_ATTACHMENT_BYTES:
        raise ValueError("Attachment exceeds 20 MiB Gmail delivery threshold")
    return data, path.name, hashlib.sha256(data).hexdigest()


def send_gmail_report(
    *,
    credentials_path: str | Path,
    subject: str,
    body_text: str,
    attachment_path: str | Path | None = None,
    receipt_path: str | Path | None = None,
    recipient_email: str | None = None,
    is_full_market_complete: bool = False,
    policy_status: str = "research_partial_sample",
    smtp_ssl_cls=None,
    smtp_cls=None,
    now: datetime | None = None,
) -> dict[str, object]:
    """Send plain-text UTF-8 summary with optional .xlsx attachment via TLS SMTP and save receipt."""
    ssl_factory = smtplib.SMTP_SSL if smtp_ssl_cls is None else smtp_ssl_cls
    starttls_factory = smtplib.SMTP if smtp_cls is None else smtp_cls
    creds = load_gmail_credentials(credentials_path)
    target = _validate_email_addr(recipient_email or creds.recipient_email, "recipient_email")
    clean_subject = _validate_header_str(subject, "subject", max_len=200)
    if not isinstance(body_text, str) or not body_text.strip():
        raise ValueError("Email body text must be non-empty")
    if type(is_full_market_complete) is not bool:
        raise ValueError("is_full_market_complete must be boolean")

    sent_at = now or datetime.now(timezone.utc)
    if sent_at.utcoffset() is None:
        raise ValueError("sent_at timestamp must be timezone-aware")

    msg = EmailMessage()
    msg["From"] = creds.sender_email
    msg["To"] = target
    msg["Subject"] = clean_subject
    msg.set_content(body_text, subtype="plain", charset="utf-8")

    att_name: str | None = None
    att_sha: str | None = None
    att_bytes: int | None = None
    if attachment_path is not None:
        att_data, att_name, att_sha = _read_attachment(Path(attachment_path))
        att_bytes = len(att_data)
        msg.add_attachment(att_data, maintype=_XLSX_MIME[0], subtype=_XLSX_MIME[1], filename=att_name)

    tls_ctx = ssl.create_default_context()
    try:
        if creds.use_starttls:
            with starttls_factory(creds.smtp_host, creds.smtp_port, timeout=30) as client:
                client.ehlo()
                client.starttls(context=tls_ctx)
                client.ehlo()
                client.login(creds.sender_email, creds.app_password)
                refused = client.send_message(msg)
        else:
            with ssl_factory(creds.smtp_host, creds.smtp_port, timeout=30, context=tls_ctx) as client:
                client.login(creds.sender_email, creds.app_password)
                refused = client.send_message(msg)
    except smtplib.SMTPException as exc:
        raise ValueError(f"SMTP delivery failed ({type(exc).__name__})") from None
    except OSError as exc:
        raise ValueError(f"SMTP transport error ({type(exc).__name__})") from None

    if refused:
        raise ValueError("SMTP server refused target recipient")

    plan = retry_plan(
        "gmail",
        phase="response",
        first_attempt_at=sent_at,
        now=sent_at,
        attempt=1,
        http_status=250,
        receipt_id=att_sha[:32] if att_sha else "smtp-250-accepted",
    )
    receipt: dict[str, object] = {
        "status": "provider_accepted",
        "channel": "gmail",
        "sent_at": sent_at.isoformat(),
        "smtp_host": creds.smtp_host,
        "smtp_port": creds.smtp_port,
        "sender_email": creds.sender_email,
        "recipient_email": target,
        "subject": clean_subject,
        "attachment_filename": att_name,
        "attachment_sha256": att_sha,
        "attachment_bytes": att_bytes,
        "policy_status": policy_status,
        "is_full_market_complete": is_full_market_complete,
        "retry_action": plan.action,
        "retry_reason": plan.reason,
        "receipt_uri_hint": quote(att_name) if att_name else None,
    }
    if receipt_path is not None:
        rpath = Path(receipt_path)
        rpath.parent.mkdir(parents=True, exist_ok=True)
        save_private_json(rpath, receipt, replace=True)
    return receipt


def main(argv: list[str] | None = None) -> int:
    parser = ArgumentParser(description="Send verified daily stock report via TLS Gmail SMTP.")
    parser.add_argument("--credentials-file", required=True, type=Path)
    parser.add_argument("--subject", required=True)
    parser.add_argument("--body-file", required=True, type=Path)
    parser.add_argument("--attachment", type=Path)
    parser.add_argument("--receipt", required=True, type=Path)
    parser.add_argument("--recipient")
    parser.add_argument("--full-market-complete", action="store_true")
    parser.add_argument("--policy-status", default="research_partial_sample")
    args = parser.parse_args(argv)

    body_text = args.body_file.read_text(encoding="utf-8")
    receipt = send_gmail_report(
        credentials_path=args.credentials_file,
        subject=args.subject,
        body_text=body_text,
        attachment_path=args.attachment,
        receipt_path=args.receipt,
        recipient_email=args.recipient,
        is_full_market_complete=args.full_market_complete,
        policy_status=args.policy_status,
    )
    print(
        json.dumps(
            {
                "status": receipt["status"],
                "attachment_sha256": receipt["attachment_sha256"],
                "attachment_bytes": receipt["attachment_bytes"],
                "is_full_market_complete": receipt["is_full_market_complete"],
            },
            ensure_ascii=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
