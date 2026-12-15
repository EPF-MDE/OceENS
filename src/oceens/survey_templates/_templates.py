"""Créer, renommer, activer et supprimer un modèle."""

from sqlmodel import Session, select

from oceens.models import Question, Section, Survey, Template
from oceens.survey_templates._errors import TemplateError
from oceens.survey_templates._rules import get_template, refuse_active


def save_template(session: Session, name: str | None, *, template_id: int | None = None) -> int:
    """Crée un modèle vide et inactif, ou renomme celui de `template_id`.

    Renvoie son identifiant. Un nom vide vaut pas de nom. Refuse un modèle
    inconnu ("unknown_template") ou actif ("template_active").
    """
    if template_id is None:
        template = Template()
    else:
        template = get_template(session, template_id)
        refuse_active(template)

    try:
        template.name = name or None
        session.add(template)
        session.commit()
        return template.template_id
    except Exception:
        session.rollback()
        raise


def delete_template(session: Session, template_id: int) -> None:
    """Supprime un modèle, ses sections et leurs questions, même s'il est actif.

    Refuse un modèle inconnu ("unknown_template") ou dont un sondage se sert
    ("template_in_use").
    """
    template = get_template(session, template_id)
    if session.exec(select(Survey).where(Survey.template_id == template_id).limit(1)).first():
        raise TemplateError("template_in_use")

    try:
        sections = session.exec(select(Section).where(Section.template_id == template_id)).all()
        for section in sections:
            questions = session.exec(
                select(Question).where(Question.section_id == section.section_id)
            ).all()
            for question in questions:
                session.delete(question)
            session.delete(section)
        session.delete(template)
        session.commit()
    except Exception:
        session.rollback()
        raise


def toggle_template(session: Session, template_id: int) -> bool:
    """Active un modèle inactif, ou l'inverse, et renvoie son nouvel état.

    Actif, il n'est plus modifiable. Refuse un modèle inconnu
    ("unknown_template").
    """
    template = get_template(session, template_id)
    try:
        template.active = not template.active
        session.add(template)
        session.commit()
        return bool(template.active)  # la base rend 0 ou 1
    except Exception:
        session.rollback()
        raise
