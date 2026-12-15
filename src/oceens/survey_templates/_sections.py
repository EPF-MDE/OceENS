from sqlmodel import Session, delete, select

from oceens.models import Option, Question, Section, Template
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
    section = get_section(session, section_id)
    refuse_active(session.get(Template, section.template_id))
    question_ids = session.exec(
        select(Question.question_id).where(Question.section_id == section_id)
    ).all()
    refuse_answered(session, question_ids)
    try:
        session.exec(delete(Option).where(Option.question_id.in_(question_ids)))
        session.exec(delete(Question).where(Question.question_id.in_(question_ids)))
        session.delete(section)
        session.commit()
    except Exception:
        session.rollback()
        raise
