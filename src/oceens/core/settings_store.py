import logging

from oceens.models import Setting

logger = logging.getLogger("uvicorn.error")

USD_TO_EUR_KEY = "usd_to_eur_rate"

DEFAULT_USD_TO_EUR = 0.92


def get_setting(session, key, default=None):
    row = session.get(Setting, key)
    return row.value if row and row.value is not None else default


def set_setting(session, key, value, description=None):
    row = session.get(Setting, key)
    if row is None:
        row = Setting(key=key, description=description)
    row.value = str(value)
    if description:
        row.description = description
    session.add(row)
    session.commit()
    return row


def get_usd_to_eur(session):
    raw = get_setting(session, USD_TO_EUR_KEY)
    if raw is None:
        return DEFAULT_USD_TO_EUR

    try:
        rate = float(str(raw).replace(",", "."))
    except ValueError:
        logger.warning(
            "Taux %s illisible (%r) : repli sur %s", USD_TO_EUR_KEY, raw, DEFAULT_USD_TO_EUR
        )
        return DEFAULT_USD_TO_EUR

    if rate <= 0:
        logger.warning("Taux %s invalide (%s) : repli sur %s", USD_TO_EUR_KEY, rate,
                       DEFAULT_USD_TO_EUR)
        return DEFAULT_USD_TO_EUR

    return rate
