"""La liste des sondages d'un dashboard : `oceens.dashboards.survey_board`."""

import pytest
from sqlmodel import Session, SQLModel, create_engine

from oceens.dashboards import SurveyFilters, survey_board
from oceens.models import (
    Program, Prompt, Respondent, Stat, StatValue, Submission, Summary, Survey,
)

CLOSED, OPEN, GENERATING, DRAFT = 0, 1, 2, 3


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all([
            Program(code="INFO", name="Informatique", campus="Cachan"),
            Program(code="GEN", name="Généraliste", campus="Cachan"),
            Program(code="MECA", name="Mécanique", campus="Montpellier"),
            Survey(survey_id=1, program="INFO", semester="Automne", school_year="2024-2025", status=CLOSED),
            Survey(survey_id=2, program="INFO", semester="Printemps", school_year="2025-2026", status=OPEN),
            Survey(survey_id=3, program="GEN", semester="Automne", school_year="2025-2026", status=DRAFT),
            Survey(survey_id=4, program="GEN", semester="Automne", school_year="2024-2025", status=GENERATING),
            Survey(survey_id=5, program="OLD", semester="Automne", school_year="2023-2024", status=CLOSED),
            Respondent(survey_id=1, user_id=1, submission_date="2025-01-10"),
            Respondent(survey_id=1, user_id=2, submission_date="2025-01-11"),
            Respondent(survey_id=1, user_id=3),
            Respondent(survey_id=2, user_id=1),
            Respondent(survey_id=4, user_id=1),
            Submission(submission_id=1, survey_id=1),
            Submission(submission_id=2, survey_id=1),
            Stat(name="NPS", color_scale='{"30": "red", "100": "green"}', section_type="F",
                 short="N", label="Recommandation", suffix="%", show_explicit_positive=1),
            StatValue(survey_id=1, name="NPS", value=40),
            StatValue(survey_id=2, name="NPS", value=100),
            StatValue(survey_id=4, name="NPS", value=10),
            Prompt(prompt_id=1, description="Court", model="small", prompt_text="{ANSWERS}"),
            Summary(survey_id=1, http_status=0),
            Summary(survey_id=1, http_status=200, summary_text="Bien"),
            Summary(survey_id=1, http_status=504),
        ])
        session.commit()
        yield session


def ids(board):
    return [survey["survey_id"] for survey in board.surveys]


def test_a_survey_comes_with_its_program_its_state_and_its_counts(session):
    board = survey_board(session, ["INFO"], SurveyFilters())
    assert ids(board) == [2, 1]
    assert board.surveys[1] == {
        "survey_id": 1, "program": "INFO", "program_name": "Informatique", "campus": "Cachan",
        "semester": "Automne", "school_year": "2024-2025",
        "is_closed": True, "is_draft": False, "is_generating": False,
        "respondents_count": 3, "answers_count": 2, "submissions_count": 2,
    }


def test_no_program_shows_no_survey_while_none_shows_them_all(session):
    assert ids(survey_board(session, [], SurveyFilters())) == []
    assert ids(survey_board(session, None, SurveyFilters())) == [5, 4, 3, 2, 1]


@pytest.mark.parametrize("programs, campus", [(["OLD"], None), (None, "Campus not found")])
def test_a_survey_whose_program_is_missing_keeps_its_code_as_a_name(session, programs, campus):
    survey = survey_board(session, programs, SurveyFilters()).surveys[0]
    assert (survey["survey_id"], survey["program_name"], survey["campus"]) == (5, "OLD", campus)


def test_only_an_open_survey_is_not_closed(session):
    board = survey_board(session, None, SurveyFilters())
    assert {
        s["survey_id"]: (s["is_closed"], s["is_draft"], s["is_generating"]) for s in board.surveys
    } == {
        1: (True, False, False), 2: (False, False, False), 3: (True, True, False),
        4: (True, False, True), 5: (True, False, False),
    }


@pytest.mark.parametrize("filters, expected", [
    (SurveyFilters(school_year="2024-2025"), [4, 1]),
    (SurveyFilters(semester="Printemps"), [2]),
    (SurveyFilters(program="GEN"), [4, 3]),
    (SurveyFilters(school_year="2024-2025", semester="Automne", program="INFO"), [1]),
    (SurveyFilters(school_year="", semester="", program=""), [5, 4, 3, 2, 1]),
])
def test_filters_narrow_the_surveys_and_not_the_menus(session, filters, expected):
    board = survey_board(session, None, filters)
    assert ids(board) == expected
    assert board.available_school_years == ["2025-2026", "2024-2025", "2023-2024"]
    assert board.available_programs == [
        {"code": "GEN", "name": "Généraliste"},
        {"code": "INFO", "name": "Informatique"},
        {"code": "OLD", "name": "OLD"},
    ]


def test_results_only_keeps_closed_surveys_with_respondents_and_every_menu_entry(session):
    board = survey_board(session, None, SurveyFilters(), results_only=True)
    assert ids(board) == [4, 1]
    assert board.available_school_years == ["2025-2026", "2024-2025", "2023-2024"]
    assert [p["code"] for p in board.available_programs] == ["GEN", "INFO", "OLD"]


def test_statistics_cover_the_closed_surveys_shown(session):
    board = survey_board(session, ["INFO", "GEN"], SurveyFilters())
    assert {
        survey_id: {name: (stat["value"], stat["color"]) for name, stat in stats.items()}
        for survey_id, stats in board.stats_by_survey.items()
    } == {1: {"NPS": (40, "green")}, 3: {}, 4: {"NPS": (10, "red")}}
    assert board.avg_stats == {"NPS": {
        "value": 25, "color": "red", "short": "N", "label": "Recommandation",
        "suffix": "%", "show_explicit_positive": 1, "surveys_count": 2,
    }}

    filtered = survey_board(session, ["INFO", "GEN"], SurveyFilters(program="INFO"))
    assert filtered.avg_stats["NPS"]["value"] == 40


def test_programs_prompts_and_summaries_do_not_depend_on_the_scope(session):
    board = survey_board(session, [], SurveyFilters())
    assert sorted(p["code"] for p in board.programs) == ["GEN", "INFO", "MECA"]
    assert board.campuses == ["Cachan", "Montpellier"]
    assert board.prompts == [{"prompt_id": 1, "description": "Court"}]
    assert board.summaries == {
        1: {"summaries_count": 3, "summaries_done": 1, "summaries_error": 1},
    }
