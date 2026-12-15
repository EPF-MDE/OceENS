from datetime import date

import pytest
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, SQLModel, create_engine, select, text

from oceens.core.settings_store import USD_TO_EUR_KEY, set_setting
from oceens.llm_catalog import (
    CatalogError, PriceAmounts, delete_price, delete_provider, get_provider, list_prices,
    save_price, save_provider,
)
from oceens.models import LLMModelPrice, LLMProvider, Prompt

USED, FREE = 1, 2
GENERIC, OWN = 1, 2
PROVIDER = {
    "name": "Neuf", "api_type": "openai", "base_url": "https://neuf.test",
    "api_key_env": "LLM_NEUF", "default_model": "m", "is_active": False,
}
AMOUNTS = PriceAmounts(flat_min=1.0, flat_max=2.0, input_per_mtok=3.0, output_per_mtok=4.0)
PRICE = {
    "model": "neuf", "flat_cost_min": 1.0, "flat_cost_max": 2.0,
    "input_price_per_mtok": 3.0, "output_price_per_mtok": 4.0,
}


@pytest.fixture
def session(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path}/test.db")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all([
            LLMProvider(provider_id=USED, name="Zeta", api_type="ollama", base_url="https://z.test"),
            LLMProvider(provider_id=FREE, name="Alpha", api_type="ollama", base_url="https://a.test"),
            Prompt(prompt_id=1, description="P", provider_id=USED),
            LLMModelPrice(price_id=GENERIC, model="zz"),
            LLMModelPrice(price_id=OWN, model="aa", provider_id=USED, note="Relevé"),
        ])
        session.commit()
        yield session


def saved(session, model):
    key = next(iter(model.__table__.primary_key)).name
    with Session(session.get_bind()) as fresh:
        rows = [
            {name: getattr(row, name) for name in model.model_fields if getattr(row, name) is not None}
            for row in fresh.exec(select(model)).all()
        ]
    return {row.pop(key): row for row in rows}


def everything(session):
    return [saved(session, model) for model in (LLMProvider, LLMModelPrice, Prompt)]


def refused(session, reason, act):
    before = everything(session)
    with pytest.raises(CatalogError) as refusal:
        act(session)
    assert refusal.value.reason == reason
    assert everything(session) == before


def test_a_provider_is_given(session):
    assert get_provider(session, USED).name == "Zeta"


@pytest.mark.parametrize("provider_id", [None, USED])
def test_a_provider_is_created_or_changed_in_place(session, provider_id):
    providers = saved(session, LLMProvider)
    saved_id = save_provider(session, provider_id=provider_id, **PROVIDER)
    assert provider_id in (None, saved_id)
    assert saved(session, LLMProvider) == providers | {saved_id: PROVIDER}


def test_a_provider_url_loses_its_last_slash_and_an_empty_model_is_no_model(session):
    save_provider(session, provider_id=FREE, **PROVIDER | {"base_url": "https://x.test/", "default_model": ""})
    row = saved(session, LLMProvider)[FREE]
    assert (row["base_url"], "default_model" in row) == ("https://x.test", False)


def test_a_provider_may_keep_its_name(session):
    save_provider(session, provider_id=FREE, **PROVIDER | {"name": "Alpha"})
    assert saved(session, LLMProvider)[FREE] == PROVIDER | {"name": "Alpha"}


@pytest.mark.parametrize("provider_id", [None, FREE])
def test_a_taken_name_is_refused(session, provider_id):
    refused(session, "name_taken",
            lambda s: save_provider(s, provider_id=provider_id, **PROVIDER | {"name": "Zeta"}))


@pytest.mark.parametrize("provider_id, reason", [
    (None, "refused_key_name"), (FREE, "refused_key_name"), (99, "unknown_provider"),
])
def test_a_key_name_is_checked_before_the_name_and_after_the_provider(session, provider_id, reason):
    wrong = PROVIDER | {"api_key_env": "SECRET_KEY", "name": "Zeta"}
    refused(session, reason, lambda s: save_provider(s, provider_id=provider_id, **wrong))


def test_an_unused_provider_is_deleted(session):
    providers = saved(session, LLMProvider)
    delete_provider(session, FREE)
    assert saved(session, LLMProvider) == {USED: providers[USED]}


@pytest.mark.parametrize("act, provider_id, reason", [
    (get_provider, 99, "unknown_provider"),
    (delete_provider, 99, "unknown_provider"),
    (delete_provider, USED, "provider_in_use"),
])
def test_an_unknown_or_used_provider_is_refused(session, act, provider_id, reason):
    refused(session, reason, lambda s: act(s, provider_id))


def test_prices_are_listed_by_model_with_their_provider(session):
    assert [(item.price.model, item.provider and item.provider.name) for item in list_prices(session)] == [
        ("aa", "Zeta"), ("zz", None),
    ]


@pytest.mark.parametrize("price_id", [None, OWN])
def test_a_price_is_created_or_changed_in_place(session, price_id):
    prices = saved(session, LLMModelPrice)
    saved_id = save_price(session, model="neuf", amounts=AMOUNTS, provider_id=FREE, note="N", price_id=price_id)
    assert price_id in (None, saved_id)
    assert saved(session, LLMModelPrice) == prices | {saved_id: PRICE | {"provider_id": FREE, "note": "N"}}


def test_a_price_for_every_provider_without_a_note(session):
    price_id = save_price(session, model="neuf", amounts=AMOUNTS)
    assert saved(session, LLMModelPrice)[price_id] == PRICE


@pytest.mark.parametrize("note, start", [("", ""), ("N", "N — ")])
def test_a_price_in_dollars_is_converted_and_says_so(session, note, start):
    set_setting(session, USD_TO_EUR_KEY, 0.5)
    price_id = save_price(session, model="neuf", amounts=AMOUNTS, currency="usd", note=note)
    row = saved(session, LLMModelPrice)[price_id]
    assert row == {
        "model": "neuf", "flat_cost_min": 0.5, "flat_cost_max": 1.0,
        "input_price_per_mtok": 1.5, "output_price_per_mtok": 2.0,
        "note": f"{start}converti de USD au taux 0.5 le {date.today():%d/%m/%Y}",
    }


def test_a_flat_cost_without_a_maximum_is_exact():
    assert PriceAmounts(flat_min=3.0, flat_max=0.0, input_per_mtok=0.0, output_per_mtok=0.0).flat_max == 3.0


def test_a_reversed_range_is_refused():
    with pytest.raises(CatalogError) as refusal:
        PriceAmounts(flat_min=3.0, flat_max=2.0, input_per_mtok=0.0, output_per_mtok=0.0)
    assert refusal.value.reason == "reversed_range"


@pytest.mark.parametrize("wanted, reason", [
    ({"model": "zz"}, "price_exists"),
    ({"model": "aa", "provider_id": USED}, "price_exists"),
    ({"model": "aa", "provider_id": 99}, "unknown_provider"),
    ({"model": "aa", "price_id": 99}, "unknown_price"),
    ({"model": "zz", "price_id": OWN}, "price_exists"),
    ({"model": "aa", "provider_id": USED, "price_id": GENERIC}, "price_exists"),
])
def test_a_price_is_refused(session, wanted, reason):
    refused(session, reason, lambda s: save_price(s, amounts=AMOUNTS, **wanted))


def test_a_price_is_changed_under_its_own_name(session):
    save_price(session, model="aa", amounts=AMOUNTS, provider_id=USED, price_id=OWN)
    assert saved(session, LLMModelPrice)[OWN] == PRICE | {"model": "aa", "provider_id": USED}


def test_the_same_model_may_have_one_price_per_provider(session):
    save_price(session, model="aa", amounts=AMOUNTS, provider_id=FREE)
    save_price(session, model="aa", amounts=AMOUNTS)
    assert len(saved(session, LLMModelPrice)) == 4


def test_a_price_is_deleted_and_an_unknown_one_changes_nothing(session):
    prices = saved(session, LLMModelPrice)
    delete_price(session, GENERIC)
    delete_price(session, 99)
    assert saved(session, LLMModelPrice) == {OWN: prices[OWN]}


@pytest.mark.parametrize("table, event, act", [
    ("llm_providers", "INSERT", lambda s: save_provider(s, **PROVIDER)),
    ("llm_providers", "UPDATE", lambda s: save_provider(s, provider_id=FREE, **PROVIDER)),
    ("llm_providers", "DELETE", lambda s: delete_provider(s, FREE)),
    ("llm_model_prices", "INSERT", lambda s: save_price(s, model="neuf", amounts=AMOUNTS)),
    ("llm_model_prices", "UPDATE", lambda s: save_price(s, model="neuf", amounts=AMOUNTS, price_id=OWN)),
    ("llm_model_prices", "DELETE", lambda s: delete_price(s, OWN)),
])
def test_a_database_failure_is_rolled_back_and_raised(session, table, event, act):
    before = everything(session)
    session.exec(text(
        f"CREATE TRIGGER panne BEFORE {event} ON {table} BEGIN SELECT RAISE(ABORT, 'panne'); END"
    ))
    session.commit()
    with pytest.raises(IntegrityError):
        act(session)
    assert len(session.exec(select(LLMProvider)).all()) == 2
    assert everything(session) == before
