"""La suppression d'un sondage et des comptes qu'elle laisse sans sondage."""

from sqlmodel import Session, delete, select

from oceens.models import Answer, Module, Respondent, Role, Submission, Summary, Survey, User
from oceens.surveys._survey import get_survey

# Un de ces rôles suffit à garder un compte : un enseignant ou un gestionnaire
# a pu répondre à un sondage.
_STAFF_ROLES = ("admin", "program_manager", "facilitator", "campus_manager")


def delete_survey(session: Session, survey_id: int) -> None:
    """Supprime le sondage et ses données, sauf le modèle, partagé avec d'autres.

    Supprime aussi les étudiants conviés qui n'ont plus aucun sondage. Refuse
    un sondage inconnu ("unknown_survey").
    """
    get_survey(session, survey_id)
    try:
        # À lire avant de supprimer les invitations.
        invited = set(
            session.exec(select(Respondent.user_id).where(Respondent.survey_id == survey_id)).all()
        )
        # Les réponses référencent les soumissions et les modules : elles partent d'abord.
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
    """Supprime ceux de ces comptes qui n'ont ni autre sondage ni rôle du personnel."""
    for user_id in user_ids:
        if session.exec(select(Respondent.user_id).where(Respondent.user_id == user_id).limit(1)).first():
            continue
        roles = session.exec(select(Role.role).where(Role.user_id == user_id)).all()
        if any(role.split(":", 1)[0] in _STAFF_ROLES for role in roles):
            continue

        # Les rôles d'abord, à cause de leur clé étrangère.
        session.exec(delete(Role).where(Role.user_id == user_id))
        user = session.get(User, user_id)
        if user:
            session.delete(user)
