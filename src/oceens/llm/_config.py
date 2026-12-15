import os
import re


API_TYPES = ("ollama", "openai", "anthropic")

_API_KEY_ENV_PATTERN = re.compile(r"LLM_[A-Z0-9_]+|[A-Z0-9_]+_API_KEY")

_CONTROL_CHARACTER = re.compile(r"[\x00-\x1f\x7f-\x9f]")

_API_KEY_ENV_DENIED = frozenset(
    {
        "SECRET_KEY",
        "ENTRA_CLIENT_ID",
        "ENTRA_CLIENT_SECRET",
        "ENTRA_TENANT_ID",
        "REDIRECT_URI",
        "ALLOWED_DOMAINS",
    }
)


class LLMConfigError(Exception):
    pass


def is_allowed_api_key_env(name):
    if not name:
        return False
    if name in _API_KEY_ENV_DENIED:
        return False
    return bool(_API_KEY_ENV_PATTERN.fullmatch(name))


def resolve_api_key(provider):
    name = (provider.api_key_env or "").strip()
    if not name:
        return None

    if not is_allowed_api_key_env(name):
        raise LLMConfigError(
            f"Nom de variable d'environnement non autorisé pour la clé d'API : {name}"
        )

    value = os.getenv(name, "").strip()
    if not value:
        raise LLMConfigError(
            f"La variable d'environnement {name} est absente ou vide. "
            "Ajoutez-la au .env puis redémarrez le daemon."
        )
    if _CONTROL_CHARACTER.search(value):
        raise LLMConfigError(
            f"La variable d'environnement {name} contient un caractère de contrôle "
            "(retour à la ligne, par exemple). Corrigez-la dans le .env puis "
            "redémarrez le daemon."
        )
    return value


def config_problems(provider):
    problems = []
    if provider.api_type not in API_TYPES:
        problems.append(
            f"type d'API inconnu : {provider.api_type!r} "
            f"(attendu : {', '.join(API_TYPES)})"
        )
    name = (provider.api_key_env or "").strip()
    if name and not is_allowed_api_key_env(name):
        problems.append(
            f"nom de variable non autorisé pour la clé d'API : {name} "
            "(doit commencer par LLM_ ou finir par _API_KEY)"
        )
    return problems


def has_api_key(provider):
    try:
        return resolve_api_key(provider) is not None
    except LLMConfigError:
        return False


def check_api_type(provider):
    if provider.api_type not in API_TYPES:
        raise LLMConfigError(
            f"Type d'API inconnu : {provider.api_type!r} "
            f"(attendu : {', '.join(API_TYPES)})"
        )
