"""Facade around the ``diplomacy`` Python package.

Architecture rule (SPEC.md): this module is the ONLY module in the repository
allowed to import ``diplomacy`` directly.
"""

from __future__ import annotations

from diplomacy import Game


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
