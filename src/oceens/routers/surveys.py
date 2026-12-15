from pathlib import Path
from typing import List, Optional
from fastapi import APIRouter, Form, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from starlette.background import BackgroundTasks
from pydantic import BaseModel
from oceens.core.auth import get_current_user
from oceens.core.database import SessionDep
from oceens import questionnaires, surveys
from oceens.core.dependencies import logger, templates
from oceens.models import SurveyStatus
from oceens.core import check_survey_access_and_status
from oceens.core.roles import is_admin
from oceens.core.security import can_manage_survey, get_results_program_codes, get_role_scopes, require_roles
from oceens.sondage_loader import load_sondage_complet
from oceens.services.export_csv import generate_csv_response
from oceens.services.export_pdf import export_survey_to_pdf_service
from oceens.services.visualisation_data import get_visualisation_context

router = APIRouter(tags=["API"], prefix="/api")


class ModuleCreate(BaseModel):
    id: int
    name: str
    one_teacher_in_list: bool = False
    teachers: List[str]


class UECreate(BaseModel):
    id: int
    name: str
    modules: List[ModuleCreate]


class SurveyFullCreate(BaseModel):
    template_id: int
    campus: str
    program: str
    semester: str
    school_year: str
    ues: List[UECreate]
    students: List[str]
    draft: int


@router.post("/surveys")
async def create_survey(
    request: Request,
    session: SessionDep,
    survey: SurveyFullCreate,
):
    """
    Crée un survey ET importe les étudiants en une seule transaction.
    Si l'import Excel échoue, le survey est annulé (ROLLBACK).
    """
    _, roles = require_roles(
        request,
        session,
        ["admin", "program_manager"],
        JSONResponse(content={"error": "Accès refusé. Rôle Admin ou RP-RM requis."}, status_code=403),
    )

    allowed_programs = get_role_scopes(roles, "program_manager")

    if not is_admin(roles) and survey.program not in allowed_programs:
        return JSONResponse(
            content={
                "error": f"Formation '{survey.program}' non autorisée pour votre rôle."
            },
            status_code=403,
        )

    new_survey = surveys.NewSurvey(
        template_id=survey.template_id,
        program=survey.program,
        semester=survey.semester,
        school_year=survey.school_year,
        modules=[
            surveys.NewModule(
                ue=ue.name,
                name=module.name,
                teachers=module.teachers,
                one_teacher_in_list=module.one_teacher_in_list,
            )
            for ue in survey.ues
            for module in ue.modules
        ],
        students=survey.students,
        draft=survey.draft == 1,
    )
    try:
        created = surveys.create_survey(session, new_survey)
    except surveys.SurveyError:
        return JSONResponse(
            content={"error": "Un sondage existe déjà pour la même formation, même semestre, même année !"},
            status_code=403,
        )
    except Exception as e:
        logger.exception(
            "[SONDAGE+IMPORT] ERREUR — ROLLBACK : %s: %s",
            type(e).__name__,
            e,
        )
        return JSONResponse(
            content={"error": f"Erreur lors de la création du survey : {str(e)}"},
            status_code=500,
        )
    logger.info("[SONDAGE+IMPORT] Transaction COMMIT réussie !")

    result = {
        "message": "Survey créé avec succès",
        "survey_id": created.survey_id,
    }
    if survey.students:
        result.update(
            {
                "nb_emails_lus": len(survey.students),
                "nb_users_crees": created.users_created,
                "nb_users_existants": created.users_existing,
                "nb_repondre_inseres": created.respondents_added,
            }
        )
    return result


@router.get("/surveys/{survey_id}", response_class=HTMLResponse)
def questionnaire_page(request: Request, survey_id: int, session: SessionDep):
    """Affiche le questionnaire à remplir par un étudiant convié.

    Réservé aux étudiants conviés et au personnel qui gère la formation.
    """
    try:
        survey = surveys.get_survey(session, survey_id)
    except surveys.SurveyError:
        request.session["survey_redirect_error"] = "not_found"
        return RedirectResponse(url="/", status_code=303)

    user, roles = require_roles(
        request,
        session,
        ["admin", "program_manager", "facilitator", "student"],
        RedirectResponse(url="/", status_code=303),
    )
    user_email = user.get("email")
    if not user_email:
        return RedirectResponse(url="/", status_code=303)

    is_authorized_staff = False
    if is_admin(roles):
        is_authorized_staff = True
    else:
        allowed_programs = get_role_scopes(roles, "program_manager") + get_role_scopes(roles, "facilitator")
        if survey.program in allowed_programs:
            is_authorized_staff = True

    questionnaire = questionnaires.show_questionnaire(session, survey_id, user_email)
    if not (questionnaire.invited or is_authorized_staff):
        request.session["survey_redirect_error"] = "access_denied"
        return RedirectResponse(url="/", status_code=303)

    return templates.TemplateResponse(
        request=request,
        name="dashboard/survey.html",
        context={
            "request": request,
            "survey": questionnaire.survey,
            "program": questionnaire.program,
            "sections": questionnaire.sections,
            "modules": questionnaire.modules,
            "ues": questionnaire.ues,
            "module_section": questionnaire.module_section,
            "module_attendance_question": questionnaire.module_attendance_question,
            "survey_is_closed": questionnaire.is_closed,
            "user_has_answered": (
                questionnaire.has_answered if questionnaire.invited else None
            ),
            "user": user,
        },
    )


class AnswerItem(BaseModel):
    section_id: int
    question_id: int
    value: str
    option_id: Optional[int] = None
    module_id: Optional[int] = None
    teacher: Optional[str] = None


class SurveySubmission(BaseModel):
    answers: List[AnswerItem]


@router.post("/surveys/{survey_id}")
def submit_reponses(
    request: Request,
    survey_id: int,
    submission: SurveySubmission,
    session: SessionDep,
):
    """Enregistre les réponses d'un étudiant à un sondage.

    Les contrôles et la transaction sont dans `oceens.questionnaires`.
    """
    user = get_current_user(request)
    if not user:
        return JSONResponse(
            content={"error": "Authentification requise. Veuillez vous connecter."},
            status_code=401,
        )

    answers = [
        questionnaires.NewAnswer(
            question_id=answer.question_id,
            value=answer.value,
            option_id=answer.option_id,
            module_id=answer.module_id,
            teacher=answer.teacher,
        )
        for answer in submission.answers
    ]
    try:
        questionnaires.submit_answers(session, survey_id, user["email"], answers)
    except questionnaires.QuestionnaireError as refusal:
        status_code, error = _refused_answers(refusal, user["email"])
        return JSONResponse(content={"error": error}, status_code=status_code)
    except Exception as e:
        return JSONResponse(
            content={"error": f"Erreur lors de l'enregistrement : {str(e)}"},
            status_code=500,
        )

    return {
        "message": "Réponses enregistrées avec succès",
    }


def _refused_answers(refusal: questionnaires.QuestionnaireError, email: str) -> tuple[int, str]:
    question_ids = ", ".join(map(str, refusal.question_ids))
    return {
        "unknown_user": (403, f"Utilisateur {email}non trouvé dans la base de données."),
        "unknown_survey": (409, "Survey introuvable."),
        "survey_closed": (403, "Le sondage est fermé"),
        "not_invited": (403, "Vous n'êtes pas autorisé ou assigné à répondre à ce sondage."),
        "already_answered": (409, "Vous avez déjà soumis vos réponses pour ce sondage."),
        "unknown_questions": (422, f"Question(s) hors du questionnaire : {question_ids}"),
        "invalid_option": (
            422, f"Option {refusal.option_id} invalide pour la question {question_ids}."
        ),
    }[refusal.reason]


@router.post("/surveys/{survey_id}/status")
def update_survey_status(
    survey_id: int,
    request: Request,
    session: SessionDep,
    status: int = Form(...),
):
    """Ouvre (1) ou ferme (0) un sondage, selon le périmètre de l'utilisateur."""
    _, roles = require_roles(
        request,
        session,
        ["admin", "program_manager", "facilitator"],
        JSONResponse(content={"error": "Accès refusé."}, status_code=403),
    )

    if status not in (SurveyStatus.CLOSED, SurveyStatus.OPEN):
        return JSONResponse(
            content={"error": "Statut invalide."},
            status_code=400,
        )

    try:
        survey = surveys.get_survey(session, survey_id)
    except surveys.SurveyError:
        return JSONResponse(
            content={"error": "Sondage introuvable."},
            status_code=409,
        )

    allowed_programs = get_role_scopes(roles, "program_manager")

    if (
        not is_admin(roles)
        and allowed_programs
        and survey.program not in allowed_programs
    ):
        return JSONResponse(
            content={"error": "Formation non autorisée pour votre rôle."},
            status_code=403,
        )

    surveys.set_status(session, survey_id, opened=status == SurveyStatus.OPEN)

    return RedirectResponse(
        url=request.headers.get("referer","/").split('?')[0],
        status_code=303,
    )



@router.delete("/surveys/{survey_id}")
@router.post("/surveys/{survey_id}/delete")
def delete_survey(
    survey_id: int,
    request: Request,
    session: SessionDep,
):
    """Supprime un sondage et toutes ses données liées.

    Accessible via DELETE (fetch API → réponse JSON) ou POST (formulaire →
    redirection dashboard).
    """
    _, roles = require_roles(
        request,
        session,
        ["admin", "program_manager"],
        JSONResponse(content={"error": "Accès refusé."}, status_code=403),
    )

    try:
        survey = surveys.get_survey(session, survey_id)
    except surveys.SurveyError:
        return JSONResponse(
            content={"error": "Sondage introuvable."},
            status_code=409,
        )

    if not can_manage_survey(roles, survey.program):
        return JSONResponse(
            content={"error": "Formation non autorisée pour votre rôle."},
            status_code=403,
        )

    dashboard_url = (
        "/dashboard/admin" if is_admin(roles) else "/dashboard/program-manager"
    )
    try:
        surveys.delete_survey(session, survey_id)
    except Exception:
        logger.exception("Suppression du sondage %s annulée", survey_id)
        error = "Le sondage n'a pas pu être supprimé."
        if request.method == "DELETE":
            return JSONResponse(content={"error": error}, status_code=500)
        return HTMLResponse(
            content=f'<h1>Erreur</h1><p>{error}</p><p><a href="{dashboard_url}">Retour</a></p>',
            status_code=500,
        )

    if request.method == "DELETE":
        return {"message": "Sondage supprimé avec succès."}
    return RedirectResponse(url=dashboard_url, status_code=303)


@router.get("/surveys/{survey_id}/export")
def export_sondage_csv(request: Request, survey_id: int, session: SessionDep):
    """Exporte les réponses d'un sondage au format CSV (rôles résultats)."""
    _, roles = require_roles(
        request,
        session,
        ["admin", "program_manager", "campus_manager"],
        JSONResponse(content={"error": "Accès refusé."}, status_code=403),
    )

    allowed_programs = get_results_program_codes(session, roles)

    survey, error_or_warning, _, _ = check_survey_access_and_status(
        session, survey_id, roles, allowed_programs
    )
    if not survey:
        return JSONResponse(
            content={"error": error_or_warning["error"]},
            status_code=error_or_warning["status_code"],
        )

    survey_obj = load_sondage_complet(session, survey_id)

    resp = generate_csv_response(survey_obj)
    if isinstance(error_or_warning, str):
        resp.headers["X-Warning"] = "Sondage en cours - donnees partielles"

    return resp


@router.get("/surveys/{survey_id}/export-pdf", response_class=HTMLResponse)
async def export_sondage_pdf(request: Request, survey_id: int, session: SessionDep, background_tasks: BackgroundTasks, expanded: Optional[bool] = False):
    """Exporte la visualisation d'un sondage au format PDF."""
    _, roles = require_roles(
        request,
        session,
        ["admin", "program_manager", "campus_manager", "facilitator"],
        JSONResponse(content={"error": "Accès refusé."}, status_code=403),
    )

    allowed_programs = get_results_program_codes(session, roles)

    survey, error_or_warning, _, _ = check_survey_access_and_status(
        session, survey_id, roles, allowed_programs
    )
    if not survey:
        return JSONResponse(
            content={"error": error_or_warning["error"]},
            status_code=error_or_warning["status_code"],
        )

    base_url = str(request.base_url)
    pdf_url = f"{base_url}api/surveys/{survey_id}/visualisation"
    if expanded:
        pdf_url += "?expanded=true"

    cookies = []
    for name, value in request.cookies.items():
        cookies.append({
            "name": name,
            "value": value,
            "domain": request.url.netloc,
            "path": "/"
        })

    pdf_file_path = await export_survey_to_pdf_service(pdf_url, survey_id, cookies=cookies)

    if not pdf_file_path:
        return JSONResponse(content={"error": "Failed to generate PDF"}, status_code=500)

    background_tasks.add_task(Path(pdf_file_path).unlink, missing_ok=True)

    if expanded:
        filename=filename=f"survey_{survey_id}_full_export.pdf"
    else:
        filename=filename=f"survey_{survey_id}_short_export.pdf"

    logger.debug(f"Envoi de {pdf_file_path} sous le nom {filename} pour téléchargement.")

    return FileResponse(
        path=pdf_file_path,
        filename=filename,
    )


@router.get("/surveys/{survey_id}/visualisation", response_class=HTMLResponse)
def visualisation_page(request: Request, survey_id: int, session: SessionDep, expanded: Optional[bool] = False):
    """Affiche la page de visualisation des résultats d'un sondage."""
    user, roles = require_roles(
        request,
        session,
        ["admin", "program_manager", "campus_manager", "facilitator"],
        RedirectResponse(url="/"),
    )

    allowed_programs = get_results_program_codes(session, roles)

    survey, error_or_warning, respondents_count, answers_count = (
        check_survey_access_and_status(
            session, survey_id, roles, allowed_programs
        )
    )
    if not survey:
        return HTMLResponse(
            content=f"<h1>Erreur</h1><p>{error_or_warning['error']}</p>",
            status_code=error_or_warning["status_code"],
        )


    context = get_visualisation_context(survey_id)
    context["user"] = user
    context["expanded"] = expanded

    referer = request.headers.get("referer", "")
    current_path = str(request.url)
    context["back_url"] = referer if referer and referer != current_path else "/"

    return templates.TemplateResponse(
        request=request, name="dashboard/visualisation.html", context=context
    )
