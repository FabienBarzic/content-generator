"""Integrite du schema defini par `specs/components/09-stockage.md`.

Ces tests portent sur ce que le **schema** garantit, pas sur la logique metier
(qui arrivera avec les composants consommateurs). Ils verifient donc surtout
que les contraintes sont bien en base et qu'elles se declenchent — une regle
seulement respectee par le code applicatif n'est pas une garantie.
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import Engine, inspect, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.models import THEME_SCOPE_V1, LLMProvider, PromptVersion, RunStatus, User
from tests import factories

# Les 18 tables de `09-stockage.md#detail-des-tables` (dont `article_sources`),
# plus les 2 ajouts arbitres.
EXPECTED_TABLES = {
    "article_sources",
    "articles",
    "audit_log",
    "auth_sessions",
    "corrections",
    "credential_references",
    "editorial_topics",
    "llm_calls",
    "metrics",
    "monitoring_signals",
    "one_time_tokens",
    "prompt_versions",
    "publications",
    "rate_limit_counters",
    "reviews",
    "runs",
    "social_posts",
    "sources",
    "user_llm_configs",
    "users",
}

# `09-stockage.md#index-recommandes`.
EXPECTED_INDEXES = {
    ("monitoring_signals", "ix_monitoring_signals_user_id_run_id"),
    ("articles", "ix_articles_user_id_status"),
    ("social_posts", "ix_social_posts_article_id_status"),
    ("editorial_topics", "ix_editorial_topics_user_id_status_weight"),
    ("metrics", "ix_metrics_publication_id_collected_at"),
    ("runs", "ix_runs_user_id_status"),
    ("llm_calls", "ix_llm_calls_user_id_called_at"),
    ("llm_calls", "ix_llm_calls_run_id"),
    ("audit_log", "ix_audit_log_user_id_created_at"),
    ("audit_log", "ix_audit_log_event_type_created_at"),
}


class TestSchemaStructure:
    def test_all_specified_tables_exist(self, test_engine: Engine) -> None:
        actual = set(inspect(test_engine).get_table_names())

        assert actual >= EXPECTED_TABLES

    def test_recommended_indexes_exist(self, test_engine: Engine) -> None:
        inspector = inspect(test_engine)

        for table, index_name in EXPECTED_INDEXES:
            names = {index["name"] for index in inspector.get_indexes(table)}
            assert index_name in names, f"index manquant : {index_name} sur {table}"

    def test_audit_log_metadata_column_keeps_its_specified_name(
        self, test_engine: Engine
    ) -> None:
        """`metadata` est reserve cote Python, pas cote base.

        L'attribut du modele est renomme `event_metadata` parce que
        `Base.metadata` existe deja, mais la colonne doit garder le nom de la
        spec — sinon le schema livre diverge de `09-stockage.md`.
        """
        columns = {c["name"] for c in inspect(test_engine).get_columns("audit_log")}

        assert "metadata" in columns
        assert "event_metadata" not in columns


class TestEnums:
    """Les 7 enums de `09-stockage.md#enums-centralises`."""

    def test_enum_types_expose_the_specified_values(self, db_session: Session) -> None:
        rows = db_session.execute(
            text(
                "SELECT t.typname, e.enumlabel "
                "FROM pg_type t JOIN pg_enum e ON e.enumtypid = t.oid"
            )
        ).all()

        values: dict[str, set[str]] = {}
        for type_name, label in rows:
            values.setdefault(type_name, set()).add(label)

        assert values["run_status"] == {
            "pending",
            "running",
            "waiting_review",
            "completed",
            "failed",
        }
        assert values["content_status"] == {
            "draft",
            "in_review",
            "approved",
            "rejected",
        }
        assert values["publication_status"] == {"pending", "published", "failed"}
        assert values["llm_provider"] == {"anthropic", "openai", "deepseek", "mistral"}
        assert values["social_platform"] == {"linkedin", "twitter"}
        assert values["source_category"] == {
            "actualite_chaude",
            "signal_terrain",
            "base_interne",
        }
        assert values["correction_type"] == {
            "ton",
            "fait_errone",
            "structure",
            "accroche",
            "sourcing",
            "autre",
        }

    def test_enum_persists_the_value_not_the_python_member_name(
        self, db_session: Session
    ) -> None:
        """Piege SQLAlchemy : `sa.Enum` persiste le nom du membre par defaut.

        Sans `values_callable`, la base contiendrait `PENDING` au lieu de
        `pending`, et le schema livre ne correspondrait plus a la spec.
        """
        run = factories.make_run(db_session)

        stored = db_session.execute(
            text("SELECT status::text FROM runs WHERE id = :id"), {"id": run.id}
        ).scalar_one()

        assert stored == RunStatus.PENDING.value == "pending"


class TestConstraints:
    def test_user_email_is_unique(self, db_session: Session) -> None:
        factories.make_user(db_session, email="doublon@example.test")

        with pytest.raises(IntegrityError), db_session.begin_nested():
            factories.make_user(db_session, email="doublon@example.test")

    def test_theme_scope_is_restricted_to_the_v1_value(
        self, db_session: Session
    ) -> None:
        """`users.theme_scope` est fixe a `tech_numerique` en v1.

        La restriction vient de `index.md#objectif-du-systeme` ; la porter en
        contrainte CHECK evite qu'un elargissement de perimetre se fasse par
        inadvertance, sans decision explicite.
        """
        with pytest.raises(IntegrityError), db_session.begin_nested():
            factories.make_user(db_session, theme_scope="marketing")

    def test_theme_scope_accepts_the_v1_value(self, db_session: Session) -> None:
        user = factories.make_user(db_session, theme_scope=THEME_SCOPE_V1)

        assert user.theme_scope == "tech_numerique"

    def test_llm_config_is_unique_per_user_provider_and_model(
        self, db_session: Session
    ) -> None:
        config = factories.make_user_llm_config(db_session)

        with pytest.raises(IntegrityError), db_session.begin_nested():
            factories.make_user_llm_config(
                db_session,
                user=db_session.get(User, config.user_id),
                provider=config.provider,
                model_name=config.model_name,
            )

    def test_review_action_is_restricted(self, db_session: Session) -> None:
        with pytest.raises(IntegrityError), db_session.begin_nested():
            factories.make_review(db_session, action="peut_etre")

    def test_review_target_type_is_restricted(self, db_session: Session) -> None:
        with pytest.raises(IntegrityError), db_session.begin_nested():
            factories.make_review(db_session, target_type="commentaire")

    def test_foreign_keys_are_enforced(self, db_session: Session) -> None:
        """Un article rattache a un utilisateur inexistant doit etre rejete."""
        with pytest.raises(IntegrityError), db_session.begin_nested():
            article = factories.make_article(db_session)
            article.user_id = uuid.uuid4()
            db_session.flush()

    def test_enum_column_rejects_an_unknown_value(self, db_session: Session) -> None:
        with pytest.raises(DBAPIError), db_session.begin_nested():
            db_session.execute(
                text(
                    "INSERT INTO runs (id, user_id, status) "
                    "VALUES (gen_random_uuid(), gen_random_uuid(), 'inconnu')"
                )
            )


class TestSinglePromptActivePerComponent:
    """`03-generation-article.md#un-seul-prompt-actif-a-la-fois`.

    La regle est portee par un index unique partiel, pas seulement par le code :
    elle doit donc resister a une ecriture concurrente ou a un script de
    maintenance qui contournerait la couche applicative.
    """

    def test_two_active_versions_of_the_same_component_are_rejected(
        self, db_session: Session
    ) -> None:
        factories.make_prompt_version(
            db_session, component="article_generation", is_active=True
        )

        with pytest.raises(IntegrityError), db_session.begin_nested():
            factories.make_prompt_version(
                db_session, component="article_generation", is_active=True
            )

    def test_several_inactive_versions_are_allowed(self, db_session: Session) -> None:
        """L'historique des versions doit rester possible."""
        factories.make_prompt_version(
            db_session, component="article_generation", is_active=True
        )
        factories.make_prompt_version(
            db_session, component="article_generation", is_active=False
        )
        factories.make_prompt_version(
            db_session, component="article_generation", is_active=False
        )

        active = (
            db_session.query(PromptVersion)
            .filter_by(component="article_generation", is_active=True)
            .count()
        )
        assert active == 1

    def test_each_component_has_its_own_active_version(
        self, db_session: Session
    ) -> None:
        factories.make_prompt_version(
            db_session, component="article_generation", is_active=True
        )
        factories.make_prompt_version(
            db_session, component="social_repurposing", is_active=True
        )

        active = db_session.query(PromptVersion).filter_by(is_active=True).count()
        assert active == 2


class TestMultiTenantIsolationPaths:
    """Chemins d'isolation des tables **sans** `user_id`.

    `social_posts`, `publications`, `metrics` et `corrections` ne portent pas de
    `user_id` : leur isolation depend entierement d'une jointure remontant vers
    `articles.user_id` ou `reviews.user_id`. Ces tests figent ces chemins des
    maintenant, car c'est sur eux qu'une fuite cross-tenant est la plus probable
    (`17-pratiques-ingenierie.md#tests-d-isolation-multi-tenant`).
    """

    def test_social_post_resolves_to_its_owner_through_its_article(
        self, db_session: Session
    ) -> None:
        owner = factories.make_user(db_session)
        intruder = factories.make_user(db_session)
        post = factories.make_social_post(
            db_session, article=factories.make_article(db_session, user=owner)
        )

        resolved = db_session.execute(
            text(
                "SELECT a.user_id FROM social_posts sp "
                "JOIN articles a ON a.id = sp.article_id "
                "WHERE sp.id = :id"
            ),
            {"id": post.id},
        ).scalar_one()

        assert resolved == owner.id
        assert resolved != intruder.id

    def test_metric_resolves_to_its_owner_through_the_full_join_chain(
        self, db_session: Session
    ) -> None:
        """`metrics` -> `publications` -> `social_posts` -> `articles`.

        Le chemin le plus long du schema, donc le plus facile a oublier dans
        une requete de lecture.
        """
        owner = factories.make_user(db_session)
        article = factories.make_article(db_session, user=owner)
        post = factories.make_social_post(db_session, article=article)
        publication = factories.make_publication(db_session, social_post=post)
        metric = factories.make_metric(db_session, publication=publication)

        resolved = db_session.execute(
            text(
                "SELECT a.user_id FROM metrics m "
                "JOIN publications p ON p.id = m.publication_id "
                "JOIN social_posts sp ON sp.id = p.social_post_id "
                "JOIN articles a ON a.id = sp.article_id "
                "WHERE m.id = :id"
            ),
            {"id": metric.id},
        ).scalar_one()

        assert resolved == owner.id

    def test_sources_is_a_shared_catalogue_without_tenant_column(
        self, test_engine: Engine
    ) -> None:
        """`sources` est volontairement partagee entre tous les utilisateurs.

        L'absence de `user_id` y est un choix (`01-veille.md#perimetre-v1`), pas
        un oubli — ce test evite qu'on "corrige" la table par reflexe.
        """
        columns = {c["name"] for c in inspect(test_engine).get_columns("sources")}

        assert "user_id" not in columns


class TestFactories:
    """Les factories doivent produire des objets valides et distincts."""

    def test_full_generation_chain_can_be_built(self, db_session: Session) -> None:
        metric = factories.make_metric(db_session)

        assert metric.id is not None
        assert metric.publication_id is not None

    def test_users_are_created_with_distinct_emails(self, db_session: Session) -> None:
        first = factories.make_user(db_session)
        second = factories.make_user(db_session)

        assert first.email != second.email
        assert first.default_llm_provider is LLMProvider.ANTHROPIC
