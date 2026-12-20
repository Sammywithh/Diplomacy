"""DATC Sections 6.I & 6.J — Building and Civil Disorder (plus Auto-Hold).

Covers building only in unoccupied home supply centers, forbidding builds on
occupied or foreign centers, special coast fleet builds (STP/NC, STP/SC),
multiple WAIVE orders, forced disbands on deficit, Civil Disorder behavior
(auto-hold, no builds, default disband on deficit), and forgotten orders.
"""

from __future__ import annotations

from backend.engine.adjudicator import compute_order_slots

from .conftest import assert_no_unit_at, assert_unit_at


def test_6i1_build_in_empty_home_center(make_position, adjudicate) -> None:
    """Building in an unoccupied home supply center succeeds."""
    engine = make_position(
        phase="W1901A",
        units={"AUSTRIA": ["A SER", "A GAL"]},
        centers={"AUSTRIA": ["VIE", "BUD", "TRI", "SER"]},
        clear_default_centers=True,
    )
    assert engine.get_builds()["AUSTRIA"] == 2

    ok_a, _, _ = engine.validate_order("AUSTRIA", "A VIE B")
    ok_f, _, _ = engine.validate_order("AUSTRIA", "F TRI B")
    assert ok_a and ok_f

    adjudicate(engine, {"AUSTRIA": ["A VIE B", "F TRI B"]})
    assert_unit_at(engine, "AUSTRIA", "A VIE")
    assert_unit_at(engine, "AUSTRIA", "F TRI")


def test_6i2_cannot_build_in_occupied_home_center(make_position) -> None:
    """6.I.5: Cannot build in a home supply center that is currently occupied."""
    engine = make_position(
        phase="W1901A",
        units={"AUSTRIA": ["A VIE", "A SER"]},
        centers={"AUSTRIA": ["VIE", "BUD", "TRI", "SER"]},
        clear_default_centers=True,
    )
    ok, _, reason = engine.validate_order("AUSTRIA", "A VIE B")
    assert not ok
    assert reason


def test_6i3_cannot_build_in_foreign_supply_center(make_position) -> None:
    """6.I.5: Cannot build in a captured non-home supply center (e.g., SER)."""
    engine = make_position(
        phase="W1901A",
        units={"AUSTRIA": ["A VIE", "A BUD", "A TRI"]},
        centers={"AUSTRIA": ["VIE", "BUD", "TRI", "SER"]},
        clear_default_centers=True,
    )
    ok, _, _ = engine.validate_order("AUSTRIA", "A SER B")
    assert not ok


def test_6i4_cannot_build_fleet_in_inland_center(make_position) -> None:
    """6.I.1: Cannot build a fleet in an inland home supply center (VIE/BUD/PAR/MUN/MOS/WAR)."""
    engine = make_position(
        phase="W1901A",
        units={"AUSTRIA": ["A SER"]},
        centers={"AUSTRIA": ["VIE", "BUD", "TRI", "SER"]},
        clear_default_centers=True,
    )
    ok_f_vie, _, _ = engine.validate_order("AUSTRIA", "F VIE B")
    assert not ok_f_vie

    ok_a_vie, _, _ = engine.validate_order("AUSTRIA", "A VIE B")
    assert ok_a_vie


def test_6i5_build_fleet_on_special_coasts_stp(make_position, adjudicate) -> None:
    """6.I.3: Building a fleet in STP requires choosing STP/NC or STP/SC (coast metadata present)."""
    engine = make_position(
        phase="W1901A",
        units={"RUSSIA": ["A MOS", "A WAR", "F SEV"]},
        centers={"RUSSIA": ["STP", "MOS", "WAR", "SEV"]},
        clear_default_centers=True,
    )
    assert engine.get_builds()["RUSSIA"] == 1

    legal = engine.get_legal_orders("RUSSIA")
    assert legal.adjustment is not None
    stp_fleets = {b.loc: b.coast for b in legal.adjustment.builds if b.unit_type == "F" and b.loc.startswith("STP")}
    assert stp_fleets == {"STP/NC": "NC", "STP/SC": "SC"}

    # Bare "F STP B" must be rejected
    ok_bare, _, _ = engine.validate_order("RUSSIA", "F STP B")
    assert not ok_bare

    # Both explicit coasts are accepted
    ok_nc, _, _ = engine.validate_order("RUSSIA", "F STP/NC B")
    ok_sc, _, _ = engine.validate_order("RUSSIA", "F STP/SC B")
    assert ok_nc and ok_sc

    # Double build on STP/NC and STP/SC in same batch must be rejected (slot collision on BUILD:STP)
    accepted, rejected = engine.validate_orders("RUSSIA", ["F STP/NC B", "F STP/SC B"])
    assert len(accepted) == 1
    assert len(rejected) == 1

    adjudicate(engine, {"RUSSIA": ["F STP/NC B"]})
    assert_unit_at(engine, "RUSSIA", "F STP/NC")


def test_6i6_multiple_waive_orders_allowed_and_slot_isolated(make_position, adjudicate) -> None:
    """Multiple WAIVE orders in one Adjustment phase validate, get distinct slots, and preserve unit count."""
    engine = make_position(
        phase="W1901A",
        units={"AUSTRIA": ["A SER"]},
        centers={"AUSTRIA": ["VIE", "BUD", "TRI", "SER"]},
        clear_default_centers=True,
    )
    assert engine.get_builds()["AUSTRIA"] == 3

    orders = ["WAIVE", "WAIVE", "A VIE B"]
    accepted, rejected = engine.validate_orders("AUSTRIA", orders)
    assert rejected == []
    assert accepted == ["WAIVE", "WAIVE", "A VIE B"]

    slots = compute_order_slots(orders)
    slot_keys = [s[0] for s in slots]
    assert slot_keys == ["WAIVE:0", "WAIVE:1", "BUILD:VIE"]

    engine.set_orders("AUSTRIA", accepted, validate=True)
    assert engine.get_orders()["AUSTRIA"].count("WAIVE") == 2

    adjudicate(engine)
    assert_unit_at(engine, "AUSTRIA", "A VIE")
    assert_unit_at(engine, "AUSTRIA", "A SER")
    assert len(engine.get_units()["AUSTRIA"]) == 2


def test_6i7_cannot_waive_when_disbanding_or_no_builds(make_position) -> None:
    """WAIVE is rejected when delta <= 0."""
    engine = make_position(
        phase="W1901A",
        units={"AUSTRIA": ["A VIE", "A BUD", "A TRI"]},
        centers={"AUSTRIA": ["VIE", "BUD"]},
        clear_default_centers=True,
    )
    assert engine.get_builds()["AUSTRIA"] == -1
    ok, _, reason = engine.validate_order("AUSTRIA", "WAIVE")
    assert not ok
    assert reason


def test_6i8_exceeding_allowed_build_count_rejected(make_position) -> None:
    """Submitting more builds than delta rejects the excess orders."""
    engine = make_position(
        phase="W1901A",
        units={"AUSTRIA": ["A SER", "A GAL", "A TYR"]},
        centers={"AUSTRIA": ["VIE", "BUD", "TRI", "SER"]},
        clear_default_centers=True,
    )
    assert engine.get_builds()["AUSTRIA"] == 1
    accepted, rejected = engine.validate_orders("AUSTRIA", ["A VIE B", "A BUD B"])
    assert accepted == ["A VIE B"]
    assert len(rejected) == 1
    assert "exceeds" in rejected[0].reason.lower()


def test_6i9_explicit_disband_on_deficit(make_position, adjudicate) -> None:
    """Power with negative build delta disbands the chosen unit."""
    engine = make_position(
        phase="W1901A",
        units={"AUSTRIA": ["A VIE", "A BUD", "A TRI"]},
        centers={"AUSTRIA": ["VIE", "BUD"]},
        clear_default_centers=True,
    )
    assert engine.get_builds()["AUSTRIA"] == -1

    legal = engine.get_legal_orders("AUSTRIA")
    assert legal.adjustment is not None
    assert legal.adjustment.delta == -1
    assert {d.loc for d in legal.adjustment.disbands} == {"VIE", "BUD", "TRI"}

    ok, norm, _ = engine.validate_order("AUSTRIA", "A TRI D")
    assert ok
    adjudicate(engine, {"AUSTRIA": [norm]})
    assert_no_unit_at(engine, "AUSTRIA", "TRI")
    assert_unit_at(engine, "AUSTRIA", "A VIE")
    assert_unit_at(engine, "AUSTRIA", "A BUD")


def test_6j1_civil_disorder_blocks_orders_and_auto_holds(make_position, adjudicate) -> None:
    """Power in permanent Civil Disorder rejects manual orders and auto-holds in Movement phase."""
    engine = make_position(
        phase="S1901M",
        units={"ITALY": ["A ROM", "A VEN", "F NAP"]},
        civil_disorder=["ITALY"],
    )
    ok, _, reason = engine.validate_order("ITALY", "A ROM - TUS")
    assert not ok
    assert reason and "civil disorder" in reason.lower()

    result = adjudicate(engine, {})
    assert set(result.auto_hold_orders["ITALY"]) == {"A ROM H", "A VEN H", "F NAP H"}
    assert_unit_at(engine, "ITALY", "A ROM")
    assert_unit_at(engine, "ITALY", "A VEN")
    assert_unit_at(engine, "ITALY", "F NAP")


def test_6j2_civil_disorder_does_not_build_on_surplus(make_position, adjudicate) -> None:
    """A power in Civil Disorder with surplus centers builds nothing during Adjustment."""
    engine = make_position(
        phase="W1901A",
        units={"ITALY": ["A TUN"]},
        centers={"ITALY": ["ROM", "NAP", "VEN", "TUN"]},
        civil_disorder=["ITALY"],
        clear_default_centers=True,
    )
    # Even if orders were somehow supplied, adjudicate_phase clears them for CD powers
    # and preserves their permanent civil_disorder flag across phases.
    adjudicate(engine, {"ITALY": ["A ROM B"]})
    assert engine.get_units()["ITALY"] == ["A TUN"]
    assert engine.get_civil_disorder()["ITALY"] is True


def test_6j2b_permanent_civil_disorder_persists_across_movement_phase(
    make_position,
    adjudicate,
) -> None:
    """Permanent Civil Disorder stays True after resolving a Movement phase."""
    engine = make_position(
        phase="S1901M",
        units={"ITALY": ["A ROM", "A VEN", "F NAP"]},
        civil_disorder=["ITALY"],
    )
    adjudicate(engine, {"ITALY": ["A ROM - TUS"]})
    assert engine.get_units()["ITALY"] == ["A ROM", "A VEN", "F NAP"]
    assert engine.get_civil_disorder()["ITALY"] is True


def test_6j3_civil_disorder_default_disbands_on_deficit(make_position, adjudicate) -> None:
    """A power in Civil Disorder with a deficit automatically disbands down to center count."""
    engine = make_position(
        phase="W1901A",
        units={"ITALY": ["A VEN", "A ROM", "F NAP", "A TYR"]},
        centers={"ITALY": ["ROM", "NAP"]},
        civil_disorder=["ITALY"],
        clear_default_centers=True,
    )
    assert engine.get_builds()["ITALY"] == -2

    adjudicate(engine, {})
    assert len(engine.get_units()["ITALY"]) == 2


def test_6j4_auto_hold_for_forgotten_orders_partial_submission(make_position, adjudicate) -> None:
    """When a player submits only some unit orders in Movement, missing units auto-hold."""
    engine = make_position(
        phase="S1901M",
        units={"AUSTRIA": ["A VIE", "A BUD", "F TRI"]},
    )
    result = adjudicate(engine, {"AUSTRIA": ["A BUD - SER"]})

    assert set(result.auto_hold_orders["AUSTRIA"]) == {"A VIE H", "F TRI H"}
    assert_unit_at(engine, "AUSTRIA", "A SER")
    assert_unit_at(engine, "AUSTRIA", "A VIE")
    assert_unit_at(engine, "AUSTRIA", "F TRI")


def test_6j5_solo_victory_at_18_centers(make_position, adjudicate) -> None:
    """Reaching 18 supply centers at the end of a Fall turn ends the game with a winner."""
    all_17 = [
        "VIE", "BUD", "TRI", "SER", "BUL", "RUM", "GRE", "CON", "SMY", "ANK",
        "SEV", "MOS", "WAR", "STP", "SWE", "NWY", "DEN",
    ]
    engine = make_position(
        phase="F1905M",
        units={"AUSTRIA": ["A VEN"]},
        centers={"AUSTRIA": all_17},
        clear_default_centers=True,
    )
    # Wait: holding VEN in Fall captures VEN -> 18 centers!
    result = adjudicate(engine, {"AUSTRIA": ["A VEN H"]})
    assert result.is_game_done
    assert result.winner == "AUSTRIA"
    assert result.new_phase_type == "C"
