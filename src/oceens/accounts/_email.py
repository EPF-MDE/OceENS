from collections.abc import Collection
import re

from oceens.accounts._errors import AccountError

_EMAIL_PATTERN = re.compile(r"^[a-zA-Z0-9._-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$")


def clean_email(raw: str, allowed_domains: Collection[str]) -> str:
    email = raw.strip().casefold()
    domain = email.rpartition("@")[2]
    if not _EMAIL_PATTERN.fullmatch(email) or domain not in allowed_domains:
        raise AccountError("invalid_email")
    return email
