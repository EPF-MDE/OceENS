"""Le refus commun à tout le paquet."""

from typing import Literal

Reason = Literal[
    "unknown_prompt",
    "prompt_in_use",
    "unknown_provider",
    "refused_key_name",
    "name_taken",
    "provider_in_use",
    "reversed_range",
    "unknown_price",
    "price_exists",
]


class CatalogError(Exception):
    """Demande refusée : rien n'a été écrit."""

    def __init__(self, reason: Reason):
        super().__init__(reason)
        self.reason = reason
