"""Environnement Alembic.

L'URL de connexion n'est jamais ecrite dans `alembic.ini` : elle vient de la
configuration applicative (donc de l'environnement), sauf si un appelant l'a
injectee explicitement — ce que font les tests pour cibler leur base ephemere.
"""

from __future__ import annotations

from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.config import get_settings
from app.db import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

if not config.get_main_option("sqlalchemy.url", None):
    config.set_main_option("sqlalchemy.url", get_settings().database_url)

# Le schema complet est declare au jalon 1 (09-stockage.md). Les modeles
# devront etre importes ici pour que l'autogeneration les voie.
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Genere le SQL sans se connecter a la base."""
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Applique les migrations sur une connexion reelle."""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
