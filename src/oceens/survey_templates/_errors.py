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
    def __init__(self, reason: Reason):
        super().__init__(reason)
        self.reason = reason
