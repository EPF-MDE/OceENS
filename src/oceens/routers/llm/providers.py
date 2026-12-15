"""Administration des fournisseurs LLM."""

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
    """Liste tous les fournisseurs LLM avec statut des clÃ©s.

    Affiche une table avec:
    - Les infos de chaque fournisseur (nom, type API, URL, etc)
    - Indicateur: clÃ© d'env prÃ©sente dans le systÃ¨me ou pas
    - Nombre de prompts qui utilisent ce fournisseur
    - Boutons Ã‰diter/Supprimer (supprimer bloquÃ© si prompts utilisent ce fournisseur)
    """
    # 1. VÃ©rifier que l'utilisateur est connectÃ©
    user, roles = signed_in_user(request, session)
    if not user:
        return RedirectResponse(url="/")

    # 2. VÃ©rifier que c'est un admin - sinon le rediriger
    if "admin" not in roles:
        return RedirectResponse(url="/")

    # 3. Chaque fournisseur, avec ce que la page affiche en plus
    provider_data = [
        {
            "provider": item.provider,
            "key_present": has_api_key(item.provider),
            "prompt_count": item.prompt_count,
        }
        for item in llm_catalog.list_providers(session)
    ]

    # 4. Renvoyer le template HTML avec les donnÃ©es
    return templates.TemplateResponse(request, "backend/llm/providers.html", {
        "request": request,
        "providers": provider_data,
    })


@backend_router.get("/providers/new", response_class=HTMLResponse)
def backend_provider_new(request: Request, session: SessionDep):
    """Formulaire de crÃ©ation d'un nouveau fournisseur."""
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
    """Le formulaire, avec le texte du refus (400)."""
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
    name: str = Form(...),  # LibellÃ© du fournisseur (ex: "OpenAI")
    api_type: str = Form(...),  # Type: "ollama", "openai", ou "anthropic"
    base_url: str = Form(...),  # URL racine (ex: https://api.openai.com)
    api_key_env: str = Form(...),  # Nom var env (ex: OPENAI_API_KEY)
    default_model: str = Form(""),  # ModÃ¨le par dÃ©faut (optionnel)
    is_active: bool = Form(False),  # Fournisseur actif ou pas?
):
    """CrÃ©e un nouveau fournisseur LLM aprÃ¨s validation.

    Ã‰tapes:
    1. VÃ©rifier que l'utilisateur est auth et admin
    2. Enregistrer, ou renvoyer le formulaire avec le texte du refus
    3. Rediriger vers la liste avec message de succÃ¨s
    """
    # 1. AUTHENTIFICATION
    user, roles = signed_in_user(request, session)
    if not user:
        return RedirectResponse(url="/")

    # VÃ©rifier admin - sinon refuser avec 403 (Forbidden)
    if "admin" not in roles:
        return RedirectResponse(url="/", status_code=403)

    # 2. VALIDATION ET ENREGISTREMENT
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
        return _refused_form(request, None, refusal, f"Un fournisseur nommÃ© '{name}' existe dÃ©jÃ ")

    # 3. REDIRECTION
    # Redirection 303 (See Other) vers la liste avec paramÃ¨tre de succÃ¨s
    # Le paramÃ¨tre ?success=created permet au template d'afficher un message
    return RedirectResponse(url="/backend/providers?success=created", status_code=303)


@backend_router.get("/providers/{provider_id}/edit", response_class=HTMLResponse)
def backend_provider_edit(request: Request, provider_id: int, session: SessionDep):
    """Formulaire d'Ã©dition d'un fournisseur existant.

    RÃ©utilise le mÃªme template que la crÃ©ation, mais en lui passant le
    fournisseur Ã  modifier (le template bascule alors en mode Ã©dition).
    """
    # 1. AUTHENTIFICATION + contrÃ´le admin
    user, roles = signed_in_user(request, session)
    if not user:
        return RedirectResponse(url="/")

    if "admin" not in roles:
        return RedirectResponse(url="/")

    # 2. Charger le fournisseur ; introuvable â†’ retour Ã  la liste avec erreur
    try:
        provider = llm_catalog.get_provider(session, provider_id)
    except llm_catalog.CatalogError:
        return RedirectResponse(
            url="/backend/providers?error=introuvable", status_code=303
        )

    # 3. Afficher le formulaire prÃ©-rempli avec le fournisseur
    return templates.TemplateResponse(request, "backend/llm/provider_form.html", {
        "request": request,
        "provider": provider,
    })


@backend_router.post("/providers/{provider_id}/update")
def update_provider(
    request: Request,
    provider_id: int,
    session: SessionDep,
    name: str = Form(...),  # LibellÃ© du fournisseur (ex: "OpenAI")
    api_type: str = Form(...),  # Type: "ollama", "openai", ou "anthropic"
    base_url: str = Form(...),  # URL racine (ex: https://api.openai.com)
    api_key_env: str = Form(...),  # Nom var env (ex: OPENAI_API_KEY)
    default_model: str = Form(""),  # ModÃ¨le par dÃ©faut (optionnel)
    is_active: bool = Form(False),  # Fournisseur actif ou pas?
):
    """Met Ã  jour un fournisseur LLM existant aprÃ¨s validation.

    Ã‰tapes:
    1. VÃ©rifier que l'utilisateur est auth et admin
    2. Charger le fournisseur Ã  modifier
    3. Enregistrer, ou renvoyer le formulaire avec le texte du refus
    4. Rediriger vers la liste avec message de succÃ¨s
    """
    # 1. AUTHENTIFICATION
    user, roles = signed_in_user(request, session)
    if not user:
        return RedirectResponse(url="/")

    # VÃ©rifier admin - sinon refuser avec 403 (Forbidden)
    if "admin" not in roles:
        return RedirectResponse(url="/", status_code=403)

    # 2. Charger le fournisseur Ã  modifier
    try:
        provider = llm_catalog.get_provider(session, provider_id)
    except llm_catalog.CatalogError:
        return RedirectResponse(
            url="/backend/providers?error=introuvable", status_code=303
        )

    # 3. VALIDATION ET ENREGISTREMENT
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
        return _refused_form(request, provider, refusal, f"Un autre fournisseur nommÃ© '{name}' existe dÃ©jÃ ")

    # 4. REDIRECTION vers la liste avec message de succÃ¨s
    return RedirectResponse(url="/backend/providers?success=updated", status_code=303)


@backend_router.post("/providers/{provider_id}/delete")
def delete_provider(request: Request, provider_id: int, session: SessionDep):
    """Supprime un fournisseur, sauf s'il est rÃ©fÃ©rencÃ© par un prompt (409).

    MÃªme principe de verrou que pour les prompts utilisÃ©s par des synthÃ¨ses :
    on refuse la suppression tant qu'au moins un prompt pointe sur ce
    fournisseur, pour ne pas casser la configuration de ces prompts.
    """
    # 1. AUTHENTIFICATION + contrÃ´le admin
    user, roles = signed_in_user(request, session)
    if not user:
        return RedirectResponse(url="/")

    if "admin" not in roles:
        return RedirectResponse(url="/", status_code=403)

    # 2. SUPPRESSION
    try:
        llm_catalog.delete_provider(session, provider_id)
    except llm_catalog.CatalogError as refusal:
        error = "introuvable" if refusal.reason == "unknown_provider" else "utilise_par_prompt"
        return RedirectResponse(url=f"/backend/providers?error={error}", status_code=303)

    # 3. REDIRECTION vers la liste avec message de succÃ¨s
    return RedirectResponse(url="/backend/providers?success=deleted", status_code=303)


@backend_router.get("/providers/{provider_id}/test")
def test_provider(request: Request, provider_id: int, session: SessionDep):
    """Teste un fournisseur : liste ses modÃ¨les, puis vÃ©rifie qu'il peut gÃ©nÃ©rer.

    AppelÃ© en fetch depuis la liste. Deux Ã©tapes, car lister les modÃ¨les ne
    prouve rien sur la facturation : chez OpenAI comme chez Anthropic, GET
    /v1/models rÃ©pond encore parfaitement avec un solde Ã  zÃ©ro. On enchaÃ®ne donc
    sur un ping de gÃ©nÃ©ration d'un token, seul moyen de voir un crÃ©dit Ã©puisÃ©
    avant que le daemon ne le dÃ©couvre en pleine campagne de synthÃ¨ses.

    Renvoie {"ok": true, "count": N} si tout rÃ©pond, {"ok": false, "error": ...}
    sinon. Les causes de configuration (clÃ©, URL, exception) restent gÃ©nÃ©riques
    cÃ´tÃ© navigateur et dÃ©taillÃ©es dans les logs ; le crÃ©dit Ã©puisÃ©, lui, est
    annoncÃ© explicitement â€” c'est justement l'information dont l'administrateur
    a besoin, et elle ne rÃ©vÃ¨le aucun secret.
    """
    # 1. AUTHENTIFICATION + contrÃ´le admin
    user, roles = signed_in_user(request, session)
    if not user:
        return JSONResponse({"ok": False, "error": "Non authentifiÃ©."}, status_code=401)

    if "admin" not in roles:
        return JSONResponse({"ok": False, "error": "AccÃ¨s refusÃ©."}, status_code=403)

    # 2. Charger le fournisseur
    try:
        provider = llm_catalog.get_provider(session, provider_id)
    except llm_catalog.CatalogError:
        return JSONResponse({"ok": False, "error": "Fournisseur introuvable."}, status_code=404)

    # 3. Tenter de lister les modÃ¨les (test de connexion en lecture)
    try:
        models = list_models(provider)
    except LLMConfigError as error:
        # Mauvaise config (clÃ© absente/non autorisÃ©e, type d'API inconnu)
        logger.warning("Test fournisseur %s : config invalide : %s", provider.name, error)
        return JSONResponse(
            {"ok": False, "error": "Configuration invalide (voir les logs serveur)."}
        )
    except RequestException as error:
        # Serveur injoignable, timeout, rÃ©ponse HTTP en erreur
        logger.warning("Test fournisseur %s : serveur injoignable : %s", provider.name, error)
        return JSONResponse(
            {"ok": False, "error": "Serveur injoignable (voir les logs serveur)."}
        )
    except Exception:
        # Filet de sÃ©curitÃ© : rien ne doit fuiter vers le navigateur
        logger.exception("Test fournisseur %s : erreur inattendue", provider.name)
        return JSONResponse(
            {"ok": False, "error": "Erreur inattendue (voir les logs serveur)."}
        )

    # 4. Le fournisseur rÃ©pond. Reste Ã  savoir s'il accepte de gÃ©nÃ©rer : on
    #    ping le modÃ¨le par dÃ©faut, ou Ã  dÃ©faut le premier modÃ¨le exposÃ©.
    model = provider.default_model or (models[0] if models else None)
    if not model:
        return JSONResponse({
            "ok": True,
            "count": 0,
            "warning": "ConnectÃ©, mais aucun modÃ¨le Ã  tester : crÃ©dit non vÃ©rifiÃ©.",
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
        # Une clÃ© refusÃ©e est un problÃ¨me de configuration : le message du
        # fournisseur peut citer la clÃ© envoyÃ©e, il reste donc dans les logs.
        # Les autres cas (crÃ©dit, dÃ©bit, modÃ¨le, panne) ne rÃ©vÃ¨lent rien et
        # gagnent Ã  Ãªtre affichÃ©s tels quels. `kind` permet au navigateur de
        # distinguer le crÃ©dit Ã©puisÃ©, bloquant, d'un dÃ©bit passager.
        client_error = (
            "ClÃ© d'API refusÃ©e par le fournisseur (voir les logs serveur)."
            if kind == ERROR_AUTH
            else message
        )
        return JSONResponse({"ok": False, "kind": kind, "error": client_error})

    # 5. SuccÃ¨s complet : la connexion rÃ©pond et le compte peut gÃ©nÃ©rer.
    return JSONResponse({"ok": True, "count": len(models), "model": model})
