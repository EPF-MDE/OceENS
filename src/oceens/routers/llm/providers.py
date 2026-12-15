from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from requests.exceptions import RequestException
from oceens import llm_catalog
from oceens.core.database import SessionDep
from oceens.core.dependencies import logger, templates
from oceens.core.security import signed_in_user
from oceens.llm import (
    ERROR_AUTH,
    ERROR_QUOTA,
    LLMConfigError,
    has_api_key,
    list_models,
    ping_generation,
)

backend_router = APIRouter(tags=["Backend"], prefix="/backend")


@backend_router.get("/providers", response_class=HTMLResponse)
def backend_providers(request: Request, session: SessionDep):
    """Liste tous les fournisseurs LLM avec statut des clés.

    Affiche une table avec:
    - Les infos de chaque fournisseur (nom, type API, URL, etc)
    - Indicateur: clé d'env présente dans le système ou pas
    - Nombre de prompts qui utilisent ce fournisseur
    - Boutons Éditer/Supprimer (supprimer bloqué si prompts utilisent ce fournisseur)
    """
    user, roles = signed_in_user(request, session)
    if not user:
        return RedirectResponse(url="/")

    if "admin" not in roles:
        return RedirectResponse(url="/")

    provider_data = [
        {
            "provider": item.provider,
            "key_present": has_api_key(item.provider),
            "prompt_count": item.prompt_count,
        }
        for item in llm_catalog.list_providers(session)
    ]

    return templates.TemplateResponse(request, "backend/llm/providers.html", {
        "request": request,
        "providers": provider_data,
    })


@backend_router.get("/providers/new", response_class=HTMLResponse)
def backend_provider_new(request: Request, session: SessionDep):
    """Formulaire de création d'un nouveau fournisseur."""
    user, roles = signed_in_user(request, session)
    if not user:
        return RedirectResponse(url="/")

    if "admin" not in roles:
        return RedirectResponse(url="/")

    return templates.TemplateResponse(request, "backend/llm/provider_form.html", {
        "request": request,
        "provider": None,
    })


REFUSED_KEY_NAME = (
    "Nom de variable refusé : majuscules, chiffres et underscores uniquement, "
    "commençant par LLM_ ou finissant par _API_KEY"
)


def _refused_form(
    request: Request, provider, refusal: llm_catalog.CatalogError, name_taken: str
) -> HTMLResponse:
    errors = {"refused_key_name": REFUSED_KEY_NAME, "name_taken": name_taken}
    return templates.TemplateResponse(request, "backend/llm/provider_form.html", {
        "request": request,
        "provider": provider,
        "error": errors[refusal.reason],
    }, status_code=400)


@backend_router.post("/providers/create")
def create_provider(
    request: Request,
    session: SessionDep,
    name: str = Form(...),
    api_type: str = Form(...),
    base_url: str = Form(...),
    api_key_env: str = Form(...),
    default_model: str = Form(""),
    is_active: bool = Form(False),
):
    """Crée un nouveau fournisseur LLM après validation.

    Étapes:
    1. Vérifier que l'utilisateur est auth et admin
    2. Enregistrer, ou renvoyer le formulaire avec le texte du refus
    3. Rediriger vers la liste avec message de succès
    """
    user, roles = signed_in_user(request, session)
    if not user:
        return RedirectResponse(url="/")

    if "admin" not in roles:
        return RedirectResponse(url="/", status_code=403)

    try:
        llm_catalog.save_provider(
            session,
            name=name,
            api_type=api_type,
            base_url=base_url,
            api_key_env=api_key_env,
            default_model=default_model,
            is_active=is_active,
        )
    except llm_catalog.CatalogError as refusal:
        return _refused_form(request, None, refusal, f"Un fournisseur nommé '{name}' existe déjà")

    return RedirectResponse(url="/backend/providers?success=created", status_code=303)


@backend_router.get("/providers/{provider_id}/edit", response_class=HTMLResponse)
def backend_provider_edit(request: Request, provider_id: int, session: SessionDep):
    """Formulaire d'édition d'un fournisseur existant.

    Réutilise le même template que la création, mais en lui passant le
    fournisseur à modifier (le template bascule alors en mode édition).
    """
    user, roles = signed_in_user(request, session)
    if not user:
        return RedirectResponse(url="/")

    if "admin" not in roles:
        return RedirectResponse(url="/")

    try:
        provider = llm_catalog.get_provider(session, provider_id)
    except llm_catalog.CatalogError:
        return RedirectResponse(
            url="/backend/providers?error=introuvable", status_code=303
        )

    return templates.TemplateResponse(request, "backend/llm/provider_form.html", {
        "request": request,
        "provider": provider,
    })


@backend_router.post("/providers/{provider_id}/update")
def update_provider(
    request: Request,
    provider_id: int,
    session: SessionDep,
    name: str = Form(...),
    api_type: str = Form(...),
    base_url: str = Form(...),
    api_key_env: str = Form(...),
    default_model: str = Form(""),
    is_active: bool = Form(False),
):
    """Met à jour un fournisseur LLM existant après validation.

    Étapes:
    1. Vérifier que l'utilisateur est auth et admin
    2. Charger le fournisseur à modifier
    3. Enregistrer, ou renvoyer le formulaire avec le texte du refus
    4. Rediriger vers la liste avec message de succès
    """
    user, roles = signed_in_user(request, session)
    if not user:
        return RedirectResponse(url="/")

    if "admin" not in roles:
        return RedirectResponse(url="/", status_code=403)

    try:
        provider = llm_catalog.get_provider(session, provider_id)
    except llm_catalog.CatalogError:
        return RedirectResponse(
            url="/backend/providers?error=introuvable", status_code=303
        )

    try:
        llm_catalog.save_provider(
            session,
            provider_id=provider_id,
            name=name,
            api_type=api_type,
            base_url=base_url,
            api_key_env=api_key_env,
            default_model=default_model,
            is_active=is_active,
        )
    except llm_catalog.CatalogError as refusal:
        return _refused_form(request, provider, refusal, f"Un autre fournisseur nommé '{name}' existe déjà")

    return RedirectResponse(url="/backend/providers?success=updated", status_code=303)


@backend_router.post("/providers/{provider_id}/delete")
def delete_provider(request: Request, provider_id: int, session: SessionDep):
    """Supprime un fournisseur, sauf s'il est référencé par un prompt (409).

    Même principe de verrou que pour les prompts utilisés par des synthèses :
    on refuse la suppression tant qu'au moins un prompt pointe sur ce
    fournisseur, pour ne pas casser la configuration de ces prompts.
    """
    user, roles = signed_in_user(request, session)
    if not user:
        return RedirectResponse(url="/")

    if "admin" not in roles:
        return RedirectResponse(url="/", status_code=403)

    try:
        llm_catalog.delete_provider(session, provider_id)
    except llm_catalog.CatalogError as refusal:
        error = "introuvable" if refusal.reason == "unknown_provider" else "utilise_par_prompt"
        return RedirectResponse(url=f"/backend/providers?error={error}", status_code=303)

    return RedirectResponse(url="/backend/providers?success=deleted", status_code=303)


@backend_router.get("/providers/{provider_id}/test")
def test_provider(request: Request, provider_id: int, session: SessionDep):
    """Teste un fournisseur : liste ses modèles, puis vérifie qu'il peut générer.

    Appelé en fetch depuis la liste. Deux étapes, car lister les modèles ne
    prouve rien sur la facturation : chez OpenAI comme chez Anthropic, GET
    /v1/models répond encore parfaitement avec un solde à zéro. On enchaîne donc
    sur un ping de génération d'un token, seul moyen de voir un crédit épuisé
    avant que le daemon ne le découvre en pleine campagne de synthèses.

    Renvoie {"ok": true, "count": N} si tout répond, {"ok": false, "error": ...}
    sinon. Les causes de configuration (clé, URL, exception) restent génériques
    côté navigateur et détaillées dans les logs ; le crédit épuisé, lui, est
    annoncé explicitement — c'est justement l'information dont l'administrateur
    a besoin, et elle ne révèle aucun secret.
    """
    user, roles = signed_in_user(request, session)
    if not user:
        return JSONResponse({"ok": False, "error": "Non authentifié."}, status_code=401)

    if "admin" not in roles:
        return JSONResponse({"ok": False, "error": "Accès refusé."}, status_code=403)

    try:
        provider = llm_catalog.get_provider(session, provider_id)
    except llm_catalog.CatalogError:
        return JSONResponse({"ok": False, "error": "Fournisseur introuvable."}, status_code=404)

    try:
        models = list_models(provider)
    except LLMConfigError as error:
        logger.warning("Test fournisseur %s : config invalide : %s", provider.name, error)
        return JSONResponse(
            {"ok": False, "error": "Configuration invalide (voir les logs serveur)."}
        )
    except RequestException as error:
        logger.warning("Test fournisseur %s : serveur injoignable : %s", provider.name, error)
        return JSONResponse(
            {"ok": False, "error": "Serveur injoignable (voir les logs serveur)."}
        )
    except Exception:
        logger.exception("Test fournisseur %s : erreur inattendue", provider.name)
        return JSONResponse(
            {"ok": False, "error": "Erreur inattendue (voir les logs serveur)."}
        )

    model = provider.default_model or (models[0] if models else None)
    if not model:
        return JSONResponse({
            "ok": True,
            "count": 0,
            "warning": "Connecté, mais aucun modèle à tester : crédit non vérifié.",
        })

    try:
        ok, kind, message = ping_generation(provider, model)
    except LLMConfigError as error:
        logger.warning("Ping fournisseur %s : config invalide : %s", provider.name, error)
        return JSONResponse(
            {"ok": False, "error": "Configuration invalide (voir les logs serveur)."}
        )
    except RequestException as error:
        logger.warning("Ping fournisseur %s : serveur injoignable : %s", provider.name, error)
        return JSONResponse(
            {"ok": False, "error": "Serveur injoignable (voir les logs serveur)."}
        )
    except Exception:
        logger.exception("Ping fournisseur %s : erreur inattendue", provider.name)
        return JSONResponse(
            {"ok": False, "error": "Erreur inattendue (voir les logs serveur)."}
        )

    if not ok:
        logger.warning("Ping fournisseur %s (%s) : %s", provider.name, kind, message)
        client_error = (
            "Clé d'API refusée par le fournisseur (voir les logs serveur)."
            if kind == ERROR_AUTH
            else message
        )
        return JSONResponse({"ok": False, "kind": kind, "error": client_error})

    return JSONResponse({"ok": True, "count": len(models), "model": model})
