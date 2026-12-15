"""Requêtes HTTP communes aux adaptateurs : URL, authentification, envoi."""

import time

import requests

from oceens.llm._config import check_api_type, resolve_api_key


ANTHROPIC_VERSION = "2023-06-01"


def _base(provider):
    """Renvoie l'URL de base du fournisseur, sans slash final."""
    return (provider.base_url or "").rstrip("/")


def build_url(provider, path):
    """Concatène base_url et chemin sans dupliquer un éventuel préfixe `/v1`."""
    base = _base(provider)
    if path.startswith("/v1/") and base.endswith("/v1"):
        path = path[3:]
    return f"{base}{path}"


def build_headers(provider):
    """En-têtes d'authentification propres à chaque fournisseur."""
    check_api_type(provider)
    key = resolve_api_key(provider)
    headers = {"Content-Type": "application/json"}

    if provider.api_type == "anthropic":
        if key:
            headers["x-api-key"] = key
        headers["anthropic-version"] = ANTHROPIC_VERSION
    elif key:
        headers["Authorization"] = f"Bearer {key}"

    return headers


def post(provider, path, payload, session, timeout):
    """POST commun aux trois adaptateurs, avec chronométrage côté client.

    Le chronomètre sert de repli quand le fournisseur n'expose pas de durée
    (OpenAI et Anthropic) : mieux vaut une durée mesurée qu'un débit inventé.
    """
    http = session or requests
    started = time.monotonic()
    response = http.post(
        build_url(provider, path),
        headers=build_headers(provider),
        json=payload,
        timeout=timeout,
    )
    return response, time.monotonic() - started
