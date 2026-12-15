"""Adaptateur `ollama` : le serveur local de l'école."""

from oceens.llm._errors import error_metadata
from oceens.llm._http import post
from oceens.llm._metadata import build_metadata, parse_iso


def ask(provider, model, prompt, session, timeout, seed, max_tokens):
    options = {"seed": seed}
    if max_tokens:
        options["num_predict"] = max_tokens
    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "options": options,
    }
    response, elapsed = post(provider, "/api/generate", payload, session, timeout)

    if response.status_code != 200:
        return None, error_metadata(response), response.status_code

    data = response.json()
    # `context` est le vecteur d'état du modèle : volumineux et inutile ici.
    data.pop("context", None)

    text = data.get("response")
    if not text:
        return None, data, response.status_code

    # Ollama compte en nanosecondes.
    total_duration = data.get("total_duration")
    duration_s = total_duration / 1_000_000_000 if total_duration else elapsed

    eval_count = data.get("eval_count")
    eval_duration = data.get("eval_duration")
    metadata = build_metadata(
        model=data.get("model") or model,
        created_at=parse_iso(data.get("created_at")),
        duration_s=duration_s,
        eval_count=eval_count,
        prompt_count=data.get("prompt_eval_count"),
    )
    # Le débit d'Ollama se calcule sur la seule phase de génération, pas sur la
    # durée totale : on écrase la valeur par défaut quand l'info est présente.
    # Cette durée vient du serveur, elle reste donc juste même servie du cache.
    if eval_count and eval_duration:
        metadata["tokens_per_s"] = eval_count / (eval_duration / 1_000_000_000)

    return text, metadata, response.status_code
