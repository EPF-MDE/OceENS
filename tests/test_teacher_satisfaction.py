import pytest
from sqlmodel import Session, SQLModel, create_engine

from oceens.core.teacher_names import normalise_stored_teacher_names
from oceens.dashboards import SurveyFilters, teacher_satisfaction
from oceens.models import Answer, Module, Option, Program, Question, Submission, Survey

CLOSED, OPEN, GENERATING, DRAFT = 0, 1, 2, 3
YES, NO = 1, 2
SATISFACTION, ATTENDANCE = 1, 2


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all([
            Program(code="INFO", name="Informatique", campus="Cachan"),
            Program(code="GEN", name="Généraliste", campus="Cachan"),
            Question(question_id=SATISFACTION, question_type="QCU_Satisfaction"),
            Question(question_id=ATTENDANCE, question_type="QCU_Attendance"),
            Option(option_id=YES, question_id=SATISFACTION, is_positive=1),
            Option(option_id=NO, question_id=SATISFACTION, is_positive=0),
            Survey(survey_id=1, program="INFO", semester="Automne", school_year="2024-2025", status=CLOSED),
            Survey(survey_id=2, program="GEN", semester="Printemps", school_year="2025-2026", status=OPEN),
            Survey(survey_id=3, program="OLD", status=DRAFT),
        ])
        for survey_id in (1, 2, 3):
            session.add_all([
                Submission(submission_id=survey_id, survey_id=survey_id),
                Module(module_id=survey_id, survey_id=survey_id),
            ])
        answers(session, 1, "zoé roy", YES, YES, NO)
        answers(session, 2, "Zoé Roy", NO)
        answers(session, 2, "éric blanc", YES)
        answers(session, 3, "Anna Dupont", YES)
        session.commit()
        normalise_stored_teacher_names(session.get_bind())
        yield session


def answers(session, survey_id, teacher, *options, question=SATISFACTION):
    session.add_all([
        Answer(submission_id=survey_id, module_id=survey_id, teacher=teacher,
               question_id=question, option_id=option)
        for option in options
    ])


ALL = ["INFO", "GEN", "OLD"]


def scores(board):
    return {
        teacher["name"]: [(s["survey_id"], s["score"], s["total_answers"]) for s in teacher["surveys"]]
        for teacher in board.teachers
    }


def test_a_teacher_has_one_score_per_survey(session):
    board = teacher_satisfaction(session, ["INFO"], SurveyFilters())
    assert board.teachers == [{"name": "Zoé Roy", "surveys": [{
        "survey_id": 1, "program": "INFO", "program_name": "Informatique",
        "school_year": "2024-2025", "semester": "Automne",
        "is_closed": True, "is_draft": False, "score": 66.7, "total_answers": 3,
    }]}]


def test_two_spellings_of_a_name_are_one_teacher_and_accents_do_not_change_the_order(session):
    board = teacher_satisfaction(session, ALL, SurveyFilters())
    assert list(scores(board)) == ["Anna Dupont", "Éric Blanc", "Zoé Roy"]
    assert sorted(scores(board)["Zoé Roy"]) == [(1, 66.7, 3), (2, 0.0, 1)]
    assert board.available_teachers == ["Anna Dupont", "Éric Blanc", "Zoé Roy"]


def test_only_satisfaction_answers_about_a_teacher_count(session):
    answers(session, 1, None, NO)
    answers(session, 1, "", NO)
    answers(session, 1, "zoé roy", NO, question=ATTENDANCE)
    session.commit()
    assert scores(teacher_satisfaction(session, ["INFO"], SurveyFilters())) == {
        "Zoé Roy": [(1, 66.7, 3)],
    }


def test_no_program_shows_no_teacher(session):
    board = teacher_satisfaction(session, [], SurveyFilters())
    assert (board.teachers, board.available_teachers) == ([], [])


def test_a_survey_without_its_details_shows_a_dash_and_its_program_code(session):
    [anna] = teacher_satisfaction(session, ["OLD"], SurveyFilters()).teachers
    [survey] = anna["surveys"]
    assert (survey["program_name"], survey["school_year"], survey["semester"]) == ("OLD", "—", "—")
    assert (survey["is_closed"], survey["is_draft"]) == (True, True)


@pytest.mark.parametrize("filters, teacher, expected", [
    (SurveyFilters(school_year="2024-2025"), None, {"Zoé Roy": [1]}),
    (SurveyFilters(semester="Printemps"), None, {"Éric Blanc": [2], "Zoé Roy": [2]}),
    (SurveyFilters(program="OLD"), None, {"Anna Dupont": [3]}),
    (SurveyFilters(semester="—"), None, {"Anna Dupont": [3]}),
    (SurveyFilters(program="GEN"), "Zoé Roy", {"Zoé Roy": [2]}),
    (SurveyFilters(), "zoé roy", {}),
    (SurveyFilters("", "", ""), "", {"Anna Dupont": [3], "Éric Blanc": [2], "Zoé Roy": [2, 1]}),
])
def test_filters_narrow_the_scores_and_not_the_menus(session, filters, teacher, expected):
    board = teacher_satisfaction(session, ALL, filters, teacher)
    assert {
        name: sorted((survey_id for survey_id, _, _ in surveys), reverse=True)
        for name, surveys in scores(board).items()
    } == expected
    assert board.available_school_years == ["2025-2026", "2024-2025"]
    assert board.available_programs == [
        {"code": "GEN", "name": "Généraliste"},
        {"code": "INFO", "name": "Informatique"},
        {"code": "OLD", "name": "OLD"},
    ]
    assert board.available_teachers == ["Anna Dupont", "Éric Blanc", "Zoé Roy"]
