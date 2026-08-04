"""Grille tarifaire et estimation de cout par appel.

`09-stockage.md` (table `llm_calls`, note de conception) est explicite sur deux
points :

- le cout est **calcule cote application** a partir d'une grille maintenue en
  configuration, pas recupere d'une API de facturation temps reel — tous les
  fournisseurs n'exposent pas ce niveau de detail ;
- c'est donc une **estimation**, a documenter comme telle dans les dashboards
  (`12-frontend-web.md`).

Ce module est le point de mise a jour unique de la grille. Un modele absent de
la grille produit un `cost_estimate` a `NULL` plutot qu'un zero : la colonne
est nullable exactement pour ce cas, et un zero se confondrait avec un appel
reellement gratuit dans les agregations de `07-mesure-performance.md`.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

#: Devise de la grille. `llm_calls.currency` a `USD` par defaut au schema :
#: toute la grille doit donc etre exprimee dans cette meme devise.
CURRENCY = "USD"

#: Precision de `llm_calls.cost_estimate` — `NUMERIC(10,6)`.
_QUANTUM = Decimal("0.000001")

_PER_MILLION = Decimal(1_000_000)


@dataclass(frozen=True)
class ModelPricing:
    """Tarif d'un modele, en devise `CURRENCY` par million de tokens."""

    input_per_million: Decimal
    output_per_million: Decimal


#: Tarifs publics Anthropic, verifies au jalon d'implementation de l'interface
#: LLM plutot que repris de memoire — la lecon du jalon de veille, ou une spec
#: citait une API decommissionnee depuis un an.
#:
#: Note sur `claude-sonnet-5` : un tarif d'introduction reduit (2,00 / 10,00)
#: court jusqu'au 31 aout 2026. La grille retient volontairement le tarif
#: **standard**, superieur : une estimation qui se met a sous-evaluer le cout
#: reel du jour au lendemain, sans qu'aucun code ne change, serait plus
#: trompeuse qu'une estimation prudente et stable.
PRICING: dict[str, ModelPricing] = {
    "claude-fable-5": ModelPricing(Decimal("10.00"), Decimal("50.00")),
    "claude-opus-5": ModelPricing(Decimal("5.00"), Decimal("25.00")),
    "claude-opus-4-8": ModelPricing(Decimal("5.00"), Decimal("25.00")),
    "claude-sonnet-5": ModelPricing(Decimal("3.00"), Decimal("15.00")),
    "claude-sonnet-4-6": ModelPricing(Decimal("3.00"), Decimal("15.00")),
    "claude-haiku-4-5": ModelPricing(Decimal("1.00"), Decimal("5.00")),
}


def estimate_cost(
    model_name: str, *, input_tokens: int, output_tokens: int
) -> Decimal | None:
    """Estime le cout d'un appel, ou `None` si le modele n'est pas tarife."""
    pricing = PRICING.get(model_name)
    if pricing is None:
        return None

    cost = (
        Decimal(input_tokens) * pricing.input_per_million
        + Decimal(output_tokens) * pricing.output_per_million
    ) / _PER_MILLION
    return cost.quantize(_QUANTUM, rounding=ROUND_HALF_UP)
