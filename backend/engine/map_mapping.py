"""Bidirectional mapping between canonical engine locations and godip SVG IDs.

Loads the shared JSON mapping file ``frontend/src/assets/map_mapping.json`` so
backend and frontend operate on a single source of truth. This module must NOT
import ``diplomacy``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

MAP_MAPPING_PATH: Path = (
    Path(__file__).resolve().parents[2]
    / "frontend"
    / "src"
    / "assets"
    / "map_mapping.json"
)


def _load_mapping() -> dict[str, Any]:
    with MAP_MAPPING_PATH.open("r", encoding="utf-8") as fh:
        return json.load(fh)


_RAW_MAPPING: dict[str, Any] = _load_mapping()

SPECIAL_COASTS: tuple[str, ...] = tuple(_RAW_MAPPING["special_coasts"])
IMPASSABLE_PROVINCES: dict[str, str] = dict(_RAW_MAPPING["impassable"])
ENGINE_TO_SVG_ALIASES: dict[str, str] = dict(_RAW_MAPPING["aliases"])
SVG_TO_ENGINE_ALIASES: dict[str, str] = {
    svg_id: eng for eng, svg_id in ENGINE_TO_SVG_ALIASES.items()
}
ENGINE_TO_SVG: dict[str, str] = dict(_RAW_MAPPING["engine_to_svg"])
SVG_TO_ENGINE: dict[str, str] = dict(_RAW_MAPPING["svg_to_engine"])
CENTER_IDS: dict[str, str] = dict(_RAW_MAPPING["center_ids"])

_IMPASSABLE_INVERSE: dict[str, str] = {
    svg_id: eng for eng, svg_id in IMPASSABLE_PROVINCES.items()
}


def normalize_engine_loc(loc: str) -> str:
    """Normalize an engine location code (trim whitespace, uppercase)."""
    return loc.strip().upper()


def engine_loc_to_svg_id(loc: str) -> str:
    """Map a canonical (or unnormalized) engine location to its SVG element ID."""
    canonical = normalize_engine_loc(loc)
    if canonical in ENGINE_TO_SVG:
        return ENGINE_TO_SVG[canonical]
    if canonical in IMPASSABLE_PROVINCES:
        return IMPASSABLE_PROVINCES[canonical]
    raise KeyError(f"Unknown engine location for SVG mapping: {loc!r}")


def svg_id_to_engine_loc(svg_id: str) -> str:
    """Map a godip SVG element ID back to its canonical uppercase engine location."""
    normalized = svg_id.strip().lower()
    if normalized in SVG_TO_ENGINE:
        return SVG_TO_ENGINE[normalized]
    if normalized in _IMPASSABLE_INVERSE:
        return _IMPASSABLE_INVERSE[normalized]
    raise KeyError(f"Unknown SVG ID for engine location mapping: {svg_id!r}")


def engine_loc_to_svg_center_id(loc: str) -> str:
    """Map a canonical (or unnormalized) engine location to its SVG center anchor ID."""
    canonical = normalize_engine_loc(loc)
    if canonical in CENTER_IDS:
        return CENTER_IDS[canonical]
    raise KeyError(f"Unknown engine location for SVG center mapping: {loc!r}")
