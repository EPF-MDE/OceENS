"""Les étudiants conviés à un sondage : `oceens.surveys`."""

import pytest
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, SQLModel, create_engine, select, text

from oceens.models import Respondent, Survey, Template, User
from oceens.surveys import (
    AddedStudents, SurveyError, SurveyStudent, add_students, list_students, remove_student,
)


@pytest.fixture
def session(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path}/test.db")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all([
            Template(template_id=1, name="Actif", active=True),
            Survey(survey_id=1, template_id=1, program="INFO", semester="S1", school_year="2025-2026", status=1),
            Survey(survey_id=2, template_id=1, program="MECA", semester="S1", school_year="2025-2026", status=1),
            User(user_id=1, mail="tom@epf.fr"),
            User(user_id=2, mail="Lea@epf.fr"),
            User(user_id=3, mail=None),
            User(user_id=4, mail="zoe@epf.fr"),
            Respondent(survey_id=1, user_id=1),
            Respondent(survey_id=1, user_id=2, submission_date="2026-01-05 10:00:00"),
            Respondent(survey_id=1, user_id=3),
            Respondent(survey_id=2, user_id=4),
        ])
        session.commit()
        yield session


def saved(session):
    """Les comptes et les invitations, relus dans une session neuve."""
    with Session(session.get_bind()) as fresh:
        return (
            fresh.exec(select(User.user_id, User.mail).order_by(User.user_id)).all(),
            fresh.exec(
                select(Respondent.survey_id, Respondent.user_id)
                .order_by(Respondent.survey_id, Respondent.user_id)
            ).all(),
        )


def refuse(session, write):
    session.exec(text(
        f"CREATE TRIGGER refuse BEFORE {write} ON respondents BEGIN SELECT RAISE(ABORT, 'refused'); END"
    ))
    session.commit()


def test_students_are_listed_by_email_with_whether_they_answered(session):
    assert list_students(session, 1) == [
        SurveyStudent(mail="Lea@epf.fr", has_answered=True),
        SurveyStudent(mail="tom@epf.fr", has_answered=False),
    ]


@pytest.mark.parametrize("act", [
    lambda session: list_students(session, 99),
    lambda session: add_students(session, 99, ["bad"]),
    lambda session: remove_student(session, 99, "tom@epf.fr"),
])
def test_an_unknown_survey_is_refused(session, act):
    with pytest.raises(SurveyError) as refusal:
        act(session)
    assert refusal.value.reason == "unknown_survey"


def test_adding_students_creates_the_missing_accounts_and_invites_each_once(session):
    added = add_students(session, 1, [" LEA@epf.fr", "zoe@epf.fr", "new@epf.fr", "NEW@epf.fr ", " "])
    assert added == AddedStudents(added=2, already_assigned=1, users_created=1)
    assert saved(session) == (
        [(1, "tom@epf.fr"), (2, "Lea@epf.fr"), (3, None), (4, "zoe@epf.fr"), (5, "new@epf.fr")],
        [(1, 1), (1, 2), (1, 3), (1, 4), (1, 5), (2, 4)],
    )


def test_an_added_student_has_not_answered_and_an_answer_is_kept(session):
    add_students(session, 1, ["lea@epf.fr", "zoe@epf.fr"])
    assert {student.mail: student.has_answered for student in list_students(session, 1)} == {
        "Lea@epf.fr": True, "tom@epf.fr": False, "zoe@epf.fr": False,
    }


@pytest.mark.parametrize("emails, reason, invalid", [
    (["zoe@epf.fr", " X@gmail.com ", "bad"], "invalid_emails", ["X@gmail.com", "bad"]),
    ([], "no_email", []),
    ([" ", ""], "no_email", []),
])
def test_a_list_with_an_invalid_email_or_none_at_all_is_refused_whole(session, emails, reason, invalid):
    before = saved(session)
    with pytest.raises(SurveyError) as refusal:
        add_students(session, 1, emails)
    assert (refusal.value.reason, refusal.value.emails) == (reason, invalid)
    assert saved(session) == before


def test_students_are_added_all_or_none(session):
    before = saved(session)
    refuse(session, "INSERT")
    with pytest.raises(IntegrityError):
        add_students(session, 1, ["new@epf.fr"])
    assert saved(session) == before
    assert len(list_students(session, 1)) == 2


def test_a_removed_student_keeps_their_account(session):
    accounts, _ = saved(session)
    remove_student(session, 1, " TOM@epf.fr ")
    assert saved(session) == (accounts, [(1, 2), (1, 3), (2, 4)])


@pytest.mark.parametrize("email, reason", [
    ("zoe@epf.fr", "unknown_student"),
    ("nobody@epf.fr", "unknown_student"),
    ("lea@epf.fr", "already_answered"),
])
def test_a_removal_that_is_refused(session, email, reason):
    before = saved(session)
    with pytest.raises(SurveyError) as refusal:
        remove_student(session, 1, email)
    assert refusal.value.reason == reason
    assert saved(session) == before


def test_a_removal_that_fails_keeps_the_student(session):
    before = saved(session)
    refuse(session, "DELETE")
    with pytest.raises(IntegrityError):
        remove_student(session, 1, "tom@epf.fr")
    assert saved(session) == before
    assert len(list_students(session, 1)) == 2
