import re

import pytest
from sqlmodel import Session

from oceens.core.database import engine
from oceens.models import Role, Summary
from tests.seeded_app import (
    ADMIN, CAMPUS_MANAGER, FACILITATOR, PROGRAM_MANAGER, TOM, TWO_ROLES, redirect,
    seeded_database, sign_in,
)


@pytest.fixture(autouse=True)
def database():
    with seeded_database():
        yield


@pytest.mark.parametrize("email, survey_id", [
    (ADMIN, 1), (ADMIN, 4), (PROGRAM_MANAGER, 1), (PROGRAM_MANAGER, 5), (TWO_ROLES, 6),
])
def test_the_cost_of_a_survey_in_scope_is_read(email, survey_id):
    answer = sign_in(email).get(f"/api/surveys/{survey_id}/cost")

    assert (answer.status_code, answer.json()["ok"]) == (200, True)


@pytest.mark.parametrize("email, survey_id, status, error", [
    (None, 1, 401, "Non authentifié."),
    (TOM, 1, 403, "Accès refusé."),
    (CAMPUS_MANAGER, 1, 403, "Accès refusé."),
    (PROGRAM_MANAGER, 4, 403, "Formation 'GEN' non autorisée pour votre rôle."),
    (FACILITATOR, 4, 403, "Formation 'GEN' non autorisée pour votre rôle."),
    (TWO_ROLES, 4, 403, "Formation 'GEN' non autorisée pour votre rôle."),
])
def test_the_cost_of_a_survey_is_refused(email, survey_id, status, error):
    answer = sign_in(email).get(f"/api/surveys/{survey_id}/cost")

    assert (answer.status_code, answer.json()) == (status, {"ok": False, "error": error})


def test_the_cost_of_an_unknown_survey_sends_home():
    assert redirect(sign_in(PROGRAM_MANAGER), "/api/surveys/99/cost") == (303, "/")


@pytest.mark.parametrize("email, status, error", [
    (None, 401, "Non authentifié."), (PROGRAM_MANAGER, 403, "Accès refusé."),
])
def test_a_refused_provider_test_is_readable(email, status, error):
    answer = sign_in(email).get("/backend/providers/1/test")

    assert (answer.status_code, answer.json()) == (status, {"ok": False, "error": error})


@pytest.mark.parametrize("email, dashboard, shown", [
    (ADMIN, "admin", [1, 4]),
    (PROGRAM_MANAGER, "program-manager", [1]),
    (FACILITATOR, "facilitator", []),
    (TWO_ROLES, "facilitator", []),
    (CAMPUS_MANAGER, "campus-manager", []),
])
def test_the_cost_button_shows_to_those_the_route_accepts(email, dashboard, shown):
    with Session(engine) as session:
        session.get(Summary, 4).summary_text = "Bien"
        session.commit()
    client = sign_in(email)
    page = client.get(f"/dashboard/{dashboard}")

    assert page.status_code == 200
    assert sorted(int(number) for number in re.findall(r'data-cost-survey="(\d+)"', page.text)) == shown
    assert all(client.get(f"/api/surveys/{number}/cost").status_code == 200 for number in shown)


def test_a_facilitator_who_manages_the_program_keeps_the_cost_button():
    with Session(engine) as session:
        session.get(Summary, 4).summary_text = "Bien"
        session.add(Role(user_id=3, role="program_manager:GEN"))
        session.commit()

    assert 'data-cost-survey="4"' in sign_in(FACILITATOR).get("/dashboard/facilitator").text
