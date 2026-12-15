import logging
from dataclasses import dataclass

from sqlmodel import Session, delete, select

from oceens.core.teacher_names import stored_teacher_name
from oceens.models import Module, Respondent, Submission, Survey, SurveyStatus, User
from oceens.surveys._errors import SurveyError

logger = logging.getLogger("uvicorn.error")


@dataclass(frozen=True)
class NewModule:
    ue: str
    name: str
    teachers: list[str]
    one_teacher_in_list: bool = False


@dataclass(frozen=True)
class NewSurvey:
    template_id: int
    program: str
    semester: str
    school_year: str
    modules: list[NewModule]
    students: list[str]
    draft: bool


@dataclass(frozen=True)
class CreatedSurvey:
    survey_id: int
    users_created: int
    users_existing: int
    respondents_added: int


def create_survey(session: Session, new: NewSurvey) -> CreatedSurvey:
    equivalent = session.exec(
        select(Survey).where(
            Survey.template_id == new.template_id,
            Survey.program == new.program,
            Survey.semester == new.semester,
            Survey.school_year == new.school_year,
        )
    ).first()
    if equivalent is not None and not _is_replaceable(session, equivalent):
        raise SurveyError("survey_exists")

    try:
        with session.no_autoflush:
            survey = Survey(
                template_id=new.template_id,
                program=new.program,
                semester=new.semester,
                school_year=new.school_year,
                status=SurveyStatus.DRAFT if new.draft else SurveyStatus.CLOSED,
            )
            session.add(survey)
            if equivalent is not None:
                session.delete(equivalent)
                logger.info("[SONDAGE+IMPORT] draft supprimé")
            session.flush()
            survey_id = survey.survey_id

            session.add_all([
                Module(
                    name=module.name,
                    teacher=(
                        ", ".join(stored_teacher_name(teacher) for teacher in module.teachers)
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
            if equivalent is not None:
                session.flush()
                for model in (Module, Respondent):
                    session.exec(delete(model).where(model.survey_id == equivalent.survey_id))
        session.commit()
    except Exception:
        session.rollback()
        raise
    return created


def _is_replaceable(session: Session, survey: Survey) -> bool:
    submissions = select(Submission.submission_id).where(Submission.survey_id == survey.survey_id).limit(1)
    return survey.status == SurveyStatus.DRAFT and session.exec(submissions).first() is None


def _invite(session: Session, survey_id: int, emails: list[str]) -> CreatedSurvey:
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
