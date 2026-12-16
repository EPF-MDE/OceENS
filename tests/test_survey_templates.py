import pytest
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, SQLModel, create_engine, select, text

from oceens.models import Answer, Option, Question, Section, Survey, Template
from oceens.survey_templates import (
    TemplateError, delete_question, delete_section, delete_template, duplicate_template, list_templates,
    save_question, save_section, save_template, toggle_template,
)

USED, DRAFT, NAMELESS = 1, 2, 3


@pytest.fixture
def session(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path}/test.db")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all([
            Template(template_id=USED, name="Cours", active=True),
            Template(template_id=DRAFT, name="Essai", user_id=7, active=False),
            Template(template_id=NAMELESS, name=None, active=True),
            Section(section_id=1, template_id=USED, name="Cours", order=1),
            Section(section_id=2, template_id=DRAFT, name="Fin", order=2, section_type="F"),
            Section(section_id=3, template_id=DRAFT, name="Début", order=1, section_type="ME"),
            Question(question_id=1, section_id=1, question_type="NPS", text_fr="Note ?"),
            Question(question_id=2, section_id=2, question_type="QCU", language="fr",
                     text_fr="Oui ?", text_en="Yes?", is_optional=True),
            Question(question_id=3, section_id=2, question_type="NPS", text_fr="Note ?"),
            Option(option_id=1, question_id=2, text_fr="Oui", text_en="Yes", is_positive=1),
            Option(option_id=2, question_id=2, text_fr="Non", text_en="No", is_positive=0),
            Survey(survey_id=2, template_id=USED, program="MECA"),
            Survey(survey_id=1, template_id=USED, program="INFO"),
        ])
        session.commit()
        yield session


def saved(session, model):
    key = next(iter(model.__table__.primary_key)).name
    with Session(session.get_bind()) as fresh:
        rows = [row.model_dump(exclude_none=True) for row in fresh.exec(select(model)).all()]
    return {row.pop(key): row for row in rows}


def everything(session):
    return [saved(session, model) for model in (Template, Section, Question, Option, Survey)]


def refuse(session, write, table):
    session.exec(text(
        f"CREATE TRIGGER refuse BEFORE {write} ON {table} BEGIN SELECT RAISE(ABORT, 'refused'); END"
    ))
    session.commit()


def test_templates_are_listed_with_their_sections_questions_and_surveys(session):
    used, draft, nameless = list_templates(session)
    assert (used.template.name, used.in_use) == ("Cours", True)
    assert [survey.survey_id for survey in used.surveys] == [1, 2]
    assert (draft.template.name, draft.in_use, draft.surveys) == ("Essai", False, [])
    assert [(item.section.name, [question.question_id for question in item.questions])
            for item in draft.sections] == [("Début", []), ("Fin", [2, 3])]
    assert (nameless.template.template_id, nameless.in_use, nameless.sections) == (NAMELESS, False, [])


@pytest.mark.parametrize("name, kept", [("Neuf", {"name": "Neuf"}), ("", {}), (None, {})])
def test_a_new_template_is_inactive_and_an_empty_name_is_no_name(session, name, kept):
    template_id = save_template(session, name)
    assert saved(session, Template)[template_id] == {"active": False} | kept


def test_an_inactive_template_is_renamed(session):
    assert save_template(session, "Autre", template_id=DRAFT) == DRAFT
    assert saved(session, Template)[DRAFT] == {"name": "Autre", "user_id": 7, "active": False}
    save_template(session, "", template_id=DRAFT)
    assert "name" not in saved(session, Template)[DRAFT]


def test_an_active_template_cannot_be_renamed(session):
    before = everything(session)
    with pytest.raises(TemplateError) as refusal:
        save_template(session, "Autre", template_id=USED)
    assert refusal.value.reason == "template_active"
    assert everything(session) == before


@pytest.mark.parametrize("act", [
    lambda session: save_template(session, "Autre", template_id=99),
    lambda session: delete_template(session, 99),
    lambda session: toggle_template(session, 99),
    lambda session: duplicate_template(session, 99),
])
def test_an_unknown_template_is_refused(session, act):
    before = everything(session)
    with pytest.raises(TemplateError) as refusal:
        act(session)
    assert refusal.value.reason == "unknown_template"
    assert everything(session) == before


def test_deleting_a_template_takes_its_sections_and_questions(session):
    delete_template(session, DRAFT)
    assert set(saved(session, Template)) == {USED, NAMELESS}
    assert set(saved(session, Section)) == {1}
    assert set(saved(session, Question)) == {1}


def test_deleting_a_section_takes_its_questions_and_their_options(session):
    templates, _, questions, _, surveys = everything(session)
    delete_section(session, 2)
    assert everything(session) == [
        templates, {1: saved(session, Section)[1], 3: saved(session, Section)[3]}, {1: questions[1]}, {}, surveys,
    ]


def test_deleting_a_question_takes_its_options_only(session):
    templates, sections, questions, _, surveys = everything(session)
    session.add(Option(option_id=3, question_id=3, text_fr="Oui"))
    session.commit()
    delete_question(session, 2)
    assert everything(session) == [
        templates, sections, {1: questions[1], 3: questions[3]}, {3: {"question_id": 3, "text_fr": "Oui"}}, surveys,
    ]


@pytest.mark.parametrize("act", [
    lambda session: delete_section(session, 2),
    lambda session: delete_question(session, 3),
])
def test_what_was_answered_cannot_be_deleted(session, act):
    session.add(Answer(answer_id=1, submission_id=1, question_id=3, value="9"))
    session.commit()
    before = everything(session)
    with pytest.raises(TemplateError) as refusal:
        act(session)
    assert refusal.value.reason == "already_answered"
    assert everything(session) == before
    assert set(saved(session, Answer)) == {1}


def test_a_question_left_by_an_old_deletion_can_be_edited_and_deleted_before_and_after_its_section_id_is_reused(session):
    session.add_all([Question(question_id=4, section_id=4), Question(question_id=5, section_id=4)])
    session.commit()

    def edit(question_id):
        save_question(session, question_type="NPS", language=None, text_fr="Neuve ?", text_en=None,
                      is_optional=False, edited_id=question_id)

    edit(4)
    delete_question(session, 4)
    assert save_section(session, name="Neuve", order=3, section_type=None, template_id=DRAFT) == 4
    edit(5)
    delete_question(session, 5)
    assert set(saved(session, Question)) == {1, 2, 3}


def test_a_template_used_by_a_survey_cannot_be_deleted(session):
    before = everything(session)
    with pytest.raises(TemplateError) as refusal:
        delete_template(session, USED)
    assert refusal.value.reason == "template_in_use"
    assert everything(session) == before


def test_an_active_template_without_survey_can_be_deleted(session):
    delete_template(session, NAMELESS)
    assert set(saved(session, Template)) == {USED, DRAFT}


def test_toggling_a_template_returns_and_saves_its_new_state(session):
    assert toggle_template(session, DRAFT) is True
    assert saved(session, Template)[DRAFT]["active"] == 1
    assert toggle_template(session, DRAFT) is False
    assert saved(session, Template)[DRAFT]["active"] == 0


def test_a_copy_has_its_own_sections_questions_and_options(session):
    templates, sections, questions, options, _ = everything(session)
    copy = duplicate_template(session, DRAFT)
    assert saved(session, Template) == templates | {copy: {"name": "Essai (copie)", "active": False}}
    assert saved(session, Section) == sections | {
        4: {"template_id": copy, "name": "Début", "order": 1, "section_type": "ME"},
        5: {"template_id": copy, "name": "Fin", "order": 2, "section_type": "F"},
    }
    assert saved(session, Question) == questions | {
        4: questions[2] | {"section_id": 5},
        5: questions[3] | {"section_id": 5},
    }
    assert saved(session, Option) == options | {
        3: options[1] | {"question_id": 4},
        4: options[2] | {"question_id": 4},
    }


def test_the_copy_of_an_active_template_without_name_is_inactive_and_named(session):
    copy = duplicate_template(session, NAMELESS)
    assert saved(session, Template)[copy] == {"name": "Template (copie)", "active": False}


@pytest.mark.parametrize("write, table, act", [
    ("INSERT", "templates", lambda session: save_template(session, "Neuf")),
    ("UPDATE", "templates", lambda session: save_template(session, "Autre", template_id=DRAFT)),
    ("DELETE", "templates", lambda session: delete_template(session, DRAFT)),
    ("UPDATE", "templates", lambda session: toggle_template(session, DRAFT)),
    ("DELETE", "sections", lambda session: delete_section(session, 2)),
    ("DELETE", "questions", lambda session: delete_question(session, 2)),
    ("INSERT", "options", lambda session: duplicate_template(session, DRAFT)),
])
def test_a_write_that_fails_changes_nothing_and_leaves_the_session_usable(session, write, table, act):
    before = everything(session)
    refuse(session, write, table)
    with pytest.raises(IntegrityError):
        act(session)
    assert len(list_templates(session)) == 3
    assert everything(session) == before
