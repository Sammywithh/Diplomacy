"""DATC Section 6.H — Retreating.

Covers valid retreat, forbidden retreat to attacker's origin, forbidden retreat
to bounce province, double retreat causing both units to disband, auto-disband
when no valid retreat exists (or order omitted), and retreat to special coast.
"""

from __future__ import annotations

from .conftest import assert_dislodged, assert_no_unit_at, assert_unit_at


def test_6h1_valid_retreat_succeeds(make_position, adjudicate) -> None:
    """A dislodged unit can retreat to an open adjacent non-bounced province."""
    engine = make_position(
        units={
            "AUSTRIA": ["A VIE", "A BUD"],
            "RUSSIA": ["A GAL"],
        }
    )
    adjudicate(
        engine,
        {
            "AUSTRIA": ["A VIE - GAL", "A BUD S A VIE - GAL"],
            "RUSSIA": ["A GAL H"],
        },
    )
    assert engine.get_phase_type() == "R"
    assert_dislodged(engine, "RUSSIA", "A GAL")

    ok, norm, reason = engine.validate_order("RUSSIA", "A GAL R UKR")
    assert ok, f"Expected retreat to UKR to be valid, got {reason}"
    adjudicate(engine, {"RUSSIA": [norm]})

    assert_unit_at(engine, "RUSSIA", "A UKR")
    assert_unit_at(engine, "AUSTRIA", "A GAL")


def test_6h2_no_retreat_to_attacker_origin_province(make_position, adjudicate) -> None:
    """A dislodged unit cannot retreat into the province from which the attacker came."""
    engine = make_position(
        units={
            "AUSTRIA": ["A VIE", "A BUD"],
            "RUSSIA": ["A GAL"],
        }
    )
    adjudicate(
        engine,
        {
            "AUSTRIA": ["A VIE - GAL", "A BUD S A VIE - GAL"],
            "RUSSIA": ["A GAL H"],
        },
    )
    assert engine.get_phase_type() == "R"
    retreats = engine.get_retreats()["RUSSIA"]["A GAL"]
    assert "VIE" not in retreats

    ok, _, _ = engine.validate_order("RUSSIA", "A GAL R VIE")
    assert not ok


def test_6h3_no_retreat_to_bounce_province(make_position, adjudicate) -> None:
    """6.H.10: A dislodged unit cannot retreat into a province where a standoff occurred."""
    engine = make_position(
        units={
            "AUSTRIA": ["A VIE", "A BUD", "A TYR"],
            "RUSSIA": ["A GAL"],
            "GERMANY": ["A SIL"],
        }
    )
    adjudicate(
        engine,
        {
            "AUSTRIA": ["A VIE - GAL", "A BUD S A VIE - GAL", "A TYR - BOH"],
            "RUSSIA": ["A GAL H"],
            "GERMANY": ["A SIL - BOH"],
        },
    )
    assert engine.get_phase_type() == "R"
    retreats = engine.get_retreats()["RUSSIA"]["A GAL"]
    assert "BOH" not in retreats

    ok, _, _ = engine.validate_order("RUSSIA", "A GAL R BOH")
    assert not ok


def test_6h4_two_units_retreating_to_same_province_both_disband(
    make_position,
    adjudicate,
) -> None:
    """6.H.11: Two dislodged units retreating to the same province are both disbanded."""
    engine = make_position(
        phase="S1901M",
        units={
            "AUSTRIA": ["A VIE", "A BUD"],
            "TURKEY": ["A BUL", "F BLA"],
            "RUSSIA": ["A GAL", "A RUM"],
        },
    )
    adjudicate(
        engine,
        {
            "AUSTRIA": ["A VIE - GAL", "A BUD S A VIE - GAL"],
            "TURKEY": ["A BUL - RUM", "F BLA S A BUL - RUM"],
            "RUSSIA": ["A GAL H", "A RUM H"],
        },
    )
    assert engine.get_phase_type() == "R"
    assert "UKR" in engine.get_retreats()["RUSSIA"]["A GAL"]
    assert "UKR" in engine.get_retreats()["RUSSIA"]["A RUM"]

    adjudicate(
        engine,
        {
            "RUSSIA": ["A GAL R UKR", "A RUM R UKR"],
        },
    )
    assert_no_unit_at(engine, "RUSSIA", "UKR")
    assert_no_unit_at(engine, "RUSSIA", "GAL")
    assert_no_unit_at(engine, "RUSSIA", "RUM")


def test_6h5_auto_disband_when_no_retreat_order_submitted(make_position, adjudicate) -> None:
    """Omitting a retreat order during an R phase automatically disbands the dislodged unit."""
    engine = make_position(
        units={
            "AUSTRIA": ["A VIE", "A BUD"],
            "RUSSIA": ["A GAL"],
        }
    )
    adjudicate(
        engine,
        {
            "AUSTRIA": ["A VIE - GAL", "A BUD S A VIE - GAL"],
            "RUSSIA": ["A GAL H"],
        },
    )
    assert engine.get_phase_type() == "R"
    result = adjudicate(engine, {})
    assert "A GAL D" in result.auto_hold_orders["RUSSIA"]
    assert_no_unit_at(engine, "RUSSIA", "GAL")


def test_6h6_auto_disband_when_surrounded_no_valid_retreats(make_position, adjudicate) -> None:
    """A dislodged unit with zero valid retreat destinations is immediately disbanded."""
    engine = make_position(
        units={
            "AUSTRIA": ["A VIE", "A BUD", "A RUM", "A BOH"],
            "RUSSIA": ["A GAL", "A WAR", "A UKR"],
            "GERMANY": ["A SIL"],
        }
    )
    adjudicate(
        engine,
        {
            "AUSTRIA": ["A VIE - GAL", "A BUD S A VIE - GAL", "A RUM H", "A BOH H"],
            "RUSSIA": ["A GAL H", "A WAR H", "A UKR H"],
            "GERMANY": ["A SIL H"],
        },
    )
    # Every neighbor of GAL (VIE, BUD, RUM, BOH, SIL, WAR, UKR) is occupied or attacker origin.
    assert engine.get_phase_type() == "M"
    assert_no_unit_at(engine, "RUSSIA", "GAL")
    assert_unit_at(engine, "AUSTRIA", "A GAL")


def test_6h7_retreat_to_special_coast_includes_coast_metadata(
    make_position,
    adjudicate,
) -> None:
    """Retreating a fleet to a bi-coastal province populates ``RetreatOption.coast``."""
    engine = make_position(
        phase="S1901R",
        units={
            "FRANCE": ["F LYO", "F MAO"],
        },
        retreats={
            "FRANCE": {"F LYO": ["SPA/SC", "WES"]},
        },
    )
    legal = engine.get_legal_orders("FRANCE")
    retreat_opts = {r.dest: r.coast for r in legal.units["LYO"].retreats}
    assert retreat_opts["SPA/SC"] == "SC"
    assert retreat_opts["WES"] is None

    ok, norm, reason = engine.validate_order("FRANCE", "F LYO R SPA/SC")
    assert ok, f"Expected retreat to SPA/SC to be valid, got {reason}"
    adjudicate(engine, {"FRANCE": [norm]})
    assert_unit_at(engine, "FRANCE", "F SPA/SC")


def test_6h8_retreat_with_explicit_disband_order(make_position, adjudicate) -> None:
    """A dislodged unit may explicitly disband via ``D``."""
    engine = make_position(
        phase="S1901R",
        units={
            "RUSSIA": ["A GAL"],
        },
        retreats={
            "RUSSIA": {"A GAL": ["UKR", "WAR"]},
        },
    )
    ok, norm, _ = engine.validate_order("RUSSIA", "A GAL D")
    assert ok
    adjudicate(engine, {"RUSSIA": [norm]})
    assert_no_unit_at(engine, "RUSSIA", "GAL")
