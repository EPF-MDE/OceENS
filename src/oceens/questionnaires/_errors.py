"""Le refus commun à tout le paquet."""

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
    """Demande refusée : rien n'a été écrit.

    `question_ids` porte, triées, les questions en cause quand `reason` vaut
    "unknown_questions" ; quand il vaut "invalid_option", la question, et
    `option_id` l'option.
    """

    def __init__(
        self, reason: Reason, question_ids: list[int] | None = None, option_id: int | None = None
    ):
        super().__init__(reason)
        self.reason = reason
        self.question_ids = question_ids or []
        self.option_id = option_id
