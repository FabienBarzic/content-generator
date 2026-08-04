"""Grille tarifaire et estimation de cout (`app/services/llm_pricing.py`).

`09-stockage.md`, table `llm_calls`, note de conception : le cout est une
**estimation** calculee cote application, pas une valeur facturee.
"""

from __future__ import annotations

from decimal import Decimal

from app.services.llm_pricing import estimate_cost


def test_known_model_computes_cost_from_the_pricing_grid() -> None:
    # claude-opus-5 : 5.00 $ / 1M tokens entree, 25.00 $ / 1M sortie.
    cost = estimate_cost(
        "claude-opus-5", input_tokens=1_000_000, output_tokens=1_000_000
    )

    assert cost == Decimal("30.000000")


def test_unknown_model_returns_none_rather_than_zero() -> None:
    """Un zero se confondrait avec un appel reellement gratuit."""
    cost = estimate_cost("un-modele-non-tarife", input_tokens=100, output_tokens=50)

    assert cost is None


def test_small_token_counts_still_produce_a_nonzero_estimate() -> None:
    cost = estimate_cost("claude-haiku-4-5", input_tokens=500, output_tokens=200)

    assert cost is not None
    assert cost > 0
