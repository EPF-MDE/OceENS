"""Les statistiques des sondages affichés, une à une et en moyenne."""

import json

from typing import Dict, List
from sqlmodel import Session, func, select
from oceens.models import Stat, StatValue


def _get_color(color_scale:dict,score:float):
    """Renvoie la couleur associée à un score selon une échelle de seuils.

    color_scale mappe un seuil (max) → couleur. On renvoie la couleur du
    premier seuil que le score ne dépasse pas. None si aucun seuil ne convient.
    """
    color = None
    for threshold in color_scale:
        if (score <= float(threshold)):
            return color_scale[threshold]

    return color


def get_stats_by_survey(session: Session, surveys: List) -> Dict[int, Dict]:
    """Renvoie les stats calculées par sondage (uniquement les sondages fermés).

    Les sondages ouverts n'ont pas encore de StatValue ; on les ignore. Pour
    chaque sondage fermé, on joint StatValue à Stat pour enrichir chaque valeur
    de ses métadonnées d'affichage (couleur, libellé, suffixe...).
    """
    if not surveys:
        return {}
    
    stats_by_survey={}
    
    for survey in surveys:
        if survey["is_closed"]: #Not open
            stats_by_survey[survey["survey_id"]] = {sv[0].name:{'value':sv[0].value,'color':_get_color(json.loads(sv[1].color_scale),sv[0].value),'short':sv[1].short,'label':sv[1].label,'suffix':sv[1].suffix,'show_explicit_positive':sv[1].show_explicit_positive} for sv in session.exec(select(StatValue,Stat).join(Stat,Stat.name==StatValue.name).where(StatValue.survey_id==survey["survey_id"])).all()}
    return stats_by_survey


def get_avg_stats(session: Session, surveys: List) -> Dict[str, Dict]:
    """Moyenne, pour chaque stat existante, sa valeur sur les sondages fermés
    parmi ceux fournis (mêmes sondages que get_stats_by_survey : les sondages
    ouverts n'ont pas encore de StatValue)."""
    closed_survey_ids = [s["survey_id"] for s in surveys if s["is_closed"]]
    if not closed_survey_ids:
        return {}

    rows = session.exec(
        select(Stat, func.avg(StatValue.value), func.count(StatValue.value))
        .join(StatValue, Stat.name == StatValue.name)
        .where(StatValue.survey_id.in_(closed_survey_ids))
        .group_by(Stat.name)
    ).all()

    avg_stats = {}
    for stat, avg_value, count in rows:
        if avg_value is None or not count:
            continue
        avg_stats[stat.name] = {
            "value": avg_value,
            "color": _get_color(json.loads(stat.color_scale), avg_value),
            "short": stat.short,
            "label": stat.label,
            "suffix": stat.suffix,
            "show_explicit_positive": stat.show_explicit_positive,
            "surveys_count": count,
        }
    return avg_stats
