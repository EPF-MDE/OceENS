"""Les comptes : utilisateurs, rôles et règle du mail.

- `clean_email` normalise un mail saisi dans l'application, ou le refuse ;
- `list_users`, `create_user` et `replace_roles` lisent et écrivent les comptes.

Un refus lève `AccountError`, dont `reason` dit la règle en cause ; l'appelant
choisit le statut et le texte. Le paquet ne connaît pas HTTP.
"""

from oceens.accounts._email import clean_email
from oceens.accounts._errors import AccountError
from oceens.accounts._users import create_user, list_users, replace_roles

__all__ = [
    "AccountError",
    "clean_email",
    "create_user",
    "list_users",
    "replace_roles",
]
