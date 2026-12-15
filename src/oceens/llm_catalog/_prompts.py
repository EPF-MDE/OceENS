from dataclasses import dataclass, field

from sqlmodel import Session, select

from oceens.llm_catalog._errors import CatalogError
from oceens.models import Prompt, Summary, Survey


@dataclass(frozen=True)
class PromptDetails:
    prompt: Prompt
    surveys: list[dict] = field(default_factory=list)


def list_prompts(session: Session) -> list[PromptDetails]:
    prompts = session.exec(select(Prompt).order_by(Prompt.prompt_id)).all()
    details = {prompt.prompt_id: PromptDetails(prompt) for prompt in prompts}
    uses = session.exec(
        select(Summary.prompt_id, Survey.program, Survey.school_year, Survey.semester)
        .join(Survey, Summary.survey_id == Survey.survey_id)
        .where(Summary.prompt_id.in_(list(details)))
        .distinct()
    ).all()
    for prompt_id, program, school_year, semester in uses:
        details[prompt_id].surveys.append(
            {"program": program, "school_year": school_year, "semester": semester}
        )
    return list(details.values())


def get_prompt(session: Session, prompt_id: int) -> Prompt:
    prompt = session.get(Prompt, prompt_id)
    if prompt is None:
        raise CatalogError("unknown_prompt")
    if session.exec(select(Summary).where(Summary.prompt_id == prompt_id).limit(1)).first():
        raise CatalogError("prompt_in_use")
    return prompt


def save_prompt(
    session: Session,
    *,
    description: str | None,
    model: str | None,
    prompt_text: str | None,
    provider_id: int | None,
    prompt_id: int | None = None,
) -> int:
    prompt = Prompt() if prompt_id is None else get_prompt(session, prompt_id)
    try:
        prompt.description = description or None
        prompt.model = model or None
        prompt.prompt_text = prompt_text or None
        prompt.provider_id = provider_id
        session.add(prompt)
        session.commit()
        return prompt.prompt_id
    except Exception:
        session.rollback()
        raise


def delete_prompt(session: Session, prompt_id: int) -> None:
    prompt = get_prompt(session, prompt_id)
    try:
        session.delete(prompt)
        session.commit()
    except Exception:
        session.rollback()
        raise
