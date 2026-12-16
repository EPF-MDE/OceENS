import atexit
import logging
import signal
import sys
import time

from dotenv import load_dotenv
from markdown_it import MarkdownIt
from requests.exceptions import RequestException
from sqlmodel import Session, select

from oceens import production_signals
from oceens.core.auth import read_sign_in_settings
from oceens.core.database import engine
from oceens.models import SUMMARY_WAITING, Answer, LLMProvider, Prompt, Submission, Summary
from oceens.llm import (
    LLMConfigError,
    ask_model,
    build_cache_session,
    check_model,
    classify_error,
    format_error_text,
    format_metadata_text,
)

load_dotenv()

logger = logging.getLogger("uvicorn.error")

DAEMON_NAME = "oceens-summaries"


POLL_INTERVAL_SECONDS = 30

REQUEST_TIMEOUT_SECONDS = 120

DEFAULT_PROVIDER_NAME = "Ollama EPF"

STATUS_MODEL_NOT_FOUND = 404
STATUS_TIMEOUT = 504
STATUS_CONFIG_ERROR = 500


class ProviderError(Exception):
    pass


def signal_handler(signal_number, frame):
    logger.info("Arrêt du daemon de synthèses.")
    sys.exit(0)


signal.signal(signal.SIGINT, signal_handler)
signal.signal(signal.SIGTERM, signal_handler)


def get_provider(session, prompt_row):
    if prompt_row.provider_id:
        provider = session.get(LLMProvider, prompt_row.provider_id)
        if provider:
            return provider
        logger.warning(
            "Fournisseur %s introuvable, repli sur %s",
            prompt_row.provider_id,
            DEFAULT_PROVIDER_NAME,
        )

    return session.exec(
        select(LLMProvider).where(LLMProvider.name == DEFAULT_PROVIDER_NAME)
    ).first()


def finish_summary(
    session,
    summary_row,
    status,
    summary_text=None,
    metadata_text=None,
    metadata=None,
):
    summary_row.summary_text = summary_text
    summary_row.metadata_text = metadata_text
    summary_row.http_status = status

    if metadata:
        summary_row.model_used = metadata.get("model")
        summary_row.input_tokens = metadata.get("prompt_count")
        summary_row.output_tokens = metadata.get("eval_count")

    session.add(summary_row)
    session.commit()


def load_verbatims(session, summary_row):
    query = (
        select(Answer.value)
        .join(Submission, Submission.submission_id == Answer.submission_id)
        .where(
            Submission.survey_id == summary_row.survey_id,
            Answer.question_id == summary_row.question_id,
        )
    )

    if summary_row.module_id:
        query = query.where(
            Answer.module_id == summary_row.module_id,
            Answer.teacher == summary_row.teacher,
        )

    return [value for value in session.exec(query).all() if value]


def process_summary(session, summary_row, http_session, md, checked_models, signals):
    prompt_row = session.get(Prompt, summary_row.prompt_id)
    if not prompt_row:
        logger.warning(
            "Synthèse %s : prompt %s introuvable",
            summary_row.summary_id,
            summary_row.prompt_id,
        )
        finish_summary(
            session,
            summary_row,
            STATUS_CONFIG_ERROR,
            metadata_text="Prompt introuvable.",
        )
        return

    provider = get_provider(session, prompt_row)
    if not provider:
        logger.error("Aucun fournisseur LLM configuré (ni prompt, ni défaut).")
        finish_summary(
            session,
            summary_row,
            STATUS_CONFIG_ERROR,
            metadata_text="Aucun fournisseur LLM configuré.",
        )
        return

    model = prompt_row.model or provider.default_model

    cache_key = (provider.provider_id, model)
    if cache_key not in checked_models:
        try:
            checked_models[cache_key] = check_model(
                provider, model, session=http_session
            )
        except (LLMConfigError, RequestException) as error:
            logger.exception(
                "Vérification du modèle %s impossible chez %s", model, provider.name
            )
            signals.report(error)
            finish_summary(
                session, summary_row, STATUS_CONFIG_ERROR, metadata_text=str(error)
            )
            return

    if not checked_models[cache_key]:
        logger.warning(
            "Modèle %s indisponible chez %s : synthèse %s marquée en échec",
            model,
            provider.name,
            summary_row.summary_id,
        )
        finish_summary(
            session,
            summary_row,
            STATUS_MODEL_NOT_FOUND,
            metadata_text=f"Modèle {model} indisponible chez {provider.name}.",
        )
        return

    verbatims = load_verbatims(session, summary_row)
    if not verbatims:
        logger.warning("Synthèse %s : aucun verbatim", summary_row.summary_id)
        finish_summary(
            session,
            summary_row,
            STATUS_CONFIG_ERROR,
            metadata_text="Aucun verbatim à synthétiser.",
        )
        return

    full_prompt = prompt_row.prompt_text.replace("{ANSWERS}", "|".join(verbatims))

    logger.info(
        "Synthèse %s : %d verbatims, modèle %s via %s",
        summary_row.summary_id,
        len(verbatims),
        model,
        provider.name,
    )

    try:
        answer, metadata, status_code = ask_model(
            provider,
            model,
            full_prompt,
            session=http_session,
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
    except LLMConfigError as error:
        logger.error("Fournisseur %s mal configuré : %s", provider.name, error)
        signals.report(error)
        finish_summary(
            session, summary_row, STATUS_CONFIG_ERROR, metadata_text=str(error)
        )
        return
    except RequestException as error:
        logger.warning("Appel au fournisseur %s en échec : %s", provider.name, error)
        signals.report(error)
        finish_summary(
            session, summary_row, STATUS_TIMEOUT, metadata_text=str(error)
        )
        return

    if not answer:
        error = ProviderError(
            f"fournisseur {provider.name}, modèle {model}, HTTP {status_code}, "
            f"erreur {classify_error(status_code, metadata)}"
        )
        logger.warning(
            "Synthèse %s : réponse vide (HTTP %s) — %s",
            summary_row.summary_id,
            status_code,
            error,
        )
        signals.report(error)
        finish_summary(
            session,
            summary_row,
            status_code,
            metadata_text=format_error_text(provider, model, status_code, metadata),
        )
        return

    metadata_text = format_metadata_text(metadata)
    logger.info("Synthèse %s : %s", summary_row.summary_id, metadata_text)

    finish_summary(
        session,
        summary_row,
        status_code,
        summary_text=md.render(answer),
        metadata_text=metadata_text,
        metadata=metadata,
    )


def work_on_summary(session, summary_row, http_session, md, checked_models, signals):
    summary_id = summary_row.summary_id
    try:
        with signals.work_context(survey_id=summary_row.survey_id):
            process_summary(
                session, summary_row, http_session, md, checked_models, signals
            )
    except Exception:
        session.rollback()
        logger.exception("Erreur inattendue sur la synthèse %s", summary_id)
        finish_summary(
            session,
            summary_row,
            STATUS_CONFIG_ERROR,
            metadata_text="Erreur interne pendant la génération.",
        )


def main():
    read_sign_in_settings()
    logging.basicConfig(
        level=logging.INFO,
        format="%(levelname)s:     %(message)s",
    )
    signals = production_signals.start(DAEMON_NAME)
    atexit.register(signals.shutdown)
    with signals.process_context(DAEMON_NAME):
        run(signals)


def run(signals):
    md = MarkdownIt()
    http_session = build_cache_session("cache_llm.db")

    checked_models = {}

    logger.info("Daemon de synthèses démarré.")

    while True:
        with Session(engine) as session:
            summary_row = session.exec(
                select(Summary).where(Summary.http_status == SUMMARY_WAITING)
            ).first()

            if not summary_row:
                time.sleep(POLL_INTERVAL_SECONDS)
                continue

            work_on_summary(
                session, summary_row, http_session, md, checked_models, signals
            )


if __name__ == "__main__":
    main()
