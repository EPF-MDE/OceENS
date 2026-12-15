"""Sondages : creation, lecture, modification, statut, suppression, export, visualisation."""

from typing import List, Optional
from fastapi import APIRouter, Form, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from starlette.background import BackgroundTasks
from pydantic import BaseModel
from oceens.core.auth import get_current_user
from oceens.core.database import SessionDep
from oceens import questionnaires, surveys
from oceens.core.dependencies import logger, templates
from oceens.core import check_survey_access_and_status
from oceens.core.security import can_manage_survey, get_results_program_codes, get_role_scopes, require_roles
from oceens.sondage_loader import load_sondage_complet
from oceens.services.export_csv import generate_csv_response
from oceens.services.export_pdf import export_survey_to_pdf_service
from oceens.services.visualisation_data import get_visualisation_context2

router = APIRouter(tags=["API"], prefix="/api")


# ── Modèles de corps de requête pour la création d'un sondage complet ──
# Structure imbriquée : un sondage contient des UE, qui contiennent des
# modules, qui listent leurs enseignants ; plus la liste des étudiants conviés.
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


# ┌─ API : Création d'un survey (accès restreint Admin + RP-RM) ────┐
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
    # ── Sécurité : vérifier que l'utilisateur est Admin ou RP-RM ──
    user,roles = require_roles(request, session, ["admin", "program_manager"])
    if user is None:
        return JSONResponse(
            content={"error": "Accès refusé. Rôle Admin ou RP-RM requis."},
            status_code=403,
        )

    # ── Sécurité : vérifier que la program est autorisée pour le RP-RM ──
    allowed_programs = get_role_scopes(roles, "program_manager")

    if "admin" not in roles and survey.program not in allowed_programs:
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

# └────────────────────────────────────────────────────────────────┘


# ┌─ Page questionnaire ─────────────────────────────────────────────┐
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

    user,roles  = require_roles(request, session, ["admin", "program_manager", "facilitator", "student"])
    user_email = user.get("email") if user else None
    if not user_email:
        return RedirectResponse(url="/", status_code=303)

    # Check if user is admin or has access to this program
    is_authorized_staff = False
    if "admin" in roles:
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

# └────────────────────────────────────────────────────────────────┘


# Une réponse individuelle envoyée par le front (choix ou texte libre)
class AnswerItem(BaseModel):
    section_id: int
    question_id: int
    value: str
    option_id: Optional[int] = None
    module_id: Optional[int] = None
    teacher: Optional[str] = None


# L'ensemble des réponses soumises pour un sondage
class SurveySubmission(BaseModel):
    answers: List[AnswerItem]


# ┌─ API : Soumission des réponses du questionnaire ─────────────────┐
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
    # Authentification : récupérer l'utilisateur connecté (Azure Entra ID)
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
    """Le statut et le texte de chaque refus des réponses."""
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
    user,roles = require_roles(request, session, ["admin", "program_manager", "facilitator"])
    if user is None:
        return JSONResponse(
            content={"error": "Accès refusé."},
            status_code=403,
        )

    if status not in (0, 1):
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
        not "admin" in roles
        and allowed_programs
        and survey.program not in allowed_programs
    ):
        return JSONResponse(
            content={"error": "Formation non autorisée pour votre rôle."},
            status_code=403,
        )

    surveys.set_status(session, survey_id, opened=status == 1)

    return RedirectResponse(
        url=request.headers.get("referer","/").split('?')[0], # Referer without eventual parameters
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
    user,roles = require_roles(request, session, ["admin", "program_manager"])
    if user is None:
        return JSONResponse(
            content={"error": "Accès refusé."},
            status_code=403,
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

    try:
        surveys.delete_survey(session, survey_id)
    except Exception:
        # Une suppression qui échoue est annulée, mais répond comme un succès.
        pass

    dashboard_url = (
        "/dashboard/admin" if "admin" in roles else "/dashboard/program-manager"
    )
    if request.method == "DELETE":
        return {"message": "Sondage supprimé avec succès."}
    return RedirectResponse(url=dashboard_url, status_code=303)

# └────────────────────────────────────────────────────────────────┘

# ┌─ Route : Dashboards par rôle ────────────────────────────────────┐


@router.get("/surveys/{survey_id}/export")
def export_sondage_csv(request: Request, survey_id: int, session: SessionDep):
    """Exporte les réponses d'un sondage au format CSV (rôles résultats)."""
    user,roles = require_roles(
        request,
        session,
        ["admin", "program_manager", "campus_manager"],
    )
    if user is None:
        return JSONResponse(content={"error": "Accès refusé."}, status_code=403)

    allowed_programs = get_results_program_codes(session, roles)

    survey, error_or_warning, _, _ = check_survey_access_and_status(
        session, survey_id, roles, allowed_programs
    )
    if not survey:
        return JSONResponse(
            content={"error": error_or_warning["error"]},
            status_code=error_or_warning["status_code"],
        )

    # Utilisation de la BDD locale pour le loader sqlite3 natif
    survey_obj = load_sondage_complet(survey_id)

    resp = generate_csv_response(survey_obj)
    if isinstance(error_or_warning, str):
        resp.headers["X-Warning"] = "Sondage en cours - donnees partielles"

    return resp


@router.get("/surveys/{survey_id}/export-pdf", response_class=HTMLResponse)
async def export_sondage_pdf(request: Request, survey_id: int, session: SessionDep, background_tasks: BackgroundTasks, expanded: Optional[bool] = False):
    """Exporte la visualisation d'un sondage au format PDF."""
    user, roles = require_roles(
        request,
        session,
        ["admin", "program_manager", "campus_manager", "facilitator"],
    )
    if user is None:
        return JSONResponse(content={"error": "Accès refusé."}, status_code=403)

    allowed_programs = get_results_program_codes(session, roles)

    survey, error_or_warning, _, _ = check_survey_access_and_status(
        session, survey_id, roles, allowed_programs
    )
    if not survey:
        return JSONResponse(
            content={"error": error_or_warning["error"]},
            status_code=error_or_warning["status_code"],
        )

    # We use the same context as for the visualisation page, but we point to a specific URL.
    # We construct the URL manually to bypass any existing query parameters (like ?teacher=...)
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

    async def cleanup_pdf(path: str):
        import os, asyncio
        await asyncio.sleep(60) # Wait for download to finish
        logger.debug(f"Suppression du pdf temporaire {path}")

        if os.path.exists(path):
            os.remove(path)

    background_tasks.add_task(cleanup_pdf, pdf_file_path)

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
    user,roles = require_roles(
        request,
        session,
        ["admin", "program_manager", "campus_manager", "facilitator"],
    )
    if user is None:
        return RedirectResponse(url="/")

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


    context = get_visualisation_context2(survey_id)
    context["user"] = user
    context["expanded"] = expanded

    # URL de retour = page qui a envoyé l'utilisateur ici (dashboard admin,
    # program_manager, etc.). Si le referer est la page elle-même (rechargement)
    # ou absent, on retombe sur l'accueil.
    referer = request.headers.get("referer", "")
    current_path = str(request.url)
    context["back_url"] = referer if referer and referer != current_path else "/"

    return templates.TemplateResponse(
        request=request, name="dashboard/visualisation.html", context=context
    )

# └───────────────────────────────────────────────────────────────────┘
