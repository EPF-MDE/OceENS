from typing import Literal

Reason = Literal[
    "unknown_user",
    "unknown_survey",
    "survey_closed",
    "not_invited",
    "already_answered",
    "unknown_questions",
    "invalid_option",
]


class QuestionnaireError(Exception):
    def __init__(
        self, reason: Reason, question_ids: list[int] | None = None, option_id: int | None = None
    ):
        super().__init__(reason)
        self.reason = reason
        self.question_ids = question_ids or []
        self.option_id = option_id
