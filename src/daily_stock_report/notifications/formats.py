"""Destination-free content only. These functions cannot send messages."""

from base64 import urlsafe_b64encode
from email.encoders import encode_base64
from email.message import EmailMessage
from email.policy import SMTP
import json

from .report import Report, ReportError


def _report(report):
    if not isinstance(report, Report):
        raise ReportError("Provide a Report")
    return report


def _chunks(text, limit):
    start, used = 0, 0
    for index, char in enumerate(text):
        size = 2 if ord(char) > 0xFFFF else 1
        if used + size > limit:
            yield text[start:index]
            start, used = index, 0
        used += size
    if start < len(text):
        yield text[start:]


def gmail_preview(report):
    report = _report(report)
    message = EmailMessage(policy=SMTP)
    message["Subject"] = report.subject
    message.set_type("text/plain")
    message.set_param("charset", "utf-8")
    message.set_payload(report.text.encode("utf-8"))
    encode_base64(message)
    return {"raw": urlsafe_b64encode(message.as_bytes()).decode("ascii")}


def line_batches(report):
    messages = [{"type": "text", "text": chunk} for chunk in _chunks(_report(report).text, 5000)]
    return tuple(tuple(messages[start:start + 5]) for start in range(0, len(messages), 5))


def notion_batches(report):
    batches, current = [], []
    for chunk in _chunks(_report(report).text, 2000):
        block = {"object": "block", "type": "paragraph", "paragraph": {
            "rich_text": [{"type": "text", "text": {"content": chunk}}]}}
        candidate = [*current, block]
        # Count escaped JSON too: a transport may use the standard library's
        # default ensure_ascii=True rather than literal UTF-8 characters.
        if len(candidate) > 100 or len(json.dumps({"children": candidate}, ensure_ascii=True).encode()) >= 490000:
            batches.append(tuple(current)); current = []
        current.append(block)
    if current:
        batches.append(tuple(current))
    return tuple(batches)
