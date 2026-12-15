"""Le questionnaire d'un sondage : l'afficher et y répondre.

- `show_questionnaire` donne son contenu, et dit si un mail y est convié ;
- `submit_answers` contrôle puis enregistre les réponses d'un étudiant.

Un refus lève `QuestionnaireError`, dont `reason` dit la règle en cause ;
l'appelant choisit le statut et le texte. Le paquet ne connaît pas HTTP.
"""

from oceens.questionnaires._answers import NewAnswer, submit_answers
from oceens.questionnaires._content import Questionnaire, show_questionnaire
from oceens.questionnaires._errors import QuestionnaireError

__all__ = [
    "NewAnswer",
    "Questionnaire",
    "QuestionnaireError",
    "show_questionnaire",
    "submit_answers",
]
