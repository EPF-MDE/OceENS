"""Adaptateur `openai` : OpenAI et les serveurs compatibles (vLLM, Groq, Mistral)."""

from datetime import datetime, timezone

from oceens.llm._errors import error_metadata
from oceens.llm._http import post
from oceens.llm._metadata import build_metadata


def ask(provider, model, prompt, session, timeout, seed, max_tokens):
    # Certains fournisseurs compatibles OpenAI (Mistral notamment) valident le
    # corps de la requête de façon stricte et renvoient un 422 pour tout champ
    # hors schéma, dont `seed`. Comme pour Anthropic ci-dessous, on ne l'envoie
    # donc pas : ce n'est qu'un confort de reproductibilité, jamais une garantie
    # exploitée ailleurs dans l'application.
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "stream": False,
    }
    if max_tokens:
        payload["max_tokens"] = max_tokens
    response, elapsed = post(
        provider, "/v1/chat/completions", payload, session, timeout
    )

    if response.status_code != 200:
        return None, error_metadata(response), response.status_code

    data = response.json()
    choices = data.get("choices") or []
    text = choices[0].get("message", {}).get("content") if choices else None
    if not text:
        return None, data, response.status_code

    created = data.get("created")
    created_at = (
        datetime.fromtimestamp(created, tz=timezone.utc) if created else None
    )

    usage = data.get("usage") or {}
    metadata = build_metadata(
        model=data.get("model") or model,
        created_at=created_at,
        duration_s=elapsed,
        eval_count=usage.get("completion_tokens"),
        prompt_count=usage.get("prompt_tokens"),
    )
    return text, metadata, response.status_code
