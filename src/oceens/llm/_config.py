"""Ce qu'un fournisseur doit porter pour être appelé : type d'API et clé."""

import os
import re

_CONTROL_CHARACTER = re.compile(r"[\x00-\x1f\x7f-\x9f]")


# Types d'API reconnus. Toute valeur hors de cette liste est refusée à la
# création d'un fournisseur comme à l'appel.
API_TYPES = ("ollama", "openai", "anthropic")

# Noms de variables d'environnement acceptables pour `api_key_env`.
_API_KEY_ENV_PATTERN = re.compile(r"LLM_[A-Z0-9_]+|[A-Z0-9_]+_API_KEY")

# Refus explicite, même si le motif ci-dessus venait à s'élargir.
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
    """Fournisseur mal configuré : type inconnu, clé absente ou non autorisée.

    Distinct d'un échec HTTP : il n'y a rien à réessayer, c'est la
    configuration qu'il faut corriger.
    """


def is_allowed_api_key_env(name):
    """Vrai si `name` est un nom de variable d'environnement acceptable.

    Utilisé à deux endroits : à la validation du formulaire d'administration et
    juste avant la résolution de la clé. Les deux doivent appliquer exactement
    la même règle, d'où la fonction unique.
    """
    if not name:
        return False
    if name in _API_KEY_ENV_DENIED:
        return False
    return bool(_API_KEY_ENV_PATTERN.fullmatch(name))


def resolve_api_key(provider):
    """Retourne la valeur de la clé du fournisseur, ou lève `LLMConfigError`.

    Un fournisseur sans `api_key_env` est accepté : certains serveurs Ollama
    auto-hébergés n'exigent aucune authentification.
    """
    name = (provider.api_key_env or "").strip()
    if not name:
        return None

    if not is_allowed_api_key_env(name):
        raise LLMConfigError(
            f"Nom de variable d'environnement non autorisé pour la clé d'API : {name}"
        )

    value = os.getenv(name, "").strip()
    if not value:
        # Le nom est journalisé, jamais la valeur.
        raise LLMConfigError(
            f"La variable d'environnement {name} est absente ou vide. "
            "Ajoutez-la au .env puis redémarrez le daemon."
        )
    # Un client HTTP cite la clé dans son erreur si elle contient un tel caractère.
    if _CONTROL_CHARACTER.search(value):
        raise LLMConfigError(
            f"La variable d'environnement {name} contient un caractère de contrôle "
            "(retour à la ligne, par exemple). Corrigez-la dans le .env puis "
            "redémarrez le daemon."
        )
    return value


def config_problems(provider):
    """Liste ce qui fera échouer chaque appel au fournisseur, sans l'appeler.

    Contrôle le type d'API et le nom de la variable de clé avec les règles des
    appels eux-mêmes ; la présence de la clé, elle, relève de `has_api_key`.
    Une liste vide ne garantit donc pas que le fournisseur répond.
    """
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
    """Indique si la clé du fournisseur est présente, sans révéler sa valeur.

    Alimente l'indicateur « clé présente / absente » de l'administration. Une
    variable vide, un nom refusé ou aucun nom : la clé est absente.
    """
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
