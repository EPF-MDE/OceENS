import logging

from sqlmodel import select

from oceens.models import LLMModelPrice, Prompt, Summary, Survey

logger = logging.getLogger("uvicorn.error")

TOKENS_PER_PRICE_UNIT = 1_000_000


def load_price_table(session):
    prices = {}
    for price in session.exec(select(LLMModelPrice)).all():
        prices[(price.provider_id, price.model)] = price
    return prices


def find_price(prices, provider_id, model):
    if not model:
        return None
    return prices.get((provider_id, model)) or prices.get((None, model))


def summary_cost(summary_row, prices, provider_id=None):
    if summary_row.input_tokens is None and summary_row.output_tokens is None:
        return None

    price = find_price(prices, provider_id, summary_row.model_used)
    if price is None:
        return None

    if summary_row.input_tokens is None and price.input_price_per_mtok != 0:
        return None
    if summary_row.output_tokens is None and price.output_price_per_mtok != 0:
        return None

    token_cost = (
        (summary_row.input_tokens or 0) * price.input_price_per_mtok
        + (summary_row.output_tokens or 0) * price.output_price_per_mtok
    ) / TOKENS_PER_PRICE_UNIT

    return (
        price.flat_cost_min + token_cost,
        price.flat_cost_max + token_cost,
    )


def _blank_report():
    return {
        "cost_min": 0.0,
        "cost_max": 0.0,
        "input_tokens": 0,
        "output_tokens": 0,
        "summaries_priced": 0,
        "summaries_unpriced": 0,
        "models": {},
    }


def _accumulate(report, summary_row, cost):
    model = summary_row.model_used or "modèle inconnu"
    entry = report["models"].setdefault(
        model,
        {"cost_min": 0.0, "cost_max": 0.0, "input_tokens": 0, "output_tokens": 0,
         "summaries": 0, "unpriced": 0},
    )
    entry["summaries"] += 1

    if cost is None:
        report["summaries_unpriced"] += 1
        entry["unpriced"] += 1
        return

    cost_min, cost_max = cost
    tokens_in = summary_row.input_tokens or 0
    tokens_out = summary_row.output_tokens or 0

    report["summaries_priced"] += 1
    report["cost_min"] += cost_min
    report["cost_max"] += cost_max
    report["input_tokens"] += tokens_in
    report["output_tokens"] += tokens_out

    entry["cost_min"] += cost_min
    entry["cost_max"] += cost_max
    entry["input_tokens"] += tokens_in
    entry["output_tokens"] += tokens_out


def _provider_by_prompt(session):
    return {
        prompt.prompt_id: prompt.provider_id
        for prompt in session.exec(select(Prompt)).all()
    }


def survey_cost(session, survey_id):
    prices = load_price_table(session)
    providers = _provider_by_prompt(session)

    report = _blank_report()
    rows = session.exec(
        select(Summary).where(
            Summary.survey_id == survey_id,
            Summary.http_status == 200,
        )
    ).all()

    for row in rows:
        provider_id = providers.get(row.prompt_id)
        _accumulate(report, row, summary_cost(row, prices, provider_id))

    report["summaries_total"] = len(rows)
    return report


def global_cost(session):
    prices = load_price_table(session)
    providers = _provider_by_prompt(session)

    total = _blank_report()
    per_survey = {}

    rows = session.exec(select(Summary).where(Summary.http_status == 200)).all()

    for row in rows:
        provider_id = providers.get(row.prompt_id)
        cost = summary_cost(row, prices, provider_id)

        _accumulate(total, row, cost)

        survey_report = per_survey.setdefault(row.survey_id, _blank_report())
        _accumulate(survey_report, row, cost)
        survey_report["summaries_total"] = survey_report.get("summaries_total", 0) + 1

    total["summaries_total"] = len(rows)

    labels = {survey.survey_id: survey for survey in session.exec(select(Survey)).all()}

    return total, per_survey, labels


def format_amount(amount_eur):
    if amount_eur is None:
        return "—"
    if amount_eur == 0:
        return "0,00 €"
    if amount_eur < 0.01:
        text = f"{amount_eur:.4f}"
    else:
        text = f"{amount_eur:.2f}"
    return text.replace(".", ",") + " €"


def format_cost(cost_min, cost_max=None):
    if cost_min is None:
        return "—"
    if cost_max is None or abs(cost_max - cost_min) < 1e-9:
        return format_amount(cost_min)
    return f"{format_amount(cost_min)} à {format_amount(cost_max)}"
