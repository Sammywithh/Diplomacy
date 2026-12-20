"""Structured parser converting raw engine order strings into UI-ready contracts.

Architecture rule (SPEC.md): this module must NOT import ``diplomacy``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from backend.engine.map_mapping import engine_loc_to_svg_id, normalize_engine_loc
from backend.schemas.contracts import (
    AdjustmentLegalOrders,
    BuildOption,
    ConvoyOption,
    DisbandOption,
    MoveTarget,
    PhaseType,
    PowerLegalOrders,
    PowerName,
    RetreatOption,
    SupportHoldOption,
    SupportMoveOption,
    UnitLegalOrders,
    UnitType,
)


def split_coast(loc: str) -> tuple[str, str | None]:
    """Return ``(normalized_loc, coast_or_none)`` e.g. ``('SPA/NC', 'NC')``."""
    canonical = normalize_engine_loc(loc)
    if "/" in canonical:
        _, coast = canonical.split("/", 1)
        return canonical, coast
    return canonical, None


def _parse_unit(unit: str) -> tuple[UnitType, str]:
    parts = unit.strip().upper().split()
    if len(parts) != 2 or parts[0] not in ("A", "F"):
        raise ValueError(f"Invalid unit string: {unit!r}")
    return parts[0], parts[1]  # type: ignore[return-value]


def _safe_svg_id(loc: str) -> str:
    return engine_loc_to_svg_id(normalize_engine_loc(loc))


def _parse_movement_order(
    order_str: str,
    target: UnitLegalOrders,
) -> None:
    tokens = order_str.split()
    if len(tokens) < 3:
        return

    action = tokens[2]
    if action == "H" and len(tokens) == 3:
        target.hold = order_str
        return

    if action == "-" and len(tokens) in (4, 5):
        dest, coast = split_coast(tokens[3])
        via_convoy = len(tokens) == 5 and tokens[4] == "VIA"
        if len(tokens) == 5 and not via_convoy:
            return
        target.moves.append(
            MoveTarget(
                dest=dest,
                svg_id=_safe_svg_id(dest),
                coast=coast,
                via_convoy=via_convoy,
                order_str=order_str,
            )
        )
        return

    if action == "S":
        # Support hold:    U LOC S SU SLOC
        # Support move:    U LOC S SU SFROM - DEST
        if len(tokens) == 5 and tokens[3] in ("A", "F"):
            sup_ut: UnitType = tokens[3]  # type: ignore[assignment]
            sup_loc = normalize_engine_loc(tokens[4])
            target.support_holds.append(
                SupportHoldOption(
                    supported_unit_type=sup_ut,
                    supported_loc=sup_loc,
                    supported_svg_id=_safe_svg_id(sup_loc),
                    order_str=order_str,
                )
            )
        elif len(tokens) == 7 and tokens[3] in ("A", "F") and tokens[5] == "-":
            sup_ut = tokens[3]  # type: ignore[assignment]
            sup_from = normalize_engine_loc(tokens[4])
            dest, coast = split_coast(tokens[6])
            target.support_moves.append(
                SupportMoveOption(
                    supported_unit_type=sup_ut,
                    supported_from=sup_from,
                    supported_from_svg_id=_safe_svg_id(sup_from),
                    dest=dest,
                    dest_svg_id=_safe_svg_id(dest),
                    coast=coast,
                    order_str=order_str,
                )
            )
        return

    if action == "C" and len(tokens) == 7 and tokens[3] in ("A", "F") and tokens[5] == "-":
        # Convoy: F LOC C A FROM - DEST
        conv_from = normalize_engine_loc(tokens[4])
        dest, _ = split_coast(tokens[6])
        target.convoys.append(
            ConvoyOption(
                convoyed_from=conv_from,
                convoyed_from_svg_id=_safe_svg_id(conv_from),
                dest=dest,
                dest_svg_id=_safe_svg_id(dest),
                order_str=order_str,
            )
        )


def _parse_retreat_order(
    order_str: str,
    target: UnitLegalOrders,
) -> None:
    tokens = order_str.split()
    if len(tokens) < 3:
        return
    if tokens[2] == "D" and len(tokens) == 3:
        target.disband = order_str
    elif tokens[2] == "R" and len(tokens) == 4:
        dest, coast = split_coast(tokens[3])
        target.retreats.append(
            RetreatOption(
                dest=dest,
                svg_id=_safe_svg_id(dest),
                coast=coast,
                order_str=order_str,
            )
        )


def _dedup_sort_movement(unit_legal: UnitLegalOrders) -> None:
    seen_moves: set[str] = set()
    moves: list[MoveTarget] = []
    for item in unit_legal.moves:
        if item.order_str not in seen_moves:
            seen_moves.add(item.order_str)
            moves.append(item)
    unit_legal.moves = sorted(moves, key=lambda m: (m.dest, m.via_convoy, m.order_str))

    seen_sh: set[str] = set()
    sh: list[SupportHoldOption] = []
    for item in unit_legal.support_holds:
        if item.order_str not in seen_sh:
            seen_sh.add(item.order_str)
            sh.append(item)
    unit_legal.support_holds = sorted(sh, key=lambda s: (s.supported_loc, s.order_str))

    seen_sm: set[str] = set()
    sm: list[SupportMoveOption] = []
    for item in unit_legal.support_moves:
        if item.order_str not in seen_sm:
            seen_sm.add(item.order_str)
            sm.append(item)
    unit_legal.support_moves = sorted(
        sm, key=lambda s: (s.supported_from, s.dest, s.order_str)
    )

    seen_cv: set[str] = set()
    cv: list[ConvoyOption] = []
    for item in unit_legal.convoys:
        if item.order_str not in seen_cv:
            seen_cv.add(item.order_str)
            cv.append(item)
    unit_legal.convoys = sorted(cv, key=lambda c: (c.convoyed_from, c.dest, c.order_str))


def _dedup_sort_retreats(unit_legal: UnitLegalOrders) -> None:
    seen: set[str] = set()
    retreats: list[RetreatOption] = []
    for item in unit_legal.retreats:
        if item.order_str not in seen:
            seen.add(item.order_str)
            retreats.append(item)
    unit_legal.retreats = sorted(retreats, key=lambda r: (r.dest, r.order_str))


def _normalize_order_str(order_str: str) -> str:
    return " ".join(order_str.strip().upper().split())


def build_power_legal_orders(
    *,
    power: PowerName,
    phase: str,
    phase_type: PhaseType,
    units: Iterable[str],
    possible_orders: Mapping[str, Iterable[str]],
    retreats: Mapping[str, Iterable[str]] | None = None,
    build_delta: int = 0,
    orderable_locations: Iterable[str] | None = None,
) -> PowerLegalOrders:
    """Convert raw engine ``possible_orders`` into a structured ``PowerLegalOrders``.

    Parameters
    ----------
    power:
        Canonical uppercase power name.
    phase:
        Phase code (e.g. ``"S1901M"``, ``"S1901R"``, ``"W1901A"``).
    phase_type:
        One of ``"M"``, ``"R"``, ``"A"``, ``"C"``.
    units:
        Active unit strings owned by ``power`` (e.g. ``["A VIE", "F STP/SC"]``).
    possible_orders:
        Mapping of uppercase province/coast code to raw order strings from the engine.
    retreats:
        Optional mapping of dislodged unit string to retreat destination codes
        for ``power`` (used during ``"R"`` phases).
    build_delta:
        Supply center count minus unit count during ``"A"`` phases
        (positive = builds, negative = disbands).
    orderable_locations:
        Optional explicit iterable of uppercase locations where ``power`` may
        issue orders (used during ``"A"`` phases to discover build sites).
    """
    normalized_possible: dict[str, list[str]] = {
        normalize_engine_loc(k): [_normalize_order_str(o) for o in v]
        for k, v in possible_orders.items()
    }
    unit_legal_map: dict[str, UnitLegalOrders] = {}
    adjustment: AdjustmentLegalOrders | None = None

    if phase_type == "M":
        for raw_unit in sorted(units):
            unit_type, unit_loc = _parse_unit(raw_unit)
            prefix = f"{unit_type} {unit_loc} "
            entry = UnitLegalOrders(
                unit_type=unit_type,
                loc=unit_loc,
                svg_id=_safe_svg_id(unit_loc),
            )
            for order_str in normalized_possible.get(unit_loc, ()):
                if not order_str.startswith(prefix):
                    continue
                _parse_movement_order(order_str, entry)
            _dedup_sort_movement(entry)
            unit_legal_map[unit_loc] = entry

    elif phase_type == "R":
        dislodged_units = sorted((retreats or {}).keys())
        for raw_unit in dislodged_units:
            unit_type, unit_loc = _parse_unit(raw_unit)
            prefix = f"{unit_type} {unit_loc} "
            entry = UnitLegalOrders(
                unit_type=unit_type,
                loc=unit_loc,
                svg_id=_safe_svg_id(unit_loc),
            )
            for order_str in normalized_possible.get(unit_loc, ()):
                if not order_str.startswith(prefix):
                    continue
                _parse_retreat_order(order_str, entry)
            _dedup_sort_retreats(entry)
            unit_legal_map[unit_loc] = entry

    elif phase_type == "A":
        builds: list[BuildOption] = []
        disbands: list[DisbandOption] = []
        waive: str | None = None

        if build_delta > 0:
            waive = "WAIVE"
            seen_builds: set[str] = set()
            loc_source = (
                [normalize_engine_loc(loc) for loc in orderable_locations]
                if orderable_locations is not None
                else sorted(normalized_possible.keys())
            )
            for loc in sorted(set(loc_source)):
                for order_str in normalized_possible.get(loc, ()):
                    if order_str == "WAIVE":
                        waive = "WAIVE"
                        continue
                    tokens = order_str.split()
                    if len(tokens) == 3 and tokens[0] in ("A", "F") and tokens[2] == "B":
                        if order_str in seen_builds:
                            continue
                        seen_builds.add(order_str)
                        b_ut: UnitType = tokens[0]  # type: ignore[assignment]
                        b_loc, coast = split_coast(tokens[1])
                        builds.append(
                            BuildOption(
                                unit_type=b_ut,
                                loc=b_loc,
                                svg_id=_safe_svg_id(b_loc),
                                coast=coast,
                                order_str=order_str,
                            )
                        )
            builds.sort(key=lambda b: (b.loc, b.unit_type, b.order_str))

        elif build_delta < 0:
            seen_disbands: set[str] = set()
            for raw_unit in sorted(units):
                unit_type, unit_loc = _parse_unit(raw_unit)
                disband_order = f"{unit_type} {unit_loc} D"
                candidates = normalized_possible.get(unit_loc, ())
                if disband_order not in candidates:
                    # Also allow fallback lookup on base province for coastal units
                    base_loc = unit_loc.split("/", 1)[0]
                    if disband_order not in normalized_possible.get(base_loc, ()):
                        continue
                if disband_order in seen_disbands:
                    continue
                seen_disbands.add(disband_order)
                svg_id = _safe_svg_id(unit_loc)
                disbands.append(
                    DisbandOption(
                        unit_type=unit_type,
                        loc=unit_loc,
                        svg_id=svg_id,
                        order_str=disband_order,
                    )
                )
                unit_legal_map[unit_loc] = UnitLegalOrders(
                    unit_type=unit_type,
                    loc=unit_loc,
                    svg_id=svg_id,
                    disband=disband_order,
                )
            disbands.sort(key=lambda d: (d.loc, d.order_str))

        adjustment = AdjustmentLegalOrders(
            delta=build_delta,
            builds=builds,
            disbands=disbands,
            waive=waive,
        )

    return PowerLegalOrders(
        power=power,
        phase=phase,
        phase_type=phase_type,
        units=unit_legal_map,
        adjustment=adjustment,
    )


def collect_valid_order_strings(legal: PowerLegalOrders) -> set[str]:
    """Return the complete set of valid order strings contained in ``legal``."""
    valid: set[str] = set()
    for unit_orders in legal.units.values():
        if unit_orders.hold:
            valid.add(unit_orders.hold)
        for move in unit_orders.moves:
            valid.add(move.order_str)
        for sh in unit_orders.support_holds:
            valid.add(sh.order_str)
        for sm in unit_orders.support_moves:
            valid.add(sm.order_str)
        for cv in unit_orders.convoys:
            valid.add(cv.order_str)
        for rt in unit_orders.retreats:
            valid.add(rt.order_str)
        if unit_orders.disband:
            valid.add(unit_orders.disband)
    if legal.adjustment is not None:
        for b in legal.adjustment.builds:
            valid.add(b.order_str)
        for d in legal.adjustment.disbands:
            valid.add(d.order_str)
        if legal.adjustment.waive and legal.adjustment.delta > 0:
            valid.add(legal.adjustment.waive)
    return valid
