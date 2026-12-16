import logging

import requests

from oceens.llm import _anthropic, _ollama, _openai
from oceens.llm._config import check_api_type
from oceens.llm._errors import classify_error, format_error_text
from oceens.llm._http import build_headers, build_url

logger = logging.getLogger("uvicorn.error")


DEFAULT_TIMEOUT = 120
DEFAULT_SEED = 42


PING_PROMPT = "ping"
PING_MAX_TOKENS = 1


def _list_models(provider, session):
    http = session or requests

    if provider.api_type == "ollama":
        path, extract = "/api/tags", lambda d: [m["name"] for m in d.get("models", [])]
    else:
        path, extract = "/v1/models", lambda d: [m["id"] for m in d.get("data", [])]

    response = http.get(build_url(provider, path), headers=build_headers(provider), timeout=30)
    response.raise_for_status()
    return extract(response.json())


def list_models(provider, session=None):
    check_api_type(provider)
    return _list_models(provider, session)


def check_model(provider, model, session=None):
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
    check_api_type(provider)
    return _ADAPTERS[provider.api_type](
        provider, model, prompt, session, timeout, seed, max_tokens
    )


def ping_generation(provider, model, session=None, timeout=30):
    check_api_type(provider)
    _, payload, status_code = ask_model(
        provider,
        model,
        PING_PROMPT,
        session=session,
        timeout=timeout,
        max_tokens=PING_MAX_TOKENS,
    )

    if status_code == 200:
        return True, None, None

    kind = classify_error(status_code, payload)
    return False, kind, format_error_text(provider, model, status_code, payload)


def build_cache_session(path="cache_llm.db"):
    import requests_cache

    return requests_cache.CachedSession(
        path,
        allowable_methods=["GET", "POST"],
        expire_after=requests_cache.NEVER_EXPIRE,
        match_headers=True,
    )
