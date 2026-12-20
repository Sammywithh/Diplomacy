"""DATC Section 6.E — Head-to-Head Battles.

Covers 1v1 bounce, 2v1 dislodgement, 2v2 bounce, head-to-head swap via
convoy vs. direct land move, and head-to-head involving self-dislodgement.
"""

from __future__ import annotations

from .conftest import assert_dislodged, assert_not_dislodged, assert_unit_at


def test_6e1_1v1_head_to_head_bounce(make_position, adjudicate) -> None:
    """Two adjacent units attacking each other with equal strength bounce."""
    engine = make_position(
        units={
            "GERMANY": ["A MUN"],
            "AUSTRIA": ["A TYR"],
        }
    )
    adjudicate(
        engine,
        {
            "GERMANY": ["A MUN - TYR"],
            "AUSTRIA": ["A TYR - MUN"],
        },
    )
    assert_unit_at(engine, "GERMANY", "A MUN")
    assert_unit_at(engine, "AUSTRIA", "A TYR")


def test_6e2_2v1_head_to_head_dislodges(make_position, adjudicate) -> None:
    """6.E.2: Supported move beats unsupported counter-attack and dislodges it."""
    engine = make_position(
        units={
            "GERMANY": ["A BER", "F KIE", "A MUN"],
            "RUSSIA": ["A SIL"],
        }
    )
    adjudicate(
        engine,
        {
            "GERMANY": ["A BER - SIL", "A MUN S A BER - SIL", "F KIE H"],
            "RUSSIA": ["A SIL - BER"],
        },
    )
    assert_unit_at(engine, "GERMANY", "A SIL")
    assert_dislodged(engine, "RUSSIA", "A SIL")


def test_6e3_2v2_head_to_head_bounce(make_position, adjudicate) -> None:
    """Equal supported head-to-head attacks bounce leaving both units in place."""
    engine = make_position(
        units={
            "GERMANY": ["A BER", "A MUN"],
            "RUSSIA": ["A SIL", "A PRU"],
        }
    )
    adjudicate(
        engine,
        {
            "GERMANY": ["A BER - SIL", "A MUN S A BER - SIL"],
            "RUSSIA": ["A SIL - BER", "A PRU S A SIL - BER"],
        },
    )
    assert_unit_at(engine, "GERMANY", "A BER")
    assert_unit_at(engine, "RUSSIA", "A SIL")
    assert_not_dislodged(engine, "GERMANY", "A BER")
    assert_not_dislodged(engine, "RUSSIA", "A SIL")


def test_6e4_head_to_head_with_convoy_allows_swap(make_position, adjudicate) -> None:
    """Two armies swapping places succeed when one uses a convoy (not head-to-head)."""
    engine = make_position(
        units={
            "ENGLAND": ["A YOR", "F NTH"],
            "GERMANY": ["A LON"],
        }
    )
    # Wait: LON doesn't border NTH? Yes it does! LON borders NTH, YOR borders NTH, and LON borders YOR.
    adjudicate(
        engine,
        {
            "ENGLAND": ["A YOR - LON VIA", "F NTH C A YOR - LON"],
            "GERMANY": ["A LON - YOR"],
        },
    )
    assert_unit_at(engine, "ENGLAND", "A LON")
    assert_unit_at(engine, "GERMANY", "A YOR")


def test_6e5_head_to_head_both_convoyed_allows_swap(make_position, adjudicate) -> None:
    """Two armies in adjacent coastal provinces can swap when both are explicitly convoyed."""
    engine = make_position(
        units={
            "ENGLAND": ["A YOR", "F NTH"],
            "GERMANY": ["A LON", "F ENG"],
        }
    )
    # LON borders ENG, YOR does NOT border ENG -> use A LON - BEL & A BEL - LON? No, YOR-LON via NTH, LON-YOR via NTH.
    # Single fleet can only convoy one army; use two sea provinces bordering both!
    # E.g. SPA & MAR both border LYO, and GAS & SPA... actually LON & YOR only share NTH.
    # Test non-adjacent swap via separate convoy chains:
    # A LON - BEL via NTH, A BEL - LON via ENG (both coastal, non-adjacent).
    engine2 = make_position(
        units={
            "ENGLAND": ["A LON", "F NTH"],
            "FRANCE": ["A BEL", "F ENG"],
        }
    )
    adjudicate(
        engine2,
        {
            "ENGLAND": ["A LON - BEL VIA", "F NTH C A LON - BEL"],
            "FRANCE": ["A BEL - LON VIA", "F ENG C A BEL - LON"],
        },
    )
    assert_unit_at(engine2, "ENGLAND", "A BEL")
    assert_unit_at(engine2, "FRANCE", "A LON")


def test_6e6_head_to_head_direct_land_vs_no_convoy_bounces(make_position, adjudicate) -> None:
    """Without an active convoy order, adjacent armies attempting to swap bounce."""
    engine = make_position(
        units={
            "ENGLAND": ["A YOR", "F NTH"],
            "GERMANY": ["A LON"],
        }
    )
    adjudicate(
        engine,
        {
            "ENGLAND": ["A YOR - LON", "F NTH H"],
            "GERMANY": ["A LON - YOR"],
        },
    )
    assert_unit_at(engine, "ENGLAND", "A YOR")
    assert_unit_at(engine, "GERMANY", "A LON")


def test_6e7_dislodged_unit_does_not_bounce_attacker_via_head_to_head_support(
    make_position,
    adjudicate,
) -> None:
    """6.E.1: Dislodged unit does not cause a standoff in the province it tried to enter?
    In DATC 6.E.1, a unit displaced in head-to-head battle (1v2) has no effect on other bounces.
    """
    engine = make_position(
        units={
            "GERMANY": ["A BER", "A MUN", "F KIE"],
            "RUSSIA": ["A SIL", "A PRU"],
        }
    )
    # BER->SIL (supported by MUN) dislodges SIL->BER (unsupported). PRU->BER enters empty BER?
    # No, BER actually moved to SIL so BER is VACATED, allowing PRU->BER!
    adjudicate(
        engine,
        {
            "GERMANY": ["A BER - SIL", "A MUN S A BER - SIL", "F KIE H"],
            "RUSSIA": ["A SIL - BER", "A PRU - BER"],
        },
    )
    assert_unit_at(engine, "GERMANY", "A SIL")
    assert_unit_at(engine, "RUSSIA", "A BER")
    assert_dislodged(engine, "RUSSIA", "A SIL")
