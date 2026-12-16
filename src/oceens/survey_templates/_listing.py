from collections import defaultdict
from dataclasses import dataclass

from sqlmodel import Session, select

from oceens.models import Question, Section, Survey, Template


@dataclass(frozen=True)
class SectionDetails:
    section: Section
    questions: list[Question]


@dataclass(frozen=True)
class TemplateDetails:
    template: Template
    in_use: bool
    sections: list[SectionDetails]
    surveys: list[Survey]


def list_templates(session: Session) -> list[TemplateDetails]:
    templates = session.exec(select(Template).order_by(Template.template_id)).all()
    sections = session.exec(select(Section).order_by(Section.template_id, Section.order)).all()
    questions = session.exec(select(Question).order_by(Question.section_id, Question.question_id)).all()
    surveys = session.exec(select(Survey).order_by(Survey.template_id, Survey.survey_id)).all()

    questions_by_section = defaultdict(list)
    for question in questions:
        questions_by_section[question.section_id].append(question)

    sections_by_template = defaultdict(list)
    for section in sections:
        sections_by_template[section.template_id].append(
            SectionDetails(section=section, questions=questions_by_section[section.section_id])
        )

    surveys_by_template = defaultdict(list)
    for survey in surveys:
        surveys_by_template[survey.template_id].append(survey)

    return [
        TemplateDetails(
            template=template,
            in_use=bool(surveys_by_template[template.template_id]),
            sections=sections_by_template[template.template_id],
            surveys=surveys_by_template[template.template_id],
        )
        for template in templates
    ]
