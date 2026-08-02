"""Suppression de compte et purge des donnees (RGPD).

`13-auth-multi-tenant.md#deconnexion-revocation` l'exige **des la v1**, pas en
evolution future : des donnees personnelles d'utilisateurs europeens sont
traitees des le lancement (email, contenu genere, jetons OAuth). Seule la purge
automatisee en self-service est repoussee.

La suppression couvre deux magasins distincts — la base applicative **et** le
magasin de secrets. Oublier le second laisserait des jetons OAuth actifs sans
aucun enregistrement pour les retrouver.
"""

from __future__ import annotations

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.core.security import verify_password
from app.errors import ApiError
from app.models import (
    Article,
    ArticleSource,
    AuditLog,
    AuthSession,
    Correction,
    CredentialReference,
    EditorialTopic,
    LLMCall,
    Metric,
    MonitoringSignal,
    OneTimeToken,
    Publication,
    RateLimitCounter,
    Review,
    Run,
    SocialPost,
    User,
    UserLLMConfig,
)
from app.services import audit
from app.services.providers import OAuthClient
from app.services.secrets import SecretStore


def delete_account(
    session: Session,
    user: User,
    *,
    password: str,
    secret_store: SecretStore,
    oauth_client: OAuthClient,
) -> None:
    """Supprime un compte et purge ses donnees.

    Le mot de passe courant est exige : l'action est irreversible et revoque
    les acces aux comptes sociaux de l'utilisateur, elle ne doit donc pas etre
    declenchable avec le seul cookie de session (vol de session, poste laisse
    ouvert).

    L'ordre de suppression suit les dependances de cles etrangeres, des
    feuilles vers la racine : PostgreSQL rejetterait toute autre sequence.
    """
    if not verify_password(password, user.password_hash):
        raise ApiError(
            status_code=403,
            error_code="invalid_credentials",
            message="Mot de passe incorrect.",
        )

    from app.services.credentials import revoke_credential

    # 1. Revoquer les credentials, ce qui appelle les endpoints de revocation
    #    des plateformes et supprime les secrets. Fait en premier : une fois les
    #    references supprimees, plus rien ne permettrait de retrouver les
    #    secrets a purger.
    for reference in session.scalars(
        select(CredentialReference).where(CredentialReference.user_id == user.id)
    ).all():
        revoke_credential(
            session,
            user,
            reference.id,
            secret_store=secret_store,
            oauth_client=oauth_client,
        )

    user_id = user.id
    article_ids = list(
        session.scalars(select(Article.id).where(Article.user_id == user_id)).all()
    )
    social_post_ids = (
        list(
            session.scalars(
                select(SocialPost.id).where(SocialPost.article_id.in_(article_ids))
            ).all()
        )
        if article_ids
        else []
    )
    publication_ids = (
        list(
            session.scalars(
                select(Publication.id).where(
                    Publication.social_post_id.in_(social_post_ids)
                )
            ).all()
        )
        if social_post_ids
        else []
    )
    review_ids = list(
        session.scalars(select(Review.id).where(Review.user_id == user_id)).all()
    )

    if publication_ids:
        session.execute(
            delete(Metric).where(Metric.publication_id.in_(publication_ids))
        )
        session.execute(delete(Publication).where(Publication.id.in_(publication_ids)))
    if review_ids:
        session.execute(delete(Correction).where(Correction.review_id.in_(review_ids)))
    session.execute(delete(Review).where(Review.user_id == user_id))
    if social_post_ids:
        session.execute(delete(SocialPost).where(SocialPost.id.in_(social_post_ids)))
    if article_ids:
        session.execute(
            delete(ArticleSource).where(ArticleSource.article_id.in_(article_ids))
        )
    session.execute(delete(LLMCall).where(LLMCall.user_id == user_id))
    session.execute(delete(Article).where(Article.user_id == user_id))
    session.execute(delete(MonitoringSignal).where(MonitoringSignal.user_id == user_id))
    session.execute(delete(EditorialTopic).where(EditorialTopic.user_id == user_id))
    session.execute(delete(Run).where(Run.user_id == user_id))
    session.execute(delete(UserLLMConfig).where(UserLLMConfig.user_id == user_id))
    session.execute(
        delete(CredentialReference).where(CredentialReference.user_id == user_id)
    )
    session.execute(delete(OneTimeToken).where(OneTimeToken.user_id == user_id))
    session.execute(delete(AuthSession).where(AuthSession.user_id == user_id))
    # Les compteurs de verrouillage portent l'email en clair dans leur cle
    # (`login:<email>`) : c'est une donnee personnelle qui doit disparaitre avec
    # le compte, sans quoi la purge RGPD serait incomplete.
    session.execute(
        delete(RateLimitCounter).where(
            RateLimitCounter.key == f"login:{user.email.lower()}"
        )
    )

    # L'entree d'audit est ecrite **avant** la suppression du compte, puis
    # detachee : `audit_log.user_id` est nullable precisement pour que la trace
    # de securite survive a la disparition du compte sans le referencer.
    audit.record_event(session, audit.EVENT_ACCOUNT_DELETED, user_id=user_id)
    session.execute(
        update(AuditLog).where(AuditLog.user_id == user_id).values(user_id=None)
    )

    session.delete(user)
    session.flush()
