import pytest
from fastapi.routing import iter_route_contexts
from sqlmodel import Session

from oceens.core.database import engine
from oceens.main import app
from oceens.models import Role
from tests.seeded_app import ADMIN, PROGRAM_MANAGER, TOM, seeded_database, sign_in

FORM = {
    "name": "x", "description": "x", "model": "x", "prompt_text": "x", "api_type": "openai",
    "base_url": "http://x.test", "api_key_env": "LLM_X", "template_id": 1, "section_id": 1,
    "section_type": "F", "order": 1, "question_type": "NPS", "text_fr": "x", "text_en": "x", "usd_to_eur": "1",
}
HOME, HOME_303, HOME_403 = (307, "/"), (303, "/"), (403, "/")
JSON = ((401, {"error": "Non authentifié."}), (403, {"error": "Accès refusé."}))
ADMIN_REQUIRED = (403, {"error": "Accès refusé. Rôle Admin requis."})
REFUSALS = {
    ("POST", "/api/users"): (ADMIN_REQUIRED, ADMIN_REQUIRED),
    ("PUT", "/api/users/{user_id}/role"): (ADMIN_REQUIRED, ADMIN_REQUIRED),
    ("GET", "/dashboard/admin"): (HOME, HOME),
    ("GET", "/backend/prompts"): (HOME, HOME),
    ("GET", "/backend/prompts/new"): (HOME, HOME),
    ("GET", "/backend/prompts/{prompt_id}/edit"): (HOME, HOME),
    ("POST", "/api/prompts"): (HOME_303, HOME_303),
    ("PUT", "/api/prompts/{prompt_id}"): (HOME_303, HOME_303),
    ("DELETE", "/api/prompts/{prompt_id}"): JSON,
    ("POST", "/api/sections"): JSON,
    ("PUT", "/api/sections/{section_id}"): JSON,
    ("DELETE", "/api/sections/{section_id}"): JSON,
    ("POST", "/api/questions"): JSON,
    ("PUT", "/api/questions/{question_id}"): JSON,
    ("DELETE", "/api/questions/{question_id}"): JSON,
    ("GET", "/backend/templates"): (HOME, HOME),
    ("POST", "/api/templates"): JSON,
    ("PUT", "/api/templates/{template_id}"): JSON,
    ("DELETE", "/api/templates/{template_id}"): JSON,
    ("POST", "/api/templates/{template_id}/toggle-active"): JSON,
    ("POST", "/api/templates/{template_id}/duplicate"): JSON,
    ("GET", "/backend/providers"): (HOME, HOME),
    ("GET", "/backend/providers/new"): (HOME, HOME),
    ("POST", "/backend/providers/create"): (HOME, HOME_403),
    ("GET", "/backend/providers/{provider_id}/edit"): (HOME, HOME),
    ("POST", "/backend/providers/{provider_id}/update"): (HOME, HOME_403),
    ("POST", "/backend/providers/{provider_id}/delete"): (HOME, HOME_403),
    ("GET", "/backend/providers/{provider_id}/test"): tuple(
        (status, {"ok": False, **body}) for status, body in JSON
    ),
    ("GET", "/backend/llm/prices"): (HOME, HOME),
    ("POST", "/backend/llm/settings/rate"): (HOME_403, HOME_403),
    ("POST", "/backend/llm/prices/save"): (HOME_403, HOME_403),
    ("POST", "/backend/llm/prices/{price_id}/delete"): (HOME_403, HOME_403),
    ("GET", "/backend/llm/costs"): (HOME, HOME),
}
ADMIN_MODULES = {
    f"oceens.routers.{name}" for name in
    ("prompts", "sections_questions", "survey_templates", "llm.providers", "llm.prices", "users")
}


@pytest.fixture(autouse=True)
def database():
    with seeded_database():
        yield


def refusal(email, method, path, **options):
    url = path.replace("{", "1{").split("{")[0] + path.partition("}")[2]
    answer = sign_in(email).request(method, url, **options)
    if location := answer.headers.get("location"):
        return answer.status_code, location
    return answer.status_code, answer.json()


@pytest.mark.parametrize("method, path", REFUSALS)
def test_only_an_administrator_passes(method, path):
    signed_out, not_admin = REFUSALS[method, path]
    options = {} if method == "GET" else {"data": FORM}

    assert refusal(None, method, path, **options) == signed_out
    assert refusal(TOM, method, path, **options) == not_admin
    assert refusal(PROGRAM_MANAGER, method, path, **options) == not_admin


def test_every_route_of_the_admin_routers_is_listed():
    routes = {
        (method, context.path)
        for context in iter_route_contexts(app.routes)
        if getattr(context, "endpoint", None) and context.endpoint.__module__ in ADMIN_MODULES
        for method in context.methods
    }
    assert len(routes) > 25
    assert routes - set(REFUSALS) == set()


@pytest.mark.parametrize("email, expected", [(None, JSON[0]), (TOM, JSON[1])])
def test_a_refused_user_learns_nothing_of_the_form(email, expected):
    assert refusal(email, "POST", "/api/sections", data={}) == expected


def test_an_administrator_learns_what_the_form_misses():
    assert sign_in(ADMIN).request("POST", "/api/sections", data={}).status_code == 422


def test_a_stored_admin_role_with_a_scope_does_not_manage_the_users():
    with Session(engine) as session:
        session.add(Role(user_id=6, role="admin:INFO"))
        session.commit()

    assert refusal(TOM, "POST", "/api/users", json={"email": "new@epf.fr"}) == ADMIN_REQUIRED
