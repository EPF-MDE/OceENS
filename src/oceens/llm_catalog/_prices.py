from dataclasses import dataclass
from datetime import date

from sqlmodel import Session, select

from oceens.core.settings_store import get_usd_to_eur
from oceens.llm_catalog._errors import CatalogError
from oceens.llm_catalog._providers import get_provider
from oceens.models import LLMModelPrice, LLMProvider


@dataclass(frozen=True)
class PriceDetails:
    price: LLMModelPrice
    provider: LLMProvider | None


@dataclass
class PriceAmounts:
    flat_min: float
    flat_max: float
    input_per_mtok: float
    output_per_mtok: float

    def __post_init__(self):
        if not self.flat_max:
            self.flat_max = self.flat_min
        if self.flat_max < self.flat_min:
            raise CatalogError("reversed_range")


def list_prices(session: Session) -> list[PriceDetails]:
    providers = {row.provider_id: row for row in session.exec(select(LLMProvider)).all()}
    prices = session.exec(select(LLMModelPrice).order_by(LLMModelPrice.model)).all()
    return [PriceDetails(price, providers.get(price.provider_id)) for price in prices]


def save_price(
    session: Session,
    *,
    model: str,
    amounts: PriceAmounts,
    currency: str = "EUR",
    provider_id: int | None = None,
    note: str = "",
    price_id: int | None = None,
) -> int:
    rate, conversion_note = 1, ""
    if currency.upper() == "USD":
        rate = get_usd_to_eur(session)
        conversion_note = f"converti de USD au taux {rate} le {date.today():%d/%m/%Y}"

    if provider_id is not None:
        get_provider(session, provider_id)
    price = LLMModelPrice() if price_id is None else _get_price(session, price_id)
    _refuse_second_price(session, model, provider_id, price_id)

    try:
        price.model = model
        price.provider_id = provider_id
        price.flat_cost_min = amounts.flat_min * rate
        price.flat_cost_max = amounts.flat_max * rate
        price.input_price_per_mtok = amounts.input_per_mtok * rate
        price.output_price_per_mtok = amounts.output_per_mtok * rate
        price.note = " — ".join(part for part in (note, conversion_note) if part) or None
        session.add(price)
        session.commit()
        return price.price_id
    except Exception:
        session.rollback()
        raise


def delete_price(session: Session, price_id: int) -> None:
    price = session.get(LLMModelPrice, price_id)
    if price is None:
        return
    try:
        session.delete(price)
        session.commit()
    except Exception:
        session.rollback()
        raise


def _get_price(session: Session, price_id: int) -> LLMModelPrice:
    price = session.get(LLMModelPrice, price_id)
    if price is None:
        raise CatalogError("unknown_price")
    return price


def _refuse_second_price(
    session: Session, model: str, provider_id: int | None, price_id: int | None
) -> None:
    same = select(LLMModelPrice.price_id).where(
        LLMModelPrice.model == model, LLMModelPrice.provider_id == provider_id
    )
    if any(found != price_id for found in session.exec(same).all()):
        raise CatalogError("price_exists")
