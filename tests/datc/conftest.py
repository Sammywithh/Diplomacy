"""Shared fixtures and compact helpers for DATC (Sections 6.A–6.J) tests.

Architecture rule (SPEC.md): tests must NOT import ``diplomacy`` directly;
all board setup, legal-order inspection, and adjudication go strictly through
``backend.engine.adjudicator`` (and ``legal_orders``, ``player_modes``, ``presets``).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from typing import Any

import pytest

from backend.engine.adjudicator import (
    AdjudicationResult,
    DiplomacyEngine,
    normalize_loc,
    normalize_order,
    normalize_power,
    normalize_unit,
)

PositionBuilder = Callable[..., DiplomacyEngine]
AdjudicateFn = Callable[
    [DiplomacyEngine, Mapping[str, Iterable[str]] | None],
    AdjudicationResult,
]


def assert_unit_at(engine: DiplomacyEngine, power: str, unit: str) -> None:
    """Assert that ``power`` owns ``unit`` on the current board."""
    p = normalize_power(power)
    expected = normalize_unit(unit)
    units = engine.get_units()[p]
    assert expected in units, f"Expected {p} to have {expected}, got {units}"


def assert_no_unit_at(engine: DiplomacyEngine, power: str, loc: str) -> None:
    """Assert that ``power`` has no unit at ``loc`` (ignoring coast suffix if bare)."""
    p = normalize_power(power)
    target = normalize_loc(loc)
    units = engine.get_units()[p]
    locs = {u.split(" ", 1)[1] for u in units}
    if "/" not in target:
        base_locs = {l.split("/", 1)[0] for l in locs}
        assert target not in base_locs, f"Expected {p} to have no unit at {target}, got {units}"
    else:
        assert target not in locs, f"Expected {p} to have no unit at {target}, got {units}"


def assert_dislodged(
    engine: DiplomacyEngine,
    power: str,
    unit: str,
    expected_retreats: Iterable[str] | None = None,
) -> None:
    """Assert that ``power``'s ``unit`` is dislodged (present in ``get_retreats()``)."""
    p = normalize_power(power)
    expected_u = normalize_unit(unit)
    retreats = engine.get_retreats()[p]
    assert expected_u in retreats, (
        f"Expected {p} {expected_u} to be dislodged; retreats={retreats}"
    )
    if expected_retreats is not None:
        assert set(retreats[expected_u]) == {normalize_loc(d) for d in expected_retreats}


def assert_not_dislodged(engine: DiplomacyEngine, power: str, unit: str) -> None:
    """Assert that ``power``'s ``unit`` is NOT in ``get_retreats()``."""
    p = normalize_power(power)
    expected_u = normalize_unit(unit)
    retreats = engine.get_retreats()[p]
    assert expected_u not in retreats, (
        f"Expected {p} {expected_u} NOT to be dislodged; retreats={retreats}"
    )


def assert_order_result(
    result: AdjudicationResult,
    order_str: str,
    expected_status: str | None = None,
    *,
    absent_ok: bool = False,
) -> list[str]:
    """Check ``result.results`` for ``order_str`` (case/whitespace normalized).

    Returns the status token list for that order.
    """
    key = normalize_order(order_str)
    statuses = result.results.get(key)
    if expected_status is None:
        assert statuses is not None, f"Missing order {key!r} in results: {result.results}"
        return statuses
    if expected_status == "":
        if absent_ok and statuses is None:
            return []
        assert statuses == [], f"Expected {key!r} to succeed ([]), got {statuses!r}"
        return statuses
    assert statuses is not None, f"Missing order {key!r} in results: {result.results}"
    assert expected_status in statuses, (
        f"Expected {expected_status!r} for {key!r}, got {statuses!r} (all={result.results})"
    )
    return statuses


@pytest.fixture
def make_position() -> PositionBuilder:
    """Factory fixture creating an arbitrary ``DiplomacyEngine`` position."""

    def _build(
        *,
        phase: str = "S1901M",
        units: Mapping[str, Iterable[str]] | None = None,
        centers: Mapping[str, Iterable[str]] | None = None,
        homes: Mapping[str, Iterable[str]] | None = None,
        retreats: Mapping[str, Mapping[str, Iterable[str]]] | None = None,
        civil_disorder: Iterable[str] | Mapping[str, bool] | None = None,
        clear_default_units: bool = True,
        clear_default_centers: bool = False,
    ) -> DiplomacyEngine:
        return DiplomacyEngine.create_custom_position(
            phase=phase,
            units=units,
            centers=centers,
            homes=homes,
            retreats=retreats,
            civil_disorder=civil_disorder,
            clear_default_units=clear_default_units,
            clear_default_centers=clear_default_centers,
        )

    return _build


@pytest.fixture
def adjudicate() -> AdjudicateFn:
    """Helper fixture to run ``engine.adjudicate_phase`` cleanly."""

    def _run(
        engine: DiplomacyEngine,
        orders_by_power: Mapping[str, Iterable[str]] | None = None,
    ) -> AdjudicationResult:
        return engine.adjudicate_phase(orders_by_power)

    return _run


@pytest.fixture
def new_game() -> Callable[..., DiplomacyEngine]:
    """Factory fixture returning a standard S1901M ``DiplomacyEngine``."""

    def _create(**kwargs: Any) -> DiplomacyEngine:
        return DiplomacyEngine.new_game(**kwargs)

    return _create
