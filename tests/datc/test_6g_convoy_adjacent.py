"""DATC Section 6.G — Convoying to Adjacent Provinces.

Tests explicit ``VIA`` convoy vs. direct land move, ``MoveTarget.via_convoy``
metadata in ``legal_orders``, and head-to-head swap enabled by explicit ``VIA``.
"""

from __future__ import annotations

from .conftest import assert_dislodged, assert_unit_at


def test_6g1_legal_orders_exposes_via_convoy_flag(make_position) -> None:
    """``legal_orders`` exposes both direct move and ``via_convoy=True`` move when adjacent."""
    engine = make_position(
        units={
            "ENGLAND": ["A YOR", "F NTH"],
        }
    )
    legal = engine.get_legal_orders("ENGLAND")
    lon_moves = [m for m in legal.units["YOR"].moves if m.dest == "LON"]

    assert len(lon_moves) == 2, f"Expected direct + VIA moves to LON, got {lon_moves}"
    by_via = {m.via_convoy: m.order_str for m in lon_moves}
    assert by_via[False] == "A YOR - LON"
    assert by_via[True] == "A YOR - LON VIA"


def test_6g2_explicit_via_convoy_fails_if_convoy_fleet_dislodged(
    make_position,
    adjudicate,
) -> None:
    """Explicit ``VIA`` move does NOT fall back to land move when its convoy is disrupted."""
    engine = make_position(
        units={
            "ENGLAND": ["A YOR", "F NTH"],
            "GERMANY": ["F DEN", "F HEL"],
        }
    )
    adjudicate(
        engine,
        {
            "ENGLAND": ["A YOR - LON VIA", "F NTH C A YOR - LON"],
            "GERMANY": ["F DEN - NTH", "F HEL S F DEN - NTH"],
        },
    )
    assert_unit_at(engine, "ENGLAND", "A YOR")
    assert_dislodged(engine, "ENGLAND", "F NTH")


def test_6g3_direct_land_move_ignores_disrupted_convoy(make_position, adjudicate) -> None:
    """Without ``VIA``, an army moves by land even if a fleet tries to convoy it and is dislodged."""
    engine = make_position(
        units={
            "ENGLAND": ["A YOR", "F NTH"],
            "GERMANY": ["F DEN", "F HEL"],
        }
    )
    adjudicate(
        engine,
        {
            "ENGLAND": ["A YOR - LON", "F NTH C A YOR - LON"],
            "GERMANY": ["F DEN - NTH", "F HEL S F DEN - NTH"],
        },
    )
    assert_unit_at(engine, "ENGLAND", "A LON")
    assert_dislodged(engine, "ENGLAND", "F NTH")


def test_6g4_swap_with_explicit_via_convoy_succeeds(make_position, adjudicate) -> None:
    """Two adjacent armies can swap places when one explicitly moves ``VIA`` an intact convoy."""
    engine = make_position(
        units={
            "ENGLAND": ["A YOR", "F NTH"],
            "GERMANY": ["A LON"],
        }
    )
    adjudicate(
        engine,
        {
            "ENGLAND": ["A YOR - LON VIA", "F NTH C A YOR - LON"],
            "GERMANY": ["A LON - YOR"],
        },
    )
    assert_unit_at(engine, "ENGLAND", "A LON")
    assert_unit_at(engine, "GERMANY", "A YOR")


def test_6g5_via_convoy_rejected_when_no_convoy_fleet_present(make_position) -> None:
    """Validation rejects ``VIA`` when no fleet can form a convoy path."""
    engine = make_position(units={"ENGLAND": ["A YOR"]})
    ok, _, reason = engine.validate_order("ENGLAND", "A YOR - LON VIA")
    assert not ok
    assert reason and "convoy" in reason.lower()


def test_6g6_direct_move_with_unwanted_foreign_convoy_bounces_swap(
    make_position,
    adjudicate,
) -> None:
    """If army A orders direct move (no VIA) and a foreign fleet offers convoy, swap still bounces."""
    engine = make_position(
        units={
            "ENGLAND": ["A YOR"],
            "GERMANY": ["A LON", "F NTH"],
        }
    )
    adjudicate(
        engine,
        {
            "ENGLAND": ["A YOR - LON"],
            "GERMANY": ["A LON - YOR", "F NTH C A YOR - LON"],
        },
    )
    # Foreign convoy without VIA must NOT kidnap England's army; swap bounces.
    assert_unit_at(engine, "ENGLAND", "A YOR")
    assert_unit_at(engine, "GERMANY", "A LON")
