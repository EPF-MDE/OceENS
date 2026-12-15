"""Lister, créer, modifier et supprimer un fournisseur."""

from dataclasses import dataclass

from sqlmodel import Session, func, select

from oceens.llm import is_allowed_api_key_env
from oceens.llm_catalog._errors import CatalogError
from oceens.models import LLMProvider, Prompt


@dataclass(frozen=True)
class ProviderDetails:
    """Un fournisseur et le nombre de prompts qui l'utilisent."""

    provider: LLMProvider
    prompt_count: int


def list_providers(session: Session, *, active_only: bool = False) -> list[ProviderDetails]:
    """Tous les fournisseurs par numéro, ou seulement les actifs, par nom."""
    query = select(LLMProvider).order_by(LLMProvider.provider_id)
    if active_only:
        query = (
            select(LLMProvider).where(LLMProvider.is_active == True).order_by(LLMProvider.name)
        )
    counts = dict(session.exec(
        select(Prompt.provider_id, func.count(Prompt.prompt_id)).group_by(Prompt.provider_id)
    ).all())
    return [
        ProviderDetails(provider, counts.get(provider.provider_id, 0))
        for provider in session.exec(query).all()
    ]


def get_provider(session: Session, provider_id: int) -> LLMProvider:
    """Renvoie le fournisseur, ou refuse ("unknown_provider")."""
    provider = session.get(LLMProvider, provider_id)
    if provider is None:
        raise CatalogError("unknown_provider")
    return provider


def save_provider(
    session: Session,
    *,
    name: str,
    api_type: str,
    base_url: str,
    api_key_env: str,
    default_model: str | None,
    is_active: bool,
    provider_id: int | None = None,
) -> int:
    """Crée un fournisseur, ou modifie celui de `provider_id`, et renvoie son identifiant.

    Refuse, dans cet ordre, un fournisseur inconnu ("unknown_provider"), un nom
    de variable que `oceens.llm` n'accepte pas ("refused_key_name") et le nom
    d'un autre fournisseur ("name_taken").
    """
    provider = LLMProvider() if provider_id is None else get_provider(session, provider_id)
    if not is_allowed_api_key_env(api_key_env):
        raise CatalogError("refused_key_name")
    namesakes = select(LLMProvider).where(LLMProvider.name == name)
    if provider_id is not None:
        namesakes = namesakes.where(LLMProvider.provider_id != provider_id)
    if session.exec(namesakes).first():
        raise CatalogError("name_taken")

    try:
        provider.name = name
        provider.api_type = api_type
        provider.base_url = base_url.rstrip("/")
        provider.api_key_env = api_key_env
        provider.default_model = default_model or None
        provider.is_active = is_active
        session.add(provider)
        session.commit()
        return provider.provider_id
    except Exception:
        session.rollback()
        raise


def delete_provider(session: Session, provider_id: int) -> None:
    """Supprime un fournisseur.

    Refuse un fournisseur inconnu ("unknown_provider") ou qu'un prompt utilise
    ("provider_in_use").
    """
    provider = get_provider(session, provider_id)
    if session.exec(select(Prompt).where(Prompt.provider_id == provider_id).limit(1)).first():
        raise CatalogError("provider_in_use")

    try:
        session.delete(provider)
        session.commit()
    except Exception:
        session.rollback()
        raise
