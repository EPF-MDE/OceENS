"""Administration des prompts LLM."""

from typing import Optional
from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from oceens import llm_catalog
from oceens.core.database import SessionDep
from oceens.core.dependencies import templates
from oceens.core.security import signed_in_user

# Deux routeurs : /api pour les mutations (form/fetch), /backend pour les pages
api_router = APIRouter(tags=["API"], prefix="/api")
backend_router = APIRouter(tags=["Backend"], prefix="/backend")

# NB : chaque route ci-dessous répète le même contrôle d'accès admin :
#   1. signed_in_user → connecté, et avec quels rôles ?
#   2. l'utilisateur est-il "admin" ?
#   3. sinon redirection vers l'accueil.

# Le texte de chaque refus du paquet llm_catalog, pour les pages et les formulaires.
_REFUSALS = {
    "unknown_prompt": "Prompt+introuvable.",
    "prompt_in_use": "Ce+prompt+est+utilisé+par+des+synthèses+existantes+et+ne+peut+pas+être+modifié.",
}


def _refused(refusal: llm_catalog.CatalogError, status_code: int = 303) -> RedirectResponse:
    return RedirectResponse(
        url=f"/backend/prompts?error={_REFUSALS[refusal.reason]}", status_code=status_code
    )


def _active_providers(session) -> list:
    """Fournisseurs actifs proposés dans le <select> du formulaire."""
    return [item.provider for item in llm_catalog.list_providers(session, active_only=True)]


# ┌─ Pages : Gestion des prompts (admin only) ──────────────────────────┐
@backend_router.get("/prompts", response_class=HTMLResponse)
def backend_prompts(request: Request, session: SessionDep):
    """Page listant tous les prompts + les sondages qui les utilisent."""
    user, roles = signed_in_user(request, session)
    if not user:
        return RedirectResponse(url="/")

    if "admin" not in roles:
        return RedirectResponse(url="/")

    prompts = llm_catalog.list_prompts(session)

    return templates.TemplateResponse(
        request=request,
        name="backend/prompts.html",
        context={
            "user": user,
            "prompts": [item.prompt for item in prompts],
            # Sert à afficher où le prompt est utilisé et à bloquer sa modification
            "prompt_surveys": {item.prompt.prompt_id: item.surveys for item in prompts if item.surveys},
            "success": request.query_params.get("success"),
            "error": request.query_params.get("error"),
        },
    )


@backend_router.get("/prompts/new", response_class=HTMLResponse)
def backend_prompt_new(request: Request, session: SessionDep):
    """Affiche le formulaire de création d'un prompt (prompt=None)."""
    user, roles = signed_in_user(request, session)
    if not user:
        return RedirectResponse(url="/")

    if "admin" not in roles:
        return RedirectResponse(url="/")

    return templates.TemplateResponse(
        request=request,
        name="backend/prompt_form.html",
        context={"user": user, "prompt": None, "providers": _active_providers(session)},
    )


@backend_router.get("/prompts/{prompt_id}/edit", response_class=HTMLResponse)
def backend_prompt_edit(request: Request, prompt_id: int, session: SessionDep):
    """Affiche le formulaire d'édition d'un prompt, sauf s'il est déjà utilisé.

    Un prompt référencé par des synthèses existantes est verrouillé : le
    modifier changerait le sens des synthèses déjà générées.
    """
    user, roles = signed_in_user(request, session)
    if not user:
        return RedirectResponse(url="/")

    if "admin" not in roles:
        return RedirectResponse(url="/")

    try:
        prompt = llm_catalog.get_prompt(session, prompt_id)
    except llm_catalog.CatalogError as refusal:
        return _refused(refusal)

    return templates.TemplateResponse(
        request=request,
        name="backend/prompt_form.html",
        context={"user": user, "prompt": prompt, "providers": _active_providers(session)},
    )

# └────────────────────────────────────────────────────────────────────┘


def _parse_provider_id(raw: Optional[str]) -> Optional[int]:
    """Convertit la valeur du <select> fournisseur en int ou None.

    Le formulaire envoie "" pour l'option « Par défaut » : on la traduit en
    None (repli sur le fournisseur par défaut côté daemon).
    """
    if not raw or not raw.strip():
        return None
    try:
        return int(raw)
    except ValueError:
        return None


# ┌─ API : CRUD Prompts via formulaires HTML (admin only) ──────────────┐
@api_router.post("/prompts")
def create_prompt(
    request: Request,
    session: SessionDep,
    description: Optional[str] = Form(None),
    model: Optional[str] = Form(None),
    prompt_text: Optional[str] = Form(None),
    provider_id: Optional[str] = Form(None),
):
    """Crée un prompt depuis le formulaire, puis redirige vers la liste."""
    user, roles = signed_in_user(request, session)
    if not user:
        return RedirectResponse(url="/", status_code=303)

    if "admin" not in roles:
        return RedirectResponse(url="/", status_code=303)

    try:
        llm_catalog.save_prompt(
            session,
            description=description,
            model=model,
            prompt_text=prompt_text,
            provider_id=_parse_provider_id(provider_id),
        )
    except Exception:
        return RedirectResponse(
            url=f"/backend/prompts/new?error=Erreur+lors+de+la+création.",
            status_code=303,
        )

    return RedirectResponse(url="/backend/prompts?success=Prompt+créé.", status_code=303)


@api_router.put("/prompts/{prompt_id}")
def update_prompt(
    request: Request,
    prompt_id: int,
    session: SessionDep,
    description: Optional[str] = Form(None),
    model: Optional[str] = Form(None),
    prompt_text: Optional[str] = Form(None),
    provider_id: Optional[str] = Form(None),
):
    """Met à jour un prompt, sauf s'il est déjà référencé par une synthèse (409)."""
    user, roles = signed_in_user(request, session)
    if not user:
        return RedirectResponse(url="/", status_code=303)

    if "admin" not in roles:
        return RedirectResponse(url="/", status_code=303)

    try:
        llm_catalog.save_prompt(
            session,
            prompt_id=prompt_id,
            description=description,
            model=model,
            prompt_text=prompt_text,
            provider_id=_parse_provider_id(provider_id),
        )
    except llm_catalog.CatalogError as refusal:
        return _refused(refusal, 409 if refusal.reason == "prompt_in_use" else 303)
    except Exception:
        return RedirectResponse(
            url=f"/backend/prompts/{prompt_id}/edit?error=Erreur+lors+de+la+mise+à+jour.",
            status_code=303,
        )

    return RedirectResponse(url="/backend/prompts?success=Prompt+modifié.", status_code=303)


@api_router.delete("/prompts/{prompt_id}")
def delete_prompt(request: Request, prompt_id: int, session: SessionDep):
    """Supprime un prompt, sauf s'il est référencé par une synthèse (409)."""
    user, roles = signed_in_user(request, session)
    if not user:
        return JSONResponse({"error": "Non authentifié."}, status_code=401)

    if "admin" not in roles:
        return JSONResponse({"error": "Accès refusé."}, status_code=403)

    try:
        llm_catalog.delete_prompt(session, prompt_id)
    except llm_catalog.CatalogError as refusal:
        if refusal.reason == "unknown_prompt":
            return JSONResponse({"error": "Prompt introuvable."}, status_code=404)
        return JSONResponse(
            {"error": "Ce prompt est utilisé par des synthèses existantes et ne peut pas être supprimé."},
            status_code=409,
        )
    except Exception:
        return JSONResponse({"error": "Erreur lors de la suppression."}, status_code=500)

    return JSONResponse({"ok": True})

# └────────────────────────────────────────────────────────────────────┘
