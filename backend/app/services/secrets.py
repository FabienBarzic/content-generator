"""Stockage des secrets applicatifs.

`14-configuration-secrets.md#principes` pose une regle sans exception : la base
applicative ne conserve **qu'une reference** (le champ `secret_manager_ref` de
`credential_references`), jamais la valeur du secret. Ce module est le seul
endroit ou une valeur de secret transite, et elle n'y est ni mise en cache
au-dela de l'appel, ni journalisee (#acces-en-runtime).

En production l'implementation cible Scaleway Secret Manager ; elle est branchee
au jalon de deploiement. En local et en test, `LocalSecretStore` garde les
valeurs en memoire du process — jamais sur disque, jamais en base.
"""

from __future__ import annotations

from typing import Protocol

from app.config import get_settings


def build_secret_name(user_id: str, purpose: str) -> str:
    """Construit l'identifiant d'un secret.

    Format `user/{user_id}/{purpose}` impose par
    `14-configuration-secrets.md#convention-de-nommage-cote-secret-manager` :
    il garantit l'isolement logique par utilisateur et rend la purge d'un
    compte (RGPD) enumerable par prefixe.
    """
    return f"user/{user_id}/{purpose}"


class SecretNotFoundError(LookupError):
    """Le secret reference n'existe pas dans le magasin.

    Doit faire echouer explicitement l'appelant plutot que d'etre traite comme
    une valeur vide (`14-configuration-secrets.md#revocation-manuelle` : toute
    tentative d'usage d'un credential revoque doit echouer franchement).
    """


class SecretStore(Protocol):
    """Contrat commun a toutes les implementations de magasin de secrets."""

    def write(self, name: str, value: str) -> str:
        """Ecrit un secret et retourne sa reference stockable en base."""
        ...

    def read(self, reference: str) -> str:
        """Resout une reference en valeur. Leve `SecretNotFoundError` sinon."""
        ...

    def delete(self, reference: str) -> None:
        """Supprime un secret. Idempotent."""
        ...


class LocalSecretStore:
    """Magasin en memoire, pour le developpement local et les tests.

    Volontairement non persistant : redemarrer le backend en local perd les
    secrets saisis, ce qui est preferable a un fichier qui finirait par etre
    committe ou sauvegarde par erreur.
    """

    def __init__(self) -> None:
        self._secrets: dict[str, str] = {}

    def write(self, name: str, value: str) -> str:
        self._secrets[name] = value
        return name

    def read(self, reference: str) -> str:
        try:
            return self._secrets[reference]
        except KeyError as exc:
            # Le message ne contient que la reference, jamais la valeur.
            raise SecretNotFoundError(f"Secret introuvable : {reference}") from exc

    def delete(self, reference: str) -> None:
        self._secrets.pop(reference, None)


_local_store = LocalSecretStore()


def get_secret_store() -> SecretStore:
    """Dependance FastAPI fournissant le magasin de secrets.

    Un seul point de substitution : le jalon de deploiement branchera ici
    l'implementation Scaleway sans toucher aux appelants.

    *Fail closed* : hors environnement de developpement, refuser de servir un
    magasin en memoire plutot que de stocker les secrets dans le process — ils
    seraient perdus au redemarrage et invisibles des autres instances.
    """
    settings = get_settings()
    if not settings.allows_test_doubles:
        raise RuntimeError(
            f"LocalSecretStore est interdit en environnement '{settings.app_env}' : "
            "brancher l'implementation Scaleway Secret Manager."
        )
    return _local_store
