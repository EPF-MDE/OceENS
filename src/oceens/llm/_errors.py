import re


def error_metadata(response):
    try:
        return response.json()
    except ValueError:
        return {"body": (response.text or "")[:500]}


ERROR_QUOTA = "quota"
ERROR_RATE_LIMIT = "rate_limit"
ERROR_AUTH = "auth"
ERROR_MODEL = "model"
ERROR_SERVER = "server"
ERROR_UNKNOWN = "unknown"

ERROR_LABELS = {
    ERROR_QUOTA: (
        "⚠️ Crédit ou quota épuisé chez le fournisseur : la clé est valide mais "
        "le compte ne peut plus générer. Rechargez le compte ou choisissez un "
        "autre fournisseur."
    ),
    ERROR_RATE_LIMIT: (
        "⏳ Limite de débit atteinte chez le fournisseur. Réessayez dans "
        "quelques minutes."
    ),
    ERROR_AUTH: (
        "🔑 Clé d'API refusée par le fournisseur. Vérifiez la variable "
        "d'environnement configurée."
    ),
    ERROR_MODEL: "❓ Modèle inconnu du fournisseur.",
    ERROR_SERVER: (
        "🛠️ Le fournisseur a renvoyé une erreur interne. Réessayez plus tard."
    ),
    ERROR_UNKNOWN: "Échec de l'appel au fournisseur.",
}

_QUOTA_CODES = ("insufficient_quota", "billing", "payment", "credit", "quota")
_QUOTA_MESSAGE = re.compile(
    r"credit balance|insufficient (quota|funds|credit)|exceeded your current quota"
    r"|billing|payment required|plans? & billing|solde|crédit",
    re.IGNORECASE,
)
_RATE_LIMIT_CODES = ("rate_limit", "too_many_requests", "overloaded")
_AUTH_CODES = ("invalid_api_key", "authentication", "permission", "unauthorized")
_MODEL_CODES = ("model_not_found", "not_found", "does not exist", "unknown model")

_DETAIL_MAX_LENGTH = 200


def _error_fields(payload):
    if not isinstance(payload, dict):
        return "", str(payload or "")

    error = payload.get("error")
    if isinstance(error, dict):
        code = error.get("code") or error.get("type") or ""
        message = error.get("message") or ""
    elif isinstance(error, str):
        code, message = "", error
    else:
        code, message = "", ""

    if not message:
        message = payload.get("message") or payload.get("detail") or payload.get("body") or ""
    if not code:
        code = payload.get("type") or payload.get("code") or ""

    return str(code), str(message)


def classify_error(status_code, payload):
    code, message = _error_fields(payload)
    code_lower = code.lower()

    if any(needle in code_lower for needle in _RATE_LIMIT_CODES):
        return ERROR_RATE_LIMIT

    if any(needle in code_lower for needle in _QUOTA_CODES):
        return ERROR_QUOTA
    if _QUOTA_MESSAGE.search(message):
        return ERROR_QUOTA
    if status_code == 402:
        return ERROR_QUOTA

    if any(needle in code_lower for needle in _AUTH_CODES) or status_code in (401, 403):
        return ERROR_AUTH
    if any(needle in code_lower for needle in _MODEL_CODES) or status_code == 404:
        return ERROR_MODEL
    if status_code == 429:
        return ERROR_RATE_LIMIT
    if status_code and status_code >= 500:
        return ERROR_SERVER

    return ERROR_UNKNOWN


def format_error_text(provider, model, status_code, payload):
    kind = classify_error(status_code, payload)
    text = f"{ERROR_LABELS[kind]} (fournisseur {provider.name}"
    if model:
        text += f", modèle {model}"
    if status_code:
        text += f", HTTP {status_code}"
    text += ")"

    _, detail = _error_fields(payload)
    detail = " ".join(detail.split())
    if detail:
        if len(detail) > _DETAIL_MAX_LENGTH:
            detail = detail[:_DETAIL_MAX_LENGTH].rstrip() + "…"
        text += f" Détail : {detail}"

    return text
