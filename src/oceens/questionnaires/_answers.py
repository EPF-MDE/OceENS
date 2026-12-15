"""L'envoi des réponses d'un étudiant."""

from dataclasses import dataclass
from datetime import datetime

from sqlmodel import Session, select

from oceens.models import Answer, Option, Question, Respondent, Section, Submission, Survey, User
from oceens.questionnaires._errors import QuestionnaireError

_CLOSED = 0


@dataclass(frozen=True)
class NewAnswer:
    """Une réponse envoyée : une option choisie, ou un texte libre dans `value`."""

    question_id: int
    value: str
    option_id: int | None = None
    module_id: int | None = None
    teacher: str | None = None


def submit_answers(session: Session, survey_id: int, email: str, answers: list[NewAnswer]) -> None:
    """Enregistre les réponses de ce mail au sondage, tout ou rien.

    La soumission est anonyme : seule l'invitation retient que l'étudiant a
    répondu. Une option choisie est enregistrée avec son libellé. Refuse, dans
    cet ordre : "unknown_user", "unknown_survey", "survey_closed",
    "not_invited", "already_answered", "unknown_questions", "invalid_option".
    """
    respondent, survey = _open_invitation(session, survey_id, email)
    _check_questions(session, survey, answers)
    options = _chosen_options(session, answers)

    try:
        submission = Submission(survey_id=survey_id, created_at=_now())
        session.add(submission)
        session.flush()  # pour obtenir le submission_id généré
        for answer in answers:
            option = options.get(answer.option_id)
            session.add(
                Answer(
                    submission_id=submission.submission_id,
                    question_id=answer.question_id,
                    option_id=answer.option_id,
                    module_id=answer.module_id,
                    teacher=answer.teacher,
                    value=(option.text_fr or option.text_en) if option else answer.value,
                )
            )
        respondent.submission_date = _now()
        session.add(respondent)
        session.commit()
    except Exception:
        session.rollback()
        raise


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _open_invitation(session: Session, survey_id: int, email: str) -> tuple[Respondent, Survey]:
    """L'invitation encore sans réponse de ce mail, et son sondage."""
    user = session.exec(select(User).where(User.mail == email.casefold())).first()
    if user is None:
        raise QuestionnaireError("unknown_user")
    survey = session.get(Survey, survey_id)
    if survey is None:
        raise QuestionnaireError("unknown_survey")
    if survey.status == _CLOSED:
        raise QuestionnaireError("survey_closed")
    respondent = session.get(Respondent, (survey_id, user.user_id))
    if respondent is None:
        raise QuestionnaireError("not_invited")
    if respondent.submission_date is not None:
        raise QuestionnaireError("already_answered")
    return respondent, survey


def _check_questions(session: Session, survey: Survey, answers: list[NewAnswer]) -> None:
    """Refuse une question qui n'est pas dans le modèle du sondage."""
    sent = {answer.question_id for answer in answers}
    known = session.exec(
        select(Question.question_id)
        .join(Section, Section.section_id == Question.section_id)
        .where(Section.template_id == survey.template_id, Question.question_id.in_(sent))
    ).all()
    unknown = sent - set(known)
    if unknown:
        raise QuestionnaireError("unknown_questions", sorted(unknown))


def _chosen_options(session: Session, answers: list[NewAnswer]) -> dict[int, Option]:
    """Les options choisies, par identifiant ; refuse celle d'une autre question."""
    chosen = {answer.option_id for answer in answers if answer.option_id is not None}
    rows = session.exec(select(Option).where(Option.option_id.in_(chosen))).all()
    options = {option.option_id: option for option in rows}
    for answer in answers:
        if answer.option_id is None:
            continue
        option = options.get(answer.option_id)
        if option is None or option.question_id != answer.question_id:
            raise QuestionnaireError("invalid_option", [answer.question_id], answer.option_id)
    return options
