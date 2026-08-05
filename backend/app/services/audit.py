"""Journal d'audit des evenements de securite.

Table `audit_log` (`09-stockage.md`), distincte de `reviews` (decisions metier)
et de `corrections` (qualite du contenu genere). Les evenements couverts sont
listes par `16-securite-transverse.md#synthese-des-risques-et-mitigations`.

Contrainte absolue : `metadata` ne doit jamais contenir de secret en clair —
ni mot de passe, ni jeton, ni cle API.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.models import AuditLog

# Evenements journalises. Centralises ici plutot qu'en chaines libres dans les
# appelants, pour que la liste reste enumerable et coherente avec la spec.
EVENT_LOGIN_SUCCESS = "login_success"
EVENT_LOGIN_FAILURE = "login_failure"
EVENT_LOGIN_LOCKED = "login_locked"
EVENT_LOGOUT = "logout"
EVENT_PASSWORD_RESET_REQUESTED = "password_reset_requested"
EVENT_PASSWORD_RESET_COMPLETED = "password_reset_completed"
EVENT_CREDENTIAL_CREATED = "credential_created"
EVENT_CREDENTIAL_REVOKED = "credential_revoked"
EVENT_CREDENTIAL_REVOCATION_FAILED = "credential_revocation_failed"
EVENT_CREDENTIAL_EXPIRED = "credential_expired"
EVENT_OAUTH_CALLBACK_REJECTED = "oauth_callback_rejected"
EVENT_ACCOUNT_DELETED = "account_deleted"


def record_event(
    session: Session,
    event_type: str,
    *,
    user_id: uuid.UUID | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> AuditLog:
    """Enregistre un evenement de securite.

    `user_id` est nullable : les evenements pre-authentification (tentative de
    connexion sur un email inconnu) doivent etre traces sans pouvoir etre
    rattaches a un compte.
    """
    entry = AuditLog(
        user_id=user_id,
        event_type=event_type,
        ip_address=ip_address,
        user_agent=user_agent,
        event_metadata=json.dumps(metadata) if metadata else None,
    )
    session.add(entry)
    session.flush()
    return entry
