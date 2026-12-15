import re
from typing import Any

_CONTINUATIONS = "\\x80-\\xbf" + re.escape(bytes(range(0x80, 0xA0)).decode("cp1252", "ignore"))
_DAMAGE = re.compile(rf"[ÂÃÄÅ][{_CONTINUATIONS}]|[Â-ô][\x80-\x9f]|â€")


def clean_mojibake(text: Any) -> str:
    if not isinstance(text, str):
        return str(text) if text is not None else ""
    try:
        return text.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return text


def looks_damaged(text: str) -> bool:
    return _DAMAGE.search(text) is not None
