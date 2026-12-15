"""Les appels offerts à l'application : lister, vérifier, générer."""

import logging

import requests

from oceens.llm import _anthropic, _ollama, _openai
from oceens.llm._config import check_api_type
from oceens.llm._errors import classify_error, format_error_text
from oceens.llm._http import build_headers, build_url

logger = logging.getLogger("uvicorn.error")


DEFAULT_TIMEOUT = 120
DEFAULT_SEED = 42


# Prompt et plafond du « ping » de génération (voir `ping_generation`) : il doit
# coûter le strict minimum, sa réponse n'est jamais lue.
PING_PROMPT = "ping"
PING_MAX_TOKENS = 1


def _list_models(provider, session):
    """Retourne la liste des identifiants de modèles exposés par le fournisseur."""
    http = session or requests

    if provider.api_type == "ollama":
        path, extract = "/api/tags", lambda d: [m["name"] for m in d.get("models", [])]
    else:
        # OpenAI et Anthropic exposent tous deux GET /v1/models -> {"data": [...]}
        path, extract = "/v1/models", lambda d: [m["id"] for m in d.get("data", [])]

    response = http.get(build_url(provider, path), headers=build_headers(provider), timeout=30)
    response.raise_for_status()
    return extract(response.json())


def list_models(provider, session=None):
    """Retourne la liste des modèles exposés par le fournisseur (test de connexion).

    Wrapper public de `_list_models` : valide d'abord le type d'API. Sert au
    bouton « Tester la connexion » de l'administration, qui vérifie ainsi que
    l'URL et la clé du fournisseur répondent. Lève `LLMConfigError` si mal
    configuré, laisse remonter les exceptions `requests` si serveur injoignable.
    """
    check_api_type(provider)
    return _list_models(provider, session)


def check_model(provider, model, session=None):
    """Vrai si `model` est disponible chez `provider`.

    Lève `LLMConfigError` si le fournisseur est mal configuré, et laisse
    remonter les exceptions `requests` en cas de serveur injoignable : ces deux
    situations doivent être distinguées par l'appelant.
    """
    check_api_type(provider)
    available = _list_models(provider, session)

    if model in available:
        return True

    logger.warning(
        "Modèle %s introuvable chez %s (%d modèles disponibles)",
        model,
        provider.name,
        len(available),
    )
    return False


_ADAPTERS = {
    "ollama": _ollama.ask,
    "openai": _openai.ask,
    "anthropic": _anthropic.ask,
}


def ask_model(
    provider,
    model,
    prompt,
    session=None,
    timeout=DEFAULT_TIMEOUT,
    seed=DEFAULT_SEED,
    max_tokens=None,
):
    """Interroge le fournisseur et retourne `(texte, métadonnées, code HTTP)`.

    `texte` vaut `None` quand la génération a échoué ; `métadonnées` contient
    alors la réponse brute du fournisseur, utile au diagnostic. Lève
    `LLMConfigError` si le fournisseur est mal configuré.

    `max_tokens` plafonne la réponse. Les synthèses le laissent à `None` (pas
    de limite hors celle qu'Anthropic impose) ; seul le ping de `ping_generation`
    s'en sert pour ne payer qu'un token.
    """
    check_api_type(provider)
    return _ADAPTERS[provider.api_type](
        provider, model, prompt, session, timeout, seed, max_tokens
    )


def ping_generation(provider, model, session=None, timeout=30):
    """Vérifie que le compte peut réellement *générer*, pas seulement répondre.

    `list_models` ne suffit pas à valider un fournisseur : chez OpenAI comme
    chez Anthropic, la liste des modèles répond encore normalement avec un
    solde à zéro. Seul un appel de génération fait apparaître le crédit épuisé
    — d'où ce ping d'un token, dont la réponse n'est jamais lue.

    Retourne `(ok, kind, message)` : `kind` et `message` valent `None` en cas de
    succès, sinon `kind` est l'une des constantes `ERROR_*` et `message` le
    texte lisible correspondant.
    """
    check_api_type(provider)
    _, payload, status_code = ask_model(
        provider,
        model,
        PING_PROMPT,
        session=session,
        timeout=timeout,
        max_tokens=PING_MAX_TOKENS,
    )

    # Une réponse vide mais en 200 suffit : la génération est autorisée, c'est
    # tout ce que ce ping cherche à établir.
    if status_code == 200:
        return True, None, None

    kind = classify_error(status_code, payload)
    return False, kind, format_error_text(provider, model, status_code, payload)


def build_cache_session(path="cache_llm.db"):
    """Construit la session HTTP mise en cache utilisée par le daemon.

    `match_headers=True` fait entrer les en-têtes d'authentification dans la
    clé de cache : deux fournisseurs distincts partageant une même URL ne se
    marchent donc pas dessus.
    """
    import requests_cache

    return requests_cache.CachedSession(
        path,
        allowable_methods=["GET", "POST"],
        expire_after=requests_cache.NEVER_EXPIRE,
        match_headers=True,
    )
