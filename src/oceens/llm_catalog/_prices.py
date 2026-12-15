"""Lister, créer, modifier et supprimer le tarif d'un modèle. Montants en euros."""

from dataclasses import dataclass
from datetime import date

from sqlmodel import Session, select

from oceens.core.settings_store import get_usd_to_eur
from oceens.llm_catalog._errors import CatalogError
from oceens.llm_catalog._providers import get_provider
from oceens.models import LLMModelPrice, LLMProvider


@dataclass(frozen=True)
class PriceDetails:
    """Un tarif et son fournisseur ; sans fournisseur, il s'applique à tous."""

    price: LLMModelPrice
    provider: LLMProvider | None


@dataclass
class PriceAmounts:
    """Les montants d'un tarif : un forfait par génération, un prix au million de tokens.

    Un forfait sans maximum est exact : le maximum prend la valeur du minimum.
    Refuse un maximum inférieur au minimum ("reversed_range"), qui rendrait les
    totaux incohérents.
    """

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
    """Tous les tarifs, par nom de modèle."""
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
    """Crée un tarif, ou modifie celui de `price_id`, et renvoie son identifiant.

    Des montants en dollars (`currency="USD"`) sont convertis ici, une fois pour
    toutes : tout ce qui est stocké est en euros. Refuse un fournisseur inconnu
    ("unknown_provider"), un tarif inconnu ("unknown_price") et, à la création,
    un second tarif pour le même modèle et le même fournisseur
    ("price_exists") : le coût dépendrait de l'ordre de lecture.
    """
    rate, conversion_note = 1, ""
    if currency.upper() == "USD":
        rate = get_usd_to_eur(session)
        conversion_note = f"converti de USD au taux {rate} le {date.today():%d/%m/%Y}"

    if provider_id is not None:
        get_provider(session, provider_id)
    price = _new_price(session, model, provider_id) if price_id is None else _get_price(session, price_id)

    try:
        price.model = model
        price.provider_id = provider_id
        price.flat_cost_min = amounts.flat_min * rate
        price.flat_cost_max = amounts.flat_max * rate
        price.input_price_per_mtok = amounts.input_per_mtok * rate
        price.output_price_per_mtok = amounts.output_per_mtok * rate
        # Sans la trace de conversion, impossible de savoir plus tard si un
        # montant en base a été converti, et à quel taux.
        price.note = " — ".join(part for part in (note, conversion_note) if part) or None
        session.add(price)
        session.commit()
        return price.price_id
    except Exception:
        session.rollback()
        raise


def delete_price(session: Session, price_id: int) -> None:
    """Supprime un tarif ; sans effet s'il n'existe pas.

    Aucune ligne ne référence un tarif : les synthèses concernées deviennent
    non chiffrables, ce qui est réversible en le recréant.
    """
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


def _new_price(session: Session, model: str, provider_id: int | None) -> LLMModelPrice:
    same = select(LLMModelPrice).where(
        LLMModelPrice.model == model, LLMModelPrice.provider_id == provider_id
    )
    if session.exec(same).first():
        raise CatalogError("price_exists")
    return LLMModelPrice()
