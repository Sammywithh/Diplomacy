"""Tests for official 2–7 player modes, random shuffling, auto-hold, and presets.

Architecture rule (SPEC.md): this test file must NOT import ``diplomacy`` directly.
"""

from __future__ import annotations

import pytest

from backend.engine.adjudicator import DiplomacyEngine
from backend.engine.legal_orders import collect_valid_order_strings
from backend.engine.player_modes import (
    ALL_POWERS,
    assign_powers_for_players,
    assign_powers_to_player_ids,
    get_mode_config,
    list_mode_options,
)
from backend.engine.presets import get_all_presets, get_presets_for_power


def _assert_full_disjoint_partition(
    slots: list[list[str]],
    cd_powers: list[str],
    expected_player_count: int,
) -> None:
    assert len(slots) == expected_player_count
    seen: list[str] = []
    for slot in slots:
        assert len(slot) >= 1, "Every player must receive at least one power"
        seen.extend(slot)
    seen.extend(cd_powers)
    assert len(seen) == 7, f"Expected 7 total powers (no duplicates/gaps), got {seen}"
    assert set(seen) == set(ALL_POWERS)


@pytest.mark.parametrize("player_count", [2, 3, 4, 5, 6, 7])
def test_all_player_counts_and_all_options_partition_all_seven_powers(
    player_count: int,
) -> None:
    options = list_mode_options(player_count)
    assert len(options) >= 1

    for cfg in options:
        slots, cd_powers = assign_powers_for_players(
            player_count,
            mode_option=cfg.option,
        )
        _assert_full_disjoint_partition(slots, cd_powers, player_count)

        # Multi-power invariants for 2–4 players
        if player_count in (2, 3):
            assert any(len(s) >= 2 for s in slots)
        if player_count == 4 and cfg.option == "standard":
            sizes = sorted(len(s) for s in slots)
            assert sizes == [1, 2, 2, 2]
        if player_count == 3 and cfg.option == "option_a":
            sizes = sorted(len(s) for s in slots)
            assert sizes == [2, 2, 2]
            assert len(cd_powers) == 1
        if player_count == 3 and cfg.option == "option_b":
            sizes = sorted(len(s) for s in slots)
            assert sizes == [2, 2, 3]
            assert cd_powers == []
        if player_count == 2 and cfg.option == "option_a":
            sizes = sorted(len(s) for s in slots)
            assert sizes == [3, 3]
            assert len(cd_powers) == 1
        if player_count == 2 and cfg.option == "option_b":
            sizes = sorted(len(s) for s in slots)
            assert sizes == [3, 4]
            assert cd_powers == []
        if player_count == 7:
            assert all(len(s) == 1 for s in slots)
            assert cd_powers == []
        if player_count == 6:
            assert all(len(s) == 1 for s in slots)
            assert len(cd_powers) == 1
        if player_count == 5:
            assert all(len(s) == 1 for s in slots)
            assert len(cd_powers) == 2


def test_assign_powers_to_player_ids_mapping() -> None:
    pids = ["p1", "p2", "p3", "p4"]
    assignments, cd_powers = assign_powers_to_player_ids(pids)
    assert list(assignments.keys()) == pids
    _assert_full_disjoint_partition(list(assignments.values()), cd_powers, 4)


def test_invalid_player_count_and_option_rejected() -> None:
    with pytest.raises(ValueError):
        list_mode_options(1)
    with pytest.raises(ValueError):
        list_mode_options(8)
    with pytest.raises(ValueError):
        get_mode_config(4, "nonexistent_option")


def test_civil_disorder_override_for_5_and_6_players() -> None:
    slots6, cd6 = assign_powers_for_players(6, civil_disorder_override=["TURKEY"])
    _assert_full_disjoint_partition(slots6, cd6, 6)
    assert cd6 == ["TURKEY"]

    slots5, cd5 = assign_powers_for_players(5, civil_disorder_override=["FRANCE", "ENGLAND"])
    _assert_full_disjoint_partition(slots5, cd5, 5)
    assert set(cd5) == {"FRANCE", "ENGLAND"}

    with pytest.raises(ValueError):
        assign_powers_for_players(6, civil_disorder_override=["ITALY", "TURKEY"])
    with pytest.raises(ValueError):
        assign_powers_for_players(4, civil_disorder_override=["ITALY", "TURKEY", "GERMANY"])


def test_random_shuffle_produces_varied_assignments() -> None:
    """Over many draws using ``secrets.SystemRandom().shuffle()``, assignments must vary."""
    observed = {
        tuple(tuple(slot) for slot in assign_powers_for_players(7)[0])
        for _ in range(40)
    }
    assert len(observed) > 5, (
        f"Expected varied random assignments over 40 draws, got only {len(observed)}"
    )

    # Also verify random_cd option varies which power goes into Civil Disorder.
    cd_observed = {
        tuple(assign_powers_for_players(6, mode_option="random_cd")[1])
        for _ in range(40)
    }
    assert len(cd_observed) > 2, (
        f"Expected varied random CD powers over 40 draws, got only {len(cd_observed)}"
    )


def test_auto_hold_for_unsubmitted_powers_in_6_player_game() -> None:
    """In a 6-player game, the CD power and any silent power auto-hold all units."""
    slots, cd_powers = assign_powers_for_players(6)
    engine = DiplomacyEngine.new_game(civil_disorder_powers=cd_powers)
    assert cd_powers == ["ITALY"]

    first_active_power = slots[0][0]
    legal = engine.get_legal_orders(first_active_power)
    sample_order = next(iter(legal.units.values())).hold
    assert sample_order is not None

    result = engine.adjudicate_phase({first_active_power: [sample_order]})
    # Italy (CD) has all 3 units auto-held
    assert len(result.auto_hold_orders["ITALY"]) == 3
    assert all(o.endswith(" H") for o in result.auto_hold_orders["ITALY"])
    # Every other untouched power also auto-holds all units
    for power in ALL_POWERS:
        if power == first_active_power:
            continue
        assert len(result.auto_hold_orders[power]) == len(engine.get_units()[power])


def test_all_s1901m_presets_are_valid_against_legal_orders() -> None:
    """Every preset returned by ``presets.py`` for S1901M must pass strict validation."""
    engine = DiplomacyEngine.new_game()
    all_legal = engine.get_all_legal_orders()

    all_presets = get_all_presets(all_legal)
    assert len(all_presets) >= 28, f"Expected >=28 presets (7 All Hold + openings), got {len(all_presets)}"

    for power in ALL_POWERS:
        power_presets = get_presets_for_power(all_legal[power])
        assert any(p.id == f"{power.lower()}_all_hold" for p in power_presets)
        assert len(power_presets) >= 4, f"Expected hold + >=3 openings for {power}"

        valid_strings = collect_valid_order_strings(all_legal[power])
        for preset in power_presets:
            assert preset.power == power
            assert len(preset.orders) > 0
            for order_str in preset.orders:
                assert order_str in valid_strings, (
                    f"Preset {preset.id} order {order_str!r} not in legal_orders for {power}"
                )
            accepted, rejected = engine.validate_orders(power, preset.orders)
            assert rejected == [], f"Preset {preset.id} rejected: {rejected}"
            assert len(accepted) == len(preset.orders)
