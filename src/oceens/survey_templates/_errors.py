"""Le refus commun à tout le paquet."""

from typing import Literal

Reason = Literal[
    "unknown_template",
    "template_active",
    "template_in_use",
    "unknown_section",
    "unknown_question",
    "already_answered",
]


class TemplateError(Exception):
    """Demande refusée : rien n'a été écrit."""

    def __init__(self, reason: Reason):
        super().__init__(reason)
        self.reason = reason
