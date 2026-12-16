from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from oceens.core.database import SessionDep
from oceens.core.dependencies import templates
from oceens.core.security import (
    admin_only,
    check_role,
    check_survey_access_and_status,
    get_role_scopes,
    redirect_home,
    signed_in_user,
)
from oceens.models import Survey
from oceens.services.llm_costs import format_cost, global_cost, survey_cost

backend_router = APIRouter(
    tags=["Backend"], prefix="/backend", dependencies=[admin_only(redirect_home)]
)
api_router = APIRouter(tags=["API"], prefix="/api")


@backend_router.get("/llm/costs", response_class=HTMLResponse)
def backend_costs(request: Request, session: SessionDep):
    """Coût global de toutes les synthèses, avec le détail par sondage."""
    total, per_survey, labels = global_cost(session)

    surveys = sorted(
        (
            {
                "survey_id": survey_id,
                "survey": labels.get(survey_id),
                "report": report,
                "cost_label": format_cost(report["cost_min"], report["cost_max"]),
            }
            for survey_id, report in per_survey.items()
        ),
        key=lambda item: item["report"]["cost_max"],
        reverse=True,
    )

    models = sorted(
        (
            {
                "model": model,
                **entry,
                "cost_label": format_cost(entry["cost_min"], entry["cost_max"]),
            }
            for model, entry in total["models"].items()
        ),
        key=lambda item: item["cost_max"],
        reverse=True,
    )

    return templates.TemplateResponse(request, "backend/llm/costs.html", {
        "request": request,
        "total": total,
        "total_label": format_cost(total["cost_min"], total["cost_max"]),
        "surveys": surveys,
        "models": models,
    })


@api_router.get("/surveys/{survey_id}/cost")
def api_survey_cost(request: Request, survey_id: int, session: SessionDep):
    """Coût des synthèses d'un sondage, en JSON.

    Appelé en fetch depuis le bouton de la ligne de sondage. Renvoie aussi le
    nombre de synthèses non chiffrables, pour que l'interface puisse dire que
    le total est partiel plutôt que de le présenter comme complet.
    """
    user, roles = signed_in_user(request, session)
    if not user:
        return JSONResponse({"ok": False, "error": "Non authentifié."}, status_code=401)
    if not check_role(roles, ["admin", "program_manager", "facilitator"]):
        return JSONResponse({"ok": False, "error": "Accès refusé."}, status_code=403)

    if not session.get(Survey, survey_id):
        return JSONResponse(
            {"ok": False, "error": "Sondage introuvable."}, status_code=404
        )

    survey, refusal, _, _ = check_survey_access_and_status(
        session, survey_id, roles, get_role_scopes(roles, "program_manager")
    )
    if not survey:
        return JSONResponse(
            {"ok": False, "error": refusal["error"]}, status_code=refusal["status_code"]
        )

    report = survey_cost(session, survey_id)

    return JSONResponse({
        "ok": True,
        "cost_label": format_cost(report["cost_min"], report["cost_max"]),
        "cost_min": report["cost_min"],
        "cost_max": report["cost_max"],
        "input_tokens": report["input_tokens"],
        "output_tokens": report["output_tokens"],
        "summaries_total": report["summaries_total"],
        "summaries_priced": report["summaries_priced"],
        "summaries_unpriced": report["summaries_unpriced"],
        "models": sorted(report["models"].keys()),
    })
