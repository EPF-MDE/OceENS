"""Client LLM multi-fournisseur utilisé par la génération des synthèses.

Ce paquet isole tout ce qui touche au dialogue HTTP avec un serveur de modèle
de langage. Le daemon ne connaît plus ni URL, ni format de payload, ni schéma
de réponse : il passe un `LLMProvider` et récupère un triplet normalisé.

Trois adaptateurs, chacun un module privé, choisis d'après `provider.api_type` :

- ``ollama``    : l'API du serveur local de l'école (comportement historique) ;
- ``openai``    : ``/v1/chat/completions``, couvre aussi les endpoints
                  compatibles OpenAI (vLLM, Groq, Mistral, LM Studio) ;
- ``anthropic`` : ``/v1/messages``.

Règle non négociable : la clé d'API n'existe que dans l'environnement. Le
fournisseur ne porte que le *nom* de la variable (`api_key_env`), et ce nom est
validé contre une liste blanche avant toute résolution — sans quoi un
administrateur pourrait pointer un fournisseur vers `SECRET_KEY` ou
`ENTRA_CLIENT_SECRET` et faire partir le secret en en-tête d'autorisation vers
un serveur tiers.
"""

from oceens.llm._client import (
    ask_model,
    build_cache_session,
    check_model,
    list_models,
    ping_generation,
)
from oceens.llm._config import (
    LLMConfigError,
    config_problems,
    has_api_key,
    is_allowed_api_key_env,
)
from oceens.llm._errors import (
    ERROR_AUTH,
    ERROR_QUOTA,
    classify_error,
    format_error_text,
)
from oceens.llm._metadata import format_metadata_text

__all__ = [
    "ERROR_AUTH",
    "ERROR_QUOTA",
    "LLMConfigError",
    "ask_model",
    "build_cache_session",
    "check_model",
    "classify_error",
    "config_problems",
    "format_error_text",
    "format_metadata_text",
    "has_api_key",
    "is_allowed_api_key_env",
    "list_models",
    "ping_generation",
]
