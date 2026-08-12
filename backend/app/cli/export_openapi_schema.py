"""Exporte le schema OpenAPI vers un fichier, sans demarrer de serveur.

`17-pratiques-ingenierie.md#dry` : le schema genere par FastAPI est le
**contrat de reference** entre backend et frontend, les types TypeScript
consommes par `12-frontend-web.md` doivent en etre **generes**, jamais
retapes a la main. Cette commande fournit le fichier source de cette
generation (`frontend/npm run generate:api-types`) sans dependre d'un
serveur HTTP en cours d'execution ni d'une base de donnees joignable :
`app.openapi()` construit le schema uniquement a partir des routes et des
modeles Pydantic deja charges en memoire.

Usage :
    uv run python -m app.cli.export_openapi_schema <chemin-de-sortie>
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.main import app


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output_path", help="ex. ../frontend/openapi/schema.json")
    args = parser.parse_args(argv)

    # `frontend/openapi/` est gitignorée (regénérée, jamais committée) —
    # absente d'un checkout neuf. `open()` ne crée pas les répertoires
    # parents manquants ; sans ceci, seul un poste de dev l'ayant déjà créée
    # une fois laissait croire que cette étape fonctionnait partout.
    Path(args.output_path).parent.mkdir(parents=True, exist_ok=True)

    with open(args.output_path, "w", encoding="utf-8") as f:
        json.dump(app.openapi(), f, indent=2, ensure_ascii=False)
        f.write("\n")

    print(f"Schema OpenAPI ecrit dans {args.output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
