"""L'affichage d'un questionnaire et l'envoi des réponses : `oceens.questionnaires`."""

import pytest
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, SQLModel, create_engine, select, text

from oceens.models import (
    Answer, Module, Option, Program, Question, Respondent, Section, Submission, Survey, Template, User,
)
from oceens.questionnaires import NewAnswer, QuestionnaireError, show_questionnaire, submit_answers

CLOSED, OPEN, GENERATING = 0, 1, 2


@pytest.fixture
def session(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path}/test.db")
    SQLModel.metadata.create_all(engine)
    period = {"semester": "S1", "school_year": "2025-2026"}
    with Session(engine) as session:
        session.add_all([
            Program(code="INFO", name="Informatique", campus="Cachan"),
            Template(template_id=1, name="Un"), Template(template_id=2, name="Deux"),
            Survey(survey_id=1, template_id=1, program="INFO", status=OPEN, **period),
            Survey(survey_id=2, template_id=2, program="OLD", status=CLOSED, **period),
            Survey(survey_id=3, template_id=2, program="INFO", status=GENERATING, **period),
            Section(section_id=1, template_id=1, name="Formation", order=2),
            Section(section_id=2, template_id=1, name="Module / Enseignant", order=1),
            Section(section_id=3, template_id=2, name="Campus", order=1),
            Question(question_id=3, section_id=2, question_type="QCU_Attendance", text_fr="Présent ?", text_en="Present?"),
            Question(question_id=2, section_id=2, question_type="QCU", text_fr="Utile ?", is_optional=True),
            Question(question_id=1, section_id=1, question_type="NPS", text_fr="Note ?"),
            Question(question_id=4, section_id=3, question_type="NPS", text_fr="Campus ?"),
            Option(option_id=2, question_id=2, text_fr="Non", text_en="No", is_positive=0),
            Option(option_id=1, question_id=2, text_fr="Oui", text_en="Yes", is_positive=1),
            Option(option_id=3, question_id=2, text_en="Maybe"),
            Option(option_id=4, question_id=4, text_fr="Bien"),
            Module(module_id=1, survey_id=1, ue="Maths", name="Algo", teacher="Ada King, ,Zoé Roy ", one_teacher_in_list=True),
            Module(module_id=2, survey_id=1, ue=None, name="Web", teacher=None),
            Module(module_id=3, survey_id=1, ue="Maths", name="Logique", teacher="Ada King"),
            Module(module_id=4, survey_id=2, ue="Maths", name="Ailleurs"),
            User(user_id=1, mail="lea@epf.fr"), User(user_id=2, mail="tom@epf.fr"),
            Respondent(survey_id=1, user_id=1), Respondent(survey_id=2, user_id=1),
            Respondent(survey_id=3, user_id=1),
            Respondent(survey_id=3, user_id=2, submission_date="2026-01-05 10:00:00"),
        ])
        session.commit()
        yield session


def saved(session, *columns):
    with Session(session.get_bind()) as fresh:
        return fresh.exec(select(*columns).order_by(*columns)).all()


def test_sections_and_their_questions_are_in_order(session):
    shown = show_questionnaire(session, 1, "lea@epf.fr")
    assert [(s["name"], [q["question_id"] for q in s["questions"]]) for s in shown.sections] == [
        ("Module / Enseignant", [2, 3]), ("Formation", [1]),
    ]
    assert shown.module_section == shown.sections[0]
    assert shown.module_attendance_question["question_id"] == 3


def test_a_question_has_its_text_in_both_languages_and_its_options(session):
    question = show_questionnaire(session, 1, "lea@epf.fr").sections[0]["questions"][0]
    assert (question["text_fr"], question["text_en"], question["is_optional"]) == ("Utile ?", "", True)
    assert question["category"] == "Module / Enseignant"
    assert [(o["option_id"], o["value"], o["is_positive"]) for o in question["options"]] == [
        (1, "Oui", True), (2, "Non", False), (3, "Maybe", None),
    ]
    assert question["options"][0]["text"] == '<text class="text_fr">Oui</text> <text class="text_en">Yes</text>'


def test_only_a_score_question_without_options_gets_a_scale(session):
    sections = show_questionnaire(session, 1, "lea@epf.fr").sections
    assert [o["value"] for o in sections[1]["questions"][0]["options"]] == [str(n) for n in range(11)]
    assert sections[0]["questions"][1]["options"] == []
    (question,) = show_questionnaire(session, 2, "lea@epf.fr").sections[0]["questions"]
    assert [o["value"] for o in question["options"]] == ["Bien"]


def test_modules_are_grouped_by_teaching_unit(session):
    shown = show_questionnaire(session, 1, "lea@epf.fr")
    assert [(m["module_id"], m["teachers"], m["one_teacher_in_list"]) for m in shown.modules] == [
        (1, ["Ada King", "Zoé Roy"], True), (2, [], False), (3, ["Ada King"], False),
    ]
    assert [(ue["name"], [m["module_id"] for m in ue["modules"]]) for ue in shown.ues] == [
        ("Maths", [1, 3]), ("Sans UE", [2]),
    ]


def test_a_survey_whose_program_is_missing_is_still_shown(session):
    shown = show_questionnaire(session, 2, "lea@epf.fr")
    assert (shown.survey["campus"], shown.program) == ("Campus non trouvé", {"code": "OLD", "name": "OLD"})
    assert (shown.module_section, shown.module_attendance_question) == (None, None)
    shown = show_questionnaire(session, 1, "lea@epf.fr")
    assert (shown.survey["campus"], shown.program) == ("Cachan", {"code": "INFO", "name": "Informatique"})


@pytest.mark.parametrize("survey_id, email, invited, answered", [
    (1, "LEA@epf.fr", True, False), (1, "tom@epf.fr", False, False), (3, "tom@epf.fr", True, True),
])
def test_it_says_whether_this_email_is_invited_and_has_answered(session, survey_id, email, invited, answered):
    shown = show_questionnaire(session, survey_id, email)
    assert (shown.invited, shown.has_answered) == (invited, answered)


@pytest.mark.parametrize("survey_id, closed", [(1, False), (2, True), (3, True)])
def test_only_an_open_survey_is_shown_as_open(session, survey_id, closed):
    assert show_questionnaire(session, survey_id, "lea@epf.fr").is_closed is closed


def test_an_unknown_survey_has_no_questionnaire(session):
    with pytest.raises(QuestionnaireError) as refusal:
        show_questionnaire(session, 99, "lea@epf.fr")
    assert refusal.value.reason == "unknown_survey"


def test_answers_are_saved_without_the_student_who_is_marked_as_having_answered(session):
    submit_answers(session, 1, "LEA@epf.fr", [
        NewAnswer(question_id=1, value="9"),
        NewAnswer(question_id=2, value="sent", option_id=2, module_id=1, teacher="Ada King"),
        NewAnswer(question_id=2, value="sent", option_id=3),
    ])
    assert saved(session, Answer.answer_id, Answer.submission_id, Answer.question_id, Answer.option_id,
                 Answer.module_id, Answer.teacher, Answer.value) == [
        (1, 1, 1, None, None, None, "9"), (2, 1, 2, 2, 1, "Ada King", "Non"), (3, 1, 2, 3, None, None, "Maybe"),
    ]
    ((submission_id, survey_id, created_at),) = saved(
        session, Submission.submission_id, Submission.survey_id, Submission.created_at)
    assert (submission_id, survey_id, len(created_at)) == (1, 1, 19)
    assert show_questionnaire(session, 1, "lea@epf.fr").has_answered


def test_a_survey_whose_summaries_are_being_generated_still_takes_answers(session):
    submit_answers(session, 3, "lea@epf.fr", [])
    assert saved(session, Submission.survey_id) == [3]


BAD_QUESTIONS = [NewAnswer(98, "", option_id=99), NewAnswer(4, ""), NewAnswer(1, "")]


@pytest.mark.parametrize("survey_id, email, reason", [
    (99, "nobody@epf.fr", "unknown_user"),
    (99, "lea@epf.fr", "unknown_survey"),
    (2, "tom@epf.fr", "survey_closed"),
    (1, "tom@epf.fr", "not_invited"),
    (3, "tom@epf.fr", "already_answered"),
    (1, "lea@epf.fr", "unknown_questions"),
])
def test_the_first_rule_broken_refuses_the_answers(session, survey_id, email, reason):
    with pytest.raises(QuestionnaireError) as refusal:
        submit_answers(session, survey_id, email, BAD_QUESTIONS)
    assert refusal.value.reason == reason
    assert refusal.value.question_ids == ([4, 98] if reason == "unknown_questions" else [])
    assert saved(session, Submission.submission_id) == []


@pytest.mark.parametrize("question_id, option_id", [(1, 2), (2, 99)])
def test_an_option_of_another_question_is_refused(session, question_id, option_id):
    with pytest.raises(QuestionnaireError) as refusal:
        submit_answers(session, 1, "lea@epf.fr", [
            NewAnswer(2, "", option_id=1), NewAnswer(question_id, "", option_id=option_id)])
    error = refusal.value
    assert (error.reason, error.question_ids, error.option_id) == ("invalid_option", [question_id], option_id)
    assert saved(session, Submission.submission_id) == []


def test_answers_are_saved_whole_or_not_at_all(session):
    session.exec(text(
        "CREATE TRIGGER refuse BEFORE UPDATE ON respondents BEGIN SELECT RAISE(ABORT, 'refused'); END"))
    session.commit()
    with pytest.raises(IntegrityError):
        submit_answers(session, 1, "lea@epf.fr", [NewAnswer(1, "9")])
    assert (saved(session, Submission.submission_id), saved(session, Answer.answer_id)) == ([], [])
    assert not show_questionnaire(session, 1, "lea@epf.fr").has_answered
