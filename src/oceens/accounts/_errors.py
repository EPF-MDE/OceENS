"""Le refus commun à tout le paquet."""

from typing import Literal

Reason = Literal["invalid_email", "user_exists", "invalid_role", "unknown_user"]


class AccountError(Exception):
    """Demande refusée : rien n'a été écrit.

    `role` porte le rôle en cause quand `reason` vaut "invalid_role".
    """

    def __init__(self, reason: Reason, role: str | None = None):
        super().__init__(reason)
        self.reason = reason
        self.role = role
