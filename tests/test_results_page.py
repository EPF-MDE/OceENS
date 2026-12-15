import json

import pytest
from sqlmodel import Session, select

from oceens.core.database import engine
from oceens.core.teacher_names import normalise_stored_teacher_names
from oceens.models import StatValue
from oceens.services.visualisation_data import get_visualisation_context
from tests.results_survey import RECORDED, SURVEY_ID, results_rows
from tests.seeded_app import seeded_database


@pytest.fixture(autouse=True)
def results():
    with seeded_database():
        with Session(engine) as session:
            session.add_all(results_rows())
            session.commit()
        normalise_stored_teacher_names(engine)
        yield


def test_the_context_of_the_results_page():
    context = get_visualisation_context(SURVEY_ID)
    recorded = (RECORDED / "results_page.json").read_text(encoding="utf-8")
    assert json.dumps(context, ensure_ascii=False, indent=2) + "\n" == recorded


def test_the_scores_saved_with_the_results_page():
    get_visualisation_context(SURVEY_ID)
    with Session(engine) as session:
        values = session.exec(select(StatValue).where(StatValue.survey_id == SURVEY_ID)).all()
    assert {value.name: value.value for value in values} == {
        "Campus": 33.3, "Programme": 33.3, "Recommandation": 0,
    }


def test_an_unknown_survey_has_no_results():
    assert get_visualisation_context(999) is None
