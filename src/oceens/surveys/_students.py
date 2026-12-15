"""Les étudiants conviés à un sondage."""

from dataclasses import dataclass

from sqlmodel import Session, func, select

from oceens.accounts import AccountError, clean_email
from oceens.models import Respondent, User
from oceens.surveys._errors import SurveyError
from oceens.surveys._survey import get_survey


@dataclass(frozen=True)
class SurveyStudent:
    """Un étudiant convié, et s'il a déjà répondu."""

    mail: str
    has_answered: bool


@dataclass(frozen=True)
class AddedStudents:
    """Ce que l'ajout a fait, un mail répété ne comptant qu'une fois."""

    added: int
    already_assigned: int
    users_created: int


def list_students(session: Session, survey_id: int) -> list[SurveyStudent]:
    """Renvoie les étudiants conviés, par mail ; un compte sans mail est omis.

    Refuse un sondage inconnu ("unknown_survey").
    """
    get_survey(session, survey_id)
    rows = session.exec(
        select(User.mail, Respondent.submission_date)
        .join(Respondent, Respondent.user_id == User.user_id)
        .where(Respondent.survey_id == survey_id)
        .order_by(User.mail)
    ).all()
    return [
        SurveyStudent(mail=mail, has_answered=submission_date is not None)
        for mail, submission_date in rows
        if mail
    ]


def add_students(session: Session, survey_id: int, emails: list[str]) -> AddedStudents:
    """Convie ces mails au sondage, en créant les comptes qui manquent, tout ou rien.

    Refuse un sondage inconnu ("unknown_survey"), une liste dont un mail est
    invalide ("invalid_emails", qui les porte) ou sans aucun mail ("no_email").
    """
    get_survey(session, survey_id)
    emails = _clean_emails(emails)
    try:
        users = session.exec(select(User).where(func.lower(User.mail).in_(emails))).all()
        users_by_email = {user.mail.casefold(): user for user in users}
        missing = [email for email in emails if email not in users_by_email]
        for email in missing:
            users_by_email[email] = User(mail=email)
            session.add(users_by_email[email])
            session.flush()  # pour obtenir le user_id généré

        user_ids = [users_by_email[email].user_id for email in emails]
        invited = set(
            session.exec(
                select(Respondent.user_id).where(
                    Respondent.survey_id == survey_id, Respondent.user_id.in_(user_ids)
                )
            ).all()
        )
        to_invite = [user_id for user_id in user_ids if user_id not in invited]
        session.add_all([Respondent(survey_id=survey_id, user_id=user_id) for user_id in to_invite])
        session.commit()
    except Exception:
        session.rollback()
        raise
    return AddedStudents(
        added=len(to_invite),
        already_assigned=len(emails) - len(to_invite),
        users_created=len(missing),
    )


def remove_student(session: Session, survey_id: int, email: str) -> None:
    """Retire l'invitation d'un étudiant ; son compte reste.

    Refuse un sondage inconnu ("unknown_survey"), un mail qui n'y est pas
    convié ("unknown_student") ou qui a déjà répondu ("already_answered").
    """
    get_survey(session, survey_id)
    respondent = session.exec(
        select(Respondent)
        .join(User, User.user_id == Respondent.user_id)
        .where(
            Respondent.survey_id == survey_id,
            func.lower(User.mail) == email.strip().casefold(),
        )
    ).first()
    if respondent is None:
        raise SurveyError("unknown_student")
    if respondent.submission_date is not None:
        raise SurveyError("already_answered")

    try:
        session.delete(respondent)
        session.commit()
    except Exception:
        session.rollback()
        raise


def _clean_emails(raw_emails: list[str]) -> list[str]:
    """Normalise les mails et ôte les lignes vides et les doublons, dans l'ordre."""
    emails = []
    invalid = []
    for raw in raw_emails:
        if not raw.strip():
            continue
        try:
            emails.append(clean_email(raw))
        except AccountError:
            invalid.append(raw.strip())
    if invalid:
        raise SurveyError("invalid_emails", invalid)
    if not emails:
        raise SurveyError("no_email")
    return list(dict.fromkeys(emails))
