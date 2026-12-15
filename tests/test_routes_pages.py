import re
from pathlib import Path

import pytest

from tests.seeded_app import (
    ADMIN, CAMPUS_MANAGER, FACILITATOR, LEA, PROGRAM_MANAGER, TOM, TWO_ROLES,
    page, redirect, seeded_database, sign_in,
)


@pytest.fixture(scope="module", autouse=True)
def database():
    with seeded_database():
        yield


def user(email):
    return {"name": "Test", "email": email}


def row(survey_id, program, name, campus, semester, year, state, respondents, answers, submissions):
    return {
        "survey_id": survey_id, "program": program, "program_name": name, "campus": campus,
        "semester": semester, "school_year": year, "is_closed": state != "open",
        "is_draft": state == "draft", "is_generating": state == "generating",
        "respondents_count": respondents, "answers_count": answers, "submissions_count": submissions,
    }


def nps(value, color, **more):
    return {"NPS": {"value": value, "color": color, "short": "N", "label": "Recommandation",
                    "suffix": "%", "show_explicit_positive": 1, **more}}


def links(*slugs):
    labels = {"facilitator": "Animateur", "program-manager": "RP-RM",
              "campus-manager": "Direction de campus", "admin": "Administrateur", "student": "Étudiant"}
    return [{"url": f"/dashboard/{slug}", "label": labels[slug]} for slug in slugs]


SURVEYS = {
    1: row(1, "INFO", "Informatique", "Cachan", "S1", "2024-2025", "closed", 2, 1, 2),
    2: row(2, "INFO", "Informatique", "Cachan", "S2", "2025-2026", "open", 1, 0, 0),
    3: row(3, "GEN", "Généraliste", "Cachan", "S1", "2025-2026", "draft", 1, 0, 0),
    4: row(4, "GEN", "Généraliste", "Cachan", "S1", "2024-2025", "generating", 1, 1, 1),
    5: row(5, "OLD", "OLD", None, "S1", "2023-2024", "closed", 1, 1, 1),
    6: row(6, "MECA", "Mécanique", "Montpellier", "S2", "2025-2026", "closed", 0, 0, 0),
}
STATS = {1: nps(40, "green"), 3: {}, 4: nps(20, "red"), 5: nps(60, "green"), 6: {}}
INFO = {"code": "INFO", "name": "Informatique"}
GEN = {"code": "GEN", "name": "Généraliste"}
MECA = {"code": "MECA", "name": "Mécanique"}
OLD = {"code": "OLD", "name": "OLD"}
PROGRAMS = [GEN | {"campus": "Cachan"}, INFO | {"campus": "Cachan"}, MECA | {"campus": "Montpellier"}]
NO_FILTER = {"selected_school_year": "", "selected_semester": "", "selected_program": ""}
SUMMARIES = {
    "prompts": [{"prompt_id": 1, "description": "Court"}, {"prompt_id": 2, "description": "Long"}],
    "summaries": {1: {"summaries_count": 3, "summaries_done": 1, "summaries_error": 1},
                  4: {"summaries_count": 1, "summaries_done": 0, "summaries_error": 0}},
}


def rights(students, delete, status, duplicate, summaries):
    return {"can_view_survey_students": students, "can_delete_survey": delete,
            "can_update_survey_status": status, "can_duplicate_survey": duplicate,
            "can_generate_summaries": summaries}


def by_code(context):
    context["programs"].sort(key=lambda program: program["code"])
    return context


def test_the_admin_dashboard_shows_every_survey():
    name, context = page(sign_in(ADMIN), "/dashboard/admin")
    assert name == "dashboard/admin.html"
    assert by_code(context) == {
        "user": user(ADMIN),
        "surveys": [SURVEYS[6], SURVEYS[5] | {"campus": "Campus not found"},
                    SURVEYS[4], SURVEYS[3], SURVEYS[2], SURVEYS[1]],
        "surveys_with_cost": [6, 5, 4, 3, 2, 1],
        "stats_by_survey": STATS,
        "avg_stats": nps(40, "green", surveys_count=3),
        "available_school_years": ["2025-2026", "2024-2025", "2023-2024"],
        "available_programs": [GEN, INFO, MECA, OLD],
        **NO_FILTER, **SUMMARIES, **rights(True, True, True, True, True),
        "programs": PROGRAMS,
        "campuses": ["Cachan", "Montpellier"],
        "users": [
            {"user_id": number, "mail": mail, "roles": roles, "split_roles": split, "initials": initials, "name": label}
            for number, mail, roles, split, initials, label in [
                (1, ADMIN, ["admin"], [["admin", []]], "A", "Admin"),
                (2, PROGRAM_MANAGER, ["program_manager:INFO;OLD"], [["program_manager", ["INFO", "OLD"]]], "P", "Pm"),
                (3, FACILITATOR, ["facilitator:GEN"], [["facilitator", ["GEN"]]], "F", "Facilitator"),
                (4, CAMPUS_MANAGER, ["campus_manager:Cachan"], [["campus_manager", ["Cachan"]]], "C", "Campus"),
                (5, LEA, ["student"], [["student", []]], "LM", "Lea Martin"),
                (6, TOM, ["student"], [["student", []]], "TP", "Tom Petit"),
                (7, TWO_ROLES, ["facilitator:GEN", "program_manager:MECA"], [["facilitator", ["GEN"]], ["program_manager", ["MECA"]]], "B", "Both"),
            ]
        ],
        "dashboard_navigation": links("facilitator", "program-manager", "student"),
    }


def test_the_users_table_shows_each_role_with_its_scopes():
    text = " ".join(sign_in(ADMIN).get("/dashboard/admin").text.split())
    assert "RPRM : INFO;OLD </span>" in text
    assert "Direction de campus : Cachan </span>" in text
    assert "Administrateur </span>" in text


def test_the_templates_leave_the_split_of_a_role_to_python():
    for path in Path("src/oceens/templates").rglob("*.html"):
        assert not re.search(r"""split\(["']:|startsWith\("(admin|\w+_manager|facilitator)""", path.read_text()), path


def test_the_program_manager_dashboard_shows_their_programs():
    name, context = page(sign_in(PROGRAM_MANAGER), "/dashboard/program-manager")
    assert name == "dashboard/program_manager.html"
    assert by_code(context) == {
        "user": user(PROGRAM_MANAGER),
        "surveys": [SURVEYS[5], SURVEYS[2], SURVEYS[1]],
        "surveys_with_cost": [5, 2, 1],
        "stats_by_survey": {1: STATS[1], 5: STATS[5]},
        "avg_stats": nps(50, "green", surveys_count=2),
        "available_school_years": ["2025-2026", "2024-2025", "2023-2024"],
        "available_programs": [INFO, OLD],
        **NO_FILTER, **SUMMARIES, **rights(True, True, True, True, True),
        "programs": PROGRAMS, "allowed_programs": ["INFO", "OLD"],
        "dashboard_navigation": [],
    }


def test_the_facilitator_dashboard_shows_their_programs():
    name, context = page(sign_in(FACILITATOR), "/dashboard/facilitator")
    assert name == "dashboard/facilitator.html"
    assert by_code(context) == {
        "user": user(FACILITATOR),
        "surveys": [SURVEYS[4], SURVEYS[3]],
        "surveys_with_cost": [],
        "stats_by_survey": {3: {}, 4: STATS[4]},
        "avg_stats": nps(20, "red", surveys_count=1),
        "available_school_years": ["2025-2026", "2024-2025"],
        "available_programs": [GEN],
        **NO_FILTER, **SUMMARIES, **rights(True, False, True, False, True),
        "programs": PROGRAMS, "allowed_programs": ["GEN"],
        "dashboard_navigation": [],
    }


def test_the_campus_manager_dashboard_shows_closed_surveys_with_respondents():
    name, context = page(sign_in(CAMPUS_MANAGER), "/dashboard/campus-manager")
    assert name == "dashboard/campus_manager.html"
    assert context == {
        "user": user(CAMPUS_MANAGER),
        "surveys": [SURVEYS[4], SURVEYS[3], SURVEYS[1]],
        "surveys_with_cost": [],
        "stats_by_survey": {1: STATS[1], 3: {}, 4: STATS[4]},
        "avg_stats": nps(30, "red", surveys_count=2),
        "available_school_years": ["2025-2026", "2024-2025"],
        "available_programs": [GEN, INFO],
        **NO_FILTER, **rights(False, False, False, False, False),
        "allowed_campuses": ["Cachan"],
        "can_view_visualisation": True, "can_export_survey": True, "can_view_survey_link": False,
        "dashboard_navigation": [],
    }


@pytest.mark.parametrize("email, slug, query, shown", [
    (ADMIN, "admin", "school_year=2025-2026", [6, 3, 2]),
    (ADMIN, "admin", "semester=S2", [6, 2]),
    (ADMIN, "admin", "program=OLD", [5]),
    (ADMIN, "admin", "school_year=2024-2025&semester=S1&program=GEN", [4]),
    (ADMIN, "admin", "school_year=&semester=&program=", [6, 5, 4, 3, 2, 1]),
    (PROGRAM_MANAGER, "program-manager", "semester=S1", [5, 1]),
    (PROGRAM_MANAGER, "program-manager", "school_year=2025-2026", [2]),
    (PROGRAM_MANAGER, "program-manager", "program=GEN", []),
    (FACILITATOR, "facilitator", "school_year=2025-2026", [3]),
    (FACILITATOR, "facilitator", "semester=S2", []),
    (FACILITATOR, "facilitator", "program=GEN", [4, 3]),
    (CAMPUS_MANAGER, "campus-manager", "school_year=2025-2026", [3]),
    (CAMPUS_MANAGER, "campus-manager", "semester=S2", []),
    (CAMPUS_MANAGER, "campus-manager", "program=INFO", [1]),
    (ADMIN, "program-manager", "", []),
    (ADMIN, "facilitator", "", []),
    (TWO_ROLES, "program-manager", "", [6]),
    (TWO_ROLES, "facilitator", "", [4, 3]),
])
def test_filters_narrow_the_list_and_not_the_menus(email, slug, query, shown):
    client = sign_in(email)
    _, whole = page(client, f"/dashboard/{slug}")
    _, context = page(client, f"/dashboard/{slug}?{query}")
    assert [survey["survey_id"] for survey in context["surveys"]] == shown
    assert set(context["stats_by_survey"]) == set(shown) - {2}
    selected = dict(part.split("=") for part in query.split("&") if part)
    for field in ("school_year", "semester", "program"):
        assert context[f"selected_{field}"] == selected.get(field, "")
    for menu in ("available_school_years", "available_programs", "dashboard_navigation"):
        assert context[menu] == whole[menu]


def test_the_navigation_lists_the_other_dashboards():
    client = sign_in(TWO_ROLES)
    assert page(client, "/dashboard/facilitator")[1]["dashboard_navigation"] == links("program-manager")
    assert page(client, "/dashboard/program-manager")[1]["dashboard_navigation"] == links("facilitator")


def invitation(survey_id, answered):
    survey = SURVEYS[survey_id]
    kept = ("survey_id", "program", "campus", "semester", "school_year", "is_closed", "is_draft")
    return {key: survey[key] for key in kept} | {"is_answered": answered}


@pytest.mark.parametrize("email, surveys, done, navigation", [
    (LEA, [(1, True), (2, False), (3, False)], False, []),
    (TOM, [(1, False), (4, True), (5, True)], True, []),
    (ADMIN, [], True, links("facilitator", "program-manager", "admin")),
])
def test_the_student_dashboard_shows_their_invitations(email, surveys, done, navigation):
    name, context = page(sign_in(email), "/dashboard/student")
    context["surveys"].sort(key=lambda survey: survey["survey_id"])
    assert name == "dashboard/student.html"
    assert context == {
        "user": user(email), "surveys": [invitation(*survey) for survey in surveys],
        "all_answered_or_closed": done, "dashboard_navigation": navigation,
    }


def score(survey_id, value, total):
    survey = SURVEYS[survey_id]
    kept = ("survey_id", "program", "program_name", "school_year", "semester", "is_closed", "is_draft")
    return {key: survey[key] for key in kept} | {"score": value, "total_answers": total}


ANNA, ERIC, ZOE = "Anna Dupont", "Éric Blanc", "Zoé Roy"
ERIC_INFO = {"name": ERIC, "surveys": [score(1, 50.0, 2)]}
ZOE_INFO = {"name": ZOE, "surveys": [score(1, 100.0, 1)]}
ANNA_GEN = {"name": ANNA, "surveys": [score(4, 0.0, 1)]}
ANNA_OLD = {"name": ANNA, "surveys": [score(5, 100.0, 1)]}


@pytest.mark.parametrize("email, query, teachers", [
    (CAMPUS_MANAGER, {}, [ANNA_GEN, ERIC_INFO, ZOE_INFO]),
    (CAMPUS_MANAGER, {"program": "INFO"}, [ERIC_INFO, ZOE_INFO]),
    (CAMPUS_MANAGER, {"teacher": ZOE}, [ZOE_INFO]),
    (CAMPUS_MANAGER, {"semester": "S2"}, []),
    (PROGRAM_MANAGER, {}, [ANNA_OLD, ERIC_INFO, ZOE_INFO]),
    (PROGRAM_MANAGER, {"school_year": "2023-2024"}, [ANNA_OLD]),
    (TWO_ROLES, {}, [ANNA_GEN]),
])
def test_the_teachers_scores(email, query, teachers):
    years, programs, names = {
        CAMPUS_MANAGER: (["2024-2025"], [GEN, INFO], [ANNA, ERIC, ZOE]),
        PROGRAM_MANAGER: (["2024-2025", "2023-2024"], [INFO, OLD], [ANNA, ERIC, ZOE]),
        TWO_ROLES: (["2024-2025"], [GEN], [ANNA]),
    }[email]
    path = "/dashboard/teachers/analytics?" + "&".join(f"{k}={v}" for k, v in query.items())
    name, context = page(sign_in(email), path)
    assert name == "dashboard/teachers-analytics.html"
    assert context == {
        "user": user(email), "teachers": teachers, "available_school_years": years,
        "available_programs": programs, "available_teachers": names,
        **{f"selected_{key}": query.get(key, "") for key in ("school_year", "semester", "program", "teacher")},
        "dashboard_navigation": {
            CAMPUS_MANAGER: links("campus-manager"), PROGRAM_MANAGER: links("program-manager"),
            TWO_ROLES: links("facilitator", "program-manager"),
        }[email],
    }


ACTIVE = {"template_id": 1, "name": "Cours", "user_id": 1, "active": True}
INACTIVE = {"template_id": 2, "name": "Ancien", "user_id": 1, "active": False}


@pytest.mark.parametrize("email, templates, programs", [
    (ADMIN, [ACTIVE, INACTIVE], PROGRAMS),
    (PROGRAM_MANAGER, [ACTIVE], PROGRAMS[1:2]),
])
def test_the_survey_form(email, templates, programs):
    name, context = page(sign_in(email), "/dashboard/survey-create")
    context["school_years"].sort()
    assert name == "dashboard/survey_create.html"
    assert by_code(context) == {
        "user": user(email), "survey_templates": templates, "programs": programs,
        "campus": {program["code"]: program["campus"] for program in programs},
        "school_years": ["2023-2024", "2024-2025", "2025-2026"],
        "teachers_list": [ANNA, ERIC, ZOE], "survey_prefill": None,
    }


def module(number, name, one_teacher, teachers):
    return {"id": number, "name": name, "one_teacher_in_list": one_teacher, "teachers": teachers}


@pytest.mark.parametrize("email, source, program, year, ues", [
    (PROGRAM_MANAGER, 1, "INFO", None, [
        {"id": 1, "name": "Maths", "_open": True, "modules": [module(1, "Algo", True, ["éric blanc", ZOE])]},
        {"id": 2, "name": "Sans UE", "_open": True, "modules": [module(2, "Web", False, [ZOE])]}]),
    (ADMIN, 3, "GEN", "2025-2026", [
        {"id": 1, "name": "Sans UE", "_open": True, "modules": [module(1, "Projet", False, [])]}]),
])
def test_the_survey_form_copies_a_survey(email, source, program, year, ues):
    _, context = page(sign_in(email), f"/dashboard/survey-create?duplicate_from={source}")
    assert context["survey_prefill"] == {
        "source_survey_id": source, "template_id": 1, "program": program, "semester": "S1",
        "school_year": year, "ues": ues,
    }


@pytest.mark.parametrize("source, status, text", [
    (3, 403, "Accès refusé."), (99, 409, "Sondage source introuvable."),
])
def test_the_survey_form_refuses_a_source(source, status, text):
    answer = sign_in(PROGRAM_MANAGER).get(f"/dashboard/survey-create?duplicate_from={source}")
    assert (answer.status_code, answer.text) == (status, text)


def text(french, english):
    return {"text": f'<text class="text_fr">{french}</text> <text class="text_en">{english}</text>',
            "text_fr": french, "text_en": english}


def option(number, french, english, positive):
    return {"option_id": number, **text(french, english), "value": french, "is_positive": positive}


def question(number, french, english, kind, optional, category, options):
    return {"question_id": number, **text(french, english), "question_type": kind,
            "is_optional": optional, "category": category, "options": options}


ATTENDANCE = question(3, "Présent ?", "Present?", "QCU_Attendance", True, "Module / Enseignant",
                      [option(3, "Toujours", "Always", None)])
MODULE_SECTION = {"section_id": 2, "name": "Module / Enseignant", "questions": [
    question(2, "Satisfait ?", "Satisfied?", "QCU_Satisfaction", False, "Module / Enseignant",
             [option(1, "Oui", "Yes", True), option(2, "Non", "No", False)]), ATTENDANCE]}
FORMATION = {"section_id": 1, "name": "Formation", "questions": [
    question(1, "Note ?", "Score?", "NPS", False, "Formation", [
        {"option_id": None, "text": str(n), "text_fr": str(n), "text_en": str(n),
         "value": str(n), "is_positive": None} for n in range(11)])]}
ALGO = {"module_id": 1, "name": "Algo", "ue": "Maths", "teachers": ["éric blanc", ZOE], "one_teacher_in_list": True}
WEB = {"module_id": 2, "name": "Web", "ue": None, "teachers": [ZOE], "one_teacher_in_list": False}
CHIMIE = {"module_id": 4, "name": "Chimie", "ue": "Sciences", "teachers": ["anna dupont"], "one_teacher_in_list": False}
PROJET = {"module_id": 5, "name": "Projet", "ue": None, "teachers": [], "one_teacher_in_list": False}


@pytest.mark.parametrize("email, survey_id, status, modules, answered", [
    (LEA, 1, 0, {"Maths": [ALGO], "Sans UE": [WEB]}, True),
    (TOM, 1, 0, {"Maths": [ALGO], "Sans UE": [WEB]}, False),
    (LEA, 2, 1, {}, False),
    (PROGRAM_MANAGER, 2, 1, {}, None),
    (FACILITATOR, 3, 3, {"Sans UE": [PROJET]}, None),
    (ADMIN, 5, 0, {"Sciences": [CHIMIE]}, None),
])
def test_the_questionnaire(email, survey_id, status, modules, answered):
    name, context = page(sign_in(email), f"/api/surveys/{survey_id}")
    survey = SURVEYS[survey_id]
    assert name == "dashboard/survey.html"
    assert context == {
        "user": user(email),
        "survey": {"template_id": 1, "survey_id": survey_id, "status": status,
                   "campus": survey["campus"] or "Campus non trouvé",
                   **{key: survey[key] for key in ("program", "semester", "school_year")}},
        "program": {"code": survey["program"], "name": survey["program_name"]},
        "sections": [MODULE_SECTION, FORMATION],
        "modules": [item for items in modules.values() for item in items],
        "ues": [{"name": ue, "modules": items} for ue, items in modules.items()],
        "module_section": MODULE_SECTION, "module_attendance_question": ATTENDANCE,
        "survey_is_closed": status != 1, "user_has_answered": answered,
    }


@pytest.mark.parametrize("survey_id, error", [(4, "survey_access"), (99, "survey_not_found")])
def test_a_refused_questionnaire_leads_to_the_dashboard_with_the_reason(survey_id, error):
    client = sign_in(LEA)
    assert redirect(client, f"/api/surveys/{survey_id}") == (303, "/")
    assert redirect(client, "/") == (307, f"/dashboard/student?error={error}")
    assert redirect(client, "/") == (307, "/dashboard/student")


def test_the_templates_page():
    name, context = page(sign_in(ADMIN), "/backend/templates?success=ok&error=no")
    assert name == "backend/templates.html"
    used, unused = context.pop("templates_data")
    assert context == {"user": user(ADMIN), "success": "ok", "error": "no"}
    assert unused == {"template": INACTIVE, "in_use": False, "sections": [], "surveys": []}
    assert (used["template"], used["in_use"]) == (ACTIVE, True)
    assert [(item["section"]["name"], [q["text_fr"] for q in item["questions"]]) for item in used["sections"]] == [
        ("Module / Enseignant", ["Satisfait ?", "Présent ?"]), ("Formation", ["Note ?"])]
    assert [(item["survey_id"], item["program"], item["status"]) for item in used["surveys"]] == [
        (1, "INFO", 0), (2, "INFO", 1), (3, "GEN", 3), (4, "GEN", 2), (5, "OLD", 0), (6, "MECA", 0)]


ECOLE = {"provider_id": 1, "name": "Ecole", "api_type": "ollama", "base_url": "http://llm.test",
         "api_key_env": "LLM_API_KEY", "default_model": None, "is_active": True}
CLOUD = {"provider_id": 2, "name": "Cloud", "api_type": "openai", "base_url": "http://cloud.test",
         "api_key_env": "CLOUD_API_KEY", "default_model": None, "is_active": False}
SHORT = {"prompt_id": 1, "description": "Court", "model": "small", "prompt_text": "{ANSWERS}", "provider_id": 1}
LONG = {"prompt_id": 2, "description": "Long", "model": "large", "prompt_text": "Long {ANSWERS}", "provider_id": None}


def test_the_prompts_page():
    name, context = page(sign_in(ADMIN), "/backend/prompts?success=ok&error=no")
    context["prompt_surveys"][1].sort(key=lambda survey: survey["program"])
    assert (name, context) == ("backend/prompts.html", {
        "user": user(ADMIN), "prompts": [SHORT, LONG], "success": "ok", "error": "no",
        "prompt_surveys": {1: [{"program": code, "school_year": "2024-2025", "semester": "S1"}
                               for code in ("GEN", "INFO")]},
    })


@pytest.mark.parametrize("path, prompt", [("new", None), ("2/edit", LONG)])
def test_the_prompt_form_offers_the_active_providers(path, prompt):
    assert page(sign_in(ADMIN), f"/backend/prompts/{path}") == (
        "backend/prompt_form.html", {"user": user(ADMIN), "prompt": prompt, "providers": [ECOLE]})


@pytest.mark.parametrize("path, target", [
    ("/backend/prompts/1/edit", "/backend/prompts?error=Ce+prompt+est+utilis%C3%A9+par+des+synth%C3%A8ses"
     "+existantes+et+ne+peut+pas+%C3%AAtre+modifi%C3%A9."),
    ("/backend/prompts/99/edit", "/backend/prompts?error=Prompt+introuvable."),
    ("/backend/providers/99/edit", "/backend/providers?error=introuvable"),
])
def test_a_form_that_cannot_open_leads_to_its_list(path, target):
    assert redirect(sign_in(ADMIN), path) == (303, target)


def test_the_providers_page(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "a-key")
    monkeypatch.delenv("CLOUD_API_KEY", raising=False)
    assert page(sign_in(ADMIN), "/backend/providers") == ("backend/llm/providers.html", {"providers": [
        {"provider": ECOLE, "key_present": True, "prompt_count": 1},
        {"provider": CLOUD, "key_present": False, "prompt_count": 0}]})


@pytest.mark.parametrize("path, provider", [("new", None), ("2/edit", CLOUD)])
def test_the_provider_form(path, provider):
    assert page(sign_in(ADMIN), f"/backend/providers/{path}") == (
        "backend/llm/provider_form.html", {"provider": provider})


def test_the_prices_page():
    def price(number, provider_id, model, *amounts):
        fields = ("flat_cost_min", "flat_cost_max", "input_price_per_mtok", "output_price_per_mtok")
        return {"price_id": number, "provider_id": provider_id, "model": model, "note": None,
                **dict(zip(fields, amounts))}

    name, context = page(sign_in(ADMIN), "/backend/llm/prices")
    context["providers"].sort(key=lambda provider: provider["provider_id"])
    assert (name, context) == ("backend/llm/prices.html", {
        "providers": [ECOLE, CLOUD], "usd_to_eur": 0.92, "prices": [
            {"price": price(2, None, "large", 0, 0, 3, 0), "provider_name": "Tous les fournisseurs",
             "flat_label": "—", "input_label": "3,00 €", "output_label": "0,00 €"},
            {"price": price(1, 1, "small", 0.25, 0.5, 1, 2), "provider_name": "Ecole",
             "flat_label": "0,25 € à 0,50 €", "input_label": "1,00 €", "output_label": "2,00 €"}]})


def test_the_costs_page_counts_the_summaries_that_are_done():
    name, context = page(sign_in(ADMIN), "/backend/llm/costs")
    amounts = {"cost_min": 2.25, "cost_max": 2.5, "input_tokens": 1_000_000, "output_tokens": 500_000}
    small = {**amounts, "summaries": 1, "unpriced": 0}
    report = {**amounts, "summaries_priced": 1, "summaries_unpriced": 0, "summaries_total": 1,
              "models": {"small": small}}
    label = "2,25 € à 2,50 €"
    (survey,) = context.pop("surveys")
    assert survey.pop("survey")["program"] == "INFO"
    assert survey == {"survey_id": 1, "report": report, "cost_label": label}
    assert (name, context) == ("backend/llm/costs.html", {
        "total": report, "total_label": label, "models": [{"model": "small", **small, "cost_label": label}]})


def test_the_home_page_signed_out():
    assert page(sign_in(), "/") == ("index.html", {})


@pytest.mark.parametrize("email, slug", [
    (ADMIN, "admin"), (PROGRAM_MANAGER, "program-manager"), (FACILITATOR, "facilitator"),
    (CAMPUS_MANAGER, "campus-manager"), (LEA, "student"), (TOM, "student"), (TWO_ROLES, "program-manager"),
])
def test_the_home_page_leads_to_the_role_s_dashboard(email, slug):
    assert redirect(sign_in(email), "/") == (307, f"/dashboard/{slug}")


@pytest.mark.parametrize("email", [PROGRAM_MANAGER, FACILITATOR, CAMPUS_MANAGER, TWO_ROLES])
def test_staff_leave_the_student_dashboard_for_their_own(email):
    client = sign_in(email)
    assert redirect(client, "/dashboard/student") == redirect(client, "/")


BACKEND = ["/backend/templates", "/backend/prompts", "/backend/prompts/new", "/backend/prompts/2/edit",
           "/backend/providers", "/backend/providers/new", "/backend/providers/2/edit",
           "/backend/llm/prices", "/backend/llm/costs"]
SERVED = {
    "/dashboard/admin": {ADMIN},
    "/dashboard/program-manager": {ADMIN, PROGRAM_MANAGER, TWO_ROLES},
    "/dashboard/facilitator": {ADMIN, FACILITATOR, TWO_ROLES},
    "/dashboard/campus-manager": {CAMPUS_MANAGER},
    "/dashboard/teachers/analytics": {CAMPUS_MANAGER, PROGRAM_MANAGER, TWO_ROLES},
    "/dashboard/survey-create": {ADMIN, PROGRAM_MANAGER, TWO_ROLES},
    **{path: {ADMIN} for path in BACKEND},
}


@pytest.mark.parametrize("email", [None, ADMIN, PROGRAM_MANAGER, FACILITATOR, CAMPUS_MANAGER, LEA, TWO_ROLES])
def test_a_page_not_served_to_a_role_leads_home(email):
    client = sign_in(email)
    answers = {path: redirect(client, path) for path in SERVED}
    assert answers == {path: (200, None) if email in served else (307, "/") for path, served in SERVED.items()}


def test_signed_out_visitors_are_led_home():
    client = sign_in()
    assert redirect(client, "/dashboard/student") == (307, "/")
    assert redirect(client, "/api/surveys/2") == (303, "/")
