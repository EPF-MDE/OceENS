"""La règle du mail saisi dans l'application."""

import re

from oceens.accounts._errors import AccountError
from oceens.core.auth import sign_in_settings

_EMAIL_PATTERN = re.compile(r"^[a-zA-Z0-9._-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$")


def clean_email(raw: str) -> str:
    """Renvoie le mail sans espaces autour et en minuscules.

    Refuse ("invalid_email") un mail mal formé ou d'un domaine non autorisé.
    """
    email = raw.strip().casefold()
    domain = email.rpartition("@")[2]
    if not _EMAIL_PATTERN.fullmatch(email) or domain not in sign_in_settings.account_domains:
        raise AccountError("invalid_email")
    return email
