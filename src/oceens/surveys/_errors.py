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
    def __init__(self, reason: Reason, emails: list[str] | None = None):
        super().__init__(reason)
        self.reason = reason
        self.emails = emails or []
