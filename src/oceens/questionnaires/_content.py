"""Le contenu d'un questionnaire, prêt à afficher."""

from dataclasses import dataclass

from sqlmodel import Session, func, select

from oceens.models import Module, Option, Program, Question, Respondent, Section, Survey, User
from oceens.questionnaires._errors import QuestionnaireError
from oceens.services.visualisation_data import bilingual_text

_OPEN = 1


@dataclass(frozen=True)
class Questionnaire:
    """Le contenu d'un questionnaire, et ce qu'un mail peut en faire.

    `modules` et `ues` portent les mêmes modules, à plat puis groupés par UE.
    `module_section` et `module_attendance_question` valent None si le modèle
    n'en a pas. `has_answered` est faux pour un mail qui n'est pas convié.
    """

    survey: dict
    program: dict
    sections: list[dict]
    modules: list[dict]
    ues: list[dict]
    module_section: dict | None
    module_attendance_question: dict | None
    is_closed: bool
    invited: bool
    has_answered: bool


def show_questionnaire(session: Session, survey_id: int, email: str) -> Questionnaire:
    """Renvoie le questionnaire du sondage, que ce mail y soit convié ou non.

    Refuse un sondage inconnu ("unknown_survey").
    """
    survey = session.get(Survey, survey_id)
    if survey is None:
        raise QuestionnaireError("unknown_survey")
    respondent = session.exec(
        select(Respondent)
        .join(User, User.user_id == Respondent.user_id)
        .where(Respondent.survey_id == survey_id, func.lower(User.mail) == email.casefold())
    ).first()
    program = session.exec(select(Program).where(Program.code == survey.program)).first()

    sections = _sections(session, survey.template_id)
    module_section = next((s for s in sections if s["name"] == "Module / Enseignant"), None)
    module_questions = module_section["questions"] if module_section else []
    modules = _modules(session, survey_id)
    ues = {}
    for module in modules:
        name = module["ue"] or "Sans UE"
        ues.setdefault(name, {"name": name, "modules": []})["modules"].append(module)

    return Questionnaire(
        survey={
            "template_id": survey.template_id,
            "survey_id": survey.survey_id,
            "campus": program.campus if program else "Campus non trouvé",
            "program": survey.program,
            "semester": survey.semester,
            "school_year": survey.school_year,
            "status": survey.status,
        },
        program={
            "code": program.code if program else survey.program,
            "name": program.name if program else survey.program,
        },
        sections=sections,
        modules=modules,
        ues=list(ues.values()),
        module_section=module_section,
        module_attendance_question=next(
            (q for q in module_questions if q["question_type"] == "QCU_Attendance"), None
        ),
        is_closed=survey.status != _OPEN,
        invited=respondent is not None,
        has_answered=respondent is not None and respondent.submission_date is not None,
    )


def _sections(session: Session, template_id: int) -> list[dict]:
    """Les sections du modèle, dans l'ordre, avec leurs questions et options."""
    sections = session.exec(
        select(Section).where(Section.template_id == template_id).order_by(Section.order)
    ).all()
    questions = session.exec(
        select(Question)
        .join(Section, Section.section_id == Question.section_id)
        .where(Section.template_id == template_id)
        .order_by(Question.question_id)
    ).all()
    options = session.exec(
        select(Option)
        .join(Question, Question.question_id == Option.question_id)
        .join(Section, Section.section_id == Question.section_id)
        .where(Section.template_id == template_id)
        .order_by(Option.option_id)
    ).all()
    return [
        {
            "section_id": section.section_id,
            "name": section.name,
            "questions": [
                _question(question, section, [o for o in options if o.question_id == question.question_id])
                for question in questions
                if question.section_id == section.section_id
            ],
        }
        for section in sections
    ]


def _question(question: Question, section: Section, options: list[Option]) -> dict:
    items = [
        {
            "option_id": option.option_id,
            "text": bilingual_text(option.text_fr, option.text_en),
            "text_fr": option.text_fr or "",
            "text_en": option.text_en or "",
            "value": option.text_fr or option.text_en or "",
            "is_positive": None if option.is_positive is None else bool(option.is_positive),
        }
        for option in options
    ]
    if question.question_type == "NPS" and not items:
        items = [
            {
                "option_id": None,
                "text": score,
                "text_fr": score,
                "text_en": score,
                "value": score,
                "is_positive": None,
            }
            for score in map(str, range(11))
        ]
    return {
        "question_id": question.question_id,
        "text": bilingual_text(question.text_fr, question.text_en),
        "text_fr": question.text_fr or "",
        "text_en": question.text_en or "",
        "question_type": question.question_type,
        "is_optional": bool(question.is_optional),
        "category": section.name,
        "options": items,
    }


def _modules(session: Session, survey_id: int) -> list[dict]:
    return [
        {
            "module_id": module.module_id,
            "name": module.name,
            "ue": module.ue,
            "teachers": [name.strip() for name in (module.teacher or "").split(",") if name.strip()],
            "one_teacher_in_list": bool(module.one_teacher_in_list),
        }
        for module in session.exec(select(Module).where(Module.survey_id == survey_id)).all()
    ]
