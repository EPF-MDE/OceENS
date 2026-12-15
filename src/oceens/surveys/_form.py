"""Le formulaire de création d'un sondage, et son préremplissage."""

from dataclasses import dataclass

from sqlmodel import Session, select

from oceens.models import Module, Program, Survey, Template
from oceens.services.helpers import teacher_sort_key
from oceens.surveys._survey import DRAFT, get_survey


@dataclass(frozen=True)
class CreationForm:
    """Les choix proposés par le formulaire.

    `prefill` porte les données du sondage à dupliquer, ou None.
    """

    templates: list[Template]
    programs: list[Program]
    school_years: list[str]
    teachers: list[str]
    prefill: dict | None


def creation_form(
    session: Session,
    programs: list[str] | None,
    *,
    archived_templates: bool = False,
    duplicate_from: int | None = None,
) -> CreationForm:
    """Renvoie les choix du formulaire, limités aux formations `programs`.

    `programs=None` les propose toutes ; une liste vide, aucune. Les années et
    les enseignants viennent de tous les sondages, quelles que soient les
    formations. Refuse un sondage à dupliquer inconnu ("unknown_survey").
    """
    prefill = None if duplicate_from is None else _prefill(session, duplicate_from)

    templates = select(Template).order_by(Template.template_id)
    if not archived_templates:
        templates = templates.where(Template.active == True)  # noqa: E712
    offered_programs = select(Program)
    if programs is not None:
        offered_programs = offered_programs.where(Program.code.in_(programs))

    return CreationForm(
        templates=session.exec(templates).all(),
        programs=session.exec(offered_programs).all(),
        school_years=session.exec(select(Survey.school_year).distinct()).all(),
        teachers=_teachers(session),
        prefill=prefill,
    )


def _teachers(session: Session) -> list[str]:
    """Les enseignants de tous les modules, une fois chacun, sans tenir compte de la casse."""
    names = {
        name.strip().title()
        for teachers in session.exec(select(Module.teacher).distinct())
        for name in (teachers or "").split(",")
    }
    return sorted(names - {""}, key=teacher_sort_key)


def _prefill(session: Session, survey_id: int) -> dict:
    """Les données du sondage, telles que le formulaire les modifie.

    L'année scolaire n'est reprise que d'un brouillon : une copie vise une autre année.
    """
    survey = get_survey(session, survey_id)
    modules = session.exec(
        select(Module).where(Module.survey_id == survey_id).order_by(Module.module_id)
    ).all()

    ues: dict[str, dict] = {}
    for module_number, module in enumerate(modules, start=1):
        name = module.ue or "Sans UE"
        ue = ues.setdefault(name, {"id": len(ues) + 1, "name": name, "_open": True, "modules": []})
        ue["modules"].append({
            "id": module_number,
            "name": module.name or "Module",
            "one_teacher_in_list": bool(module.one_teacher_in_list),
            "teachers": [name.strip() for name in (module.teacher or "").split(",") if name.strip()],
        })

    return {
        "source_survey_id": survey.survey_id,
        "template_id": survey.template_id,
        "program": survey.program,
        "semester": survey.semester,
        "school_year": survey.school_year if survey.status == DRAFT else None,
        "ues": list(ues.values()),
    }
