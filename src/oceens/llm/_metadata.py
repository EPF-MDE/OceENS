from datetime import datetime


_MIN_DURATION_FOR_RATE = 0.05


def build_metadata(model, created_at, duration_s, eval_count, prompt_count=None):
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
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
