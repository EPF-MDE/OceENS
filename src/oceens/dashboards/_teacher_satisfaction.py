"""Le score de satisfaction des enseignants, sondage par sondage."""

from dataclasses import dataclass

from sqlmodel import Session, case, func, select

from oceens.dashboards._filters import SurveyFilters, available_programs, filter_surveys
from oceens.models import Answer, Module, Option, Program, Question, Submission, Survey
from oceens.services.helpers import teacher_sort_key


@dataclass(frozen=True)
class TeacherSatisfaction:
    """Ce que la page affiche ; les champs portent les noms lus par le template."""

    # Enseignants retenus par les filtres, chacun avec ses sondages et leur score
    teachers: list[dict]
    # Menus des filtres : ils couvrent tout le périmètre, pas la seule sélection
    available_school_years: list[str]
    available_programs: list[dict]
    available_teachers: list[str]


def teacher_satisfaction(
    session: Session,
    programs: list[str],
    filters: SurveyFilters,
    teacher: str | None = None,
) -> TeacherSatisfaction:
    """Réunit les scores des enseignants dans les sondages des filières `programs`.

    `teacher` ne garde qu'un enseignant, nommé comme dans `available_teachers`.
    """
    surveys_by_teacher = _scores_by_teacher(session, programs)
    in_scope = [s for surveys in surveys_by_teacher.values() for s in surveys]

    teachers = []
    for name in sorted(surveys_by_teacher, key=teacher_sort_key):
        surveys = filter_surveys(surveys_by_teacher[name], filters)
        # Un enseignant sans sondage retenu disparaît de la page
        if surveys and (not teacher or name == teacher):
            teachers.append({"name": name, "surveys": surveys})

    return TeacherSatisfaction(
        teachers=teachers,
        available_school_years=sorted(
            {s["school_year"] for s in in_scope if s["school_year"] != "—"}, reverse=True
        ),
        available_programs=available_programs(in_scope),
        available_teachers=sorted(surveys_by_teacher, key=teacher_sort_key),
    )


def _scores_by_teacher(session: Session, programs: list[str]) -> dict[str, list[dict]]:
    """Par enseignant, la part de réponses positives obtenue à chaque sondage.

    Seules comptent les réponses QCU_Satisfaction où `Answer.teacher` est
    renseigné : elles viennent des sections ME (module / enseignant).
    """
    name_by_code = {
        p.code: p.name
        for p in session.exec(select(Program).where(Program.code.in_(programs))).all()
    }
    rows = session.exec(
        select(
            Answer.teacher,
            Survey,
            func.count(Answer.answer_id),
            func.sum(case((Option.is_positive == 1, 1), else_=0)),
        )
        .join(Module, Module.module_id == Answer.module_id)
        .join(Survey, Survey.survey_id == Module.survey_id)
        .join(Submission, Submission.submission_id == Answer.submission_id)
        .join(Question, Question.question_id == Answer.question_id)
        .join(Option, Option.option_id == Answer.option_id)
        .where(
            Survey.program.in_(programs),
            Question.question_type == "QCU_Satisfaction",
            Answer.teacher.is_not(None),
            Answer.teacher != "",
        )
        .group_by(Answer.teacher, Module.survey_id)
        .order_by(Answer.teacher, Survey.school_year.desc(), Module.survey_id.desc())
    ).all()

    surveys_by_teacher: dict[str, list[dict]] = {}
    for teacher, survey, total, positives in rows:
        # "anna dupont" et "Anna Dupont" sont la même personne
        surveys_by_teacher.setdefault(teacher.title(), []).append(
            {
                "survey_id": survey.survey_id,
                "program": survey.program,
                "program_name": name_by_code.get(survey.program, survey.program),
                "school_year": survey.school_year or "—",
                "semester": survey.semester or "—",
                "is_closed": survey.status != 1,  # brouillon et génération compris
                "is_draft": survey.status == 3,
                "score": round(100 * positives / total, 1),
                "total_answers": total,
            }
        )
    return surveys_by_teacher
