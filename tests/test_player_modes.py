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
    victory_centers_for_player_count,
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


def test_five_player_standard_puts_italy_and_germany_in_civil_disorder() -> None:
    slots, cd_powers = assign_powers_for_players(5)
    _assert_full_disjoint_partition(slots, cd_powers, 5)
    assert cd_powers == ["ITALY", "GERMANY"]
    assigned = {s[0] for s in slots}
    assert assigned == {"AUSTRIA", "ENGLAND", "FRANCE", "RUSSIA", "TURKEY"}


def test_victory_centers_by_player_count() -> None:
    assert victory_centers_for_player_count(2) == 24
    for count in (3, 4, 5, 6, 7):
        assert victory_centers_for_player_count(count) == 18
    with pytest.raises(ValueError):
        victory_centers_for_player_count(1)
    with pytest.raises(ValueError):
        victory_centers_for_player_count(8)

    for cfg in list_mode_options(2):
        assert cfg.victory_centers == 24
    for count in (3, 4, 5, 6, 7):
        for cfg in list_mode_options(count):
            assert cfg.victory_centers == 18


def test_two_player_victory_threshold_is_24_centers() -> None:
    """With victory_centers=24, reaching 18 centers does not win; 24 centers wins."""
    sc_17 = [
        "LON", "EDI", "LVP", "BRE", "PAR", "MAR", "SPA", "POR",
        "BEL", "HOL", "DEN", "NWY", "SWE", "KIE", "BER", "MUN", "TUN",
    ]
    sc_23 = sc_17 + ["ROM", "NAP", "VEN", "TRI", "VIE", "BUD"]

    # 1) 2-player game (threshold 24): growing from 17 -> 18 in Fall must NOT win.
    eng_2p_18 = DiplomacyEngine.create_custom_position(
        phase="F1905M",
        units={"FRANCE": ["A PAR", "A GAS"], "AUSTRIA": ["A VIE"]},
        centers={"FRANCE": sc_17, "AUSTRIA": ["VIE"]},
        victory_centers=24,
        clear_default_centers=True,
    )
    assert eng_2p_18.get_victory_centers() == 24
    # Move into an unowned supply center (SER) to grow from 17 to 18.
    eng_2p_18.set_units("FRANCE", ["A BUL"])
    res_18 = eng_2p_18.adjudicate_phase({"FRANCE": ["A BUL - SER"]})
    assert len(eng_2p_18.get_centers()["FRANCE"]) == 18
    assert res_18.is_game_done is False
    assert res_18.winner is None

    # 2) Standard game (threshold 18): growing from 17 -> 18 in Fall MUST win.
    eng_std_18 = DiplomacyEngine.create_custom_position(
        phase="F1905M",
        units={"FRANCE": ["A BUL"], "AUSTRIA": ["A VIE"]},
        centers={"FRANCE": sc_17, "AUSTRIA": ["VIE"]},
        victory_centers=18,
        clear_default_centers=True,
    )
    res_std = eng_std_18.adjudicate_phase({"FRANCE": ["A BUL - SER"]})
    assert len(eng_std_18.get_centers()["FRANCE"]) == 18
    assert res_std.is_game_done is True
    assert res_std.winner == "FRANCE"

    # 3) 2-player game (threshold 24): growing from 23 -> 24 in Fall MUST win.
    eng_2p_24 = DiplomacyEngine.create_custom_position(
        phase="F1905M",
        units={"FRANCE": ["A BUL"], "AUSTRIA": ["A SMY"]},
        centers={"FRANCE": sc_23, "AUSTRIA": ["SMY"]},
        victory_centers=24,
        clear_default_centers=True,
    )
    res_24 = eng_2p_24.adjudicate_phase({"FRANCE": ["A BUL - SER"]})
    assert len(eng_2p_24.get_centers()["FRANCE"]) == 24
    assert res_24.is_game_done is True
    assert res_24.winner == "FRANCE"


def test_spring_supply_center_occupation_without_fall_hold_grants_no_sc_or_build() -> None:
    """Occupying neutral or enemy supply centers only in Spring must NOT award SCs or builds."""
    engine = DiplomacyEngine.new_game()
    # Spring 1901: Germany moves onto neutral DEN; Austria moves into enemy VEN.
    res_spring = engine.adjudicate_phase({
        "GERMANY": ["F KIE - DEN"],
        "AUSTRIA": ["A VIE - TYR", "A BUD - SER"],
        "ITALY": ["A VEN - PIE"],
    })
    assert res_spring.new_phase == "F1901M"
    assert "DEN" not in engine.get_centers()["GERMANY"]
    assert "SER" not in engine.get_centers()["AUSTRIA"]
    assert engine.get_builds()["GERMANY"] == 0
    assert engine.get_builds()["AUSTRIA"] == 0

    # Fall 1901: move Austria into VEN in Spring? Do a second clean custom position for enemy SC.
    # Also move Germany out of DEN and Austria out of SER in Fall -> still 3 SCs and 0 builds!
    res_fall = engine.adjudicate_phase({
        "GERMANY": ["F DEN - SWE"],
        "AUSTRIA": ["A SER - GRE", "A TYR - VEN"],
    })
    assert res_fall.new_phase == "W1901A"
    # DEN & SER were left before Winter capture, so not gained; SWE & GRE were occupied in Fall, so gained.
    assert "DEN" not in engine.get_centers()["GERMANY"]
    assert "SWE" in engine.get_centers()["GERMANY"]
    assert engine.get_builds()["GERMANY"] == 1
    assert "SER" not in engine.get_centers()["AUSTRIA"]
    assert "GRE" in engine.get_centers()["AUSTRIA"]
    assert "VEN" in engine.get_centers()["AUSTRIA"]
    assert engine.get_builds()["AUSTRIA"] == 2

    # Enemy SC entered in Spring and vacated in Fall stays with original owner.
    enemy_eng = DiplomacyEngine.create_custom_position(
        phase="S1901M",
        units={"AUSTRIA": ["A TYR", "A BUD", "F TRI"], "ITALY": ["A ROM", "F NAP"]},
        centers={"AUSTRIA": ["VIE", "BUD", "TRI"], "ITALY": ["VEN", "ROM", "NAP"]},
        clear_default_centers=True,
    )
    enemy_eng.adjudicate_phase({"AUSTRIA": ["A TYR - VEN"]})
    assert enemy_eng.get_phase() == "F1901M"
    assert "VEN" in enemy_eng.get_centers()["ITALY"]
    assert "VEN" not in enemy_eng.get_centers()["AUSTRIA"]
    enemy_eng.adjudicate_phase({"AUSTRIA": ["A VEN - PIE"]})
    assert enemy_eng.get_phase() == "W1901A"
    assert "VEN" in enemy_eng.get_centers()["ITALY"]
    assert "VEN" not in enemy_eng.get_centers()["AUSTRIA"]
    assert enemy_eng.get_builds()["AUSTRIA"] == 0
