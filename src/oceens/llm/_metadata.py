"""Métadonnées d'une génération : leur forme normalisée et leur affichage."""

from datetime import datetime


# En dessous de ce seuil, la durée mesurée côté client ne vient pas d'une
# génération réelle : c'est une réponse servie par le cache. Calculer un débit
# dessus afficherait des millions de tokens/s à l'utilisateur.
_MIN_DURATION_FOR_RATE = 0.05


def build_metadata(model, created_at, duration_s, eval_count, prompt_count=None):
    """Forme normalisée des métadonnées, commune aux trois adaptateurs.

    `eval_count` (tokens générés) et `prompt_count` (tokens consommés en
    entrée) sont les deux compteurs facturés : les remonter séparément est ce
    qui permet de calculer un coût, l'entrée et la sortie n'étant jamais au
    même tarif. `None` quand le fournisseur ne les expose pas — un compteur
    manquant doit rester visible, pas devenir un zéro trompeur.
    """
    tokens_per_s = None
    if eval_count and duration_s and duration_s >= _MIN_DURATION_FOR_RATE:
        tokens_per_s = eval_count / duration_s

    return {
        "model": model,
        "created_at": created_at,
        "duration_s": duration_s,
        "eval_count": eval_count,
        "prompt_count": prompt_count,
        "tokens_per_s": tokens_per_s,
    }


def format_metadata_text(metadata):
    """Rend les métadonnées sous la forme affichée à l'utilisateur.

    Conserve le libellé historique produit par le daemon, en dégradant
    proprement quand un fournisseur n'expose pas le compte de tokens.
    """
    model = metadata.get("model") or "modèle inconnu"

    created_at = metadata.get("created_at")
    if created_at:
        date_pretty = created_at.strftime("%d/%m/%Y %H:%M")
    else:
        date_pretty = datetime.now().strftime("%d/%m/%Y %H:%M")

    text = f"Réponse synthétisée par {model} le {date_pretty}"

    duration_s = metadata.get("duration_s")
    if duration_s and duration_s >= _MIN_DURATION_FOR_RATE:
        text += f" en {duration_s:.1f}s"

    tokens_per_s = metadata.get("tokens_per_s")
    if tokens_per_s:
        text += f" ({tokens_per_s:.1f} token/s)"

    return text


def parse_iso(value):
    """Parse une date ISO 8601, en tolérant le suffixe `Z`."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
