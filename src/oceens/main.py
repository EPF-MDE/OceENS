from contextlib import asynccontextmanager
import os
import shutil
import sys
import subprocess
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlmodel import Session, select
from starlette.middleware.sessions import SessionMiddleware
import uvicorn

from oceens import production_signals
from oceens.core.auth import (
    SESSION_IDLE_SECONDS, SignInSettings, dev_router, entra_router, is_ended, read_sign_in_settings,
)
from oceens.core.database import create_db_and_tables, engine
from oceens.core.dependencies import logger
from oceens.core.security import AccessRefused
from oceens.core.seed import DEFAULT_PROVIDER_NAME, seed_all_if_necessary
from oceens.models import LLMProvider
from oceens.llm import config_problems

from oceens.routers import (
    pages,
    prompts,
    sections_questions,
    students,
    summaries,
    survey_templates,
    surveys,
    users,
)
from oceens.routers.llm import costs as llm_costs
from oceens.routers.llm import prices as llm_prices
from oceens.routers.llm import providers as llm_providers

load_dotenv()


STATIC_DIR = Path(__file__).resolve().parent / "static"

_TRUTHY = {"1", "true", "yes", "on"}


def _maybe_start_summaries_daemon():
    if os.environ.get("RUN_SUMMARIES_DAEMON", "").strip().lower() not in _TRUTHY:
        return None

    logger.info("Démarrage du daemon de synthèses (RUN_SUMMARIES_DAEMON activé)...")
    command = _summaries_daemon_command()
    return subprocess.Popen(command)


def _summaries_daemon_command():
    bin_dir = Path(sys.executable).parent
    for name in ("oceens-summaries", "oceens-summaries.exe"):
        entry_point = bin_dir / name
        if entry_point.exists():
            return [str(entry_point)]

    entry_point = shutil.which("oceens-summaries")
    if entry_point:
        return [entry_point]

    return [sys.executable, "-m", "oceens.summaries_generator_daemon"]


def _warn_about_default_provider():
    with Session(engine) as session:
        provider = session.exec(
            select(LLMProvider).where(LLMProvider.name == DEFAULT_PROVIDER_NAME)
        ).first()
        if provider is None:
            return
        for problem in config_problems(provider):
            logger.warning(
                f"Fournisseur « {DEFAULT_PROVIDER_NAME} » : {problem}. Ses "
                "synthèses échoueront : corrigez-le dans /backend/providers "
                "(ou, sur une base neuve, les variables DEFAULT_PROVIDER_*)."
            )


@asynccontextmanager
async def lifespan(app: FastAPI):
    signals = production_signals.start("oceens")
    app.state.production_signals = signals

    logger.info("Initialisation de la base de données...")
    create_db_and_tables()
    seed_all_if_necessary()
    _warn_about_default_provider()

    daemon_process = _maybe_start_summaries_daemon()

    yield

    if daemon_process is not None:
        logger.info("Arrêt du daemon de synthèses...")
        daemon_process.terminate()
        try:
            daemon_process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            daemon_process.kill()

    logger.info("Fermeture de la connexion...")
    signals.shutdown()


def create_app(sign_in_settings: SignInSettings) -> FastAPI:
    app = FastAPI(
        title="OceENS",
        description="Système de gestion et de connexion pour étudiants, professeurs et admins",
        lifespan=lifespan,
    )
    app.state.sign_in_settings = sign_in_settings
    production_signals.read_settings()
    app.state.production_signals = production_signals.ProductionSignals()

    @app.exception_handler(AccessRefused)
    async def answer_refusal(request: Request, refused: AccessRefused):
        return refused.response

    @app.middleware("http")
    async def production_signals_context(request: Request, call_next):
        with request.app.state.production_signals.request_context(request):
            return await call_next(request)

    @app.middleware("http")
    async def keep_used_session_alive(request: Request, call_next):
        if is_ended(request.session):
            request.session.clear()
        if request.session:
            request.session.mark_modified()
        response = await call_next(request)
        if is_ended(request.session):
            request.session.clear()
            request.session.modified = False
        return response

    app.add_middleware(
        SessionMiddleware,
        secret_key=sign_in_settings.secret_key,
        max_age=SESSION_IDLE_SECONDS,
        https_only=sign_in_settings.https_only,
        same_site="lax",
    )

    @app.middleware("http")
    async def redirect_errors(request: Request, call_next):
        response = await call_next(request)

        if response.status_code == 404 and request.url.path not in ("/", "/dev/login"):
            return RedirectResponse(url="/", status_code=303)
        return response

    app.include_router(dev_router if sign_in_settings.is_dev else entra_router)

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    app.include_router(pages.router)

    for module in (surveys, students, users, summaries, sections_questions):
        app.include_router(module.router)

    for module in (prompts, survey_templates, llm_costs):
        app.include_router(module.api_router)

    app.include_router(pages.dashboard_router)

    for module in (prompts, survey_templates, llm_providers, llm_prices, llm_costs):
        app.include_router(module.backend_router)

    return app


app = create_app(read_sign_in_settings())


SERVER_OPTIONS = {"host": "0.0.0.0", "port": 8000}


def run():
    uvicorn.run("oceens.main:app", **SERVER_OPTIONS)


if __name__ == "__main__":
    run()
