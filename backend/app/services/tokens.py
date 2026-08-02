"""Consommation atomique des jetons a usage unique.

`SELECT ... WHERE used_at IS NULL` suivi d'une affectation est un
*check-then-act* : sous READ COMMITTED, deux requetes concurrentes portant le
meme jeton passent toutes les deux le test avant qu'aucune n'ait ecrit. Le
« usage unique » exige par
`13-auth-multi-tenant.md#reinitialisation-de-mot-de-passe` et
`14-configuration-secrets.md#tokens-oauth-linkedin-twitter-x` ne serait alors
pas tenu.

Un `UPDATE ... WHERE used_at IS NULL ... RETURNING` fait de la verification et
de la consommation une seule operation : PostgreSQL garantit qu'une seule des
requetes concurrentes obtient une ligne.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.security import hash_token
from app.models import OneTimeToken


def consume(
    session: Session, *, token: str, purpose: str, now: datetime | None = None
) -> OneTimeToken | None:
    """Consomme un jeton et le retourne, ou `None` s'il est inutilisable.

    Inutilisable couvre : inconnu, deja consomme, expire, ou emis pour un autre
    usage. L'appelant ne doit pas distinguer ces cas dans sa reponse.
    """
    now = now or datetime.now(UTC)

    consumed = session.scalars(
        update(OneTimeToken)
        .where(
            OneTimeToken.token_hash == hash_token(token),
            OneTimeToken.purpose == purpose,
            OneTimeToken.used_at.is_(None),
            OneTimeToken.expires_at > now,
        )
        .values(used_at=now)
        .returning(OneTimeToken)
    ).one_or_none()

    return consumed
