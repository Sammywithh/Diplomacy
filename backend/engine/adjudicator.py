"""Facade around the ``diplomacy`` Python package.

Architecture rule (SPEC.md): this module is the ONLY module in the repository
allowed to import ``diplomacy`` directly.
"""

from __future__ import annotations

import copy
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from diplomacy import Game

from backend.engine.legal_orders import (
    build_power_legal_orders,
    collect_valid_order_strings,
)
from backend.engine.map_mapping import engine_loc_to_svg_id, normalize_engine_loc
from backend.engine.player_modes import ALL_POWERS, TWO_PLAYER_VICTORY_CENTERS
from backend.schemas.contracts import (
    GameStateSnapshot,
    GameStatus,
    OrderType,
    OrderValidationError,
    PhaseType,
    PlayerInfo,
    PowerLegalOrders,
    PowerName,
    UnitRef,
    UnitType,
    VictoryReason,
)

VICTORY_CENTERS: int = 18
_POWER_SET: frozenset[str] = frozenset(ALL_POWERS)


def normalize_loc(loc: str) -> str:
    """Normalize a province or special coast code to stripped uppercase."""
    return normalize_engine_loc(loc)


def normalize_power(power: str) -> PowerName:
    """Validate and normalize a power name to canonical uppercase."""
    canonical = power.strip().upper()
    if canonical not in _POWER_SET:
        raise ValueError(f"Unknown power name: {power!r}")
    return canonical  # type: ignore[return-value]


def normalize_unit(unit: str, *, preserve_dislodged: bool = False) -> str:
    """Normalize a unit string (e.g. ``'f stp/nc'`` -> ``'F STP/NC'``).

    ``diplomacy`` prefixes dislodged units in ``state['units']`` with ``'*'``
    during retreat phases. When ``preserve_dislodged=True``, that marker is
    retained for lossless state round-tripping.
    """
    stripped = unit.strip().upper()
    is_dislodged = stripped.startswith("*")
    if is_dislodged:
        stripped = stripped[1:].strip()
    tokens = stripped.split()
    if len(tokens) != 2 or tokens[0] not in ("A", "F"):
        raise ValueError(f"Invalid unit string: {unit!r}")
    normalized = f"{tokens[0]} {normalize_loc(tokens[1])}"
    return f"*{normalized}" if (preserve_dislodged and is_dislodged) else normalized


def normalize_order(order_str: str) -> str:
    """Normalize whitespace and casing in an order string."""
    return " ".join(order_str.strip().upper().split())


def classify_order(order_str: str) -> tuple[OrderType, str | None]:
    """Classify a Diplomacy order string into ``(OrderType, unit_loc_or_none)``.

    Examples
    --------
    - ``"WAIVE"`` -> ``("WAIVE", None)``
    - ``"A VIE B"`` -> ``("BUILD", "VIE")``
    - ``"F STP/NC B"`` -> ``("BUILD", "STP/NC")``
    - ``"A PAR D"`` -> ``("DISBAND", "PAR")``
    - ``"A TYR R MUN"`` -> ``("RETREAT", "TYR")``
    - ``"A VIE H"`` -> ``("HOLD", "VIE")``
    - ``"A YOR - LON VIA"`` -> ``("MOVE", "YOR")``
    - ``"A VIE S A BUD"`` -> ``("SUPPORT_HOLD", "VIE")``
    - ``"A VIE S A BUD - GAL"`` -> ``("SUPPORT_MOVE", "VIE")``
    - ``"F NTH C A YOR - NWY"`` -> ``("CONVOY", "NTH")``
    """
    normalized = normalize_order(order_str)
    if not normalized:
        raise ValueError("Empty order string")

    tokens = normalized.split()
    if tokens == ["WAIVE"]:
        return "WAIVE", None

    if len(tokens) < 3 or tokens[0] not in ("A", "F"):
        raise ValueError(f"Cannot classify order string: {order_str!r}")

    unit_loc = normalize_loc(tokens[1])
    action = tokens[2]

    if action == "H" and len(tokens) == 3:
        return "HOLD", unit_loc
    if action == "-" and len(tokens) in (4, 5):
        if len(tokens) == 5 and tokens[4] != "VIA":
            raise ValueError(f"Cannot classify order string: {order_str!r}")
        return "MOVE", unit_loc
    if action == "S":
        if len(tokens) == 5 and tokens[3] in ("A", "F"):
            return "SUPPORT_HOLD", unit_loc
        if len(tokens) == 7 and tokens[3] in ("A", "F") and tokens[5] == "-":
            return "SUPPORT_MOVE", unit_loc
        raise ValueError(f"Cannot classify support order string: {order_str!r}")
    if action == "C" and len(tokens) == 7 and tokens[3] in ("A", "F") and tokens[5] == "-":
        return "CONVOY", unit_loc
    if action == "R" and len(tokens) == 4:
        return "RETREAT", unit_loc
    if action == "D" and len(tokens) == 3:
        return "DISBAND", unit_loc
    if action == "B" and len(tokens) == 3:
        return "BUILD", unit_loc

    raise ValueError(f"Cannot classify order string: {order_str!r}")


def compute_order_slots(
    orders: Iterable[str],
) -> list[tuple[str, str | None, OrderType, str]]:
    """Assign collision-free DB ``order_slot`` keys for a power's order list.

    Returns tuples of ``(order_slot, unit_loc, order_type, normalized_order)``:
    - Unit orders use ``unit_loc`` as slot.
    - ``BUILD`` orders use ``BUILD:<BASE_LOC>`` (so coastal double-builds collide).
    - ``WAIVE`` orders use ``WAIVE:0``, ``WAIVE:1``, ... (allowing multiple waives).
    """
    entries: list[tuple[str, str | None, OrderType, str]] = []
    waive_index = 0
    for raw in orders:
        normalized = normalize_order(raw)
        if not normalized:
            continue
        order_type, unit_loc = classify_order(normalized)
        if order_type == "WAIVE":
            slot = f"WAIVE:{waive_index}"
            waive_index += 1
        elif order_type == "BUILD" and unit_loc is not None:
            base_loc = unit_loc.split("/", 1)[0]
            slot = f"BUILD:{base_loc}"
        else:
            slot = unit_loc or normalized
        entries.append((slot, unit_loc, order_type, normalized))
    return entries


def get_standard_map_locations() -> tuple[list[str], list[str]]:
    """Return canonical playable ``(provinces, special_coasts)`` for the standard map.

    - Excludes impassable ``SHUT`` provinces (e.g. ``SWI``).
    - Normalizes all province and coast codes to uppercase (``bul`` -> ``BUL``,
      ``spa`` -> ``SPA``, ``stp`` -> ``STP``).
    - Separates the 75 provinces (without ``/``) from the 6 special coasts
      (``BUL/EC``, ``BUL/SC``, ``SPA/NC``, ``SPA/SC``, ``STP/NC``, ``STP/SC``).
    """
    game = Game()
    provinces: list[str] = []
    coasts: list[str] = []

    for loc in game.map.locs:
        if game.map.loc_type.get(loc) == "SHUT":
            continue
        canonical = loc.strip().upper()
        if "/" in canonical:
            coasts.append(canonical)
        else:
            provinces.append(canonical)

    return sorted(provinces), sorted(coasts)


def _normalize_state_dict(state_dict: dict[str, Any]) -> dict[str, Any]:
    """Return a deep copy of a diplomacy state dict with canonical uppercase codes."""
    state = copy.deepcopy(state_dict)
    if "name" in state and isinstance(state["name"], str):
        state["name"] = state["name"].strip().upper()

    if "units" in state and isinstance(state["units"], dict):
        state["units"] = {
            p.strip().upper(): [normalize_unit(u, preserve_dislodged=True) for u in units]
            for p, units in state["units"].items()
        }

    for key in ("centers", "homes", "influence"):
        if key in state and isinstance(state[key], dict):
            state[key] = {
                p.strip().upper(): [normalize_loc(loc) for loc in locs]
                for p, locs in state[key].items()
            }

    if "retreats" in state and isinstance(state["retreats"], dict):
        state["retreats"] = {
            p.strip().upper(): {
                normalize_unit(u, preserve_dislodged=False): [normalize_loc(dest) for dest in dests]
                for u, dests in ret_map.items()
            }
            for p, ret_map in state["retreats"].items()
        }

    if "civil_disorder" in state and isinstance(state["civil_disorder"], dict):
        state["civil_disorder"] = {
            p.strip().upper(): int(bool(flag))
            for p, flag in state["civil_disorder"].items()
        }

    if "builds" in state and isinstance(state["builds"], dict):
        normalized_builds: dict[str, dict[str, Any]] = {}
        for p, info in state["builds"].items():
            norm_info = dict(info) if isinstance(info, dict) else {"count": 0, "homes": []}
            norm_info["count"] = int(norm_info.get("count", 0))
            norm_info["homes"] = [normalize_loc(h) for h in norm_info.get("homes", [])]
            normalized_builds[p.strip().upper()] = norm_info
        state["builds"] = normalized_builds

    return state


def _phase_type_from_name(phase: str) -> PhaseType:
    upper = phase.strip().upper()
    if upper == "COMPLETED":
        return "C"
    if upper and upper[-1] in ("M", "R", "A", "C"):
        return upper[-1]  # type: ignore[return-value]
    return "M"


@dataclass
class AdjudicationResult:
    """Structured result of resolving one Diplomacy phase."""

    previous_phase: str
    previous_phase_type: PhaseType
    new_phase: str
    new_phase_type: PhaseType
    resolved_orders: dict[PowerName, list[str]]
    auto_hold_orders: dict[PowerName, list[str]]
    results: dict[str, list[str]]
    state_before: dict[str, Any]
    state_after: dict[str, Any]
    is_game_done: bool
    winner: PowerName | None
    draw_powers: list[PowerName] = field(default_factory=list)


class DiplomacyEngine:
    """Facade wrapping ``diplomacy.Game`` with strict uppercase normalization."""

    def __init__(
        self,
        state_dict: dict[str, Any] | None = None,
        *,
        civil_disorder_powers: Iterable[str] | None = None,
        victory_centers: int | None = None,
    ) -> None:
        self._game: Game = Game()
        self._victory_centers: int = (
            VICTORY_CENTERS if victory_centers is None else int(victory_centers)
        )
        # Preserve submitted WAIVE orders per power during Adjustment phase because
        # ``diplomacy.Game.get_orders()`` intentionally omits WAIVE entries.
        self._tracked_waives: dict[PowerName, int] = {}
        self._apply_victory_threshold()
        if state_dict is not None:
            self.load_state(state_dict)
        if civil_disorder_powers is not None:
            self.set_civil_disorder(civil_disorder_powers)

    def _apply_victory_threshold(self) -> None:
        self._game.victory = [self._victory_centers]
        self._game.win = self._victory_centers

    def get_victory_centers(self) -> int:
        return self._victory_centers

    # ------------------------------------------------------------------
    # Constructors & Serialization
    # ------------------------------------------------------------------

    @classmethod
    def new_game(
        cls,
        civil_disorder_powers: Iterable[str] | None = None,
        victory_centers: int | None = None,
    ) -> DiplomacyEngine:
        return cls(
            civil_disorder_powers=civil_disorder_powers,
            victory_centers=victory_centers,
        )

    @classmethod
    def from_state(
        cls,
        state_dict: dict[str, Any],
        *,
        victory_centers: int | None = None,
    ) -> DiplomacyEngine:
        return cls(state_dict=state_dict, victory_centers=victory_centers)

    @classmethod
    def create_custom_position(
        cls,
        *,
        phase: str = "S1901M",
        units: Mapping[str, Iterable[str]] | None = None,
        centers: Mapping[str, Iterable[str]] | None = None,
        homes: Mapping[str, Iterable[str]] | None = None,
        retreats: Mapping[str, Mapping[str, Iterable[str]]] | None = None,
        civil_disorder: Iterable[str] | Mapping[str, bool] | None = None,
        victory_centers: int | None = None,
        clear_default_units: bool = True,
        clear_default_centers: bool = False,
    ) -> DiplomacyEngine:
        """Create an arbitrary board position for tests/DATC without importing ``diplomacy``."""
        engine = cls(victory_centers=victory_centers)
        engine.set_phase(phase)
        if clear_default_units:
            engine.clear_units()
        if clear_default_centers or centers is not None:
            if clear_default_centers:
                engine.clear_centers()
        if centers is not None:
            for power, c_list in centers.items():
                engine.set_centers(power, c_list, sync=False)
        if homes is not None:
            for power, h_list in homes.items():
                engine.set_homes(power, h_list)
        if units is not None:
            for power, u_list in units.items():
                engine.set_units(power, u_list)
        if retreats is not None:
            for power, ret_map in retreats.items():
                engine.set_retreats(power, ret_map)
        if civil_disorder is not None:
            engine.set_civil_disorder(civil_disorder)
        engine.sync_builds()
        return engine

    def export_state(self) -> dict[str, Any]:
        """Return a deep-copied, uppercase-normalized serializable state dictionary."""
        return _normalize_state_dict(self._game.get_state())

    def load_state(self, state_dict: dict[str, Any]) -> None:
        """Load a serialized state dictionary into the underlying engine."""
        normalized = _normalize_state_dict(state_dict)
        self._game.set_state(normalized, clear_history=True)
        self._apply_victory_threshold()
        self._tracked_waives.clear()

    # ------------------------------------------------------------------
    # Inspection Getters
    # ------------------------------------------------------------------

    def get_phase(self) -> str:
        return self._game.get_current_phase().strip().upper()

    def get_phase_type(self) -> PhaseType:
        phase = self.get_phase()
        if phase == "COMPLETED":
            return "C"
        pt = str(self._game.phase_type).strip().upper()
        if pt in ("M", "R", "A", "C"):
            return pt  # type: ignore[return-value]
        return _phase_type_from_name(phase)

    def get_powers(self) -> list[PowerName]:
        return [normalize_power(p) for p in sorted(self._game.powers.keys())]

    def get_units(self) -> dict[PowerName, list[str]]:
        raw = self._game.get_units()
        return {
            normalize_power(p): [normalize_unit(u) for u in raw.get(p, [])]
            for p in ALL_POWERS
        }

    def get_centers(self) -> dict[PowerName, list[str]]:
        raw = self._game.get_centers()
        return {
            normalize_power(p): [normalize_loc(c) for c in raw.get(p, [])]
            for p in ALL_POWERS
        }

    def get_homes(self) -> dict[PowerName, list[str]]:
        state = self._game.get_state()
        raw = state.get("homes", {})
        return {
            normalize_power(p): [normalize_loc(h) for h in raw.get(p, [])]
            for p in ALL_POWERS
        }

    def get_influence(self) -> dict[PowerName, list[str]]:
        state = self._game.get_state()
        raw = state.get("influence", {})
        return {
            normalize_power(p): [normalize_loc(loc) for loc in raw.get(p, [])]
            for p in ALL_POWERS
        }

    def get_retreats(self) -> dict[PowerName, dict[str, list[str]]]:
        state = self._game.get_state()
        raw = state.get("retreats", {})
        return {
            normalize_power(p): {
                normalize_unit(u): [normalize_loc(dest) for dest in dests]
                for u, dests in raw.get(p, {}).items()
            }
            for p in ALL_POWERS
        }

    def get_builds(self) -> dict[PowerName, int]:
        state = self._game.get_state()
        raw = state.get("builds", {})
        result: dict[PowerName, int] = {}
        for p in ALL_POWERS:
            info = raw.get(p, {})
            result[p] = int(info.get("count", 0)) if isinstance(info, dict) else 0
        return result

    def get_civil_disorder(self) -> dict[PowerName, bool]:
        state = self._game.get_state()
        raw = state.get("civil_disorder", {})
        return {p: bool(raw.get(p, 0)) for p in ALL_POWERS}

    def get_orderable_locations(self, power: str) -> list[str]:
        p = normalize_power(power)
        return [normalize_loc(loc) for loc in self._game.get_orderable_locations(p)]

    def get_all_possible_orders(self) -> dict[str, list[str]]:
        raw = self._game.get_all_possible_orders()
        return {
            normalize_loc(loc): sorted({normalize_order(o) for o in orders})
            for loc, orders in raw.items()
            if orders
        }

    def get_possible_orders_for_power(self, power: str) -> dict[str, list[str]]:
        p = normalize_power(power)
        all_orders = self.get_all_possible_orders()
        orderable = set(self.get_orderable_locations(p))
        # Also include special coast keys for coastal units belonging to power.
        for unit in self.get_units()[p]:
            _, loc = unit.split(" ", 1)
            orderable.add(loc)
        for unit in self.get_retreats()[p]:
            _, loc = unit.split(" ", 1)
            orderable.add(loc)
        return {loc: all_orders[loc] for loc in sorted(orderable) if loc in all_orders}

    def get_orders(self) -> dict[PowerName, list[str]]:
        result: dict[PowerName, list[str]] = {}
        for p in ALL_POWERS:
            orders = [normalize_order(o) for o in self._game.get_orders(p)]
            waive_count = self._tracked_waives.get(p, 0)
            if self.get_phase_type() == "A" and waive_count > 0:
                orders.extend(["WAIVE"] * waive_count)
            result[p] = orders
        return result

    def get_order_results(self, phase: str | None = None) -> dict[str, list[str]]:
        target_phase = (
            phase.strip().upper()
            if phase is not None
            else (
                list(self._game.result_history.keys())[-1]
                if self._game.result_history
                else self.get_phase()
            )
        )
        raw = self._game.result_history.get(target_phase, {})
        results: dict[str, list[str]] = {}
        for key, vals in raw.items():
            norm_key = normalize_order(key)
            results[norm_key] = [str(v) for v in vals]
        return results

    def is_game_done(self) -> bool:
        return bool(self._game.is_game_done)

    def get_winner(self) -> PowerName | None:
        outcome = [normalize_power(p) for p in self._game.outcome if p.strip().upper() in _POWER_SET]
        if len(outcome) == 1:
            return outcome[0]
        if self.is_game_done() and not outcome:
            # Fallback check if finished without explicit single-element outcome.
            centers = self.get_centers()
            leaders = [p for p, cs in centers.items() if len(cs) >= self._victory_centers]
            if len(leaders) == 1:
                return leaders[0]
        return None

    def get_draw_powers(self) -> list[PowerName]:
        outcome = [normalize_power(p) for p in self._game.outcome if p.strip().upper() in _POWER_SET]
        if len(outcome) > 1:
            return sorted(outcome)
        return []

    def is_power_eliminated(self, power: str) -> bool:
        """Return True iff ``power`` has no units, no centers, no retreats, and no orderable locations."""
        p = normalize_power(power)
        return (
            not self.get_units()[p]
            and not self.get_centers()[p]
            and not self.get_retreats()[p]
            and not self.get_orderable_locations(p)
        )

    def finish_game(self, victors: Iterable[str]) -> None:
        """Finalize the game via the underlying engine with ``victors``."""
        norm_victors = [normalize_power(p) for p in victors]
        self._game._finish(norm_victors)
        self._tracked_waives.clear()

    # ------------------------------------------------------------------
    # Position Setup Helpers (DATC / Unit Tests)
    # ------------------------------------------------------------------

    def set_phase(self, phase: str) -> None:
        self._game.set_current_phase(phase.strip().upper())
        self._tracked_waives.clear()

    def clear_units(self) -> None:
        self._game.clear_units()
        self._tracked_waives.clear()

    def clear_centers(self) -> None:
        self._game.clear_centers()

    def set_units(self, power: str, units: Iterable[str]) -> None:
        p = normalize_power(power)
        normalized = [normalize_unit(u) for u in units]
        self._game.set_units(p, normalized, reset=True)

    def set_centers(self, power: str, centers: Iterable[str], *, sync: bool = True) -> None:
        p = normalize_power(power)
        normalized = [normalize_loc(c) for c in centers]
        self._game.set_centers(p, normalized, reset=True)
        if sync:
            self.sync_builds()

    def set_homes(self, power: str, homes: Iterable[str]) -> None:
        p = normalize_power(power)
        state = self.export_state()
        state["homes"][p] = [normalize_loc(h) for h in homes]
        self.load_state(state)

    def set_retreats(
        self,
        power: str,
        retreats: Mapping[str, Iterable[str]],
    ) -> None:
        p = normalize_power(power)
        state = self.export_state()
        norm_retreats = {
            normalize_unit(u, preserve_dislodged=False): [normalize_loc(d) for d in dests]
            for u, dests in retreats.items()
        }
        # diplomacy requires dislodged units in state['units'][p] to carry a '*' prefix.
        existing_units: list[str] = list(state["units"].get(p, []))
        for unit in norm_retreats:
            starred = f"*{unit}"
            if unit in existing_units:
                idx = existing_units.index(unit)
                existing_units[idx] = starred
            elif starred not in existing_units:
                existing_units.append(starred)
        state["units"][p] = existing_units
        state["retreats"][p] = norm_retreats
        self.load_state(state)

    def set_dislodged(
        self,
        power: str,
        unit: str,
        retreat_locs: Iterable[str],
    ) -> None:
        p = normalize_power(power)
        norm_unit = normalize_unit(unit, preserve_dislodged=False)
        state = self.export_state()
        existing_units: list[str] = list(state["units"].get(p, []))
        starred = f"*{norm_unit}"
        if norm_unit in existing_units:
            idx = existing_units.index(norm_unit)
            existing_units[idx] = starred
        elif starred not in existing_units:
            existing_units.append(starred)
        state["units"][p] = existing_units
        state["retreats"].setdefault(p, {})[norm_unit] = [
            normalize_loc(loc) for loc in retreat_locs
        ]
        self.load_state(state)

    def set_civil_disorder(
        self,
        powers: Iterable[str] | Mapping[str, bool],
    ) -> None:
        state = self.export_state()
        if isinstance(powers, Mapping):
            for p, flag in powers.items():
                state["civil_disorder"][normalize_power(p)] = int(bool(flag))
        else:
            cd_set = {normalize_power(p) for p in powers}
            for p in ALL_POWERS:
                state["civil_disorder"][p] = int(p in cd_set)
        self.load_state(state)

    def sync_builds(self) -> None:
        """Recompute internal build counts/homes after mutating units, centers, or phase."""
        self.load_state(self.export_state())

    # ------------------------------------------------------------------
    # Structured Legal Orders & Validation
    # ------------------------------------------------------------------

    def get_legal_orders(
        self,
        power: str,
        possible_orders: dict[str, list[str]] | None = None,
    ) -> PowerLegalOrders:
        p = normalize_power(power)
        phase = self.get_phase()
        phase_type = self.get_phase_type()
        units = self.get_units()[p]
        retreats = self.get_retreats()[p]
        builds = self.get_builds()
        orderable = self.get_orderable_locations(p)
        possible = (
            self.get_all_possible_orders()
            if possible_orders is None
            else possible_orders
        )
        return build_power_legal_orders(
            power=p,
            phase=phase,
            phase_type=phase_type,
            units=units,
            possible_orders=possible,
            retreats=retreats,
            build_delta=builds[p],
            orderable_locations=orderable,
        )

    def get_all_legal_orders(self) -> dict[PowerName, PowerLegalOrders]:
        possible = self.get_all_possible_orders()
        return {
            p: self.get_legal_orders(p, possible_orders=possible)
            for p in ALL_POWERS
        }

    def validate_order(
        self,
        power: str,
        order_str: str,
        _valid_set: set[str] | None = None,
    ) -> tuple[bool, str, str | None]:
        """Validate a single order string for ``power`` against legal orders.

        Returns ``(is_valid, normalized_order, error_reason_or_none)``.
        """
        p = normalize_power(power)
        normalized = normalize_order(order_str)
        if not normalized:
            return False, normalized, "Order string is empty."

        phase_type = self.get_phase_type()
        if phase_type == "C":
            return False, normalized, "Game is already completed."

        if self.get_civil_disorder()[p]:
            return False, normalized, f"Power {p} is in permanent Civil Disorder."

        try:
            order_type, unit_loc = classify_order(normalized)
        except ValueError as exc:
            return False, normalized, str(exc)

        if _valid_set is None:
            legal = self.get_legal_orders(p)
            valid_set = collect_valid_order_strings(legal)
        else:
            valid_set = _valid_set

        if normalized in valid_set:
            return True, normalized, None

        # Helpful, explicit rejection messages for common DATC / user errors.
        if order_type == "WAIVE":
            if phase_type != "A":
                return False, normalized, "WAIVE is only valid during Adjustment phases."
            delta = self.get_builds()[p]
            if delta <= 0:
                return (
                    False,
                    normalized,
                    f"WAIVE is only allowed when {p} has builds available (delta={delta}).",
                )

        if unit_loc is not None:
            if phase_type == "M":
                power_units = {u.split(" ", 1)[1] for u in self.get_units()[p]}
                if unit_loc not in power_units:
                    base = unit_loc.split("/", 1)[0]
                    if any(u.split("/", 1)[0] == base for u in power_units):
                        return (
                            False,
                            normalized,
                            f"Coastal specification mismatch for unit at {base}.",
                        )
                    all_units = {
                        u.split(" ", 1)[1]
                        for plist in self.get_units().values()
                        for u in plist
                    }
                    if unit_loc in all_units:
                        return False, normalized, f"Unit at {unit_loc} belongs to another power."
                    return False, normalized, f"No unit at {unit_loc} for {p}."
                if order_type == "MOVE" and normalized.endswith(" VIA"):
                    return (
                        False,
                        normalized,
                        f"No legal convoy path available for {normalized}.",
                    )

            elif phase_type == "R":
                dislodged_locs = {u.split(" ", 1)[1] for u in self.get_retreats()[p]}
                if unit_loc not in dislodged_locs:
                    return False, normalized, f"No dislodged unit at {unit_loc} for {p}."

            elif phase_type == "A":
                if order_type == "BUILD":
                    delta = self.get_builds()[p]
                    if delta <= 0:
                        return (
                            False,
                            normalized,
                            f"{p} cannot build in this phase (delta={delta}).",
                        )
                    return (
                        False,
                        normalized,
                        f"Cannot build at {unit_loc} (must be an unoccupied home supply center).",
                    )
                if order_type == "DISBAND":
                    delta = self.get_builds()[p]
                    if delta >= 0:
                        return (
                            False,
                            normalized,
                            f"{p} does not need to disband (delta={delta}).",
                        )

        return False, normalized, f"Illegal order {normalized!r} for {p} in phase {self.get_phase()}."

    def validate_orders(
        self,
        power: str,
        orders: Iterable[str],
    ) -> tuple[list[str], list[OrderValidationError]]:
        """Validate a batch of orders for ``power`` including phase-level constraints."""
        p = normalize_power(power)
        phase_type = self.get_phase_type()
        accepted: list[str] = []
        rejected: list[OrderValidationError] = []

        seen_slots: set[str] = set()
        delta = self.get_builds()[p] if phase_type == "A" else 0
        max_adjust = abs(delta) if phase_type == "A" else 0
        order_list = list(orders)
        valid_set: set[str] = (
            collect_valid_order_strings(self.get_legal_orders(p))
            if order_list and phase_type != "C" and not self.get_civil_disorder()[p]
            else set()
        )

        for raw in order_list:
            ok, norm, reason = self.validate_order(p, raw, _valid_set=valid_set)
            if not ok:
                rejected.append(OrderValidationError(order_str=norm or raw, reason=reason or "Illegal order."))
                continue

            order_type, unit_loc = classify_order(norm)
            if order_type == "WAIVE":
                slot = f"WAIVE:{len([a for a in accepted if a == 'WAIVE'])}"
            elif order_type == "BUILD" and unit_loc is not None:
                slot = f"BUILD:{unit_loc.split('/', 1)[0]}"
            else:
                slot = unit_loc or norm

            if slot in seen_slots:
                rejected.append(
                    OrderValidationError(
                        order_str=norm,
                        reason=f"Duplicate order for slot {slot}.",
                    )
                )
                continue

            if phase_type == "A" and len(accepted) >= max_adjust:
                rejected.append(
                    OrderValidationError(
                        order_str=norm,
                        reason=f"Exceeds allowed adjustment count ({max_adjust}) for {p}.",
                    )
                )
                continue

            seen_slots.add(slot)
            accepted.append(norm)

        return accepted, rejected

    def clear_orders(self, power: str | None = None) -> None:
        if power is None:
            self._game.clear_orders()
            self._tracked_waives.clear()
        else:
            p = normalize_power(power)
            self._game.clear_orders(p)
            self._tracked_waives.pop(p, None)

    def set_orders(
        self,
        power: str,
        orders: Iterable[str],
        *,
        validate: bool = False,
    ) -> list[OrderValidationError]:
        """Set orders for ``power`` (replaces existing orders for that power)."""
        p = normalize_power(power)
        order_list = [normalize_order(o) for o in orders if normalize_order(o)]
        rejected: list[OrderValidationError] = []

        if validate:
            order_list, rejected = self.validate_orders(p, order_list)

        self._tracked_waives[p] = sum(1 for o in order_list if o == "WAIVE")
        self._game.set_orders(p, order_list, expand=True, replace=True)
        return rejected

    # ------------------------------------------------------------------
    # Adjudication
    # ------------------------------------------------------------------

    def adjudicate_phase(
        self,
        orders_by_power: Mapping[str, Iterable[str]] | None = None,
    ) -> AdjudicationResult:
        """Atomically adjudicate the current phase and return structured results.

        Automatically applies:
        - Auto-Hold (``<U> <LOC> H``) for missing orders in Movement (``M``) phases.
        - Auto-Disband (``<U> <LOC> D``) for missing orders in Retreat (``R``) phases.
        - Civil Disorder handling (no builds; engine auto-disbands on deficit) in ``A`` phases.
        """
        previous_phase = self.get_phase()
        previous_phase_type = self.get_phase_type()
        state_before = self.export_state()
        cd_map = self.get_civil_disorder()

        if orders_by_power is not None:
            for power_key, power_orders in orders_by_power.items():
                p_norm = normalize_power(power_key)
                if cd_map[p_norm]:
                    self.clear_orders(p_norm)
                    continue
                self.set_orders(p_norm, power_orders, validate=False)

        # Ensure powers in permanent Civil Disorder never execute submitted orders
        # in Movement, Retreat, or Adjustment phases.
        for p in ALL_POWERS:
            if cd_map[p]:
                self.clear_orders(p)

        auto_hold_orders: dict[PowerName, list[str]] = {p: [] for p in ALL_POWERS}

        if previous_phase_type == "M":
            units_by_power = self.get_units()
            current_orders = self.get_orders()
            for p in ALL_POWERS:
                ordered_locs: set[str] = set()
                existing = list(current_orders.get(p, []))
                for order_str in existing:
                    try:
                        _, loc = classify_order(order_str)
                        if loc is not None:
                            ordered_locs.add(loc)
                    except ValueError:
                        continue
                missing_holds: list[str] = []
                for unit in units_by_power[p]:
                    ut, loc = unit.split(" ", 1)
                    if loc not in ordered_locs:
                        missing_holds.append(f"{ut} {loc} H")
                if missing_holds:
                    auto_hold_orders[p] = missing_holds
                    self._game.set_orders(
                        p, existing + missing_holds, expand=True, replace=True
                    )

        elif previous_phase_type == "R":
            retreats_by_power = self.get_retreats()
            current_orders = self.get_orders()
            for p in ALL_POWERS:
                ordered_locs = set()
                existing = list(current_orders.get(p, []))
                for order_str in existing:
                    try:
                        _, loc = classify_order(order_str)
                        if loc is not None:
                            ordered_locs.add(loc)
                    except ValueError:
                        continue
                missing_disbands: list[str] = []
                for unit in retreats_by_power[p]:
                    ut, loc = unit.split(" ", 1)
                    if loc not in ordered_locs:
                        missing_disbands.append(f"{ut} {loc} D")
                if missing_disbands:
                    auto_hold_orders[p] = missing_disbands
                    self._game.set_orders(
                        p, existing + missing_disbands, expand=True, replace=True
                    )

        elif previous_phase_type == "A":
            for p in ALL_POWERS:
                if cd_map[p]:
                    self.clear_orders(p)

        resolved_orders = self.get_orders()
        self._game.process()
        self._tracked_waives.clear()

        # ``diplomacy==1.2.0`` resets civil_disorder flags to 0 during process().
        # Restore permanent Civil Disorder flags in-place without clearing history.
        for p in ALL_POWERS:
            if cd_map[p]:
                self._game.get_power(p).civil_disorder = 1

        new_phase = self.get_phase()
        new_phase_type = self.get_phase_type()
        results = self.get_order_results(previous_phase)
        state_after = self.export_state()

        winner = self.get_winner()
        draw_powers = self.get_draw_powers()
        is_done = self.is_game_done()

        return AdjudicationResult(
            previous_phase=previous_phase,
            previous_phase_type=previous_phase_type,
            new_phase=new_phase,
            new_phase_type=new_phase_type,
            resolved_orders=resolved_orders,
            auto_hold_orders=auto_hold_orders,
            results=results,
            state_before=state_before,
            state_after=state_after,
            is_game_done=is_done,
            winner=winner,
            draw_powers=draw_powers,
        )

    # ------------------------------------------------------------------
    # Snapshot Serialization (API / WebSocket Contract)
    # ------------------------------------------------------------------

    def to_snapshot(
        self,
        *,
        game_id: str,
        join_code: str,
        status: GameStatus,
        turn_number: int,
        player_count: int,
        players: list[PlayerInfo] | None = None,
        civil_disorder: Mapping[str, bool] | None = None,
        last_phase_results: Mapping[str, list[str]] | None = None,
        winner_override: PowerName | None = None,
        draw_powers_override: list[PowerName] | None = None,
        winner_player_id: str | None = None,
        victory_reason: VictoryReason | None = None,
        can_claim_victory: bool = False,
        eligible_victory_player_id: str | None = None,
    ) -> GameStateSnapshot:
        """Build a ``GameStateSnapshot`` Pydantic model matching ``contracts.py``."""
        raw_units = self.get_units()
        unit_refs: dict[PowerName, list[UnitRef]] = {}
        for p in ALL_POWERS:
            refs: list[UnitRef] = []
            for unit in raw_units[p]:
                ut_str, loc = unit.split(" ", 1)
                ut: UnitType = ut_str  # type: ignore[assignment]
                refs.append(
                    UnitRef(
                        unit_type=ut,
                        loc=loc,
                        svg_id=engine_loc_to_svg_id(loc),
                        power=p,
                    )
                )
            unit_refs[p] = refs

        cd_state = self.get_civil_disorder()
        if civil_disorder is not None:
            for p, flag in civil_disorder.items():
                cd_state[normalize_power(p)] = bool(flag)

        draw_powers = (
            list(draw_powers_override)
            if draw_powers_override is not None
            else self.get_draw_powers()
        )
        if winner_override is not None:
            winner: PowerName | None = winner_override
        elif draw_powers:
            winner = None
        else:
            winner = self.get_winner()

        effective_status: GameStatus = (
            "COMPLETED" if (self.is_game_done() or status == "COMPLETED") else status
        )

        return GameStateSnapshot(
            game_id=game_id,
            join_code=join_code,
            status=effective_status,
            phase=self.get_phase(),
            phase_type=self.get_phase_type(),
            turn_number=turn_number,
            player_count=player_count,
            units=unit_refs,
            centers=self.get_centers(),
            homes=self.get_homes(),
            influence=self.get_influence(),
            retreats=self.get_retreats(),
            civil_disorder=cd_state,
            builds=self.get_builds(),
            players=list(players or []),
            last_phase_results=(
                {k: list(v) for k, v in last_phase_results.items()}
                if last_phase_results is not None
                else None
            ),
            winner=winner,
            draw_powers=draw_powers,
            winner_player_id=winner_player_id,
            victory_reason=victory_reason,
            can_claim_victory=can_claim_victory,
            eligible_victory_player_id=eligible_victory_player_id,
        )


def new_game_state(
    civil_disorder_powers: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Create and return the initial serialized state dictionary for a new game."""
    return DiplomacyEngine.new_game(civil_disorder_powers=civil_disorder_powers).export_state()
