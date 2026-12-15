"""Les modèles de sondage et leur contenu.

- `list_templates` donne tous les modèles, avec leurs sections, questions et sondages ;
- `save_template`, `delete_template`, `toggle_template` et `duplicate_template`
  écrivent, et valident leur travail ;
- `save_section`, `delete_section`, `save_question` et `delete_question` de même,
  sur le contenu d'un modèle inactif.

Un refus lève `TemplateError`, dont `reason` dit la règle en cause ; l'appelant
choisit le statut et le texte. Le paquet ne connaît pas HTTP.
"""

from oceens.survey_templates._duplication import duplicate_template
from oceens.survey_templates._errors import TemplateError
from oceens.survey_templates._listing import SectionDetails, TemplateDetails, list_templates
from oceens.survey_templates._questions import delete_question, save_question
from oceens.survey_templates._sections import delete_section, save_section
from oceens.survey_templates._templates import delete_template, save_template, toggle_template

__all__ = [
    "SectionDetails",
    "TemplateDetails",
    "TemplateError",
    "delete_question",
    "delete_section",
    "delete_template",
    "duplicate_template",
    "list_templates",
    "save_question",
    "save_section",
    "save_template",
    "toggle_template",
]
