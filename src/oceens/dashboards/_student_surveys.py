"""Les sondages auxquels un étudiant est convié."""

from dataclasses import dataclass

from sqlmodel import Session, select

from oceens.models import Program, Respondent, Survey, User


@dataclass(frozen=True)
class StudentSurveys:
    """Ce que le dashboard étudiant affiche, sous les noms lus par le template."""

    surveys: list[dict]
    all_answered_or_closed: bool


def student_surveys(session: Session, email: str) -> StudentSurveys:
    """Réunit les sondages auxquels l'étudiant `email` est convié."""
    rows = session.exec(
        select(
            Survey.survey_id,
            Survey.program,
            Program.campus,
            Survey.semester,
            Survey.school_year,
            Survey.status,
            Respondent.submission_date,
        )
        .join(User, Respondent.user_id == User.user_id)
        .join(Survey, Respondent.survey_id == Survey.survey_id)
        .join(Program, Program.code == Survey.program, isouter=True)
        .where(User.mail == email.casefold())
    ).all()

    surveys = []
    all_answered_or_closed = True
    for survey_id, program, campus, semester, school_year, status, answered_on in rows:
        surveys.append(
            {
                "survey_id": survey_id,
                "program": program,
                "campus": campus,
                "semester": semester,
                "school_year": school_year,
                "is_closed": status != 1,  # brouillon et génération compris
                "is_draft": status == 3,
                "is_answered": answered_on is not None,
            }
        )
        # Ici, seul un sondage vraiment fermé (0) n'attend plus de réponse
        if answered_on is None and status != 0:
            all_answered_or_closed = False
    return StudentSurveys(surveys, all_answered_or_closed)
