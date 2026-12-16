from sqlmodel import Session, delete, select

from oceens.core.roles import role_name
from oceens.models import Answer, Module, Respondent, Role, Submission, Summary, Survey, User
from oceens.surveys._survey import get_survey

_STAFF_ROLES = ("admin", "program_manager", "facilitator", "campus_manager")


def delete_survey(session: Session, survey_id: int) -> None:
    get_survey(session, survey_id)
    try:
        invited = set(
            session.exec(select(Respondent.user_id).where(Respondent.survey_id == survey_id)).all()
        )
        submissions = select(Submission.submission_id).where(Submission.survey_id == survey_id)
        session.exec(delete(Answer).where(Answer.submission_id.in_(submissions)))
        for model in (Respondent, Summary, Module, Submission, Survey):
            session.exec(delete(model).where(model.survey_id == survey_id))
        _delete_orphan_students(session, invited)
        session.commit()
    except Exception:
        session.rollback()
        raise


def _delete_orphan_students(session: Session, user_ids: set[int]) -> None:
    for user_id in user_ids:
        if session.exec(select(Respondent.user_id).where(Respondent.user_id == user_id).limit(1)).first():
            continue
        roles = session.exec(select(Role.role).where(Role.user_id == user_id)).all()
        if any(role_name(role) in _STAFF_ROLES for role in roles):
            continue

        session.exec(delete(Role).where(Role.user_id == user_id))
        user = session.get(User, user_id)
        if user:
            session.delete(user)
