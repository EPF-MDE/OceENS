"""Créer, modifier et supprimer une section."""

from sqlmodel import Session, select

from oceens.models import Question, Section, Template
from oceens.survey_templates._rules import (
    get_section, get_template, refuse_active, refuse_answered,
)


def save_section(
    session: Session,
    *,
    name: str | None,
    order: int,
    section_type: str | None,
    template_id: int | None = None,
    edited_id: int | None = None,
) -> int:
    """Ajoute une section au modèle `template_id`, ou modifie la section `edited_id`.

    Donner l'un des deux. Renvoie l'identifiant de la section. Un texte vide
    vaut pas de texte. Refuse un modèle ou une section inconnus
    ("unknown_template", "unknown_section"), ou un modèle actif
    ("template_active").
    """
    if edited_id is None:
        refuse_active(get_template(session, template_id))
        section = Section(template_id=template_id)
    else:
        section = get_section(session, edited_id)
        refuse_active(session.get(Template, section.template_id))

    try:
        section.name = name or None
        section.order = order
        section.section_type = section_type or None
        session.add(section)
        session.commit()
        return section.section_id
    except Exception:
        session.rollback()
        raise


def delete_section(session: Session, section_id: int) -> None:
    """Supprime une section ; ses questions restent en base.

    Refuse une section inconnue ("unknown_section"), un modèle actif
    ("template_active") ou une question déjà répondue ("already_answered").
    """
    section = get_section(session, section_id)
    refuse_active(session.get(Template, section.template_id))
    refuse_answered(
        session,
        session.exec(select(Question.question_id).where(Question.section_id == section_id)).all(),
    )
    try:
        session.delete(section)
        session.commit()
    except Exception:
        session.rollback()
        raise
