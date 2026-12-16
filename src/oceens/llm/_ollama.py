from oceens.llm._errors import error_metadata
from oceens.llm._http import post
from oceens.llm._metadata import build_metadata, parse_iso


SEED = 42


def ask(provider, model, prompt, session, timeout, max_tokens):
    options = {"seed": SEED}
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
    data.pop("context", None)

    text = data.get("response")
    if not text:
        return None, data, response.status_code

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
    if eval_count and eval_duration:
        metadata["tokens_per_s"] = eval_count / (eval_duration / 1_000_000_000)

    return text, metadata, response.status_code
