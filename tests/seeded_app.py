import dataclasses
import threading
import time
from contextlib import contextmanager
from functools import cache

import requests
import uvicorn
from sqlmodel import Session, SQLModel

from oceens.core.database import engine
from oceens.main import app
from oceens.models import (
    Answer, LLMModelPrice, LLMProvider, Module, Option, Program, Prompt, Question,
    Respondent, Role, Section, Stat, StatValue, Submission, Summary, Survey, Template, User,
)

ADMIN = "admin@epf.fr"
PROGRAM_MANAGER = "pm@epf.fr"
FACILITATOR = "facilitator@epf.fr"
CAMPUS_MANAGER = "campus@epf.fr"
LEA = "lea.martin@epfedu.fr"
TOM = "tom.petit@epfedu.fr"
TWO_ROLES = "both@epf.fr"

OPEN, CLOSED, GENERATING, DRAFT = 1, 0, 2, 3


def seed_rows():
    return [
        Program(code="INFO", name="Informatique", campus="Cachan"),
        Program(code="GEN", name="Généraliste", campus="Cachan"),
        Program(code="MECA", name="Mécanique", campus="Montpellier"),
        User(user_id=1, mail=ADMIN), Role(user_id=1, role="admin"),
        User(user_id=2, mail=PROGRAM_MANAGER), Role(user_id=2, role="program_manager:INFO;OLD"),
        User(user_id=3, mail=FACILITATOR), Role(user_id=3, role="facilitator:GEN"),
        User(user_id=4, mail=CAMPUS_MANAGER), Role(user_id=4, role="campus_manager:Cachan"),
        User(user_id=5, mail=LEA),
        User(user_id=6, mail=TOM), Role(user_id=6, role="student"),
        User(user_id=7, mail=TWO_ROLES),
        Role(user_id=7, role="facilitator:GEN"), Role(user_id=7, role="program_manager:MECA"),
        Template(template_id=1, name="Cours", user_id=1, active=True),
        Template(template_id=2, name="Ancien", user_id=1, active=False),
        Section(section_id=1, template_id=1, name="Formation", order=2, section_type="F"),
        Section(section_id=2, template_id=1, name="Module / Enseignant", order=1, section_type="ME"),
        Question(question_id=1, section_id=1, question_type="NPS", text_fr="Note ?", text_en="Score?"),
        Question(question_id=2, section_id=2, question_type="QCU_Satisfaction",
                 text_fr="Satisfait ?", text_en="Satisfied?"),
        Question(question_id=3, section_id=2, question_type="QCU_Attendance",
                 text_fr="Présent ?", text_en="Present?", is_optional=True),
        Option(option_id=1, question_id=2, text_fr="Oui", text_en="Yes", is_positive=1),
        Option(option_id=2, question_id=2, text_fr="Non", text_en="No", is_positive=0),
        Option(option_id=3, question_id=3, text_fr="Toujours", text_en="Always"),
        Survey(survey_id=1, template_id=1, program="INFO", semester="S1", school_year="2024-2025", status=CLOSED),
        Survey(survey_id=2, template_id=1, program="INFO", semester="S2", school_year="2025-2026", status=OPEN),
        Survey(survey_id=3, template_id=1, program="GEN", semester="S1", school_year="2025-2026", status=DRAFT),
        Survey(survey_id=4, template_id=1, program="GEN", semester="S1", school_year="2024-2025", status=GENERATING),
        Survey(survey_id=5, template_id=1, program="OLD", semester="S1", school_year="2023-2024", status=CLOSED),
        Survey(survey_id=6, template_id=1, program="MECA", semester="S2", school_year="2025-2026", status=CLOSED),
        Respondent(survey_id=1, user_id=5, submission_date="2025-01-10"),
        Respondent(survey_id=1, user_id=6),
        Respondent(survey_id=2, user_id=5),
        Respondent(survey_id=3, user_id=5),
        Respondent(survey_id=4, user_id=6, submission_date="2025-01-11"),
        Respondent(survey_id=5, user_id=6, submission_date="2024-01-12"),
        Submission(submission_id=1, survey_id=1), Submission(submission_id=2, survey_id=4),
        Submission(submission_id=3, survey_id=5), Submission(submission_id=4, survey_id=1),
        Module(module_id=1, survey_id=1, name="Algo", ue="Maths", teacher="éric blanc, Zoé Roy", one_teacher_in_list=True),
        Module(module_id=2, survey_id=1, name="Web", teacher="Zoé Roy"),
        Module(module_id=3, survey_id=4, name="Physique", ue="Sciences", teacher="Anna Dupont"),
        Module(module_id=4, survey_id=5, name="Chimie", ue="Sciences", teacher="anna dupont"),
        Module(module_id=5, survey_id=3, name="Projet"),
        Answer(submission_id=1, module_id=1, teacher="éric blanc", question_id=2, option_id=1),
        Answer(submission_id=4, module_id=1, teacher="éric blanc", question_id=2, option_id=2),
        Answer(submission_id=1, module_id=2, teacher="Zoé Roy", question_id=2, option_id=1),
        Answer(submission_id=1, module_id=2, teacher="Zoé Roy", question_id=3, option_id=3),
        Answer(submission_id=1, module_id=1, teacher=None, question_id=2, option_id=1),
        Answer(submission_id=2, module_id=3, teacher="Anna Dupont", question_id=2, option_id=2),
        Answer(submission_id=3, module_id=4, teacher="anna dupont", question_id=2, option_id=1),
        Stat(name="NPS", color_scale='{"30": "red", "100": "green"}', section_type="F",
             short="N", label="Recommandation", suffix="%", show_explicit_positive=1),
        StatValue(survey_id=1, name="NPS", value=40), StatValue(survey_id=4, name="NPS", value=20),
        StatValue(survey_id=5, name="NPS", value=60),
        LLMProvider(provider_id=1, name="Ecole", api_type="ollama", base_url="http://llm.test", api_key_env="LLM_API_KEY"),
        LLMProvider(provider_id=2, name="Cloud", api_type="openai", base_url="http://cloud.test",
                    api_key_env="CLOUD_API_KEY", is_active=False),
        Prompt(prompt_id=1, description="Court", model="small", prompt_text="{ANSWERS}", provider_id=1),
        Prompt(prompt_id=2, description="Long", model="large", prompt_text="Long {ANSWERS}"),
        LLMModelPrice(price_id=1, provider_id=1, model="small", flat_cost_min=0.25, flat_cost_max=0.5,
                      input_price_per_mtok=1, output_price_per_mtok=2),
        LLMModelPrice(price_id=2, model="large", input_price_per_mtok=3),
        Summary(summary_id=1, survey_id=1, question_id=1, prompt_id=1, http_status=0),
        Summary(summary_id=2, survey_id=1, question_id=1, prompt_id=1, http_status=200, summary_text="Bien",
                model_used="small", input_tokens=1_000_000, output_tokens=500_000),
        Summary(summary_id=3, survey_id=1, question_id=1, prompt_id=1, http_status=504),
        Summary(summary_id=4, survey_id=4, question_id=1, prompt_id=1, http_status=0),
    ]


@contextmanager
def seeded_database():
    SQLModel.metadata.drop_all(engine)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all(seed_rows())
        session.commit()
    try:
        yield
    finally:
        SQLModel.metadata.drop_all(engine)


rendered = {}
requested = set()


async def app_with_context(scope, receive, send):
    async def keep_context(message):
        if message["type"] == "http.response.debug":
            rendered.update(message["info"])
        else:
            await send(message)

    extensions = {**scope.get("extensions", {}), "http.response.debug": {}}
    await app({**scope, "extensions": extensions}, receive, keep_context)


@cache
def address():
    server = uvicorn.Server(uvicorn.Config(
        app_with_context, host="127.0.0.1", port=0, log_config=None, lifespan="off",
    ))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        assert thread.is_alive(), "the app did not start"
        time.sleep(0.05)
    return f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"


class Client(requests.Session):
    def request(self, method, path, **options):
        rendered.clear()
        requested.add((method, path.split("?")[0]))
        options.setdefault("allow_redirects", False)
        options.setdefault("timeout", 30)
        answer = super().request(method, address() + path, **options)
        answer.template = rendered.get("template")
        answer.context = rendered.get("context")
        return answer

    def get(self, path, **options):
        return self.request("GET", path, **options)


def sign_in(email=None):
    client = Client()
    if email:
        answer = client.post("/dev/login", data={"email": email, "name": "Test"})
        assert answer.status_code == 303, answer.text
    return client


def plain(value):
    if isinstance(value, SQLModel):
        value = value.model_dump()
    elif dataclasses.is_dataclass(value):
        value = {f.name: getattr(value, f.name) for f in dataclasses.fields(value)}
    elif hasattr(value, "_mapping"):
        value = dict(value._mapping)
    if isinstance(value, dict):
        return {key: plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(item) for item in value]
    if isinstance(value, (set, frozenset)):
        return sorted(plain(item) for item in value)
    if value is None or isinstance(value, (str, int, float)):
        return value
    raise TypeError(f"{type(value).__name__} is not plain data")


def page(client, path):
    answer = client.get(path)
    assert answer.status_code == 200, (answer.status_code, answer.headers.get("location"))
    context = {key: item for key, item in answer.context.items() if key != "request"}
    return answer.template.name, plain(context)


def redirect(client, path):
    answer = client.get(path)
    return answer.status_code, answer.headers.get("location")
