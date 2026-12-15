"""=============================================================================
Gestion de l'authentification avec Microsoft Entra ID (Azure AD)
=============================================================================

Ce module gère tout le flux OAuth 2.0 / OpenID Connect avec Microsoft :

1. /login
   - Génère une URL d'authentification Microsoft
   - L'utilisateur sera redirigé vers Microsoft pour se connecter

2. /auth/callback
   - Microsoft redirige l'utilisateur avec un code d'authentification
   - On échange ce code contre un token d'accès
   - On récupère les infos utilisateur du Microsoft Graph
   - On stocke l'utilisateur en session

3. /logout
   - Efface la session de l'utilisateur
   - Redirige vers Microsoft pour se déconnecter proprement

Flux typique :
Utilisateur → /login → Microsoft Login → /auth/callback → Dashboard

Connexion de développement (`AUTH_MODE=dev`) :
Aucun fournisseur d'identité : `GET /dev/login` affiche une page listant les
utilisateurs par rôle, et `POST /dev/login` (champs `email`, `name`
optionnel, `key`) connecte directement en tant que l'utilisateur choisi.
`/login` redirige vers `/dev/login`, `/auth/callback` n'existe pas et
`/logout` se contente d'effacer la session. Ne jamais utiliser en production.
"""

from sqlmodel import select, func
from oceens.models import (
    User,
    Role,
)
from dotenv import load_dotenv

from dataclasses import dataclass, field
import hmac
import secrets
import uuid
import requests
import msal
from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from oceens.core.database import SessionDep, get_or_create_user
from oceens.core.dependencies import templates
import logging

import os
import sys
import time
load_dotenv()

logger = logging.getLogger("uvicorn")


@dataclass(frozen=True)
class SignInSettings:
    """Tout ce que la connexion lit dans l'environnement, une fois, à l'import.

    Les secrets sont hors du `repr`, pour ne jamais finir dans un log.
    """

    # "entra" (défaut) : Microsoft Entra ID ; "dev" : connexion de développement
    mode: str
    # Clé optionnelle exigée par POST /dev/login
    dev_login_key: str | None = field(repr=False)
    # Domaines admis à la connexion
    allowed_domains: tuple[str, ...]
    # Domaines admis pour un mail saisi dans l'application (compte, étudiants)
    account_domains: frozenset[str]
    entra_client_id: str | None
    entra_client_secret: str | None = field(repr=False)
    entra_tenant_id: str | None
    # URL où Microsoft redirige après authentification
    redirect_uri: str
    # Clé de signature des cookies de session
    secret_key: str = field(repr=False)

    @property
    def is_dev(self) -> bool:
        return self.mode == "dev"

    @property
    def https_only(self) -> bool:
        """En mode dev, le cookie de session doit passer en http://localhost."""
        return not self.is_dev

    @property
    def entra_authority(self) -> str:
        return f"https://login.microsoftonline.com/{self.entra_tenant_id}"


def _read_sign_in_settings() -> SignInSettings:
    """Lit et contrôle les réglages ; sort avec le code 1 si l'un d'eux manque.

    Ce que chaque mode exige :
    - entra : ENTRA_CLIENT_ID, ENTRA_CLIENT_SECRET, ENTRA_TENANT_ID, SECRET_KEY ;
    - dev : rien. ALLOWED_DOMAINS vaut alors epf.fr,epfedu.fr, et SECRET_KEY
      est tirée au hasard.

    Pour un mail saisi dans l'application, ALLOWED_DOMAINS absente vaut
    epf.fr,epfedu.fr dans les deux modes ; présente mais vide, elle n'admet rien.
    """
    mode = os.environ.get("AUTH_MODE", "entra").strip().lower() or "entra"
    if mode not in ("entra", "dev"):
        logger.critical(f"INVALID AUTH_MODE {mode!r}: expected 'entra' or 'dev'")
        sys.exit(1)
    is_dev = mode == "dev"

    dev_login_key = os.environ.get("DEV_LOGIN_KEY") or None
    if is_dev:
        logger.warning(
            "AUTH_MODE=dev: connexion de développement active, NE PAS UTILISER EN PRODUCTION "
            f"(DEV_LOGIN_KEY {'définie' if dev_login_key else 'non définie : connexion ouverte'})"
        )
    elif dev_login_key:
        logger.warning("DEV_LOGIN_KEY est ignorée car AUTH_MODE=entra")

    client_id = os.environ.get("ENTRA_CLIENT_ID")
    client_secret = os.environ.get("ENTRA_CLIENT_SECRET")
    tenant_id = os.environ.get("ENTRA_TENANT_ID")
    if not is_dev and not all((client_id, client_secret, tenant_id)):
        logger.critical("MISSING ENTRA INFO. Please check .env")
        sys.exit(1)

    # Sans clé, un cookie forgé suffirait pour se connecter en tant que n'importe qui.
    secret_key = os.environ.get("SECRET_KEY", "").strip()
    if not secret_key:
        if not is_dev:
            logger.critical("MISSING SECRET_KEY. Required with AUTH_MODE=entra, please check .env")
            sys.exit(1)
        secret_key = secrets.token_urlsafe(32)
        logger.warning("SECRET_KEY non définie : clé de session aléatoire, les sessions seront perdues au redémarrage")

    allowed_domains = os.environ.get("ALLOWED_DOMAINS") or ("epf.fr,epfedu.fr" if is_dev else "")
    account_domains = os.environ.get("ALLOWED_DOMAINS", "epf.fr,epfedu.fr")

    return SignInSettings(
        mode=mode,
        dev_login_key=dev_login_key,
        allowed_domains=tuple(allowed_domains.split(",")),
        account_domains=frozenset(
            domain.strip().casefold() for domain in account_domains.split(",") if domain.strip()
        ),
        entra_client_id=client_id,
        entra_client_secret=client_secret,
        entra_tenant_id=tenant_id,
        redirect_uri=os.environ.get("REDIRECT_URI", "https://localhost/auth/callback"),
        secret_key=secret_key,
    )


sign_in_settings = _read_sign_in_settings()
AUTH_MODE = sign_in_settings.mode

# Exposés à tous les templates (bandeau du mode dev dans le header partagé)
templates.env.globals["auth_mode"] = sign_in_settings.mode
templates.env.globals["dev_login_key_set"] = bool(sign_in_settings.dev_login_key)

# Droits demandés à l'utilisateur (accès au profil basique)
SCOPES = ["User.Read"]

# Un seul des deux routeurs est exposé (`router`, en bas du module)
entra_router = APIRouter()
dev_router = APIRouter()

# Durée sans requête après laquelle il faut se reconnecter (issue #102).
SESSION_IDLE_SECONDS = 6 * 60 * 60

# Sessions déconnectées : leur identifiant, et quand l'oublier. En mémoire, donc
# propre à ce processus et perdu au redémarrage.
_ended_sessions: dict[str, float] = {}

# ┌─ Stockage en mémoire (fallback pour développement local) ──────────────────┐
# En production (vrai certificat SSL), les cookies de session Starlette fonctionnent
# bien et ces structures ne sont jamais utilisées.
# En développement local (certificat auto-signé), les sessions sont vides,
# donc on les stocke temporairement en mémoire comme fallback.
_pending_states: set = set()
# Stockage temporaire des "states" en attente de confirmation
_user_sessions: dict = {}
# Stockage temporaire des sessions utilisateur : session_token → user dict
# └───────────────────────────────────────────────────────────────────────────┘


def start_session(session: dict, name: str | None, email: str) -> None:
    """Connecte l'utilisateur, sous un identifiant de session tiré au hasard."""
    session["id"] = secrets.token_urlsafe(16)
    session["user"] = {"name": name, "email": email}


def end_session(session: dict) -> None:
    """Vide la session et retient son identifiant.

    Le cookie est renouvelé à chaque requête : sans cela, une réponse arrivée
    après la déconnexion, ou une copie du cookie, reconnecterait l'utilisateur.
    """
    now = time.monotonic()
    for session_id, forget_after in list(_ended_sessions.items()):
        if forget_after < now:
            del _ended_sessions[session_id]
    if session_id := session.get("id"):
        _ended_sessions[session_id] = now + SESSION_IDLE_SECONDS
    session.clear()


def is_ended(session: dict) -> bool:
    return session.get("id") in _ended_sessions


def _build_msal_app():
    """
    Crée et retourne une instance MSAL (Microsoft Authentication Library)

    MSAL gère tout le flux OAuth 2.0 :
    - Génération d'URL d'authentification
    - Échange du code contre un token
    - Stockage et renouvellement des tokens
    """
    return msal.ConfidentialClientApplication(
        sign_in_settings.entra_client_id,
        authority=sign_in_settings.entra_authority,
        client_credential=sign_in_settings.entra_client_secret,  # Authentification de l'application
    )


def _is_email_allowed(email: str) -> bool:
    """Vérifie que l'email appartient à un domaine autorisé"""
    if not email:
        return False
    domain = email.split("@")[1].lower()
    return domain in [d.lower().strip() for d in sign_in_settings.allowed_domains if d]


# ┌─ Route 1/3 : Initier la connexion ────────────────────────────────────────┐


@entra_router.get("/login")
async def login(request: Request):
    """
    Initié le flux de connexion OAuth 2.0 avec Microsoft

    Mécanisme de sécurité (CSRF Protection) :
    - Génère un "state" aléatoire et unique (UUID)
    - Le stocke en session
    - Le transmet à Microsoft
    - Microsoft le renvoie inchangé
    - On vérifie qu'il correspond

    Flux :
    1. Générer state aléatoire
    2. Stocker state en session
    3. Construire URL de connexion Microsoft
    4. Rediriger l'utilisateur vers Microsoft
    """
    # Génère un identifiant unique pour cette tentative de connexion
    state = str(uuid.uuid4())

    # Stocke le state en session Starlette (fonctionne en production)
    request.session["auth_state"] = state
    # _pending_states.add(state)  # Optionnel : fallback pour dev

    # Construit l'URL de redirection vers Microsoft Login
    auth_url = _build_msal_app().get_authorization_request_url(
        scopes=SCOPES,  # Droits demandés
        state=state,  # Code de sécurité CSRF
        redirect_uri=sign_in_settings.redirect_uri,  # Où revenir après authentification
    )
    return RedirectResponse(auth_url)


# └───────────────────────────────────────────────────────────────────────────┘

# ┌─ Route 2/3 : Callback après authentification Microsoft ─────────────────────┐


@entra_router.get("/auth/callback")
async def auth_callback(request: Request):
    """
    Callback endpoint (la route où Microsoft redirige l'utilisateur après authentification)

    Paramètres transmis par Microsoft en GET :
    - code : code d'authentification (sécurisé, valide 10 min)
    - state : le state qu'on a envoyé (vérification CSRF)

    Étapes :
    1. Vérifier que le state est correct (CSRF check)
    2. Échanger le code contre un token d'accès
    3. Utiliser le token pour récupérer les infos utilisateur
    4. Récupérer le rôle de l'utilisateur depuis la base de données
    5. Stocker l'utilisateur en session
    6. Rediriger vers le dashboard
    """
    # Récupère le state que Microsoft a renvoyé
    received_state = request.query_params.get("state")

    # ┌─ Vérification CSRF : le state doit correspondre ─────────────────────┐
    # Cas production : la session Starlette fonctionne, on l'utilise
    # Cas développement : certificat auto-signé, session vide, on utilise la mémoire
    session_state = request.session.get("auth_state")
    if session_state:
        # Production : session disponible
        if received_state != session_state:
            return Response("State invalide - attaque CSRF détectée", status_code=400)
    # En dev, cette vérification est commentée car session est vide
    # else:
    #     if received_state not in _pending_states:
    #         return Response("State invalide", status_code=400)
    #     _pending_states.discard(received_state)
    # └──────────────────────────────────────────────────────────────────────┘

    # Échange le code d'authentification contre un token d'accès
    # C'est un appel sécurisé de serveur à serveur (ENTRA_CLIENT_SECRET est transmis)
    token_result = _build_msal_app().acquire_token_by_authorization_code(
        code=request.query_params["code"],
        scopes=SCOPES,
        redirect_uri=sign_in_settings.redirect_uri,
    )

    # Vérification d'erreur : Microsoft a-t-il rejeté le code?
    if "error" in token_result:
        return Response(
            f"Erreur lors de l'authentification : {token_result.get('error_description')}",
            status_code=400,
        )

    # Utilise le token pour récupérer les infos utilisateur depuis Microsoft Graph
    # Microsoft Graph = API de Microsoft pour accéder aux infos utilisateur
    graph = requests.get(
        "https://graph.microsoft.com/v1.0/me",
        headers={"Authorization": f"Bearer {token_result['access_token']}"},
    ).json()

    # Extrait l'email (mail est prioritaire, fallback sur userPrincipalName)
    email = graph.get("mail") or graph.get("userPrincipalName")

    #  Vérifier le domaine de l'email
    if not _is_email_allowed(email):
        return Response(
            f"Accès refusé : domaine non autorisé. Domaines acceptés: {', '.join(sign_in_settings.allowed_domains)}",
            status_code=403,
        )

    # Récupère le rôle de cet utilisateur depuis notre base de données
    # Si l'utilisateur n'existe pas, il est créé avec le rôle "student"
    get_or_create_user(email)

    # Construit l'objet utilisateur avec les infos Microsoft + notre rôle
    user = {
        "name": graph.get("displayName"),
        "email": email,
    }

    # Stocke l'utilisateur en session Starlette (fonctionne en production)
    start_session(request.session, user["name"], user["email"])

    # Optionnel : génère aussi un token de session pour fallback en dev
    session_token = str(uuid.uuid4())
    _user_sessions[session_token] = user

    # Redirige vers la racine
    response = RedirectResponse(url=f"/")

    # Code commenté : stockage du token en cookie sécurisé
    # Utilisé uniquement en développement avec certificat auto-signé
    # response.set_cookie(
    #     key="session_token",
    #     value=session_token,
    #     httponly=True,            # Protégé contre le vol JavaScript
    #     secure=True,              # Transmis uniquement en HTTPS
    #     samesite="none",          # Pour les cross-site requests
    # )
    return response


# └───────────────────────────────────────────────────────────────────────────┘

# ┌─ Fonction utilitaire : Récupérer l'utilisateur courant ─────────────────────┐


def get_current_user(request: Request) -> dict | None:
    """
    Récupère l'utilisateur actuellement connecté

    Mécanisme de fallback :
    1. D'abord : session Starlette (fonctionne en production)
    2. Sinon : cookie manuel (fallback pour dev local avec cert auto-signé)
    3. Sinon : None (utilisateur non connecté)

    Return : dict avec {"name", "email", "role"} ou None si pas connecté
    """
    # Essaie de récupérer l'utilisateur depuis la session Starlette
    user = request.session.get("user")
    if user:
        return user

    # Fallback : essaie de récupérer depuis le cookie et la mémoire (dev local)
    # session_token = request.cookies.get("session_token")
    # if session_token and session_token in _user_sessions:
    #     return _user_sessions[session_token]

    # Aucune session trouvée
    return None


# └───────────────────────────────────────────────────────────────────────────┘




# └───────────────────────────────────────────────────────────────────────────┘

# ┌─ Route 3/3 : Déconnexion ──────────────────────────────────────────────────┐


@entra_router.get("/logout")
async def logout(request: Request):
    """
    Déconnexion de l'utilisateur

    Étapes :
    1. Efface la session en mémoire (dev fallback)
    2. Efface la session Starlette
    3. Efface le cookie de session
    4. Redirige vers le logout Microsoft pour nettoyer les cookies Microsoft
    """
    # Efface la session en mémoire (optimisation pour dev)
    session_token = request.cookies.get("session_token")
    if session_token:
        _user_sessions.pop(session_token, None)

    # Efface la session Starlette (détruit l'utilisateur stocké)
    end_session(request.session)

    # Redirige vers le logout Microsoft pour déconnecter aussi de là-bas
    # Les utilisateurs seront déconnectés de tous les services Microsoft
    response = RedirectResponse(
        f"{sign_in_settings.entra_authority}/oauth2/v2.0/logout?post_logout_redirect_uri={sign_in_settings.redirect_uri.split('/auth')[0]}"
    )
    # Supprime le cookie de session (dev fallback)
    response.delete_cookie("session_token")
    return response


# └───────────────────────────────────────────────────────────────────────────┘

# ┌─ Connexion de développement (AUTH_MODE=dev) ───────────────────────────────┐


def _name_from_email(email: str) -> str:
    """Construit un nom affichable depuis le mail : bob.leponge@… → "Bob Leponge"."""
    local_part = email.split("@")[0].replace(".", " ").replace("_", " ")
    return " ".join(local_part.split()).title()


@dev_router.get("/login")
async def dev_login_redirect():
    """En mode dev, la connexion passe par /dev/login."""
    return RedirectResponse("/dev/login")


# Ordre d'affichage des groupes ; un rôle inconnu est ajouté à la fin
_DEV_LOGIN_ROLE_ORDER = ["admin", "program_manager", "campus_manager", "facilitator", "student"]


@dev_router.get("/dev/login", response_class=HTMLResponse)
def dev_login_page(request: Request, session: SessionDep):
    """
    Page de connexion de développement : choisir en tant que qui se connecter

    Les utilisateurs sont regroupés par nom de rôle, sans périmètre
    (`program_manager:INFO` → `program_manager`). Sans ligne `roles`, un
    utilisateur est rangé sous `student` ; avec plusieurs rôles, il apparaît
    dans chaque groupe. Chaque formulaire poste vers `POST /dev/login`.
    """
    rows = session.exec(
        select(User.mail, Role.role)
        .join(Role, Role.user_id == User.user_id, isouter=True)
        .where(User.mail != None)
        .order_by(User.mail)
    ).all()

    groups: dict[str, list[str]] = {}
    for mail, role in rows:
        role_name = role.split(":")[0] if role else "student"
        mails = groups.setdefault(role_name, [])
        if mail not in mails:
            mails.append(mail)

    rank = {role_name: i for i, role_name in enumerate(_DEV_LOGIN_ROLE_ORDER)}
    ordered_groups = sorted(
        groups.items(),
        key=lambda item: (rank.get(item[0], len(rank)), item[0]),
    )
    return templates.TemplateResponse(
        request=request,
        name="dev_login.html",
        context={
            "role_groups": ordered_groups,
            "key_required": bool(sign_in_settings.dev_login_key),
            "user": get_current_user(request),
        },
    )


@dev_router.post("/dev/login")
async def dev_login(
    request: Request,
    email: str = Form(...),
    name: str | None = Form(None),
    key: str | None = Form(None),
):
    """
    Connecte directement en tant que l'utilisateur `email`, sans preuve d'identité

    Étapes :
    1. Si DEV_LOGIN_KEY est définie, vérifier `key` (comparaison à temps constant)
    2. Vérifier le domaine de l'email (comme au callback Entra)
    3. Récupérer ou créer l'utilisateur (mail inconnu = nouvel étudiant)
    4. Remplacer la session par {id, user: {name, email}} puis rediriger vers la racine
    """
    if sign_in_settings.dev_login_key and not hmac.compare_digest(
        (key or "").encode(), sign_in_settings.dev_login_key.encode()
    ):
        return Response("Clé de connexion de développement invalide", status_code=401)

    email = email.strip()
    if "@" not in email or not _is_email_allowed(email):
        return Response(
            f"Accès refusé : domaine non autorisé. Domaines acceptés: {', '.join(sign_in_settings.allowed_domains)}",
            status_code=403,
        )

    get_or_create_user(email)

    # Une nouvelle connexion écrase la session : c'est ainsi qu'on change d'utilisateur
    request.session.clear()
    start_session(request.session, (name or "").strip() or _name_from_email(email), email)
    return RedirectResponse(url="/", status_code=303)


@dev_router.get("/logout")
async def dev_logout(request: Request):
    """En mode dev, efface la session sans passer par la déconnexion Microsoft."""
    end_session(request.session)
    return RedirectResponse(url="/")


router = dev_router if sign_in_settings.is_dev else entra_router

# └───────────────────────────────────────────────────────────────────────────┘
