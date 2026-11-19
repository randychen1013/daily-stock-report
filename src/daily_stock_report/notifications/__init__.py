"""Daily notification delivery adapters (Gmail, Telegram, optional LINE/Notion)."""


def _chunks(text: str, limit: int):
    start, used = 0, 0
    for index, char in enumerate(text):
        size = 2 if ord(char) > 0xFFFF else 1
        if used + size > limit:
            yield text[start:index]
            start, used = index, 0
        used += size
    if start < len(text):
        yield text[start:]


__all__ = ["_chunks"]
