"""Les sondages : formulaire de création, lecture, création, statut, suppression, étudiants.

- `creation_form` donne les choix du formulaire, prérempli pour une duplication ;
- `get_survey` lit un sondage ;
- `create_survey`, `set_status` et `delete_survey` écrivent, et valident leur travail ;
- `list_students`, `add_students` et `remove_student` gèrent les étudiants conviés.

Un refus lève `SurveyError`, dont `reason` dit la règle en cause ; l'appelant
choisit le statut et le texte. Le paquet ne connaît pas HTTP.
"""

from oceens.surveys._creation import CreatedSurvey, NewModule, NewSurvey, create_survey
from oceens.surveys._deletion import delete_survey
from oceens.surveys._errors import SurveyError
from oceens.surveys._form import CreationForm, creation_form
from oceens.surveys._survey import get_survey, set_status
from oceens.surveys._students import (
    AddedStudents, SurveyStudent, add_students, list_students, remove_student,
)

__all__ = [
    "AddedStudents",
    "CreatedSurvey",
    "CreationForm",
    "NewModule",
    "NewSurvey",
    "SurveyError",
    "SurveyStudent",
    "add_students",
    "create_survey",
    "creation_form",
    "delete_survey",
    "get_survey",
    "list_students",
    "remove_student",
    "set_status",
]
