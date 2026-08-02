"""Seed du catalogue de sources de veille.

`01-veille.md#perimetre-v1` : catalogue restreint au perimetre tech/numerique
et **partage entre tous les utilisateurs** — pas de duplication par tenant.
Seuls les resultats collectes (`monitoring_signals`) sont propres a un
utilisateur.

Les sources servent a orienter les requetes, pas a etre interrogees
directement : l'integration de recherche travaille sur des requetes en langage
naturel (#integration-technique-de-recherche). `url_or_feed` documente donc
l'origine sans etre appele par le systeme en v1.

La categorie `base_interne` n'a volontairement aucune entree : elle designe
l'historique propre a l'utilisateur (articles deja publies, pour
l'anti-repetition), qui se lit dans nos propres tables et ne donne jamais lieu
a une recherche web.

Revision ID: 0005
Revises: 0004
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SOURCES: list[tuple[str, str, str]] = [
    # --- Actualite chaude : annonces, presse specialisee, rapports ---
    ("TechCrunch", "https://techcrunch.com/feed/", "actualite_chaude"),
    (
        "Ars Technica",
        "https://feeds.arstechnica.com/arstechnica/index",
        "actualite_chaude",
    ),
    ("The Verge", "https://www.theverge.com/rss/index.xml", "actualite_chaude"),
    (
        "MIT Technology Review",
        "https://www.technologyreview.com/feed/",
        "actualite_chaude",
    ),
    ("Stanford AI Index", "https://aiindex.stanford.edu/", "actualite_chaude"),
    ("InfoQ", "https://feed.infoq.com/", "actualite_chaude"),
    (
        "Le Monde Informatique",
        "https://www.lemondeinformatique.fr/rss/rss.xml",
        "actualite_chaude",
    ),
    # --- Signal terrain : praticiens, retours d'experience ---
    ("Hacker News", "https://news.ycombinator.com/rss", "signal_terrain"),
    ("Lobsters", "https://lobste.rs/rss", "signal_terrain"),
    ("Martin Fowler", "https://martinfowler.com/feed.atom", "signal_terrain"),
    (
        "ThoughtWorks Technology Radar",
        "https://www.thoughtworks.com/radar",
        "signal_terrain",
    ),
    ("ACM Queue", "https://queue.acm.org/rss/feeds/queuecontent.xml", "signal_terrain"),
]


def upgrade() -> None:
    # SQL explicite plutot que `op.bulk_insert` : `category` est un ENUM
    # PostgreSQL, et le cast necessaire ne peut pas etre exprime dans les
    # parametres lies d'un insert en masse.
    connection = op.get_bind()
    for name, url, category in SOURCES:
        connection.execute(
            sa.text(
                "INSERT INTO sources (id, name, url_or_feed, category, is_active) "
                "VALUES (:id, :name, :url, CAST(:category AS source_category), true)"
            ),
            {
                "id": uuid.uuid4(),
                "name": name,
                "url": url,
                "category": category,
            },
        )


def downgrade() -> None:
    names = ", ".join(f"'{name}'" for name, _, _ in SOURCES)
    op.execute(f"DELETE FROM sources WHERE name IN ({names})")
