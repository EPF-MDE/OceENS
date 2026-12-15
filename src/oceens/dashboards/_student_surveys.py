from dataclasses import dataclass

from sqlmodel import Session, select

from oceens.models import Program, Respondent, Survey, SurveyStatus, User


@dataclass(frozen=True)
class StudentSurveys:
    surveys: list[dict]
    all_answered_or_closed: bool


def student_surveys(session: Session, email: str) -> StudentSurveys:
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
                "is_closed": status != SurveyStatus.OPEN,
                "is_draft": status == SurveyStatus.DRAFT,
                "is_answered": answered_on is not None,
            }
        )
        if answered_on is None and status != SurveyStatus.CLOSED:
            all_answered_or_closed = False
    return StudentSurveys(surveys, all_answered_or_closed)
