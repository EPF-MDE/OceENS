"""Le refus commun à tout le paquet."""

from typing import Literal

Reason = Literal[
    "unknown_survey",
    "survey_exists",
    "invalid_emails",
    "no_email",
    "unknown_student",
    "already_answered",
]


class SurveyError(Exception):
    """Demande refusée : rien n'a été écrit.

    `emails` porte les mails en cause quand `reason` vaut "invalid_emails".
    """

    def __init__(self, reason: Reason, emails: list[str] | None = None):
        super().__init__(reason)
        self.reason = reason
        self.emails = emails or []
