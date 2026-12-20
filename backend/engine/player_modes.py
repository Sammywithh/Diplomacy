"""Official 2- to 7-player power assignments and permanent Civil Disorder modes.

Uses ``secrets.SystemRandom().shuffle()`` for cryptographically strong random
power assignment. Architecture rule (SPEC.md): this module must NOT import
``diplomacy``.
"""

from __future__ import annotations

import secrets
from collections.abc import Iterable
from dataclasses import dataclass

from backend.schemas.contracts import PowerName

ALL_POWERS: tuple[PowerName, ...] = (
    "AUSTRIA",
    "ENGLAND",
    "FRANCE",
    "GERMANY",
    "ITALY",
    "RUSSIA",
    "TURKEY",
)

_POWER_SET: frozenset[str] = frozenset(ALL_POWERS)


DEFAULT_VICTORY_CENTERS: int = 18
TWO_PLAYER_VICTORY_CENTERS: int = 24


@dataclass(frozen=True)
class PlayerModeConfig:
    """Definition of a power-sharing and Civil Disorder layout."""

    player_count: int
    option: str
    description: str
    power_slots: tuple[tuple[PowerName, ...], ...]
    civil_disorder: tuple[PowerName, ...] = ()
    randomize_civil_disorder: bool = False
    victory_centers: int = DEFAULT_VICTORY_CENTERS


_MODE_CONFIGS: dict[int, tuple[PlayerModeConfig, ...]] = {
    7: (
        PlayerModeConfig(
            player_count=7,
            option="standard",
            description="7 players, 1 power each, no Civil Disorder.",
            power_slots=tuple((p,) for p in ALL_POWERS),
            civil_disorder=(),
        ),
    ),
    6: (
        PlayerModeConfig(
            player_count=6,
            option="standard",
            description="6 players, 1 power each; Italy in permanent Civil Disorder.",
            power_slots=(
                ("AUSTRIA",),
                ("ENGLAND",),
                ("FRANCE",),
                ("GERMANY",),
                ("RUSSIA",),
                ("TURKEY",),
            ),
            civil_disorder=("ITALY",),
        ),
        PlayerModeConfig(
            player_count=6,
            option="random_cd",
            description="6 players, 1 power each; 1 random power in permanent Civil Disorder.",
            power_slots=tuple((p,) for p in ALL_POWERS[:6]),
            civil_disorder=(ALL_POWERS[6],),
            randomize_civil_disorder=True,
        ),
    ),
    5: (
        PlayerModeConfig(
            player_count=5,
            option="standard",
            description="5 players, 1 power each; Italy and Germany in permanent Civil Disorder.",
            power_slots=(
                ("AUSTRIA",),
                ("ENGLAND",),
                ("FRANCE",),
                ("RUSSIA",),
                ("TURKEY",),
            ),
            civil_disorder=("ITALY", "GERMANY"),
        ),
        PlayerModeConfig(
            player_count=5,
            option="random_cd",
            description="5 players, 1 power each; 2 random powers in permanent Civil Disorder.",
            power_slots=tuple((p,) for p in ALL_POWERS[:5]),
            civil_disorder=ALL_POWERS[5:],
            randomize_civil_disorder=True,
        ),
    ),
    4: (
        PlayerModeConfig(
            player_count=4,
            option="standard",
            description="4 players: official pairing (A+F, E+T, G+I, R), no Civil Disorder.",
            power_slots=(
                ("AUSTRIA", "FRANCE"),
                ("ENGLAND", "TURKEY"),
                ("GERMANY", "ITALY"),
                ("RUSSIA",),
            ),
            civil_disorder=(),
        ),
        PlayerModeConfig(
            player_count=4,
            option="single_with_cd",
            description="4 players, 1 power each (A, E, F, R); G, I, T in Civil Disorder.",
            power_slots=(
                ("AUSTRIA",),
                ("ENGLAND",),
                ("FRANCE",),
                ("RUSSIA",),
            ),
            civil_disorder=("GERMANY", "ITALY", "TURKEY"),
        ),
    ),
    3: (
        PlayerModeConfig(
            player_count=3,
            option="option_a",
            description="3 players (2/2/2): (A+E), (F+G), (R+T); Italy in Civil Disorder.",
            power_slots=(
                ("AUSTRIA", "ENGLAND"),
                ("FRANCE", "GERMANY"),
                ("RUSSIA", "TURKEY"),
            ),
            civil_disorder=("ITALY",),
        ),
        PlayerModeConfig(
            player_count=3,
            option="option_b",
            description="3 players (3/2/2): (A+E+G), (F+T), (I+R), no Civil Disorder.",
            power_slots=(
                ("AUSTRIA", "ENGLAND", "GERMANY"),
                ("FRANCE", "TURKEY"),
                ("ITALY", "RUSSIA"),
            ),
            civil_disorder=(),
        ),
    ),
    2: (
        PlayerModeConfig(
            player_count=2,
            option="option_a",
            description="2 players (3v3): (A+E+F) vs (G+I+T); Russia in Civil Disorder.",
            power_slots=(
                ("AUSTRIA", "ENGLAND", "FRANCE"),
                ("GERMANY", "ITALY", "TURKEY"),
            ),
            civil_disorder=("RUSSIA",),
            victory_centers=TWO_PLAYER_VICTORY_CENTERS,
        ),
        PlayerModeConfig(
            player_count=2,
            option="option_b",
            description="2 players (3v4): (A+E+G) vs (F+I+R+T), no Civil Disorder.",
            power_slots=(
                ("AUSTRIA", "ENGLAND", "GERMANY"),
                ("FRANCE", "ITALY", "RUSSIA", "TURKEY"),
            ),
            civil_disorder=(),
            victory_centers=TWO_PLAYER_VICTORY_CENTERS,
        ),
    ),
}


def victory_centers_for_player_count(player_count: int) -> int:
    """Return the required supply centers to win for ``player_count`` (24 for 2p, else 18)."""
    if player_count not in _MODE_CONFIGS:
        raise ValueError(f"player_count must be between 2 and 7, got {player_count!r}")
    return TWO_PLAYER_VICTORY_CENTERS if player_count == 2 else DEFAULT_VICTORY_CENTERS


def list_mode_options(player_count: int) -> list[PlayerModeConfig]:
    """Return all supported mode configurations for ``player_count`` (2..7)."""
    if player_count not in _MODE_CONFIGS:
        raise ValueError(f"player_count must be between 2 and 7, got {player_count!r}")
    return list(_MODE_CONFIGS[player_count])


def get_mode_config(player_count: int, mode_option: str | None = None) -> PlayerModeConfig:
    """Resolve the requested (or default) mode configuration for ``player_count``."""
    options = list_mode_options(player_count)
    if mode_option is None or mode_option == "standard":
        return options[0]
    normalized = mode_option.strip().lower()
    for cfg in options:
        if cfg.option == normalized:
            return cfg
    valid = ", ".join(cfg.option for cfg in options)
    raise ValueError(
        f"Unknown mode_option {mode_option!r} for {player_count} players. "
        f"Valid options: {valid}"
    )


def _normalize_power_list(powers: Iterable[str]) -> tuple[PowerName, ...]:
    result: list[PowerName] = []
    seen: set[str] = set()
    for raw in powers:
        name = raw.strip().upper()
        if name not in _POWER_SET:
            raise ValueError(f"Unknown power name: {raw!r}")
        if name in seen:
            raise ValueError(f"Duplicate power name: {name!r}")
        seen.add(name)
        result.append(name)  # type: ignore[arg-type]
    return tuple(result)


def assign_powers_for_players(
    player_count: int,
    *,
    mode_option: str | None = None,
    civil_disorder_override: Iterable[str] | None = None,
) -> tuple[list[list[PowerName]], list[PowerName]]:
    """Randomly assign powers to ``player_count`` players using ``secrets.SystemRandom``.

    Returns ``(player_power_slots, civil_disorder_powers)``. Every one of the
    7 standard powers appears exactly once across the union of player slots
    and ``civil_disorder_powers``.
    """
    rng = secrets.SystemRandom()
    cfg = get_mode_config(player_count, mode_option)

    if civil_disorder_override is not None:
        if player_count not in (5, 6):
            raise ValueError(
                "civil_disorder_override is only supported for 5- or 6-player single-power modes"
            )
        cd_tuple = _normalize_power_list(civil_disorder_override)
        expected_cd_count = 7 - player_count
        if len(cd_tuple) != expected_cd_count:
            raise ValueError(
                f"Expected {expected_cd_count} civil disorder power(s) for {player_count} players, "
                f"got {len(cd_tuple)}"
            )
        active_powers = [p for p in ALL_POWERS if p not in cd_tuple]
        rng.shuffle(active_powers)
        return [[p] for p in active_powers], list(cd_tuple)

    if cfg.randomize_civil_disorder:
        shuffled = list(ALL_POWERS)
        rng.shuffle(shuffled)
        assigned = [[p] for p in shuffled[:player_count]]
        cd_powers = sorted(shuffled[player_count:])
        return assigned, cd_powers

    slots = [list(slot) for slot in cfg.power_slots]
    rng.shuffle(slots)
    return slots, list(cfg.civil_disorder)


def assign_powers_to_player_ids(
    player_ids: list[str],
    *,
    mode_option: str | None = None,
    civil_disorder_override: Iterable[str] | None = None,
) -> tuple[dict[str, list[PowerName]], list[PowerName]]:
    """Assign shuffled power slots directly to concrete ``player_ids``."""
    slots, cd_powers = assign_powers_for_players(
        len(player_ids),
        mode_option=mode_option,
        civil_disorder_override=civil_disorder_override,
    )
    assignments = {pid: slot for pid, slot in zip(player_ids, slots, strict=True)}
    return assignments, cd_powers
