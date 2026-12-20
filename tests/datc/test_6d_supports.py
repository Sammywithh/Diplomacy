"""DATC Section 6.D — Supports and Dislodges.

Tests support cut by attack on supporting unit, NO cut from destination
province, NO cut by own unit, beleaguered garrison, forbidden self-dislodgement,
and supporting a move against one's own unit.
"""

from __future__ import annotations

from .conftest import assert_dislodged, assert_not_dislodged, assert_unit_at


def test_6d1_supported_hold_can_prevent_dislodgement(make_position, adjudicate) -> None:
    """6.D.1: A supported hold (strength 2) bounces a supported attack (strength 2)."""
    engine = make_position(
        units={
            "AUSTRIA": ["A VIE", "A BUD"],
            "RUSSIA": ["A GAL", "A BOH"],
        }
    )
    adjudicate(
        engine,
        {
            "AUSTRIA": ["A VIE H", "A BUD S A VIE"],
            "RUSSIA": ["A GAL - VIE", "A BOH S A GAL - VIE"],
        },
    )
    assert_unit_at(engine, "AUSTRIA", "A VIE")
    assert_unit_at(engine, "RUSSIA", "A GAL")


def test_6d3_support_cut_by_attack_on_supporting_unit(make_position, adjudicate) -> None:
    """Support is cut when the supporting unit is attacked from another province."""
    engine = make_position(
        units={
            "AUSTRIA": ["A VIE", "A BUD"],
            "RUSSIA": ["A GAL", "A BOH"],
            "TURKEY": ["A SER"],
        }
    )
    adjudicate(
        engine,
        {
            "AUSTRIA": ["A VIE H", "A BUD S A VIE"],
            "RUSSIA": ["A GAL - VIE", "A BOH S A GAL - VIE"],
            "TURKEY": ["A SER - BUD"],
        },
    )
    # TURKEY A SER - BUD cuts BUD's support -> A GAL (2) dislodges A VIE (1).
    assert_unit_at(engine, "RUSSIA", "A VIE")
    assert_dislodged(engine, "AUSTRIA", "A VIE")


def test_6d4_support_not_cut_by_attack_from_target_province_unless_dislodged(
    make_position,
    adjudicate,
) -> None:
    """6.D.4: Support for an attack is NOT cut by a unit attacking from the target province."""
    engine = make_position(
        units={
            "RUSSIA": ["A SIL", "A PRU"],
            "GERMANY": ["A BER"],
        }
    )
    adjudicate(
        engine,
        {
            "RUSSIA": ["A SIL - BER", "A PRU S A SIL - BER"],
            "GERMANY": ["A BER - PRU"],
        },
    )
    # A BER attacks A PRU (which is supporting a move INTO BER). Support is NOT cut!
    assert_unit_at(engine, "RUSSIA", "A BER")
    assert_unit_at(engine, "RUSSIA", "A PRU")
    assert_dislodged(engine, "GERMANY", "A BER")


def test_6d5_support_IS_cut_if_supporter_is_dislodged_from_target_province(
    make_position,
    adjudicate,
) -> None:
    """6.D.5: Support IS cut when the supporting unit is dislodged, even from the target province."""
    engine = make_position(
        units={
            "RUSSIA": ["A SIL", "A PRU"],
            "GERMANY": ["A BER", "F BAL"],
        }
    )
    adjudicate(
        engine,
        {
            "RUSSIA": ["A SIL - BER", "A PRU S A SIL - BER"],
            "GERMANY": ["A BER - PRU", "F BAL S A BER - PRU"],
        },
    )
    # F BAL helps A BER dislodge A PRU, cutting PRU's support; A SIL walks into vacated BER.
    assert_unit_at(engine, "GERMANY", "A PRU")
    assert_dislodged(engine, "RUSSIA", "A PRU")
    assert_unit_at(engine, "RUSSIA", "A BER")


def test_6d6_cannot_cut_own_support(make_position, adjudicate) -> None:
    """6.D.6: A power cannot cut the support of its own unit."""
    engine = make_position(
        units={
            "ENGLAND": ["F LON", "F NTH", "A YOR"],
            "FRANCE": ["F ENG"],
        }
    )
    adjudicate(
        engine,
        {
            "ENGLAND": [
                "F LON S F NTH - ENG",
                "F NTH - ENG",
                "A YOR - LON",
            ],
            "FRANCE": ["F ENG H"],
        },
    )
    # England's own A YOR - LON must NOT cut F LON's support!
    assert_unit_at(engine, "ENGLAND", "F ENG")
    assert_dislodged(engine, "FRANCE", "F ENG")


def test_6d11_beleaguered_garrison_stays_put(make_position, adjudicate) -> None:
    """6.D.11: Two equally strong attackers bounce, leaving the weaker defender untouched."""
    engine = make_position(
        units={
            "GERMANY": ["A MUN"],
            "FRANCE": ["A BUR", "A RUH"],
            "AUSTRIA": ["A TYR", "A BOH"],
        }
    )
    adjudicate(
        engine,
        {
            "GERMANY": ["A MUN H"],
            "FRANCE": ["A BUR - MUN", "A RUH S A BUR - MUN"],
            "AUSTRIA": ["A TYR - MUN", "A BOH S A TYR - MUN"],
        },
    )
    assert_unit_at(engine, "GERMANY", "A MUN")
    assert_not_dislodged(engine, "GERMANY", "A MUN")
    assert_unit_at(engine, "FRANCE", "A BUR")
    assert_unit_at(engine, "AUSTRIA", "A TYR")


def test_6d14_self_dislodgement_is_prohibited(make_position, adjudicate) -> None:
    """6.D.14: A power cannot dislodge its own unit."""
    engine = make_position(
        units={
            "GERMANY": ["A BER", "A MUN", "A SIL"],
        }
    )
    adjudicate(
        engine,
        {
            "GERMANY": [
                "A BER H",
                "A MUN - BER",
                "A SIL S A MUN - BER",
            ]
        },
    )
    assert_unit_at(engine, "GERMANY", "A BER")
    assert_unit_at(engine, "GERMANY", "A MUN")
    assert_not_dislodged(engine, "GERMANY", "A BER")


def test_6d15_support_move_against_own_unit_cannot_dislodge_own_unit(
    make_position,
    adjudicate,
) -> None:
    """6.D.15: Supporting a foreign move into a province with your own unit does NOT dislodge it."""
    engine = make_position(
        units={
            "GERMANY": ["A BER", "A SIL"],
            "RUSSIA": ["A PRU"],
        }
    )
    adjudicate(
        engine,
        {
            "GERMANY": ["A BER H", "A SIL S A PRU - BER"],
            "RUSSIA": ["A PRU - BER"],
        },
    )
    assert_unit_at(engine, "GERMANY", "A BER")
    assert_unit_at(engine, "RUSSIA", "A PRU")
    assert_not_dislodged(engine, "GERMANY", "A BER")


def test_6d16_self_dislodgement_with_beleaguered_garrison(make_position, adjudicate) -> None:
    """6.D.16: A unit cannot support an attack on its own unit to bounce a stronger foreign attacker?
    Wait: supporting another power against own unit DOES help dislodge it.
    Here test: own supported attack (2) cannot dislodge own unit (1) even with a third unit attacking (1).
    """
    engine = make_position(
        units={
            "GERMANY": ["A MUN", "A BER", "A SIL"],
            "FRANCE": ["A BUR"],
        }
    )
    adjudicate(
        engine,
        {
            "GERMANY": [
                "A MUN H",
                "A BER - MUN",
                "A SIL S A BER - MUN",
            ],
            "FRANCE": ["A BUR - MUN"],
        },
    )
    assert_unit_at(engine, "GERMANY", "A MUN")
    assert_unit_at(engine, "GERMANY", "A BER")
    assert_unit_at(engine, "FRANCE", "A BUR")


def test_6d18_support_move_against_own_unit_does_not_dislodge_with_unrelated_support(
    make_position,
    adjudicate,
) -> None:
    """6.D.18: Own unit stays put when power supports a foreign attack on its own holding unit."""
    engine = make_position(
        units={
            "GERMANY": ["A BER", "A MUN"],
            "RUSSIA": ["A PRU", "A SIL"],
        }
    )
    # Germany's support for A PRU - BER does not help dislodge Germany's own A BER.
    adjudicate(
        engine,
        {
            "GERMANY": ["A BER H", "A MUN S A PRU - BER"],
            "RUSSIA": ["A PRU - BER", "A SIL H"],
        },
    )
    assert_unit_at(engine, "GERMANY", "A BER")
    assert_unit_at(engine, "RUSSIA", "A PRU")
    assert_not_dislodged(engine, "GERMANY", "A BER")
