import pytest
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, SQLModel, create_engine, select, text

from oceens.models import (
    Answer, Module, Program, Respondent, Role, Submission, Summary, Survey, Template, User,
)
from oceens.surveys import (
    NewModule, NewSurvey, SurveyError, create_survey, creation_form, delete_survey, get_survey,
    set_status,
)

CLOSED, OPEN, GENERATING, DRAFT = 0, 1, 2, 3


@pytest.fixture
def session(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path}/test.db")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all([
            Program(code="INFO", name="Informatique", campus="Cachan"),
            Program(code="MECA", name="Mécanique", campus="Montpellier"),
            Template(template_id=1, name="Actif", active=True),
            Template(template_id=2, name="Archivé", active=False),
            Survey(survey_id=1, template_id=1, program="INFO", semester="S1", school_year="2025-2026", status=OPEN),
            Survey(survey_id=2, template_id=1, program="MECA", semester="S1", school_year="2025-2026", status=DRAFT),
            Module(module_id=1, survey_id=1, ue="Sciences", name="Algèbre", teacher="Zoé Petit, élise durand"),
            Module(module_id=2, survey_id=1, ue=None, name=None, teacher=None),
            Module(module_id=3, survey_id=1, ue="Sciences", name="Analyse", teacher="ÉLISE DURAND,", one_teacher_in_list=True),
            Module(module_id=4, survey_id=2, ue="Langues", name="Anglais", teacher="Ada King"),
            User(user_id=1, mail="Lea@epf.fr"), Role(user_id=1, role="student"),
            User(user_id=2, mail="tom@epf.fr"),
            User(user_id=3, mail="chef@epf.fr"), Role(user_id=3, role="program_manager:INFO"),
            Respondent(survey_id=1, user_id=1), Respondent(survey_id=1, user_id=2),
            Respondent(survey_id=1, user_id=3), Respondent(survey_id=2, user_id=2),
            Submission(submission_id=1, survey_id=1), Submission(submission_id=2, survey_id=2),
            Answer(answer_id=1, submission_id=1, module_id=1, value="Bien"),
            Answer(answer_id=2, submission_id=2, module_id=4, value="Mieux"),
            Summary(summary_id=1, survey_id=1, summary_text="", metadata_text=""),
            Summary(summary_id=2, survey_id=2, summary_text="", metadata_text=""),
        ])
        session.commit()
        yield session


@pytest.fixture
def unanswered_draft(session):
    for row in (session.get(Answer, 2), session.get(Submission, 2), session.get(Summary, 2)):
        session.delete(row)
    session.commit()


def saved(session, *columns):
    with Session(session.get_bind()) as fresh:
        return sorted(fresh.exec(select(*columns)).all())


def everything(session):
    tables = SQLModel.metadata.sorted_tables
    with Session(session.get_bind()) as fresh:
        return {table.name: fresh.execute(table.select()).all() for table in tables}


def refuse(session, write, table):
    session.exec(text(
        f"CREATE TRIGGER refuse BEFORE {write} ON {table} BEGIN SELECT RAISE(ABORT, 'refused'); END"
    ))
    session.commit()


def new_survey(**fields):
    return NewSurvey(**{
        "template_id": 1, "program": "INFO", "semester": "S2", "school_year": "2025-2026",
        "modules": [], "students": [], "draft": False, **fields,
    })


def test_a_survey_is_found_by_its_id(session):
    assert get_survey(session, 2).program == "MECA"


@pytest.mark.parametrize("act", [
    lambda session: get_survey(session, 99),
    lambda session: set_status(session, 99, opened=True),
    lambda session: delete_survey(session, 99),
    lambda session: creation_form(session, None, duplicate_from=99),
])
def test_an_unknown_survey_is_refused(session, act):
    with pytest.raises(SurveyError) as refusal:
        act(session)
    assert refusal.value.reason == "unknown_survey"


@pytest.mark.parametrize("draft, status", [(False, CLOSED), (True, DRAFT)])
def test_a_survey_is_saved_closed_or_as_a_draft(session, draft, status):
    created = create_survey(session, new_survey(draft=draft))
    assert created.survey_id == 3
    with Session(session.get_bind()) as fresh:
        survey = fresh.get(Survey, 3)
        assert (survey.template_id, survey.program, survey.semester, survey.school_year, survey.status) == (
            1, "INFO", "S2", "2025-2026", status)


def test_a_survey_is_saved_even_after_another_write_in_the_session(session):
    session.add(Program(code="GEN", name="Généraliste", campus="Troyes"))
    session.flush()
    create_survey(session, new_survey())
    assert 3 in saved(session, Survey.survey_id)


def test_the_modules_are_saved_in_order_with_their_teachers_names_capitalised(session):
    create_survey(session, new_survey(modules=[
        NewModule(ue="Sciences", name="Optique", teachers=["anna LEE", "Bob Ray"], one_teacher_in_list=True),
        NewModule(ue="Langues", name="Espagnol", teachers=[]),
        NewModule(ue="Langues", name="Latin", teachers=[""]),
    ]))
    rows = saved(session, Module.module_id, Module.survey_id, Module.ue, Module.name, Module.teacher, Module.one_teacher_in_list)
    assert rows[4:] == [
        (5, 3, "Sciences", "Optique", "Anna Lee, Bob Ray", 1),
        (6, 3, "Langues", "Espagnol", None, 0),
        (7, 3, "Langues", "Latin", "", 0),
    ]


def test_the_students_are_invited_and_the_missing_accounts_created(session):
    created = create_survey(session, new_survey(
        students=["lea@epf.fr", "new@epf.fr", "new@epf.fr"]))
    assert (created.users_created, created.users_existing, created.respondents_added) == (1, 2, 2)
    assert saved(session, User.user_id, User.mail)[3:] == [(4, "new@epf.fr")]
    assert [row for row in saved(session, Respondent.survey_id, Respondent.user_id) if row[0] == 3] == [(3, 1), (3, 4)]


def test_an_invitation_left_by_a_replaced_draft_is_not_added_twice(session):
    session.add(Respondent(survey_id=3, user_id=1))
    session.commit()
    created = create_survey(session, new_survey(students=["lea@epf.fr", "tom@epf.fr"]))
    assert created.respondents_added == 1


@pytest.mark.parametrize("status", [CLOSED, OPEN, GENERATING])
def test_a_second_survey_for_the_same_program_and_period_is_refused(session, status):
    get_survey(session, 1).status = status
    session.commit()
    before = everything(session)
    with pytest.raises(SurveyError) as refusal:
        create_survey(session, new_survey(semester="S1"))
    assert refusal.value.reason == "survey_exists"
    assert everything(session) == before


@pytest.mark.parametrize("field, value", [
    ("template_id", 2), ("program", "MECA"), ("semester", "S2"), ("school_year", "2026-2027"),
])
def test_a_survey_that_differs_by_one_field_is_accepted(session, field, value):
    session.delete(get_survey(session, 2))
    session.commit()
    create_survey(session, new_survey(**{"semester": "S1", field: value}))


def test_a_draft_is_replaced_under_a_new_id_and_takes_its_rows_with_it(session, unanswered_draft):
    created = create_survey(session, new_survey(
        program="MECA", semester="S1", students=["lea@epf.fr"],
        modules=[NewModule(ue="Langues", name="Latin", teachers=[])]))
    assert created.survey_id == 3
    assert saved(session, Survey.survey_id) == [1, 3]
    assert saved(session, Module.module_id, Module.survey_id) == [(1, 1), (2, 1), (3, 1), (5, 3)]
    assert saved(session, Respondent.survey_id, Respondent.user_id) == [(1, 1), (1, 2), (1, 3), (3, 1)]


def test_a_draft_that_was_answered_is_not_replaced(session):
    before = everything(session)
    with pytest.raises(SurveyError) as refusal:
        create_survey(session, new_survey(program="MECA", semester="S1"))
    assert refusal.value.reason == "survey_exists"
    assert everything(session) == before


@pytest.mark.parametrize("write, table", [
    ("INSERT", "respondents"), ("DELETE", "modules"), ("DELETE", "respondents"), ("DELETE", "surveys"),
])
def test_a_creation_that_fails_leaves_everything_as_it_was(session, unanswered_draft, write, table):
    refuse(session, write, table)
    before = everything(session)
    with pytest.raises(IntegrityError):
        create_survey(session, new_survey(
            program="MECA", semester="S1", students=["new@epf.fr"],
            modules=[NewModule(ue="Sciences", name="Optique", teachers=[])]))
    session.commit()
    assert everything(session) == before


@pytest.mark.parametrize("opened, status", [(True, OPEN), (False, CLOSED)])
def test_a_survey_is_opened_or_closed(session, opened, status):
    set_status(session, 2, opened=opened)
    assert saved(session, Survey.survey_id, Survey.status) == [(1, OPEN), (2, status)]


def test_a_status_that_cannot_be_saved_is_rolled_back(session):
    refuse(session, "UPDATE", "surveys")
    with pytest.raises(IntegrityError):
        set_status(session, 1, opened=False)
    assert get_survey(session, 1).status == OPEN


def test_deleting_a_survey_removes_its_rows_and_only_the_students_left_without_one(session):
    delete_survey(session, 1)
    assert saved(session, Survey.survey_id) == [2]
    assert saved(session, Module.module_id) == [4]
    assert saved(session, Submission.submission_id) == [2]
    assert saved(session, Answer.answer_id) == [2]
    assert saved(session, Summary.summary_id) == [2]
    assert saved(session, Respondent.survey_id, Respondent.user_id) == [(2, 2)]
    assert saved(session, User.user_id) == [2, 3]
    assert saved(session, Role.user_id) == [3]
    assert saved(session, Template.template_id) == [1, 2]


@pytest.mark.parametrize("role, kept", [
    ("admin", True), ("program_manager:INFO", True), ("facilitator:INFO", True),
    ("campus_manager:Cachan", True), ("student", False),
])
def test_only_a_staff_role_keeps_an_account_without_survey(session, role, kept):
    session.get(Role, (3, "program_manager:INFO")).role = role
    session.commit()
    delete_survey(session, 1)
    assert (3 in saved(session, User.user_id)) is kept


def test_a_deletion_that_fails_leaves_everything_and_says_so(session):
    refuse(session, "DELETE", "users")
    before = everything(session)
    with pytest.raises(IntegrityError):
        delete_survey(session, 1)
    session.commit()
    assert everything(session) == before


def test_the_creation_form_offers_every_program_or_only_the_given_ones(session):
    def codes(programs):
        return [program.code for program in creation_form(session, programs).programs]

    assert codes(None) == ["INFO", "MECA"]
    assert codes(["MECA"]) == ["MECA"]
    assert codes([]) == []


def test_the_creation_form_offers_archived_templates_only_on_request(session):
    def names(**options):
        return [template.name for template in creation_form(session, [], **options).templates]

    assert names() == ["Actif"]
    assert names(archived_templates=True) == ["Actif", "Archivé"]


def test_the_creation_form_lists_each_year_and_teacher_once_whatever_the_programs(session):
    form = creation_form(session, [])
    assert form.school_years == ["2025-2026"]
    assert form.teachers == ["Ada King", "Élise Durand", "Zoé Petit"]
    assert form.prefill is None


def test_duplicating_a_survey_prefills_everything_but_its_school_year(session):
    assert creation_form(session, None, duplicate_from=1).prefill == {
        "source_survey_id": 1, "template_id": 1, "program": "INFO", "semester": "S1",
        "school_year": None,
        "ues": [
            {"id": 1, "name": "Sciences", "_open": True, "modules": [
                {"id": 1, "name": "Algèbre", "one_teacher_in_list": False, "teachers": ["Zoé Petit", "élise durand"]},
                {"id": 3, "name": "Analyse", "one_teacher_in_list": True, "teachers": ["ÉLISE DURAND"]},
            ]},
            {"id": 2, "name": "Sans UE", "_open": True, "modules": [
                {"id": 2, "name": "Module", "one_teacher_in_list": False, "teachers": []},
            ]},
        ],
    }


def test_a_draft_prefills_its_school_year_too(session):
    assert creation_form(session, None, duplicate_from=2).prefill["school_year"] == "2025-2026"
