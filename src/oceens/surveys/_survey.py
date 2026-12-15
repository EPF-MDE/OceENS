from sqlmodel import Session

from oceens.models import Survey, SurveyStatus
from oceens.surveys._errors import SurveyError


def get_survey(session: Session, survey_id: int) -> Survey:
    survey = session.get(Survey, survey_id)
    if survey is None:
        raise SurveyError("unknown_survey")
    return survey


def set_status(session: Session, survey_id: int, *, opened: bool) -> None:
    survey = get_survey(session, survey_id)
    try:
        survey.status = SurveyStatus.OPEN if opened else SurveyStatus.CLOSED
        session.add(survey)
        session.commit()
    except Exception:
        session.rollback()
        raise
