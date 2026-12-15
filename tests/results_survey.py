from pathlib import Path

from oceens.models import (
    Answer, Module, Option, Question, Section, Stat, Submission, Summary, Survey, Template,
)

RECORDED = Path(__file__).parent / "recorded"
SURVEY_ID = 7


def results_rows():
    return [
        Template(template_id=3, name="Complet", user_id=1, active=True),
        Section(section_id=11, template_id=3, name="Campus", order=1, section_type="C"),
        Section(section_id=12, template_id=3, name="Programme", order=2, section_type="P"),
        Section(section_id=13, template_id=3, name="Recommandation", order=3, section_type="R"),
        Section(section_id=14, template_id=3, name="Modules", order=4, section_type="ME"),
        Question(question_id=21, section_id=11, question_type="QCU_Satisfaction",
                 text_fr="Le campus de [CAMPUS] ?", text_en="The [CAMPUS] campus?"),
        Question(question_id=22, section_id=11, question_type="Question_ouverte",
                 text_fr="Pourquoi ?", text_en="Why?"),
        Question(question_id=23, section_id=12, question_type="QCU_Satisfaction",
                 text_fr="La formation [FORMATION] ?", text_en="The [FORMATION] program?"),
        Question(question_id=24, section_id=13, question_type="NPS", text_fr="Note ?", text_en="Score?"),
        Question(question_id=25, section_id=14, question_type="QCU_Attendance",
                 text_fr="Présent ?", text_en="Present?"),
        Question(question_id=26, section_id=14, question_type="QCU_Satisfaction",
                 text_fr="[MODULE] avec [ENSEIGNANT] ?", text_en="[MODULE] with [ENSEIGNANT]?"),
        Question(question_id=27, section_id=14, question_type="Question_ouverte",
                 text_fr="Un avis ?", text_en="A view?"),
        *[
            Option(option_id=first + place, question_id=question, text_fr=fr, text_en=en, is_positive=positive)
            for first, question in ((41, 21), (51, 23), (61, 26))
            for place, (fr, en, positive) in enumerate(
                [("Très satisfait", "Very satisfied", 1), ("Insatisfait", "Dissatisfied", 0)])
        ],
        Option(option_id=71, question_id=25, text_fr="Oui", text_en="Yes"),
        Option(option_id=72, question_id=25, text_fr="Non", text_en="No"),
        Survey(survey_id=SURVEY_ID, template_id=3, program="MECA", semester="S1", school_year="2026-2027", status=0),
        *[Submission(submission_id=number, survey_id=SURVEY_ID) for number in (11, 12, 13)],
        Module(module_id=11, survey_id=SURVEY_ID, name="Optique", ue="Physique",
               teacher="Anna Dupont, Zoé Roy", one_teacher_in_list=True),
        Module(module_id=12, survey_id=SURVEY_ID, name="Anglais", teacher="Tom O'neil"),
        Answer(submission_id=11, question_id=21, option_id=41),
        Answer(submission_id=12, question_id=21, option_id=42),
        Answer(submission_id=11, question_id=22, value="Lumineux"),
        Answer(submission_id=12, question_id=22, value="DÃ©gradÃ©"),
        Answer(submission_id=13, question_id=23, option_id=51),
        *[
            Answer(submission_id=submission, question_id=24, value=score)
            for submission, score in ((11, "10"), (12, "7"), (13, "3"), (13, "onze"))
        ],
        *[
            Answer(submission_id=submission, question_id=question, module_id=module, teacher=teacher,
                   option_id=option, value=value)
            for submission, question, module, teacher, option, value in [
                (11, 25, 11, "Anna Dupont", 71, None),
                (12, 25, 11, "anna DUPONT", 72, None),
                (11, 26, 11, "Anna Dupont", 61, None),
                (12, 26, 11, "anna DUPONT", 62, None),
                (11, 27, 11, "Anna Dupont", None, "Clair"),
                (12, 27, 11, "anna DUPONT", None, "Rapide"),
                (13, 26, 11, "Zoé Roy", 61, None),
                (13, 27, 12, "Tom O'neil", None, "Vivant"),
                (12, 27, 12, None, None, "Sans nom"),
            ]
        ],
        Stat(name="Campus", color_scale="{}", section_type="C", short="C", label="Campus", suffix="%", show_explicit_positive=0),
        Stat(name="Programme", color_scale="{}", section_type="P", short="P", label="Programme", suffix="%", show_explicit_positive=0),
        Stat(name="Recommandation", color_scale="{}", section_type="R", short="R", label="NPS", suffix="", show_explicit_positive=0),
        *[
            Summary(survey_id=SURVEY_ID, question_id=question, module_id=module, teacher=teacher, prompt_id=1,
                    http_status=status, summary_text=text, metadata_text="{}")
            for question, module, teacher, status, text in [
                (22, None, None, 200, "Campus apprécié"),
                (27, 11, "Anna Dupont", 200, "Cours clair"),
                (27, 12, "Tom O'neil", 0, None),
                (27, 12, "Zoé Roy", 200, "Sans réponse correspondante"),
            ]
        ],
    ]
