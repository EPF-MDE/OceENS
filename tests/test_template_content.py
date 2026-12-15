"""Les sections et les questions d'un modèle : `oceens.survey_templates`."""

import pytest
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, SQLModel, create_engine, select, text

from oceens.models import Answer, Question, Section, Template
from oceens.survey_templates import (
    TemplateError, delete_question, delete_section, save_question, save_section,
)

ACTIVE, INACTIVE = 1, 2
LOCKED, ANSWERED, FREE, ORPHAN = 1, 2, 3, 4
SECTION = {"name": "Neuve", "order": 3, "section_type": "ME"}
QUESTION = {"question_type": "NPS", "language": "en", "text_fr": "Neuve ?", "text_en": "New?", "is_optional": True}
EMPTY_SECTION = {"name": "", "order": 0, "section_type": ""}
EMPTY_QUESTION = {"question_type": "", "language": "", "text_fr": "", "text_en": "", "is_optional": False}


@pytest.fixture
def session(tmp_path):
    """Chaque question porte le numéro de sa section ; la section 4 a perdu son modèle."""
    # Un fichier, et non la mémoire : une session neuve n'y voit que ce qui est validé.
    engine = create_engine(f"sqlite:///{tmp_path}/test.db")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all([
            Template(template_id=ACTIVE, active=True),
            Template(template_id=INACTIVE, active=False),
            Section(section_id=LOCKED, template_id=ACTIVE, name="Verrouillée", order=1),
            Section(section_id=ANSWERED, template_id=INACTIVE, name="Répondue", order=1),
            Section(section_id=FREE, template_id=INACTIVE, name="Libre", order=2, section_type="F"),
            Section(section_id=ORPHAN, template_id=99, name="Orpheline", order=1),
            *[Question(question_id=number, section_id=number, text_fr=f"Q{number}") for number in range(1, 5)],
            Question(question_id=5, section_id=99, text_fr="Q5"),
            Answer(submission_id=1, question_id=LOCKED, value="Bien"),
            Answer(submission_id=1, question_id=ANSWERED, value="Bien"),
        ])
        session.commit()
        yield session


def saved(session, model):
    """Les lignes d'une table par clé, relues dans une session neuve, sans leurs champs vides."""
    key = next(iter(model.__table__.primary_key)).name
    with Session(session.get_bind()) as fresh:
        rows = [row.model_dump(exclude_none=True) for row in fresh.exec(select(model)).all()]
    return {row.pop(key): row for row in rows}


def everything(session):
    return [saved(session, model) for model in (Template, Section, Question, Answer)]


def test_a_section_is_added_to_an_inactive_template(session):
    sections = saved(session, Section)
    section_id = save_section(session, template_id=INACTIVE, **SECTION)
    assert saved(session, Section) == sections | {section_id: SECTION | {"template_id": INACTIVE}}


def test_a_question_is_added_to_a_section(session):
    questions = saved(session, Question)
    question_id = save_question(session, section_id=FREE, **QUESTION)
    assert saved(session, Question) == questions | {question_id: QUESTION | {"section_id": FREE}}


@pytest.mark.parametrize("number", [FREE, ORPHAN])
def test_a_section_and_a_question_are_changed_in_place(session, number):
    template_id = saved(session, Section)[number]["template_id"]
    assert save_section(session, edited_id=number, **SECTION) == number
    assert save_question(session, edited_id=number, **QUESTION) == number
    assert saved(session, Section)[number] == SECTION | {"template_id": template_id}
    assert saved(session, Question)[number] == QUESTION | {"section_id": number}


def test_empty_texts_are_saved_as_no_text(session):
    save_section(session, edited_id=FREE, **EMPTY_SECTION)
    save_question(session, edited_id=FREE, **EMPTY_QUESTION)
    assert saved(session, Section)[FREE] == {"template_id": INACTIVE, "order": 0}
    assert saved(session, Question)[FREE] == {"section_id": FREE, "is_optional": False}


def test_a_question_whose_section_is_gone_can_still_be_changed_and_deleted(session):
    save_question(session, edited_id=5, **QUESTION)
    assert saved(session, Question)[5] == QUESTION | {"section_id": 99}
    delete_question(session, 5)
    assert 5 not in saved(session, Question)


def test_deleting_a_section_leaves_its_questions(session):
    questions = saved(session, Question)
    delete_section(session, FREE)
    assert set(saved(session, Section)) == {LOCKED, ANSWERED, ORPHAN}
    assert saved(session, Question) == questions


def test_deleting_a_question(session):
    delete_question(session, FREE)
    assert set(saved(session, Question)) == {1, 2, 4, 5}


def test_a_section_whose_questions_have_answers_can_be_changed(session):
    save_section(session, edited_id=ANSWERED, **SECTION)
    assert saved(session, Section)[ANSWERED]["name"] == "Neuve"


@pytest.mark.parametrize("reason, act", [
    ("unknown_template", lambda session: save_section(session, template_id=99, **SECTION)),
    ("unknown_section", lambda session: save_section(session, edited_id=99, **SECTION)),
    ("unknown_section", lambda session: delete_section(session, 99)),
    ("unknown_section", lambda session: save_question(session, section_id=99, **QUESTION)),
    ("unknown_question", lambda session: save_question(session, edited_id=99, **QUESTION)),
    ("unknown_question", lambda session: delete_question(session, 99)),
    ("template_active", lambda session: save_section(session, template_id=ACTIVE, **SECTION)),
    ("template_active", lambda session: save_section(session, edited_id=LOCKED, **SECTION)),
    # Les trois suivantes ont aussi des réponses : le modèle actif passe d'abord.
    ("template_active", lambda session: delete_section(session, LOCKED)),
    ("template_active", lambda session: save_question(session, edited_id=LOCKED, **QUESTION)),
    ("template_active", lambda session: delete_question(session, LOCKED)),
    ("template_active", lambda session: save_question(session, section_id=LOCKED, **QUESTION)),
    ("already_answered", lambda session: delete_section(session, ANSWERED)),
    ("already_answered", lambda session: save_question(session, edited_id=ANSWERED, **QUESTION)),
    ("already_answered", lambda session: delete_question(session, ANSWERED)),
])
def test_a_refusal_says_why_and_writes_nothing(session, reason, act):
    before = everything(session)
    with pytest.raises(TemplateError) as refusal:
        act(session)
    assert refusal.value.reason == reason
    assert everything(session) == before


@pytest.mark.parametrize("write, table, act", [
    ("INSERT", "sections", lambda session: save_section(session, template_id=INACTIVE, **SECTION)),
    ("UPDATE", "sections", lambda session: save_section(session, edited_id=FREE, **SECTION)),
    ("DELETE", "sections", lambda session: delete_section(session, FREE)),
    ("INSERT", "questions", lambda session: save_question(session, section_id=FREE, **QUESTION)),
    ("UPDATE", "questions", lambda session: save_question(session, edited_id=FREE, **QUESTION)),
    ("DELETE", "questions", lambda session: delete_question(session, FREE)),
])
def test_a_write_that_fails_changes_nothing_and_leaves_the_session_usable(session, write, table, act):
    before = everything(session)
    session.exec(text(
        f"CREATE TRIGGER refuse BEFORE {write} ON {table} BEGIN SELECT RAISE(ABORT, 'refused'); END"
    ))
    session.commit()
    with pytest.raises(IntegrityError):
        act(session)
    assert session.get(Template, ACTIVE) is not None
    assert everything(session) == before
