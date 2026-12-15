"""Les données affichées par les dashboards.

- `survey_board` réunit tout ce que montre la liste des sondages, commune aux
  dashboards responsable de programme, animateur, direction de campus et
  administrateur ;
- `student_surveys` réunit les sondages auxquels un étudiant est convié ;
- `teacher_satisfaction` réunit les scores de satisfaction des enseignants.

Qui a le droit de voir quoi se décide chez l'appelant : il passe les filières du
périmètre ou le mail de l'étudiant, le paquet ne connaît ni les rôles ni HTTP.
"""

from oceens.dashboards._filters import SurveyFilters
from oceens.dashboards._student_surveys import StudentSurveys, student_surveys
from oceens.dashboards._survey_board import SurveyBoard, survey_board
from oceens.dashboards._teacher_satisfaction import (
    TeacherSatisfaction,
    teacher_satisfaction,
)

__all__ = [
    "StudentSurveys",
    "SurveyBoard",
    "SurveyFilters",
    "TeacherSatisfaction",
    "student_surveys",
    "survey_board",
    "teacher_satisfaction",
]
