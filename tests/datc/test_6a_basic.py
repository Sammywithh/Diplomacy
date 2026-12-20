"""DATC Section 6.A — Basic Checks.

Tests invalid destinations, army-to-sea, fleet-to-inland, self-move,
missing/foreign units, impassable provinces, and invalid order syntax.
"""

from __future__ import annotations

import pytest

from backend.engine.adjudicator import DiplomacyEngine

from .conftest import assert_no_unit_at, assert_unit_at


def test_6a1_moving_to_non_neighboring_area_is_illegal(make_position, adjudicate) -> None:
    """6.A.1: Moving to an area that is not a neighbour fails."""
    engine = make_position(units={"ENGLAND": ["F NTH"]})

    ok, _, reason = engine.validate_order("ENGLAND", "F NTH - PIC")
    assert not ok
    assert reason

    adjudicate(engine, {"ENGLAND": ["F NTH - PIC"]})
    assert_unit_at(engine, "ENGLAND", "F NTH")
    assert_no_unit_at(engine, "ENGLAND", "PIC")


def test_6a2_move_army_to_sea(make_position, adjudicate) -> None:
    """6.A.2: An army cannot move to a sea province."""
    engine = make_position(units={"ENGLAND": ["A LVP"]})

    ok, _, reason = engine.validate_order("ENGLAND", "A LVP - IRI")
    assert not ok
    assert reason

    adjudicate(engine, {"ENGLAND": ["A LVP - IRI"]})
    assert_unit_at(engine, "ENGLAND", "A LVP")
    assert_no_unit_at(engine, "ENGLAND", "IRI")


def test_6a3_move_fleet_to_land(make_position, adjudicate) -> None:
    """6.A.3: A fleet cannot move to an inland province."""
    engine = make_position(units={"GERMANY": ["F KIE"]})

    ok, _, reason = engine.validate_order("GERMANY", "F KIE - MUN")
    assert not ok
    assert reason

    adjudicate(engine, {"GERMANY": ["F KIE - MUN"]})
    assert_unit_at(engine, "GERMANY", "F KIE")
    assert_no_unit_at(engine, "GERMANY", "MUN")


def test_6a4_move_to_own_sector_is_illegal(make_position, adjudicate) -> None:
    """6.A.4: Moving a unit to its own province is illegal."""
    engine = make_position(units={"GERMANY": ["F KIE"]})

    ok, _, reason = engine.validate_order("GERMANY", "F KIE - KIE")
    assert not ok
    assert reason

    adjudicate(engine, {"GERMANY": ["F KIE - KIE"]})
    assert_unit_at(engine, "GERMANY", "F KIE")


def test_6a5_move_to_impassable_switzerland(make_position) -> None:
    """Impassable province (SWI) cannot be targeted."""
    engine = make_position(units={"FRANCE": ["A MAR"]})

    ok, _, _ = engine.validate_order("FRANCE", "A MAR - SWI")
    assert not ok


def test_6a6_ordering_unit_of_another_power(make_position) -> None:
    """6.A.6: Ordering a foreign power's unit is rejected with explicit reason."""
    engine = make_position(
        units={
            "ENGLAND": ["F LON"],
            "GERMANY": ["F KIE"],
        }
    )

    ok, _, reason = engine.validate_order("ENGLAND", "F KIE - DEN")
    assert not ok
    assert reason and "another power" in reason.lower()


def test_6a7_ordering_missing_unit(make_position) -> None:
    """Ordering a province where the power has no unit is rejected."""
    engine = make_position(units={"AUSTRIA": ["A VIE"]})

    ok, _, reason = engine.validate_order("AUSTRIA", "A BUD - SER")
    assert not ok
    assert reason and "no unit" in reason.lower()


def test_6a8_only_armies_can_be_convoyed(make_position) -> None:
    """6.A.7: Fleets cannot be convoyed."""
    engine = make_position(
        units={
            "ENGLAND": ["F LON", "F NTH"],
        }
    )

    ok_convoy, _, _ = engine.validate_order("ENGLAND", "F NTH C F LON - NWY")
    assert not ok_convoy

    ok_move, _, _ = engine.validate_order("ENGLAND", "F LON - NWY VIA")
    assert not ok_move


def test_6a9_support_hold_own_unit_is_illegal(make_position) -> None:
    """6.A.8: A unit cannot support itself holding."""
    engine = make_position(units={"ITALY": ["A VEN"]})

    ok, _, _ = engine.validate_order("ITALY", "A VEN S A VEN")
    assert not ok


def test_6a10_fleet_must_be_in_water_to_convoy(make_position) -> None:
    """6.A.9: A fleet on a coastal land province cannot convoy."""
    engine = make_position(
        units={
            "ENGLAND": ["A LON", "F WAL"],
        }
    )

    ok, _, _ = engine.validate_order("ENGLAND", "F WAL C A LON - YOR")
    assert not ok


def test_6a11_invalid_support_where_unit_cannot_move(make_position) -> None:
    """6.A.11: A unit cannot support a move to a province it cannot reach itself."""
    engine = make_position(
        units={
            "AUSTRIA": ["A VIE", "A BUD"],
            "ITALY": ["F ADR"],
        }
    )
    # Army in Vienna cannot support a move into the Adriatic Sea.
    ok, _, _ = engine.validate_order("AUSTRIA", "A VIE S F ADR - TRI")
    assert ok  # VIE borders TRI so it CAN support into TRI
    ok_sea, _, _ = engine.validate_order("AUSTRIA", "A VIE S F TRI - ADR")
    assert not ok_sea  # VIE cannot move to ADR


@pytest.mark.parametrize(
    "bad_order",
    [
        "",
        "   ",
        "HOLD",
        "G VIE H",
        "A VIE X BUD",
        "A VIE -",
        "A VIE - BUD EXTRA",
        "A VIE S BUD",
        "A VIE S A BUD X GAL",
        "F NTH C A YOR",
        "F NTH C F YOR - NWY",
        "A VIE R BUD",
        "A VIE B",
        "A VIE D",
        "WAIVE",
    ],
)
def test_6a12_invalid_order_syntax_and_phase_mismatch(
    make_position,
    bad_order: str,
) -> None:
    """Invalid order syntax and wrong-phase order types are rejected in Movement phase."""
    engine: DiplomacyEngine = make_position(units={"AUSTRIA": ["A VIE", "A BUD"]})
    ok, _, reason = engine.validate_order("AUSTRIA", bad_order)
    assert not ok
    assert reason
