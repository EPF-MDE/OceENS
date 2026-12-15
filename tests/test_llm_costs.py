import pytest
from sqlmodel import Session, SQLModel, create_engine

from oceens.models import LLMModelPrice, Summary
from oceens.services.llm_costs import survey_cost

SURVEY_ID = 7


@pytest.fixture
def session(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path}/test.db")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all([
            LLMModelPrice(model="m", input_price_per_mtok=1.0, output_price_per_mtok=4.0),
            LLMModelPrice(model="school", flat_cost_min=0.02, flat_cost_max=0.05),
            LLMModelPrice(model="free-input", output_price_per_mtok=4.0),
            LLMModelPrice(model="free-output", input_price_per_mtok=1.0),
        ])
        yield session


@pytest.mark.parametrize("tokens_in, tokens_out, priced, cost", [
    (1_000_000, 500_000, 1, 3.0),
    (1_000_000, 0, 1, 1.0),
    (1_000_000, None, 0, 0.0),
    (None, 500_000, 0, 0.0),
    (None, None, 0, 0.0),
])
def test_a_summary_missing_a_counter_is_counted_apart(session, tokens_in, tokens_out, priced, cost):
    session.add(Summary(
        survey_id=SURVEY_ID, question_id=1, prompt_id=1, http_status=200,
        model_used="m", input_tokens=tokens_in, output_tokens=tokens_out,
    ))
    session.commit()

    report = survey_cost(session, SURVEY_ID)

    assert (report["summaries_priced"], report["summaries_unpriced"]) == (priced, 1 - priced)
    assert (report["cost_min"], report["cost_max"]) == (cost, cost)


@pytest.mark.parametrize("model, tokens_in, tokens_out, priced, cost", [
    ("school", None, 500, 1, (0.02, 0.05)),
    ("school", 500, None, 1, (0.02, 0.05)),
    ("school", None, None, 0, (0.0, 0.0)),
    ("free-input", None, 500_000, 1, (2.0, 2.0)),
    ("free-input", 500_000, None, 0, (0.0, 0.0)),
    ("free-output", 500_000, None, 1, (0.5, 0.5)),
    ("free-output", None, 500_000, 0, (0.0, 0.0)),
])
def test_a_missing_counter_matters_only_when_its_tokens_have_a_price(
    session, model, tokens_in, tokens_out, priced, cost,
):
    session.add(Summary(
        survey_id=SURVEY_ID, question_id=1, prompt_id=1, http_status=200,
        model_used=model, input_tokens=tokens_in, output_tokens=tokens_out,
    ))
    session.commit()

    report = survey_cost(session, SURVEY_ID)

    assert (report["summaries_priced"], report["summaries_unpriced"]) == (priced, 1 - priced)
    assert (report["cost_min"], report["cost_max"]) == cost
