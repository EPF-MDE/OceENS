"""La copie d'un modèle et de tout son contenu."""

from sqlmodel import Session, select

from oceens.models import Option, Question, Section, Template
from oceens.survey_templates._rules import get_template


def duplicate_template(session: Session, template_id: int) -> int:
    """Copie un modèle, ses sections, leurs questions et leurs options, tout ou rien.

    La copie est inactive et sans auteur. Renvoie son identifiant. Refuse un
    modèle inconnu ("unknown_template").
    """
    original = get_template(session, template_id)
    try:
        copy = Template(name=f"{original.name or 'Template'} (copie)", active=False)
        session.add(copy)
        session.flush()  # pour obtenir le template_id généré

        sections = session.exec(
            select(Section).where(Section.template_id == template_id).order_by(Section.order)
        ).all()
        for section in sections:
            _copy_section(session, section, copy.template_id)

        session.commit()
        return copy.template_id
    except Exception:
        session.rollback()
        raise


def _copy_section(session: Session, section: Section, template_id: int) -> None:
    copy = Section(
        template_id=template_id,
        name=section.name,
        order=section.order,
        section_type=section.section_type,
    )
    session.add(copy)
    session.flush()  # pour obtenir le section_id généré

    questions = session.exec(
        select(Question)
        .where(Question.section_id == section.section_id)
        .order_by(Question.question_id)
    ).all()
    for question in questions:
        _copy_question(session, question, copy.section_id)


def _copy_question(session: Session, question: Question, section_id: int) -> None:
    copy = Question(
        section_id=section_id,
        question_type=question.question_type,
        language=question.language,
        text_fr=question.text_fr,
        text_en=question.text_en,
        is_optional=question.is_optional,
    )
    session.add(copy)
    session.flush()  # pour obtenir le question_id généré

    options = session.exec(select(Option).where(Option.question_id == question.question_id)).all()
    for option in options:
        session.add(Option(
            question_id=copy.question_id,
            text_fr=option.text_fr,
            text_en=option.text_en,
            is_positive=option.is_positive,
        ))
