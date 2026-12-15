"""Les sondages d'un étudiant : `oceens.dashboards.student_surveys`."""

import pytest
from sqlmodel import Session, SQLModel, create_engine

from oceens.dashboards import student_surveys
from oceens.models import Program, Respondent, Survey, User

CLOSED, OPEN, GENERATING, DRAFT = 0, 1, 2, 3
LEA = "lea.martin@epfedu.fr"


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all([
            Program(code="INFO", name="Informatique", campus="Cachan"),
            User(user_id=1, mail=LEA),
            User(user_id=2, mail="tom.petit@epfedu.fr"),
        ])
        session.commit()
        yield session


def invite(session, survey_id, status, answered_on=None, user_id=1, program="INFO"):
    session.add_all([
        Survey(survey_id=survey_id, program=program, semester="Automne",
               school_year="2025-2026", status=status),
        Respondent(survey_id=survey_id, user_id=user_id, submission_date=answered_on),
    ])
    session.commit()


def test_a_student_sees_the_surveys_they_are_invited_to(session):
    invite(session, 1, OPEN)
    invite(session, 2, OPEN, user_id=2)
    assert student_surveys(session, "Lea.Martin@EPFEDU.fr").surveys == [{
        "survey_id": 1, "program": "INFO", "campus": "Cachan",
        "semester": "Automne", "school_year": "2025-2026",
        "is_closed": False, "is_draft": False, "is_answered": False,
    }]


def test_a_survey_whose_program_is_missing_has_no_campus(session):
    invite(session, 1, OPEN, program="OLD")
    [survey] = student_surveys(session, LEA).surveys
    assert (survey["program"], survey["campus"]) == ("OLD", None)


@pytest.mark.parametrize("status, answered_on, shown, nothing_left", [
    (OPEN, None, (False, False, False), False),
    (OPEN, "2025-01-10", (False, False, True), True),
    (CLOSED, None, (True, False, False), True),
    # Affichés comme fermés, ils restent pourtant à remplir
    (DRAFT, None, (True, True, False), False),
    (GENERATING, None, (True, False, False), False),
])
def test_what_is_left_to_answer(session, status, answered_on, shown, nothing_left):
    invite(session, 1, status, answered_on)
    board = student_surveys(session, LEA)
    [survey] = board.surveys
    assert (survey["is_closed"], survey["is_draft"], survey["is_answered"]) == shown
    assert board.all_answered_or_closed is nothing_left


def test_one_survey_left_is_enough(session):
    invite(session, 1, OPEN)
    invite(session, 2, CLOSED)
    assert student_surveys(session, LEA).all_answered_or_closed is False


def test_a_student_without_a_survey_has_nothing_left_to_answer(session):
    board = student_surveys(session, LEA)
    assert (board.surveys, board.all_answered_or_closed) == ([], True)
