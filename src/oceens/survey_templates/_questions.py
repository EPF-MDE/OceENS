"""Créer, modifier et supprimer une question."""

from sqlmodel import Session

from oceens.models import Question, Section, Template
from oceens.survey_templates._errors import TemplateError
from oceens.survey_templates._rules import get_section, refuse_active, refuse_answered


def save_question(
    session: Session,
    *,
    question_type: str | None,
    language: str | None,
    text_fr: str | None,
    text_en: str | None,
    is_optional: bool,
    section_id: int | None = None,
    edited_id: int | None = None,
) -> int:
    """Ajoute une question à la section `section_id`, ou modifie la question `edited_id`.

    Donner l'un des deux. Renvoie l'identifiant de la question. Un texte vide
    vaut pas de texte. Refuse une section ou une question inconnues
    ("unknown_section", "unknown_question"), un modèle actif
    ("template_active") ou une question déjà répondue ("already_answered").
    """
    if edited_id is None:
        section = get_section(session, section_id)
        refuse_active(session.get(Template, section.template_id))
        question = Question(section_id=section_id)
    else:
        question = _editable_question(session, edited_id)

    try:
        question.question_type = question_type or None
        question.language = language or None
        question.text_fr = text_fr or None
        question.text_en = text_en or None
        question.is_optional = is_optional
        session.add(question)
        session.commit()
        return question.question_id
    except Exception:
        session.rollback()
        raise


def delete_question(session: Session, question_id: int) -> None:
    """Supprime une question ; ses options restent en base.

    Refuse une question inconnue ("unknown_question"), un modèle actif
    ("template_active") ou une question déjà répondue ("already_answered").
    """
    question = _editable_question(session, question_id)
    try:
        session.delete(question)
        session.commit()
    except Exception:
        session.rollback()
        raise


def _editable_question(session: Session, question_id: int) -> Question:
    question = session.get(Question, question_id)
    if question is None:
        raise TemplateError("unknown_question")
    # Supprimer une section laisse ses questions : elles restent modifiables.
    section = session.get(Section, question.section_id)
    if section:
        refuse_active(session.get(Template, section.template_id))
    refuse_answered(session, [question_id])
    return question
