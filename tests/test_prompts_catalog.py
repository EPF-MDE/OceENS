"""Les prompts du catalogue LLM : `oceens.llm_catalog`."""

import pytest
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, SQLModel, create_engine, select, text

from oceens.llm_catalog import (
    CatalogError, delete_prompt, get_prompt, list_prompts, list_providers, save_prompt,
)
from oceens.models import LLMProvider, Prompt, Summary, Survey

USED, FREE, LOST = 1, 2, 3
PROMPT = {"description": "Neuf", "model": "m2", "prompt_text": "Résume {ANSWERS}", "provider_id": 2}
EMPTY = {"description": "", "model": "", "prompt_text": "", "provider_id": None}
URL = {"api_type": "openai", "base_url": "https://llm.test"}


@pytest.fixture
def session(tmp_path):
    """Le prompt LOST sert à une synthèse dont le sondage n'existe plus."""
    # Un fichier, et non la mémoire : une session neuve n'y voit que ce qui est validé.
    engine = create_engine(f"sqlite:///{tmp_path}/test.db")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all([
            LLMProvider(provider_id=1, name="Zeta", is_active=True, **URL),
            LLMProvider(provider_id=2, name="Alpha", is_active=True, **URL),
            LLMProvider(provider_id=3, name="Muet", is_active=False, **URL),
            Prompt(prompt_id=LOST, description="Perdu"),
            Prompt(prompt_id=USED, description="Utilisé", provider_id=1),
            Prompt(prompt_id=FREE, description="Libre", model="m1", prompt_text="T", provider_id=1),
            Survey(survey_id=1, program="P1", school_year="2025-2026", semester="S1", status="closed"),
            Summary(survey_id=1, prompt_id=USED, http_status=200),
            Summary(survey_id=1, prompt_id=USED, http_status=0),
            Summary(survey_id=99, prompt_id=LOST, http_status=0),
        ])
        session.commit()
        yield session


def saved(session):
    """Les prompts par clé, relus dans une session neuve, sans leurs champs vides."""
    with Session(session.get_bind()) as fresh:
        rows = [row.model_dump(exclude_none=True) for row in fresh.exec(select(Prompt)).all()]
    return {row.pop("prompt_id"): row for row in rows}


def test_prompts_are_listed_by_number_with_each_survey_once(session):
    survey = {"program": "P1", "school_year": "2025-2026", "semester": "S1"}
    assert [(item.prompt.prompt_id, item.surveys) for item in list_prompts(session)] == [
        (USED, [survey]), (FREE, []), (LOST, []),
    ]


def test_providers_are_listed_by_number_with_their_prompt_count(session):
    assert [(item.provider.name, item.prompt_count) for item in list_providers(session)] == [
        ("Zeta", 2), ("Alpha", 0), ("Muet", 0),
    ]


def test_active_providers_are_listed_by_name(session):
    names = [item.provider.name for item in list_providers(session, active_only=True)]
    assert names == ["Alpha", "Zeta"]


def test_an_unused_prompt_is_given(session):
    assert get_prompt(session, FREE).description == "Libre"


def test_a_prompt_is_created(session):
    prompts = saved(session)
    prompt_id = save_prompt(session, **PROMPT)
    assert saved(session) == prompts | {prompt_id: PROMPT}


def test_a_prompt_is_changed_in_place(session):
    prompts = saved(session)
    assert save_prompt(session, prompt_id=FREE, **PROMPT) == FREE
    assert saved(session) == prompts | {FREE: PROMPT}


def test_an_empty_text_is_no_text(session):
    save_prompt(session, prompt_id=FREE, **EMPTY)
    assert saved(session)[FREE] == {}


def test_a_prompt_is_deleted(session):
    prompts = saved(session)
    delete_prompt(session, FREE)
    assert saved(session) == {number: prompts[number] for number in (USED, LOST)}


@pytest.mark.parametrize("act", [
    get_prompt, delete_prompt,
    lambda session, number: save_prompt(session, prompt_id=number, **PROMPT),
])
@pytest.mark.parametrize("number, reason", [
    (USED, "prompt_in_use"), (LOST, "prompt_in_use"), (99, "unknown_prompt"),
])
def test_a_used_or_unknown_prompt_is_refused(session, act, number, reason):
    prompts = saved(session)
    with pytest.raises(CatalogError) as refusal:
        act(session, number)
    assert refusal.value.reason == reason
    assert saved(session) == prompts


@pytest.mark.parametrize("event, act", [
    ("INSERT", lambda session: save_prompt(session, **PROMPT)),
    ("UPDATE", lambda session: save_prompt(session, prompt_id=FREE, **PROMPT)),
    ("DELETE", lambda session: delete_prompt(session, FREE)),
])
def test_a_database_failure_is_rolled_back_and_raised(session, event, act):
    prompts = saved(session)
    session.exec(text(
        f"CREATE TRIGGER panne BEFORE {event} ON prompts BEGIN SELECT RAISE(ABORT, 'panne'); END"
    ))
    session.commit()
    with pytest.raises(IntegrityError):
        act(session)
    # Sans rollback, la session refuserait cette lecture.
    assert len(session.exec(select(Prompt)).all()) == 3
    assert saved(session) == prompts
