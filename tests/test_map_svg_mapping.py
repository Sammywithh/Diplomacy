from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path

from backend.engine.adjudicator import get_standard_map_locations
from backend.engine.map_mapping import (
    CENTER_IDS,
    ENGINE_TO_SVG,
    ENGINE_TO_SVG_ALIASES,
    IMPASSABLE_PROVINCES,
    MAP_MAPPING_PATH,
    SPECIAL_COASTS,
    SVG_TO_ENGINE,
    engine_loc_to_svg_center_id,
    engine_loc_to_svg_id,
    normalize_engine_loc,
    svg_id_to_engine_loc,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
MAP_SVG_PATH = REPO_ROOT / "frontend" / "src" / "assets" / "map.svg"
EXPECTED_SPECIAL_COASTS = {"STP/NC", "STP/SC", "SPA/NC", "SPA/SC", "BUL/EC", "BUL/SC"}


def _collect_svg_ids() -> dict[str, int]:
    """Return mapping of SVG element ID -> occurrence count."""
    root = ET.parse(MAP_SVG_PATH).getroot()
    counts: dict[str, int] = {}
    for elem in root.iter():
        elem_id = elem.attrib.get("id")
        if elem_id:
            counts[elem_id] = counts.get(elem_id, 0) + 1
    return counts


def test_shared_mapping_json_structure() -> None:
    assert MAP_MAPPING_PATH.is_file(), f"Missing shared mapping JSON: {MAP_MAPPING_PATH}"
    data = json.loads(MAP_MAPPING_PATH.read_text(encoding="utf-8"))

    for key in (
        "special_coasts",
        "impassable",
        "aliases",
        "engine_to_svg",
        "svg_to_engine",
        "center_ids",
    ):
        assert key in data, f"Missing key {key!r} in map_mapping.json"

    assert set(data["special_coasts"]) == EXPECTED_SPECIAL_COASTS
    assert len(data["engine_to_svg"]) == 81
    assert len(data["svg_to_engine"]) == 81
    assert len(data["center_ids"]) == 81

    # Verify exact invertibility inside JSON itself.
    for eng, svg_id in data["engine_to_svg"].items():
        assert data["svg_to_engine"][svg_id] == eng
        assert data["center_ids"][eng] == f"{svg_id}Center"

    # Verify constants loaded by Python module stay synchronized with JSON.
    assert set(SPECIAL_COASTS) == EXPECTED_SPECIAL_COASTS
    assert ENGINE_TO_SVG == data["engine_to_svg"]
    assert SVG_TO_ENGINE == data["svg_to_engine"]
    assert CENTER_IDS == data["center_ids"]
    assert ENGINE_TO_SVG_ALIASES == data["aliases"]
    assert IMPASSABLE_PROVINCES == data["impassable"]


def test_all_provinces_and_special_coasts_map_uniquely_to_svg() -> None:
    svg_id_counts = _collect_svg_ids()
    provinces, coasts = get_standard_map_locations()

    assert len(provinces) == 75, f"Expected 75 provinces, got {len(provinces)}"
    assert len(coasts) == 6, f"Expected 6 special coasts, got {len(coasts)}"
    assert set(coasts) == EXPECTED_SPECIAL_COASTS

    raw_json = json.loads(MAP_MAPPING_PATH.read_text(encoding="utf-8"))
    all_playable = provinces + coasts
    assert len(all_playable) == 81

    seen_svg_ids: set[str] = set()
    seen_center_ids: set[str] = set()

    for loc in all_playable:
        canonical = normalize_engine_loc(loc)
        svg_id = engine_loc_to_svg_id(canonical)
        center_id = engine_loc_to_svg_center_id(canonical)

        # Cross-check against shared JSON file.
        assert raw_json["engine_to_svg"][canonical] == svg_id
        assert raw_json["center_ids"][canonical] == center_id

        # Existence and uniqueness in map.svg.
        assert svg_id in svg_id_counts, f"{canonical} -> {svg_id!r} missing from map.svg"
        assert svg_id_counts[svg_id] == 1, (
            f"SVG ID {svg_id!r} occurs {svg_id_counts[svg_id]} times in map.svg"
        )
        assert center_id in svg_id_counts, (
            f"{canonical} -> {center_id!r} missing from map.svg"
        )
        assert svg_id_counts[center_id] == 1, (
            f"Center ID {center_id!r} occurs {svg_id_counts[center_id]} times in map.svg"
        )

        # No mapping collisions.
        assert svg_id not in seen_svg_ids, f"Collision on SVG ID {svg_id!r}"
        assert center_id not in seen_center_ids, f"Collision on center ID {center_id!r}"
        seen_svg_ids.add(svg_id)
        seen_center_ids.add(center_id)

        # Lossless roundtrip.
        assert svg_id_to_engine_loc(svg_id) == canonical

    assert len(seen_svg_ids) == 81
    assert len(seen_center_ids) == 81
    assert set(raw_json["engine_to_svg"].keys()) == set(all_playable)


def test_case_normalization_and_abbreviation_aliases() -> None:
    # Lower/mixed case normalization (including mother provinces bul/spa/stp).
    assert engine_loc_to_svg_id("bul") == "bul"
    assert engine_loc_to_svg_id("spa") == "spa"
    assert engine_loc_to_svg_id("stp") == "stp"
    assert engine_loc_to_svg_id("stp/nc") == "stp/nc"
    assert engine_loc_to_svg_id("SPA/sc") == "spa/sc"
    assert engine_loc_to_svg_id("  vie  ") == "vie"
    assert svg_id_to_engine_loc("STP/NC") == "STP/NC"
    assert svg_id_to_engine_loc("bul/ec") == "BUL/EC"

    # Known abbreviation differences between diplomacy and godip map.svg.
    expected_aliases = {
        "LYO": "gol",
        "MAO": "mid",
        "NAO": "nat",
        "NWG": "nrg",
    }
    for eng, svg_id in expected_aliases.items():
        assert engine_loc_to_svg_id(eng) == svg_id
        assert engine_loc_to_svg_id(eng.lower()) == svg_id
        assert svg_id_to_engine_loc(svg_id) == eng
        assert engine_loc_to_svg_center_id(eng) == f"{svg_id}Center"

    # Impassable Switzerland mapping.
    svg_id_counts = _collect_svg_ids()
    assert engine_loc_to_svg_id("SWI") == "swiss"
    assert engine_loc_to_svg_id("swi") == "swiss"
    assert svg_id_to_engine_loc("swiss") == "SWI"
    assert svg_id_counts.get("swiss") == 1


def test_names_layer_uses_uniform_title_case_without_stray_abbreviations() -> None:
    root = ET.parse(MAP_SVG_PATH).getroot()
    names_group = next(
        (el for el in root.iter() if el.attrib.get("id") == "names"),
        None,
    )
    assert names_group is not None, "Missing #names layer in map.svg"

    removed_abbrs = {"LVN", "LVP", "GOL", "NRG", "NTH", "BOT", "HEL", "TYS"}
    present_ids: set[str] = set()
    sea_labels: dict[str, str] = {}
    land_labels: dict[str, str] = {}
    coast_labels: list[str] = []

    for child in list(names_group):
        if not child.tag.endswith("text"):
            continue
        tid = child.attrib.get("id", "")
        cls = child.attrib.get("class", "")
        present_ids.add(tid)
        text = " ".join(
            "".join(t.itertext()).strip()
            for t in child.iter()
            if t.tag.endswith("tspan")
        ).strip()
        if cls == "map-label-sea":
            sea_labels[tid] = text
        elif cls == "map-label-land":
            land_labels[tid] = text
        elif cls == "map-label-coast":
            coast_labels.append(text)

    assert present_ids.isdisjoint(removed_abbrs), (
        f"Unexpected stray abbreviation labels left in #names: {present_ids & removed_abbrs}"
    )
    assert len(land_labels) == 56
    assert len(sea_labels) == 20
    assert len(coast_labels) == 6
    assert land_labels["Livonia"] == "Livonia"
    assert land_labels["Liverpool"] == "Liverpool"
    assert sea_labels["SKA"] == "Skagerrak"
    assert sea_labels["North-Sea"] == "North Sea"
    assert sea_labels["Norwegian-Sea"] == "Norwegian Sea"
    assert sea_labels["Gulf-of-Lyon"] == "Gulf of Lyon"
    for tid, txt in sea_labels.items():
        assert txt != txt.upper(), f"Sea label {tid!r} must not be ALL CAPS: {txt!r}"
