from sqlmodel import Session, select

from oceens.models import Answer, Section, Template
from oceens.survey_templates._errors import TemplateError


def get_template(session: Session, template_id: int) -> Template:
    template = session.get(Template, template_id)
    if template is None:
        raise TemplateError("unknown_template")
    return template


def get_section(session: Session, section_id: int) -> Section:
    section = session.get(Section, section_id)
    if section is None:
        raise TemplateError("unknown_section")
    return section


def refuse_active(template: Template | None) -> None:
    if template and template.active:
        raise TemplateError("template_active")


def refuse_answered(session: Session, question_ids: list[int]) -> None:
    answers = select(Answer.answer_id).where(Answer.question_id.in_(question_ids)).limit(1)
    if session.exec(answers).first() is not None:
        raise TemplateError("already_answered")
