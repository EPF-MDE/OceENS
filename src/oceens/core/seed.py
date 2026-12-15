from sqlmodel import Session, delete, select
import logging
import os

import csv
import json
from oceens.models import (
    Program,
    User,
    Role,
    Template,
    Section,
    Question,
    Option,
    Module,
    Survey,
    SurveyStatus,
    Respondent,
    Answer,
    Submission,
    Prompt,
    LLMModelPrice,
    LLMProvider,
    Setting,
    Stat,
)
from oceens.core.database import engine
from oceens.seed_data import DATA_DIR
from oceens.core.settings_store import (
    DEFAULT_USD_TO_EUR,
    USD_TO_EUR_KEY,
    get_usd_to_eur,
    set_setting,
)

logger = logging.getLogger("uvicorn")



SEEDED_USERS = [
    {"user_id": 1, "mail": "antoine.gademer@epf.fr"},
    {"user_id": 2, "mail": "bob.leponge@epfedu.fr"},
    {"user_id": 3, "mail": "peter.parker@epfedu.fr"},
    {"user_id": 4, "mail": "mickey.mouse@epfedu.fr"},
    {"user_id": 5, "mail": "naruto.uzumaki@epfedu.fr"},
    {"user_id": 6, "mail": "yassine.gharbi@epfedu.fr"},
    {"user_id": 7, "mail": "arnaud.jousset@epf.fr"},
    {"user_id": 8, "mail": "etienne.gibaud@epf.fr"},
    {"user_id": 9, "mail": "oceens.student07@epf.fr"},
    {"user_id": 10, "mail": "oceens.student08@epf.fr"},
    {"user_id": 11, "mail": "oceens.student09@epf.fr"},
    {"user_id": 12, "mail": "oceens.student10@epf.fr"},
    {"user_id": 13, "mail": "oceens.student11@epf.fr"},
    {"user_id": 14, "mail": "oceens.student12@epf.fr"},
    {"user_id": 15, "mail": "oceens.student13@epf.fr"},
    {"user_id": 16, "mail": "oceens.student14@epf.fr"},
    {"user_id": 17, "mail": "oceens.student15@epf.fr"},
    {"user_id": 18, "mail": "oceens.student16@epf.fr"},
    {"user_id": 19, "mail": "oceens.student17@epf.fr"},
    {"user_id": 20, "mail": "oceens.student18@epf.fr"},
    {"user_id": 21, "mail": "oceens.student19@epf.fr"},
    {"user_id": 22, "mail": "oceens.student20@epf.fr"},
    {"user_id": 23, "mail": "oceens.facilitator@epf.fr"},
    {"user_id": 24, "mail": "oceens.program.manager@epf.fr"},
    {"user_id": 25, "mail": "oceens.campus.manager@epf.fr"},
]


SEEDED_ROLES = [
    {"user_id": 1, "role": "admin"},
    {"user_id": 1, "role": "program_manager:MDAI5"},
    {"user_id": 6, "role": "admin"},
    {"user_id": 6, "role": "campus_manager:Montpellier"},
    {"user_id": 7, "role": "admin"},
    {"user_id": 8, "role": "admin"},
    {"user_id": 23, "role": "facilitator:MDAI5"},
    {"user_id": 24, "role": "program_manager:MDAI5"},
    {"user_id": 25, "role": "campus_manager:Troyes"},
]


SEEDED_SUBMISSIONS = [
    {"submission_id": 1, "user_id": 1, "created_at": "2026-06-30 16:24:04"},
    {"submission_id": 2, "user_id": 2, "created_at": "2026-06-30 16:27:04"},
    {"submission_id": 3, "user_id": 3, "created_at": "2026-06-30 16:22:04"},
    {"submission_id": 4, "user_id": 4, "created_at": "2026-06-30 16:26:04"},
    {"submission_id": 5, "user_id": 5, "created_at": "2026-06-30 16:32:04"},
    {"submission_id": 6, "user_id": 6, "created_at": "2026-06-30 16:32:04"},
    {"submission_id": 7, "user_id": 9, "created_at": "2026-06-30 16:36:04"},
    {"submission_id": 8, "user_id": 10, "created_at": "2026-06-30 16:39:04"},
    {"submission_id": 9, "user_id": 11, "created_at": "2026-06-30 16:43:04"},
    {"submission_id": 10, "user_id": 12, "created_at": "2026-06-30 16:47:04"},
]


SEEDED_SURVEYS = [
    {
        "survey_id": 1,
        "program": "MDAI5",
        "campus": "Montpellier",
        "answers_file": "seed_answers.csv",
        "status": SurveyStatus.OPEN,
    },
    {
        "survey_id": 2,
        "program": "MDAI4",
        "campus": "Montpellier",
        "answers_file": "seed_answers_survey_2.csv",
        "status": SurveyStatus.OPEN,
    },
    {
        "survey_id": 3,
        "program": "MIAN5",
        "campus": "Saint-Nazaire",
        "answers_file": "seed_answers_survey_3.csv",
        "status": SurveyStatus.OPEN,
    },
    {
        "survey_id": 4,
        "program": "MDID5",
        "campus": "Troyes",
        "answers_file": "seed_answers_survey_4.csv",
        "status": SurveyStatus.CLOSED,
    },
]


def seed_users(session: Session):
    for user in SEEDED_USERS:
        session.merge(User(**user))
    session.commit()


def seed_roles(session: Session):
    for role in SEEDED_ROLES:
        session.merge(Role(**role))
    session.commit()


def seed_templates(session: Session):
    templates_data = [
        {"template_id": 1, "name": "Sondage_Semestriel_2025", "user_id": 1, "active": True},
        {"template_id": 2, "name": "Sondage_Court",            "user_id": 1, "active": True},
        {"template_id": 3, "name": "Évaluation_Pédagogique",   "user_id": 1, "active": True},
    ]
    for data in templates_data:
        session.merge(Template(**data))
    session.commit()


SEEDED_SECTIONS = [
    {
        "section_id": 1,
        "template_id": 1,
        "name": "Campus",
        "order": 1,
        "section_type": "C",
        "questions": [
            {
                "question_id": 1,
                "question_type": "QCU_Satisfaction",
                "language": "FR_EN",
                "text_fr": "Dans l'ensemble, par rapport à votre expérience étudiante à l'EPF sur le campus de [CAMPUS], vous êtes :",
                "text_en": "Overall, compared to your student experience at EPF on the [CAMPUS] campus, you are:",
                "is_optional": False,
                "options": [
                    {"option_id": 1, "text_fr": "Totalement satisfait", "text_en": "Totally satisfied", "is_positive": 1},
                    {"option_id": 2, "text_fr": "Très satisfait", "text_en": "Very satisfied", "is_positive": 1},
                    {"option_id": 3, "text_fr": "Plutôt satisfait", "text_en": "Somewhat satisfied", "is_positive": 1},
                    {"option_id": 4, "text_fr": "Plutôt pas satisfait", "text_en": "Somewhat dissatisfied", "is_positive": 0},
                    {"option_id": 5, "text_fr": "Pas du tout satisfait", "text_en": "Not at all satisfied", "is_positive": 0},
                    {"option_id": 6, "text_fr": "Totalement insatisfait", "text_en": "Totally dissatisfied", "is_positive": 0},
                ],
            },
            {
                "question_id": 2,
                "question_type": "QCM_Insatisfaction",
                "language": "FR_EN",
                "text_fr": "Votre insatisfaction est liée à un ou plusieurs des éléments suivants :",
                "text_en": "Your dissatisfaction is related to one or more of the following factors:",
                "is_optional": False,
                "options": [
                    {"option_id": 7, "text_fr": "La scolarité", "text_en": "The scolarity service", "is_positive": None},
                    {"option_id": 8, "text_fr": "Le service des examens", "text_en": "The examination service", "is_positive": None},
                    {"option_id": 9, "text_fr": "La direction", "text_en": "The management", "is_positive": None},
                    {"option_id": 10, "text_fr": "L'expérience associative", "text_en": "The associative experience", "is_positive": None},
                    {"option_id": 11, "text_fr": "Les locaux et les moyens à disposition", "text_en": "The buildings and resources available", "is_positive": None},
                    {"option_id": 12, "text_fr": "L'ambiance entre les élèves", "text_en": "The atmosphere among students", "is_positive": None},
                    {"option_id": 13, "text_fr": "L'ambiance avec le personnel", "text_en": "The atmosphere with staff", "is_positive": None},
                ],
            },
            {
                "question_id": 3,
                "question_type": "Question_ouverte",
                "language": "FR_EN",
                "text_fr": "Expliquez précisément en quoi vous n'êtes pas satisfait de votre expérience étudiante à l'EPF. N'hésitez pas à illustrer votre avis par des exemples et à proposer des pistes d'amélioration.",
                "text_en": "Explain precisely why you might feel dissatisfied by your student experience at EPF. Don't hesitate to illustrate your opinion with examples and to suggest ways for improvement.",
                "is_optional": False,
                "options": [],
            },
            {
                "question_id": 4,
                "question_type": "Question_ouverte",
                "language": "FR_EN",
                "text_fr": "Malgré votre réponse précédente, quels éléments positifs pouvez-vous quand même retenir ?",
                "text_en": "Despite your previous answer, what positive aspects can you still take away from this?",
                "is_optional": True,
                "options": [],
            },
            {
                "question_id": 5,
                "question_type": "Question_ouverte",
                "language": "FR_EN",
                "text_fr": "Expliquez précisément en quoi vous êtes satisfait de votre expérience étudiante à l'EPF. N'hésitez pas à illustrer votre avis par des exemples.",
                "text_en": "Explain precisely why you might feel satisfied by your student experience at EPF. Don't hesitate to illustrate your opinion with examples.",
                "is_optional": True,
                "options": [],
            },
        ],
    },
    {
        "section_id": 2,
        "template_id": 1,
        "name": "Formation",
        "order": 2,
        "section_type": "P",
        "questions": [
            {
                "question_id": 6,
                "question_type": "QCU_Satisfaction",
                "language": "FR_EN",
                "text_fr": "Dans l'ensemble, par rapport à votre expérience globale de la formation [FORMATION] sur le campus de [CAMPUS], vous êtes :",
                "text_en": "Overall, compared to your overall experience of the [FORMATION] program on the [CAMPUS] campus, you are:",
                "is_optional": False,
                "options": [
                    {"option_id": 14, "text_fr": "Totalement satisfait", "text_en": "Totally satisfied", "is_positive": 1},
                    {"option_id": 15, "text_fr": "Très satisfait", "text_en": "Very satisfied", "is_positive": 1},
                    {"option_id": 16, "text_fr": "Plutôt satisfait", "text_en": "Somewhat satisfied", "is_positive": 1},
                    {"option_id": 17, "text_fr": "Plutôt pas satisfait", "text_en": "Somewhat dissatisfied", "is_positive": 0},
                    {"option_id": 18, "text_fr": "Pas du tout satisfait", "text_en": "Not at all satisfied", "is_positive": 0},
                    {"option_id": 19, "text_fr": "Totalement insatisfait", "text_en": "Totally dissatisfied", "is_positive": 0},
                ],
            },
            {
                "question_id": 7,
                "question_type": "QCM_Insatisfaction",
                "language": "FR_EN",
                "text_fr": "Votre insatisfaction est liée à un ou plusieurs des éléments suivants :",
                "text_en": "Your dissatisfaction is related to one or more of the following factors:",
                "is_optional": False,
                "options": [
                    {"option_id": 20, "text_fr": "L'emploi du temps", "text_en": "Timetable", "is_positive": None},
                    {"option_id": 21, "text_fr": "Les examens et évaluations", "text_en": "Exams and assessments", "is_positive": None},
                    {"option_id": 22, "text_fr": "La disponibilité du Responsable Pédagogique", "text_en": "Availability of the Academic Advisor", "is_positive": None},
                    {"option_id": 23, "text_fr": "L'accompagnement du Responsable Pédagogique", "text_en": "Support from the Academic Advisor", "is_positive": None},
                ],
            },
            {
                "question_id": 8,
                "question_type": "Question_ouverte",
                "language": "FR_EN",
                "text_fr": "Expliquez précisément en quoi vous n'êtes pas satisfait de votre expérience étudiante à l'EPF. N'hésitez par exemple à illustrer votre avis par des exemples.",
                "text_en": "Explain precisely why you might feel dissatisfied by your student experience at EPF. Don't hesitate to illustrate your opinion with examples.",
                "is_optional": False,
                "options": [],
            },
            {
                "question_id": 9,
                "question_type": "Question_ouverte",
                "language": "FR_EN",
                "text_fr": "Malgré votre réponse précédente, quels éléments positifs pouvez-vous quand même retenir ?",
                "text_en": "Despite your previous answer, what positive aspects can you still take away from this?",
                "is_optional": True,
                "options": [],
            },
            {
                "question_id": 10,
                "question_type": "Question_ouverte",
                "language": "FR_EN",
                "text_fr": "Expliquez précisément en quoi vous êtes satisfait de votre expérience étudiante à l'EPF. N'hésitez pas à illustrer votre avis par des exemples.",
                "text_en": "Explain precisely why you might feel satisfied by your student experience at EPF. Don't hesitate to illustrate your opinion with examples.",
                "is_optional": True,
                "options": [],
            },
        ],
    },
    {
        "section_id": 3,
        "template_id": 1,
        "name": "Module / Enseignant",
        "order": 3,
        "section_type": "ME",
        "questions": [
            {
                "question_id": 11,
                "question_type": "QCU_Attendance",
                "language": "FR_EN",
                "text_fr": "Avez-vous suivi ce module ?",
                "text_en": "Did you take this module?",
                "is_optional": False,
                "options": [
                    {"option_id": 24, "text_fr": "Oui", "text_en": "Yes", "is_positive": 1},
                    {"option_id": 25, "text_fr": "Non", "text_en": "No", "is_positive": 0},
                ],
            },
            {
                "question_id": 12,
                "question_type": "QCU_Satisfaction",
                "language": "FR_EN",
                "text_fr": "Dans l'ensemble, pour le module [MODULE] avec l'enseignant [ENSEIGNANT], en tenant compte de l'organisation, des ressources et de la pédagogie, vous êtes :",
                "text_en": "Overall, for the module [MODULE] with the teacher [ENSEIGNANT], taking into account the organization, resources and pedagogy, you are:",
                "is_optional": False,
                "options": [
                    {"option_id": 26, "text_fr": "Totalement satisfait", "text_en": "Totally satisfied", "is_positive": 1},
                    {"option_id": 27, "text_fr": "Très satisfait", "text_en": "Very satisfied", "is_positive": 1},
                    {"option_id": 28, "text_fr": "Plutôt satisfait", "text_en": "Somewhat satisfied", "is_positive": 1},
                    {"option_id": 29, "text_fr": "Plutôt pas satisfait", "text_en": "Somewhat dissatisfied", "is_positive": 0},
                    {"option_id": 30, "text_fr": "Pas du tout satisfait", "text_en": "Not at all satisfied", "is_positive": 0},
                    {"option_id": 31, "text_fr": "Totalement insatisfait", "text_en": "Totally dissatisfied", "is_positive": 0},
                ],
            },
            {
                "question_id": 13,
                "question_type": "QCM_Insatisfaction",
                "language": "FR_EN",
                "text_fr": "Votre insatisfaction est liée à un ou plusieurs des éléments suivants :",
                "text_en": "Your dissatisfaction is related to one or more of the following factors:",
                "is_optional": False,
                "options": [
                    {"option_id": 32, "text_fr": "L'organisation des séances et du module", "text_en": "The organization of the sessions and of the module", "is_positive": None},
                    {"option_id": 33, "text_fr": "Les pré-requis et les objectifs du module", "text_en": "The prerequisites and objectives of the module", "is_positive": None},
                    {"option_id": 34, "text_fr": "Les ressources pédagogiques mises à disposition", "text_en": "The teaching resources made available", "is_positive": None},
                    {"option_id": 35, "text_fr": "Les évaluations associées au module", "text_en": "The assessments associated with the module", "is_positive": None},
                    {"option_id": 36, "text_fr": "L'intérêt du module dans le cursus", "text_en": "The relevance of the module in the program", "is_positive": None},
                    {"option_id": 37, "text_fr": "Les explications et les retours de l'enseignant", "text_en": "The teacher's explanations and feedback", "is_positive": None},
                    {"option_id": 38, "text_fr": "L'implication et la disponibilité de l'enseignant", "text_en": "The teacher's involvement and availability", "is_positive": None},
                    {"option_id": 39, "text_fr": "L'attitude professionnelle et juste de l'enseignant", "text_en": "The teacher's professional and fair attitude", "is_positive": None},
                ],
            },
            {
                "question_id": 14,
                "question_type": "Question_ouverte",
                "language": "FR_EN",
                "text_fr": "Expliquez précisément en quoi vous n'êtes pas satisfait du ou des points choisis ci-dessus. N'hésitez pas à illustrer votre avis par des exemples.",
                "text_en": "Explain specifically why you are not satisfied with the point(s) chosen above. Please feel free to illustrate your opinion with examples.",
                "is_optional": False,
                "options": [],
            },
            {
                "question_id": 15,
                "question_type": "Question_ouverte",
                "language": "FR_EN",
                "text_fr": "Malgré votre réponse précédente, quels éléments positifs pouvez-vous quand même retenir ?",
                "text_en": "Despite your previous answer, what positive aspects can you still take away from this?",
                "is_optional": True,
                "options": [],
            },
            {
                "question_id": 16,
                "question_type": "Question_ouverte",
                "language": "FR_EN",
                "text_fr": "Expliquez précisément en quoi vous êtes satisfait par l'expérience de ce module avec cet enseignant(e). N'hésitez pas à illustrer votre avis par des exemples.",
                "text_en": "Explain precisely why you might feel satisfied by your experience in this course with this teacher. Don't hesitate to illustrate your opinion with examples.",
                "is_optional": True,
                "options": [],
            },
        ],
    },
    {
        "section_id": 4,
        "template_id": 1,
        "name": "Recommandation",
        "order": 4,
        "section_type": "R",
        "questions": [
            {
                "question_id": 17,
                "question_type": "NPS",
                "language": "FR_EN",
                "text_fr": "Seriez-vous prêts à recommander la formation à un ami ?",
                "text_en": "Would you recommend the program to a friend?",
                "is_optional": False,
                "options": [],
            },
        ],
    },
    {
        "section_id": 5,
        "template_id": 2,
        "name": "Campus",
        "order": 1,
        "section_type": "C",
        "questions": [
            {
                "question_id": 18,
                "question_type": "QCU_Satisfaction",
                "language": "FR_EN",
                "text_fr": "Comment évaluez-vous votre satisfaction globale vis-à-vis de la vie sur le campus ?",
                "text_en": "How would you rate your overall satisfaction with campus life?",
                "is_optional": False,
                "options": [
                    {"option_id": 40, "text_fr": "Totalement satisfait", "text_en": "Totally satisfied", "is_positive": 1},
                    {"option_id": 41, "text_fr": "Très satisfait", "text_en": "Very satisfied", "is_positive": 1},
                    {"option_id": 42, "text_fr": "Plutôt satisfait", "text_en": "Somewhat satisfied", "is_positive": 1},
                    {"option_id": 43, "text_fr": "Plutôt pas satisfait", "text_en": "Somewhat dissatisfied", "is_positive": 0},
                    {"option_id": 44, "text_fr": "Pas du tout satisfait", "text_en": "Not at all satisfied", "is_positive": 0},
                    {"option_id": 45, "text_fr": "Totalement insatisfait", "text_en": "Totally dissatisfied", "is_positive": 0},
                ],
            },
            {
                "question_id": 19,
                "question_type": "Question_ouverte",
                "language": "FR_EN",
                "text_fr": "Avez-vous des suggestions pour améliorer la vie sur le campus ?",
                "text_en": "Do you have any suggestions to improve campus life?",
                "is_optional": True,
                "options": [],
            },
        ],
    },
    {
        "section_id": 6,
        "template_id": 2,
        "name": "Formation",
        "order": 2,
        "section_type": "P",
        "questions": [
            {
                "question_id": 20,
                "question_type": "QCU_Satisfaction",
                "language": "FR_EN",
                "text_fr": "Comment évaluez-vous votre satisfaction globale vis-à-vis de votre formation ce semestre ?",
                "text_en": "How would you rate your overall satisfaction with your program this semester?",
                "is_optional": False,
                "options": [
                    {"option_id": 46, "text_fr": "Totalement satisfait", "text_en": "Totally satisfied", "is_positive": 1},
                    {"option_id": 47, "text_fr": "Très satisfait", "text_en": "Very satisfied", "is_positive": 1},
                    {"option_id": 48, "text_fr": "Plutôt satisfait", "text_en": "Somewhat satisfied", "is_positive": 1},
                    {"option_id": 49, "text_fr": "Plutôt pas satisfait", "text_en": "Somewhat dissatisfied", "is_positive": 0},
                    {"option_id": 50, "text_fr": "Pas du tout satisfait", "text_en": "Not at all satisfied", "is_positive": 0},
                    {"option_id": 51, "text_fr": "Totalement insatisfait", "text_en": "Totally dissatisfied", "is_positive": 0},
                ],
            },
            {
                "question_id": 21,
                "question_type": "Question_ouverte",
                "language": "FR_EN",
                "text_fr": "Qu'est-ce qui vous a le plus marqué dans votre formation ce semestre ? (positif ou négatif)",
                "text_en": "What stood out the most to you about your program this semester? (positive or negative)",
                "is_optional": True,
                "options": [],
            },
        ],
    },
    {
        "section_id": 7,
        "template_id": 2,
        "name": "Module / Enseignant",
        "order": 3,
        "section_type": "ME",
        "questions": [
            {
                "question_id": 22,
                "question_type": "QCU_Attendance",
                "language": "FR_EN",
                "text_fr": "Avez-vous suivi ce module ?",
                "text_en": "Did you attend this module?",
                "is_optional": False,
                "options": [
                    {"option_id": 58, "text_fr": "Oui", "text_en": "Yes", "is_positive": 1},
                    {"option_id": 59, "text_fr": "Non", "text_en": "No", "is_positive": 0},
                ],
            },
            {
                "question_id": 23,
                "question_type": "QCU_Satisfaction",
                "language": "FR_EN",
                "text_fr": "Comment évaluez-vous ce module et l'enseignant(e) en quelques mots ?",
                "text_en": "How would you rate this module and the teacher overall?",
                "is_optional": False,
                "options": [
                    {"option_id": 52, "text_fr": "Totalement satisfait", "text_en": "Totally satisfied", "is_positive": 1},
                    {"option_id": 53, "text_fr": "Très satisfait", "text_en": "Very satisfied", "is_positive": 1},
                    {"option_id": 54, "text_fr": "Plutôt satisfait", "text_en": "Somewhat satisfied", "is_positive": 1},
                    {"option_id": 55, "text_fr": "Plutôt pas satisfait", "text_en": "Somewhat dissatisfied", "is_positive": 0},
                    {"option_id": 56, "text_fr": "Pas du tout satisfait", "text_en": "Not at all satisfied", "is_positive": 0},
                    {"option_id": 57, "text_fr": "Totalement insatisfait", "text_en": "Totally dissatisfied", "is_positive": 0},
                ],
            },
            {
                "question_id": 24,
                "question_type": "Question_ouverte",
                "language": "FR_EN",
                "text_fr": "Un commentaire libre sur ce module ou cet(te) enseignant(e) ?",
                "text_en": "Any free comment about this module or teacher?",
                "is_optional": True,
                "options": [],
            },
        ],
    },
    {
        "section_id": 8,
        "template_id": 2,
        "name": "Recommandation",
        "order": 4,
        "section_type": "R",
        "questions": [
            {
                "question_id": 25,
                "question_type": "NPS",
                "language": "FR_EN",
                "text_fr": "Recommanderiez-vous cette formation à un ami ou un collègue ?",
                "text_en": "Would you recommend this program to a friend or colleague?",
                "is_optional": False,
                "options": [],
            },
        ],
    },
    {
        "section_id": 9,
        "template_id": 3,
        "name": "Module / Enseignant",
        "order": 1,
        "section_type": "ME",
        "questions": [
            {
                "question_id": 26,
                "question_type": "QCU_Attendance",
                "language": "FR_EN",
                "text_fr": "Avez-vous participé à ce module ?",
                "text_en": "Did you participate in this module?",
                "is_optional": False,
                "options": [
                    {"option_id": 60, "text_fr": "Oui", "text_en": "Yes", "is_positive": 1},
                    {"option_id": 61, "text_fr": "Non", "text_en": "No", "is_positive": 0},
                ],
            },
            {
                "question_id": 27,
                "question_type": "QCU_Satisfaction",
                "language": "FR_EN",
                "text_fr": "Dans l'ensemble, êtes-vous satisfait(e) de la qualité pédagogique de ce module ?",
                "text_en": "Overall, are you satisfied with the teaching quality of this module?",
                "is_optional": False,
                "options": [
                    {"option_id": 62, "text_fr": "Totalement satisfait", "text_en": "Totally satisfied", "is_positive": 1},
                    {"option_id": 63, "text_fr": "Très satisfait", "text_en": "Very satisfied", "is_positive": 1},
                    {"option_id": 64, "text_fr": "Plutôt satisfait", "text_en": "Somewhat satisfied", "is_positive": 1},
                    {"option_id": 65, "text_fr": "Plutôt pas satisfait", "text_en": "Somewhat dissatisfied", "is_positive": 0},
                    {"option_id": 66, "text_fr": "Pas du tout satisfait", "text_en": "Not at all satisfied", "is_positive": 0},
                    {"option_id": 67, "text_fr": "Totalement insatisfait", "text_en": "Totally dissatisfied", "is_positive": 0},
                ],
            },
            {
                "question_id": 28,
                "question_type": "QCM_Insatisfaction",
                "language": "FR_EN",
                "text_fr": "Si vous n'êtes pas satisfait(e), quels aspects ont posé problème ?",
                "text_en": "If you are not satisfied, which aspects were problematic?",
                "is_optional": False,
                "options": [
                    {"option_id": 68, "text_fr": "L'organisation des séances", "text_en": "The organization of sessions", "is_positive": None},
                    {"option_id": 69, "text_fr": "Les objectifs et pré-requis du module", "text_en": "The module objectives and prerequisites", "is_positive": None},
                    {"option_id": 70, "text_fr": "Les ressources pédagogiques", "text_en": "Teaching resources", "is_positive": None},
                    {"option_id": 71, "text_fr": "Les méthodes d'évaluation", "text_en": "Assessment methods", "is_positive": None},
                    {"option_id": 72, "text_fr": "La qualité des explications", "text_en": "Quality of explanations", "is_positive": None},
                    {"option_id": 73, "text_fr": "La disponibilité de l'enseignant(e)", "text_en": "Teacher availability", "is_positive": None},
                ],
            },
            {
                "question_id": 29,
                "question_type": "Question_ouverte",
                "language": "FR_EN",
                "text_fr": "Quels points forts avez-vous appréciés dans ce module ?",
                "text_en": "What strengths did you appreciate in this module?",
                "is_optional": True,
                "options": [],
            },
            {
                "question_id": 30,
                "question_type": "Question_ouverte",
                "language": "FR_EN",
                "text_fr": "Quelles améliorations suggèreriez-vous pour ce module ?",
                "text_en": "What improvements would you suggest for this module?",
                "is_optional": True,
                "options": [],
            },
        ],
    },
    {
        "section_id": 10,
        "template_id": 3,
        "name": "Recommandation",
        "order": 2,
        "section_type": "R",
        "questions": [
            {
                "question_id": 31,
                "question_type": "NPS",
                "language": "FR_EN",
                "text_fr": "Dans quelle mesure recommanderiez-vous cette formation à quelqu'un de votre entourage ?",
                "text_en": "To what extent would you recommend this program to someone you know?",
                "is_optional": False,
                "options": [],
            },
        ],
    },
]


def seed_sections(session: Session):
    for section in SEEDED_SECTIONS:
        columns = {name: value for name, value in section.items() if name != "questions"}
        session.merge(Section(**columns))
    session.commit()


def seed_questions(session: Session):
    for section in SEEDED_SECTIONS:
        for question in section["questions"]:
            columns = {name: value for name, value in question.items() if name != "options"}
            session.merge(Question(section_id=section["section_id"], **columns))
    session.commit()


def seed_options(session: Session):
    for section in SEEDED_SECTIONS:
        for question in section["questions"]:
            for option in question["options"]:
                session.merge(Option(question_id=question["question_id"], **option))
    session.commit()


def _normalize_header(value: str) -> str:
    return (
        (value or "")
        .strip()
        .lower()
        .replace("é", "e")
        .replace("è", "e")
        .replace("ê", "e")
        .replace("à", "a")
        .replace(" ", "_")
    )


def _get_csv_value(row: dict, *possible_names: str) -> str:
    normalized_row = {_normalize_header(key): value for key, value in row.items()}

    for name in possible_names:
        key = _normalize_header(name)
        if key in normalized_row:
            return (normalized_row[key] or "").strip()

    return ""


def seed_programs(session: Session):
    session.exec(delete(Program))

    csv_path = DATA_DIR / "Program_list.csv"

    if not csv_path.exists():
        logger.warning("[SEED] %s introuvable.", csv_path)
        return

    inserted = 0

    with csv_path.open("r", encoding="utf-8-sig", newline="") as csv_file:
        sample = csv_file.read(2048)
        csv_file.seek(0)

        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=";,")
        except csv.Error:
            dialect = csv.excel
            dialect.delimiter = ";"

        reader = csv.reader(csv_file, dialect=dialect)

        for row in reader:
            if len(row) < 3:
                continue

            code = (row[0] or "").strip().upper()
            name = (row[1] or "").strip()
            campus = (row[2] or "").strip()

            if not code or not name or not campus:
                continue

            program = Program(
                code=code,
                name=name,
                campus=campus,
            )

            session.merge(program)
            inserted += 1

    session.commit()
    logger.debug(
        f"[SEED] {inserted} programme(s) inséré(s)/mis à jour depuis Liste_Formations.csv."
    )


def seed_surveys(session: Session):
    for survey_data in SEEDED_SURVEYS:
        program = session.get(Program, survey_data["program"])
        if program is None or program.campus != survey_data["campus"]:
            raise ValueError(
                "Formation de seed absente ou campus incohérent : "
                f"{survey_data['program']} / {survey_data['campus']}"
            )

        survey = Survey(
            template_id=1,
            survey_id=survey_data["survey_id"],
            program=survey_data["program"],
            semester="Automne",
            status=survey_data["status"],
            school_year="2026-2027",
            password=None,
        )
        session.merge(survey)
    session.commit()


SEEDED_MODULES = [
    {
        "module_id": 1,
        "name": "Introduction to Cloud",
        "teacher": "Théo B.",
        "ue": "UE1 – Software as a Service",
        "one_teacher_in_list": False,
    },
    {
        "module_id": 2,
        "name": "Coding Agents Management",
        "teacher": "Xavier C.",
        "ue": "UE1 – Software as a Service",
        "one_teacher_in_list": False,
    },
    {
        "module_id": 3,
        "name": "Complex Web Services",
        "teacher": "Xavier C.",
        "ue": "UE1 – Software as a Service",
        "one_teacher_in_list": False,
    },
    {
        "module_id": 4,
        "name": "Machine Learning and Deep Learning",
        "teacher": "Thalita D.",
        "ue": "UE2 – Machine Learning Theory & Practice",
        "one_teacher_in_list": False,
    },
    {
        "module_id": 5,
        "name": "Natural Language Processing",
        "teacher": "Maksim K.",
        "ue": "UE2 – Machine Learning Theory & Practice",
        "one_teacher_in_list": False,
    },
    {
        "module_id": 6,
        "name": "GenAI : Applied Large Language Models",
        "teacher": "Enzo F.",
        "ue": "UE2 – Machine Learning Theory & Practice",
        "one_teacher_in_list": False,
    },
    {
        "module_id": 7,
        "name": "Data Governance and Data Quality Management",
        "teacher": "Cédrine M., Daniel B.",
        "ue": "UE3 – Data Strategy",
        "one_teacher_in_list": False,
    },
    {
        "module_id": 8,
        "name": "Cybersecurity and Data Protection",
        "teacher": "Florian L.",
        "ue": "UE3 – Data Strategy",
        "one_teacher_in_list": False,
    },
    {
        "module_id": 9,
        "name": "Analytics & Experimentation",
        "teacher": "Issame B.",
        "ue": "UE3 – Data Strategy",
        "one_teacher_in_list": False,
    },
    {
        "module_id": 10,
        "name": "Data and Ethics",
        "teacher": "Ikram C.",
        "ue": "UE4 – Responsible Data Science",
        "one_teacher_in_list": False,
    },
    {
        "module_id": 11,
        "name": "Data Law",
        "teacher": "Joey B. F., Robert R., Hannah G.",
        "ue": "UE4 – Responsible Data Science",
        "one_teacher_in_list": False,
    },
    {
        "module_id": 12,
        "name": "Socio-Ecological impact of IT",
        "teacher": "Sonia T., Sylvie M.",
        "ue": "UE4 – Responsible Data Science",
        "one_teacher_in_list": False,
    },
    {
        "module_id": 13,
        "name": "Unmodelable Reality",
        "teacher": "Valentin B.",
        "ue": "UE4 – Responsible Data Science",
        "one_teacher_in_list": False,
    },
    {
        "module_id": 14,
        "name": "Time Series Analysis",
        "teacher": "Abdoul Salam D.",
        "ue": "UE5A – Advanced Machine Learning",
        "one_teacher_in_list": False,
    },
    {
        "module_id": 15,
        "name": "From Poc to Prod",
        "teacher": "Guillaume D.",
        "ue": "UE5A – Advanced Machine Learning",
        "one_teacher_in_list": False,
    },
    {
        "module_id": 16,
        "name": "Data Mining and Machine Learning on Graphs",
        "teacher": "Domenico M.",
        "ue": "UE5A – Advanced Machine Learning",
        "one_teacher_in_list": False,
    },
    {
        "module_id": 17,
        "name": "Remote Sensing and Computer Vision with Machine Learning",
        "teacher": "Abelle C., Antoine G.",
        "ue": "UE5A – Advanced Machine Learning",
        "one_teacher_in_list": False,
    },
    {
        "module_id": 18,
        "name": "Semester's project (Agile Coach)",
        "teacher": "Olivier D., Luigi N.",
        "ue": "UE6A – Major’s Project S9",
        "one_teacher_in_list": True,
    },
    {
        "module_id": 19,
        "name": "Semester's project (Engineering Coach)",
        "teacher": "Thalita D., Xavier C.",
        "ue": "UE6A – Major’s Project S9",
        "one_teacher_in_list": True,
    },
    {
        "module_id": 20,
        "name": "Professionalization",
        "teacher": "Louis G.",
        "ue": "UE6A – Major’s Project S9",
        "one_teacher_in_list": False,
    },
]


def seed_modules(session: Session):
    for survey_data in SEEDED_SURVEYS:
        module_offset = (survey_data["survey_id"] - 1) * len(SEEDED_MODULES)
        for module in SEEDED_MODULES:
            columns = {**module, "module_id": module["module_id"] + module_offset}
            session.merge(Module(survey_id=survey_data["survey_id"], **columns))
    session.commit()


def seed_respondents(session: Session):
    for survey_data in SEEDED_SURVEYS:
        for seeded in SEEDED_SUBMISSIONS:
            respondent = Respondent(
                survey_id=survey_data["survey_id"],
                user_id=seeded["user_id"],
                submission_date=seeded["created_at"],
            )
            session.merge(respondent)
    session.commit()


def seed_submissions(session: Session):
    submissions_per_survey = len(SEEDED_SUBMISSIONS)
    for survey_data in SEEDED_SURVEYS:
        submission_offset = (
            survey_data["survey_id"] - 1
        ) * submissions_per_survey
        for seeded in SEEDED_SUBMISSIONS:
            submission = Submission(
                survey_id=survey_data["survey_id"],
                submission_id=seeded["submission_id"] + submission_offset,
                created_at=seeded["created_at"],
            )
            session.merge(submission)
    session.commit()


STAT_COLOR_THRESHOLDS = {
    "campus_satisfaction": {"color_scale":{20: "red", 50: "orange", 100: "green"},"section_type":"C", "short":"C","label":"Satisfaction campus","suffix":"%","show_explicit_positive":False},
    "program_satisfaction": {"color_scale":{20: "red", 50: "orange", 100: "green"},"section_type":"P", "short":"F","label":"Satisfaction formation","suffix":"%","show_explicit_positive":False},
    "recommendation_score": {"color_scale":{-33: "red", 33: "orange", 100: "green"},"section_type":"R", "short":"NPS","label":"Score de recommandation","suffix":"","show_explicit_positive":True},
}

def seed_stats(session: Session):
    for stat in STAT_COLOR_THRESHOLDS:
        stats = Stat(
            name=stat,
            color_scale=json.dumps(STAT_COLOR_THRESHOLDS[stat]["color_scale"]),
            section_type=STAT_COLOR_THRESHOLDS[stat]["section_type"],
            short=STAT_COLOR_THRESHOLDS[stat]["short"],
            label=STAT_COLOR_THRESHOLDS[stat]["label"],
            suffix=STAT_COLOR_THRESHOLDS[stat]["suffix"],

            show_explicit_positive=STAT_COLOR_THRESHOLDS[stat]["show_explicit_positive"],
        )
        session.add(stats)
    session.commit()


def seed_answers(session: Session):
    for survey_data in SEEDED_SURVEYS:
        csv_path = DATA_DIR / survey_data["answers_file"]

        if not csv_path.exists():
            logger.warning(f"[SEED] {csv_path} introuvable.")
            continue

        with csv_path.open("r", encoding="utf-8-sig", newline="") as csv_file:
            reader = csv.reader(csv_file, delimiter=";")
            next(reader, None)
            for r_data in reader:
                answer = Answer(
                    submission_id=int(r_data[0]),
                    question_id=int(r_data[1]),
                    module_id=int(r_data[2]) if r_data[2] else None,
                    teacher=r_data[3] or None,
                    option_id=int(r_data[4]) if r_data[4] else None,
                    value=r_data[5] or None,
                )

                session.add(answer)

    session.commit()

DEFAULT_PROVIDER_NAME = "Ollama EPF"


def _setting(name, default):
    return os.environ.get(name, "").strip() or default


def seed_llm_providers(session: Session):
    existing = session.exec(
        select(LLMProvider).where(LLMProvider.name == DEFAULT_PROVIDER_NAME)
    ).first()
    if existing:
        return

    session.add(
        LLMProvider(
            name=DEFAULT_PROVIDER_NAME,
            api_type=_setting("DEFAULT_PROVIDER_API_TYPE", "ollama"),
            base_url=_setting(
                "DEFAULT_PROVIDER_BASE_URL", "https://locallm.mde.epf.fr/ollama"
            ),
            api_key_env=_setting("DEFAULT_PROVIDER_KEY_ENV", "LLM_API_KEY"),
            default_model=_setting("DEFAULT_PROVIDER_MODEL", "gemma4:26b"),
            is_active=True,
        )
    )
    session.commit()


_ANTHROPIC_USD_PER_MTOK = (
    ("claude-opus-5", 5.00, 25.00),
    ("claude-sonnet-5", 3.00, 15.00),
    ("claude-haiku-4-5", 1.00, 5.00),
)

EPF_FLAT_COST_EUR = (0.02, 0.05)


def default_model_prices(usd_to_eur=DEFAULT_USD_TO_EUR):
    prices = [
        (
            "gemma4:26b",
            EPF_FLAT_COST_EUR[0],
            EPF_FLAT_COST_EUR[1],
            0.0,
            0.0,
            "Ollama auto-hébergé (EPF) : 2 à 5 centimes par synthèse, tout inclus "
            "(GPU, électricité, amortissement)",
        )
    ]

    note = (
        f"Grille publique Anthropic, convertie de USD au taux {usd_to_eur} "
        "— à revérifier"
    )
    for model, price_in, price_out in _ANTHROPIC_USD_PER_MTOK:
        prices.append(
            (model, 0.0, 0.0, price_in * usd_to_eur, price_out * usd_to_eur, note)
        )

    return tuple(prices)


def seed_model_prices(session: Session):
    usd_to_eur = get_usd_to_eur(session)

    for model, flat_min, flat_max, price_in, price_out, note in default_model_prices(
        usd_to_eur
    ):
        existing = session.exec(
            select(LLMModelPrice).where(
                LLMModelPrice.model == model,
                LLMModelPrice.provider_id.is_(None),
            )
        ).first()
        if existing:
            continue

        session.add(
            LLMModelPrice(
                model=model,
                provider_id=None,
                flat_cost_min=flat_min,
                flat_cost_max=flat_max,
                input_price_per_mtok=price_in,
                output_price_per_mtok=price_out,
                note=note,
            )
        )

    session.commit()


def seed_settings(session: Session):
    if session.get(Setting, USD_TO_EUR_KEY) is None:
        set_setting(
            session,
            USD_TO_EUR_KEY,
            DEFAULT_USD_TO_EUR,
            description="Taux dollar → euro appliqué aux tarifs saisis en dollars.",
        )


def seed_prompts(session: Session):
    prompt = Prompt(
        description="Phrases représentatives (positives et négatives)",
        model=None,
        prompt_text="""
Tu trouveras ci-dessous une une liste de réponses à une question de satisfaction.
1/ Regroupe les phrases positives et les phrases négatives en deux catégories sous forme de liste à puce avec une phrase par ligne). En cas de doublon, ne met qu'une seule ligne et rajoute le nombre d’occurrences entre parenthèse. Si une catégorie est vide ne l'affiche pas.
2/ Si il y a plus de trois phrases dans la catégorie, affiche les trois phrases les plus représentatives de la catégories. Si une catégorie est vide ne l'affiche pas.
3/ Ordonne les phrases de la plus pertinente à la moins pertinente.  Si une catégorie est vide ne l'affiche pas.
CONSERVES TOUJOURS LES VERBATIMS DES REPONSES.

Réponses : ```{ANSWERS}```
"""
    )
    session.merge(
        prompt
    )
    session.commit()


def seed_all_if_necessary():
    with Session(engine) as session:
        seed_programs(session)

        seed_llm_providers(session)

        seed_settings(session)

        seed_model_prices(session)

        database_is_empty = session.query(User).first() is None

        if database_is_empty:
            seed_users(session)
            seed_roles(session)

            seed_templates(session)
            seed_sections(session)
            seed_questions(session)
            seed_options(session)

            seed_surveys(session)
            seed_modules(session)
            seed_respondents(session)
            seed_submissions(session)

            seed_answers(session)

            seed_prompts(session)

            seed_stats(session)

            logger.debug("Database seeding completed successfully!")
