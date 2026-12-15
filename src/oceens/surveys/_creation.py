"""La création d'un sondage, avec ses modules et ses étudiants conviés."""

import logging
from dataclasses import dataclass

from sqlmodel import Session, select

from oceens.models import Module, Respondent, Survey, User
from oceens.surveys._errors import SurveyError
from oceens.surveys._survey import CLOSED, DRAFT

logger = logging.getLogger("uvicorn.error")


@dataclass(frozen=True)
class NewModule:
    """Un module à évaluer, rattaché à son UE par le nom."""

    ue: str
    name: str
    teachers: list[str]
    one_teacher_in_list: bool = False


@dataclass(frozen=True)
class NewSurvey:
    """Le sondage demandé ; `students` contient les mails à convier."""

    template_id: int
    program: str
    semester: str
    school_year: str
    modules: list[NewModule]
    students: list[str]
    draft: bool


@dataclass(frozen=True)
class CreatedSurvey:
    """Le sondage créé, et ce que l'import des étudiants a fait.

    Un mail répété dans la demande compte comme un utilisateur existant.
    """

    survey_id: int
    users_created: int
    users_existing: int
    respondents_added: int


def create_survey(session: Session, new: NewSurvey) -> CreatedSurvey:
    """Crée le sondage, ses modules et ses invitations, tout ou rien.

    Un brouillon équivalent (même modèle, formation, semestre et année) est
    remplacé ; tout autre sondage équivalent fait refuser ("survey_exists").
    Les modules et les invitations du brouillon remplacé restent en base.
    """
    equivalent = session.exec(
        select(Survey).where(
            Survey.template_id == new.template_id,
            Survey.program == new.program,
            Survey.semester == new.semester,
            Survey.school_year == new.school_year,
        )
    ).first()
    if equivalent is not None and equivalent.status != DRAFT:
        raise SurveyError("survey_exists")

    try:
        with session.no_autoflush:
            survey = Survey(
                template_id=new.template_id,
                program=new.program,
                semester=new.semester,
                school_year=new.school_year,
                status=DRAFT if new.draft else CLOSED,
            )
            session.add(survey)
            if equivalent is not None:
                # Un même flush insère avant de supprimer : le nouveau sondage
                # ne reprend donc pas l'identifiant du brouillon.
                session.delete(equivalent)
                logger.info("[SONDAGE+IMPORT] draft supprimé")
            session.flush()  # pour obtenir le survey_id généré
            survey_id = survey.survey_id

            session.add_all([
                Module(
                    name=module.name,
                    teacher=(
                        ", ".join(teacher.title() for teacher in module.teachers)
                        if module.teachers
                        else None
                    ),
                    ue=module.ue,
                    one_teacher_in_list=module.one_teacher_in_list,
                    survey_id=survey_id,
                )
                for module in new.modules
            ])
            created = _invite(session, survey_id, new.students)
        session.commit()
    except Exception:
        session.rollback()
        raise
    return created


def _invite(session: Session, survey_id: int, emails: list[str]) -> CreatedSurvey:
    """Convie ces mails au sondage, en créant les comptes qui manquent."""
    if not emails:
        return CreatedSurvey(survey_id, 0, 0, 0)

    users = session.exec(select(User)).all()
    ids_by_email = {user.mail.lower(): user.user_id for user in users if user.mail}
    logger.info("[SONDAGE+IMPORT] %d user(s) existant(s) en BDD", len(ids_by_email))

    next_id = max((user.user_id for user in users), default=0) + 1
    created = 0
    for email in emails:
        if email not in ids_by_email:
            ids_by_email[email] = next_id + created
            session.add(User(user_id=next_id + created, mail=email))
            created += 1
    existing = len(emails) - created
    logger.info("[SONDAGE+IMPORT] Users : %d créé(s), %d existant(s)", created, existing)

    # SQLite peut redonner l'identifiant d'un brouillon remplacé, dont les
    # invitations sont restées : ne pas les ajouter une seconde fois.
    invited = set(
        session.exec(select(Respondent.user_id).where(Respondent.survey_id == survey_id)).all()
    )
    missing = [
        user_id
        for user_id in dict.fromkeys(ids_by_email[email] for email in emails)
        if user_id not in invited
    ]
    session.add_all([Respondent(survey_id=survey_id, user_id=user_id) for user_id in missing])
    logger.info("[SONDAGE+IMPORT] Respondent : %d affectation(s) ajoutée(s).", len(missing))

    return CreatedSurvey(survey_id, created, existing, len(missing))
