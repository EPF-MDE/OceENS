"""Inscription et desinscription des etudiants a un sondage."""

from dataclasses import asdict
from typing import List
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from oceens import surveys
from oceens.core.database import SessionDep
from oceens.core.security import can_manage_survey, require_roles

router = APIRouter(tags=["API"], prefix="/api")


@router.get("/surveys/{survey_id}/students")
def get_survey_students(
    survey_id: int,
    request: Request,
    session: SessionDep,
):
    """Retourne les étudiants associés à un sondage géré par l'utilisateur."""
    _, error = _get_survey_for_student_management(survey_id, request, session)
    if error:
        return error

    return _get_survey_students_payload(session, survey_id)


class SurveyStudentsAdd(BaseModel):
    emails: List[str]


@router.post("/surveys/{survey_id}/students")
def add_survey_students(
    survey_id: int,
    body: SurveyStudentsAdd,
    request: Request,
    session: SessionDep,
):
    """Ajoute un ou plusieurs étudiants à un sondage.

    Valide chaque mail (format + domaine autorisé), crée les utilisateurs
    manquants à la volée, puis les inscrit comme respondents sans doublon.
    """
    # Vérifier que l'utilisateur peut gérer les étudiants de ce sondage
    _, error = _get_survey_for_student_management(survey_id, request, session)
    if error:
        return error

    try:
        added = surveys.add_students(session, survey_id, body.emails)
    except surveys.SurveyError as refusal:
        if refusal.reason == "invalid_emails":
            return JSONResponse(
                content={
                    "error": "Adresse(s) e-mail invalide(s) ou domaine non autorisé : "
                    + ", ".join(refusal.emails)
                },
                status_code=422,
            )
        return JSONResponse(
            content={"error": "Saisissez au moins une adresse e-mail."},
            status_code=400,
        )
    except Exception:
        return JSONResponse(
            content={"error": "Impossible d'ajouter les étudiants au sondage."},
            status_code=500,
        )

    result = _get_survey_students_payload(session, survey_id)
    result.update(
        {
            "message": "Liste des étudiants mise à jour.",
            "added_count": added.added,
            "already_assigned_count": added.already_assigned,
            "created_users_count": added.users_created,
        }
    )
    return result


@router.delete("/surveys/{survey_id}/students")
def remove_survey_student(
    survey_id: int,
    email: str,
    request: Request,
    session: SessionDep,
):
    """Retire un étudiant n'ayant pas encore répondu au sondage."""
    _, error = _get_survey_for_student_management(survey_id, request, session)
    if error:
        return error

    try:
        surveys.remove_student(session, survey_id, email)
    except surveys.SurveyError as refusal:
        return JSONResponse(
            content={
                "error": (
                    "Cet étudiant a déjà répondu et ne peut plus être retiré."
                    if refusal.reason == "already_answered"
                    else "Étudiant non associé à ce sondage."
                )
            },
            status_code=409,
        )
    except Exception:
        return JSONResponse(
            content={"error": "Impossible de retirer cet étudiant du sondage. ({e})"},
            status_code=500,
        )

    result = _get_survey_students_payload(session, survey_id)
    result["message"] = "Étudiant retiré du sondage."
    return result


def _get_survey_for_student_management(
    survey_id: int,
    request: Request,
    session: SessionDep,
):
    """Retourne le sondage si l'utilisateur peut gérer ses étudiants."""
    user, roles = require_roles(request, session, ["admin", "program_manager"])
    if user is None:
        return None, JSONResponse(
            content={"error": "Accès refusé."}, status_code=403
        )

    try:
        survey = surveys.get_survey(session, survey_id)
    except surveys.SurveyError:
        return None, JSONResponse(
            content={"error": "Sondage introuvable."}, status_code=404
        )

    if not can_manage_survey(roles, survey.program):
        return None, JSONResponse(
            content={"error": "Formation non autorisée pour votre rôle."},
            status_code=403,
        )

    return survey, None


def _get_survey_students_payload(session: SessionDep, survey_id: int) -> dict:
    """Construit le payload JSON de la liste des étudiants d'un sondage.

    Renvoie pour chaque étudiant son mail et s'il a répondu (has_answered),
    plus le compte total.
    """
    students = surveys.list_students(session, survey_id)
    return {
        "survey_id": survey_id,
        "count": len(students),
        "students": [asdict(student) for student in students],
    }
