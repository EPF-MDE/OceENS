"""Adaptateur `anthropic` : `/v1/messages`."""

from oceens.llm._errors import error_metadata
from oceens.llm._http import post
from oceens.llm._metadata import build_metadata


# Anthropic impose `max_tokens`. Les synthèses de verbatims sont courtes ;
# 4096 laisse de la marge sans autoriser une réponse hors de proportion.
DEFAULT_MAX_TOKENS = 4096


def ask(provider, model, prompt, session, timeout, seed, max_tokens):
    # Anthropic n'expose pas de paramètre `seed` : la reproductibilité est
    # approchée par température nulle.
    payload = {
        "model": model,
        "max_tokens": max_tokens or DEFAULT_MAX_TOKENS,
        "temperature": 0,
        "messages": [{"role": "user", "content": prompt}],
    }
    response, elapsed = post(provider, "/v1/messages", payload, session, timeout)

    if response.status_code != 200:
        return None, error_metadata(response), response.status_code

    data = response.json()
    blocks = data.get("content") or []
    text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
    if not text:
        return None, data, response.status_code

    usage = data.get("usage") or {}
    metadata = build_metadata(
        model=data.get("model") or model,
        created_at=None,  # non fourni par l'API
        duration_s=elapsed,
        eval_count=usage.get("output_tokens"),
        prompt_count=usage.get("input_tokens"),
    )
    return text, metadata, response.status_code
