"""Rate limiting et verrouillage progressif, portes par PostgreSQL.

`11-backend-api.md#principes` impose un rate limiting sur l'ensemble de l'API
et `13-auth-multi-tenant.md#securite-complementaire` un verrouillage apres
plusieurs echecs de connexion.

**Pourquoi la base et pas la memoire du process** : le backend s'execute sur
Serverless Containers, donc sur plusieurs instances simultanees
(`15-deploiement.md#composants-d-infrastructure-scaleway`). Un compteur en
memoire donnerait une limite effective multipliee par le nombre d'instances, et
remise a zero a chaque demarrage a froid — autrement dit, aucune protection
reelle. L'increment se fait en `INSERT ... ON CONFLICT DO UPDATE`, atomique
cote PostgreSQL, donc correct meme sous ecritures concurrentes.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, cast

from sqlalchemy import CursorResult, delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import RateLimitCounter


def _window_start(now: datetime, window_seconds: int) -> datetime:
    """Aligne l'instant courant sur le debut de sa fenetre.

    Fenetres fixes plutot que glissantes : un compteur glissant exact
    demanderait de conserver chaque evenement. L'approximation est acceptable
    pour de la protection anti-abus, et la table reste bornee.
    """
    epoch_seconds = int(now.timestamp())
    aligned = epoch_seconds - (epoch_seconds % window_seconds)
    return datetime.fromtimestamp(aligned, tz=UTC)


def increment(
    session: Session,
    key: str,
    *,
    window_seconds: int,
    now: datetime | None = None,
) -> int:
    """Incremente le compteur de `key` et retourne sa valeur dans la fenetre."""
    now = now or datetime.now(UTC)
    window = _window_start(now, window_seconds)

    statement = (
        insert(RateLimitCounter)
        .values(key=key, window_start=window, count=1)
        .on_conflict_do_update(
            index_elements=["key", "window_start"],
            set_={"count": RateLimitCounter.count + 1},
        )
        .returning(RateLimitCounter.count)
    )
    return session.execute(statement).scalar_one()


def current_count(
    session: Session,
    key: str,
    *,
    window_seconds: int,
    now: datetime | None = None,
) -> int:
    """Lit le compteur sans l'incrementer."""
    now = now or datetime.now(UTC)
    window = _window_start(now, window_seconds)

    count = session.execute(
        select(RateLimitCounter.count).where(
            RateLimitCounter.key == key,
            RateLimitCounter.window_start == window,
        )
    ).scalar_one_or_none()
    return count or 0


def reset(session: Session, key: str) -> None:
    """Efface les compteurs d'une cle.

    Appele apres une connexion reussie : un utilisateur qui retrouve son mot de
    passe ne doit pas rester penalise par ses tentatives precedentes.
    """
    session.execute(delete(RateLimitCounter).where(RateLimitCounter.key == key))


def purge_expired(
    session: Session, *, older_than_seconds: int, now: datetime | None = None
) -> int:
    """Supprime les fenetres anciennes. Retourne le nombre de lignes effacees.

    Sans purge, la table croit indefiniment : chaque cle y laisse une ligne par
    fenetre traversee.
    """
    now = now or datetime.now(UTC)
    cutoff = now - timedelta(seconds=older_than_seconds)
    result = cast(
        "CursorResult[Any]",
        session.execute(
            delete(RateLimitCounter).where(RateLimitCounter.window_start < cutoff)
        ),
    )
    return result.rowcount
