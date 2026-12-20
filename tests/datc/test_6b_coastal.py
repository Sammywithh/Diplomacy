"""DATC Section 6.B — Coastal Issues.

Covers all 6 special coasts (STP/NC, STP/SC, SPA/NC, SPA/SC, BUL/EC, BUL/SC):
valid moves, wrong coast rejection, missing coast specification, support for
fleets on special coasts, and ``legal_orders`` returning ``coast`` accurately.
"""

from __future__ import annotations

import pytest

from .conftest import assert_no_unit_at, assert_unit_at

ALL_SPECIAL_COASTS = ("BUL/EC", "BUL/SC", "SPA/NC", "SPA/SC", "STP/NC", "STP/SC")


@pytest.mark.parametrize(
    ("sea_loc", "target_coast", "expected_coast", "wrong_coast"),
    [
        ("BAR", "STP/NC", "NC", "STP/SC"),
        ("BOT", "STP/SC", "SC", "STP/NC"),
        ("GAS", "SPA/NC", "NC", "SPA/SC"),
        ("LYO", "SPA/SC", "SC", "SPA/NC"),
        ("BLA", "BUL/EC", "EC", "BUL/SC"),
        ("AEG", "BUL/SC", "SC", "BUL/EC"),
    ],
)
def test_6b_all_six_special_coasts_move_and_legal_orders(
    make_position,
    adjudicate,
    sea_loc: str,
    target_coast: str,
    expected_coast: str,
    wrong_coast: str,
) -> None:
    """Verify all 6 special coasts in validation, ``legal_orders.coast``, and adjudication."""
    engine = make_position(units={"RUSSIA": [f"F {sea_loc}"]})
    legal = engine.get_legal_orders("RUSSIA")
    unit_legal = legal.units[sea_loc]

    matching_moves = [m for m in unit_legal.moves if m.dest == target_coast]
    assert len(matching_moves) == 1, f"Missing {target_coast} in {unit_legal.moves}"
    assert matching_moves[0].coast == expected_coast

    # Wrong coast must be rejected
    ok_wrong, _, _ = engine.validate_order("RUSSIA", f"F {sea_loc} - {wrong_coast}")
    assert not ok_wrong

    # Right coast must be accepted and resolve properly
    ok_right, norm, reason = engine.validate_order("RUSSIA", f"F {sea_loc} - {target_coast}")
    assert ok_right, f"Expected {target_coast} move to be valid, got {reason}"
    assert norm == f"F {sea_loc} - {target_coast}"

    adjudicate(engine, {"RUSSIA": [norm]})
    assert_unit_at(engine, "RUSSIA", f"F {target_coast}")


def test_6b1_move_with_unspecified_coast_from_mao_to_spa_rejected(make_position) -> None:
    """6.B.1: Fleet in MAO moving to SPA without specifying NC/SC is ambiguous and rejected."""
    engine = make_position(units={"FRANCE": ["F MAO"]})

    # Bare "SPA" is rejected by strict validation against legal_orders.
    ok_bare, _, _ = engine.validate_order("FRANCE", "F MAO - SPA")
    assert not ok_bare

    # Both explicit coasts are valid and carry coast metadata in legal_orders.
    legal = engine.get_legal_orders("FRANCE")
    spa_moves = {m.dest: m.coast for m in legal.units["MAO"].moves if m.dest.startswith("SPA/")}
    assert spa_moves == {"SPA/NC": "NC", "SPA/SC": "SC"}


def test_6b3_move_to_wrong_coast_when_coast_is_unique(make_position, adjudicate) -> None:
    """6.B.3: Fleet in GAS cannot move to SPA/SC (only SPA/NC is reachable)."""
    engine = make_position(units={"FRANCE": ["F GAS"]})

    ok_sc, _, _ = engine.validate_order("FRANCE", "F GAS - SPA/SC")
    assert not ok_sc

    ok_nc, _, _ = engine.validate_order("FRANCE", "F GAS - SPA/NC")
    assert ok_nc

    adjudicate(engine, {"FRANCE": ["F GAS - SPA/SC"]})
    assert_unit_at(engine, "FRANCE", "F GAS")
    assert_no_unit_at(engine, "FRANCE", "SPA")


def test_6b4_support_to_unreachable_coast_is_still_allowed(make_position, adjudicate) -> None:
    """6.B.4: A fleet can support a unit in a bi-coastal province from the other coast."""
    engine = make_position(
        units={
            "FRANCE": ["F GAS", "F MAR"],
            "ITALY": ["F LYO"],
        }
    )
    # GAS borders SPA/NC (not SPA/SC), yet CAN support F LYO -> SPA/SC.
    ok, _, reason = engine.validate_order("FRANCE", "F GAS S F LYO - SPA/SC")
    assert ok, f"Expected cross-coast support to be legal, got {reason}"

    legal = engine.get_legal_orders("FRANCE")
    sup_matches = [
        sm
        for sm in legal.units["GAS"].support_moves
        if sm.supported_from == "LYO" and sm.dest == "SPA/SC"
    ]
    assert len(sup_matches) == 1
    assert sup_matches[0].coast == "SC"

    # Fleet in MAR trying to move to SPA/SC is blocked? No, MAR -> SPA/SC vs LYO -> SPA/SC supported by GAS.
    result = adjudicate(
        engine,
        {
            "FRANCE": ["F GAS S F LYO - SPA/SC", "F MAR - SPA/SC"],
            "ITALY": ["F LYO - SPA/SC"],
        },
    )
    assert result is not None
    assert_unit_at(engine, "ITALY", "F SPA/SC")
    assert_unit_at(engine, "FRANCE", "F MAR")


def test_6b6_fleet_on_special_coast_without_coast_spec_rejected(make_position) -> None:
    """Ordering a fleet stationed on a special coast without its coast suffix is rejected."""
    engine = make_position(units={"RUSSIA": ["F STP/NC"]})

    ok_bare, _, reason = engine.validate_order("RUSSIA", "F STP - BAR")
    assert not ok_bare
    assert reason and "coast" in reason.lower()

    ok_wrong, _, reason_wrong = engine.validate_order("RUSSIA", "F STP/SC - BOT")
    assert not ok_wrong
    assert reason_wrong and "coast" in reason_wrong.lower()

    ok_right, _, _ = engine.validate_order("RUSSIA", "F STP/NC - BAR")
    assert ok_right


def test_6b7_fleet_cannot_move_between_special_coasts(make_position) -> None:
    """6.B.7: A fleet on one coast of a bi-coastal province cannot move directly to the other coast."""
    engine = make_position(units={"TURKEY": ["F BUL/EC"]})
    ok, _, _ = engine.validate_order("TURKEY", "F BUL/EC - BUL/SC")
    assert not ok


def test_6b8_army_in_bicoastal_province_has_no_coast_suffix(make_position, adjudicate) -> None:
    """6.B.8: Armies ignore coastal splits and cannot be ordered with a coast suffix."""
    engine = make_position(
        units={
            "TURKEY": ["A BUL"],
            "RUSSIA": ["F BLA"],
        }
    )
    ok_army_coast, _, _ = engine.validate_order("TURKEY", "A BUL/EC - RUM")
    assert not ok_army_coast

    # Supporting an army in BUL works cleanly; fleet cannot move to BUL/EC while occupied by A BUL.
    adjudicate(
        engine,
        {
            "TURKEY": ["A BUL H"],
            "RUSSIA": ["F BLA - BUL/EC"],
        },
    )
    assert_unit_at(engine, "TURKEY", "A BUL")
    assert_unit_at(engine, "RUSSIA", "F BLA")


def test_6b9_support_hold_for_fleet_on_special_coast(make_position, adjudicate) -> None:
    """Support hold for a fleet stationed on a special coast succeeds and defends it."""
    engine = make_position(
        units={
            "RUSSIA": ["F STP/NC", "A FIN"],
            "ENGLAND": ["F BAR", "F NWG"],
        }
    )
    # Army in Finland can support F STP/NC holding even without coast suffix in support-hold.
    ok, norm, reason = engine.validate_order("RUSSIA", "A FIN S F STP/NC")
    assert ok, f"Expected support hold for F STP/NC to be legal, got {reason}"
    assert norm == "A FIN S F STP/NC"

    adjudicate(
        engine,
        {
            "RUSSIA": ["F STP/NC H", "A FIN S F STP/NC"],
            "ENGLAND": ["F BAR - STP/NC", "F NWG S F BAR - STP/NC"],
        },
    )
    # 2 vs 2 standoff -> Russian fleet stays on STP/NC.
    assert_unit_at(engine, "RUSSIA", "F STP/NC")
    assert_unit_at(engine, "ENGLAND", "F BAR")
