"""Le catalogue LLM : les prompts, les fournisseurs et les tarifs des modèles.

- `list_prompts`, `list_providers` et `list_prices` donnent tout ce que montrent
  les pages ;
- `get_prompt` donne un prompt encore modifiable, `get_provider` un fournisseur ;
- les fonctions `save_*` et `delete_*` écrivent, et valident leur travail.

Un refus lève `CatalogError`, dont `reason` dit la règle en cause ; l'appelant
choisit le statut et le texte. Le paquet ne connaît pas HTTP.
"""

from oceens.llm_catalog._errors import CatalogError
from oceens.llm_catalog._prices import (
    PriceAmounts,
    PriceDetails,
    delete_price,
    list_prices,
    save_price,
)
from oceens.llm_catalog._prompts import (
    PromptDetails,
    delete_prompt,
    get_prompt,
    list_prompts,
    save_prompt,
)
from oceens.llm_catalog._providers import (
    ProviderDetails,
    delete_provider,
    get_provider,
    list_providers,
    save_provider,
)

__all__ = [
    "CatalogError",
    "PriceAmounts",
    "PriceDetails",
    "PromptDetails",
    "ProviderDetails",
    "delete_price",
    "delete_prompt",
    "delete_provider",
    "get_prompt",
    "get_provider",
    "list_prices",
    "list_prompts",
    "list_providers",
    "save_price",
    "save_prompt",
    "save_provider",
]
