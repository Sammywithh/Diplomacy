"""Dynamic hold preset and classic S1901M opening templates.

Every returned preset is strictly validated against the provided
``PowerLegalOrders`` so no illegal order can ever be offered to the UI.
Architecture rule (SPEC.md): this module must NOT import ``diplomacy``.
"""

from __future__ import annotations

from dataclasses import dataclass

from backend.engine.legal_orders import collect_valid_order_strings
from backend.schemas.contracts import PowerLegalOrders, PowerName, PresetTemplate


@dataclass(frozen=True)
class _OpeningDef:
    id: str
    name: str
    power: PowerName
    phase_hint: str
    description: str
    orders: tuple[str, ...]


_S1901M_OPENINGS: tuple[_OpeningDef, ...] = (
    # AUSTRIA
    _OpeningDef(
        id="aus_hedgehog",
        name="Hedgehog",
        power="AUSTRIA",
        phase_hint="S1901M",
        description="Defensive Austrian opening guarding Trieste and Galicia while taking Serbia.",
        orders=("A VIE - GAL", "A BUD - SER", "F TRI - ALB"),
    ),
    _OpeningDef(
        id="aus_southern",
        name="Southern Hedgehog",
        power="AUSTRIA",
        phase_hint="S1901M",
        description="Secures Trieste against Italy while advancing into Serbia and Albania.",
        orders=("A VIE - TRI", "A BUD - SER", "F TRI - ALB"),
    ),
    _OpeningDef(
        id="aus_tyrolian",
        name="Tyrolian Opening",
        power="AUSTRIA",
        phase_hint="S1901M",
        description="Aggressive push into Tyrolia threatening Munich and Venice.",
        orders=("A VIE - TYR", "A BUD - SER", "F TRI - ALB"),
    ),
    # ENGLAND
    _OpeningDef(
        id="eng_northern",
        name="Northern Opening",
        power="ENGLAND",
        phase_hint="S1901M",
        description="Standard convoy setup toward Norway with London in the North Sea.",
        orders=("F EDI - NWG", "F LON - NTH", "A LVP - YOR"),
    ),
    _OpeningDef(
        id="eng_channel",
        name="Channel Opening",
        power="ENGLAND",
        phase_hint="S1901M",
        description="Early challenge in the English Channel paired with North Sea pressure.",
        orders=("F EDI - NTH", "F LON - ENG", "A LVP - YOR"),
    ),
    _OpeningDef(
        id="eng_norway_fast",
        name="Churchill Opening",
        power="ENGLAND",
        phase_hint="S1901M",
        description="Aggressive anti-French start placing the fleet in the Channel and army in Wales.",
        orders=("F EDI - NTH", "F LON - ENG", "A LVP - WAL"),
    ),
    # FRANCE
    _OpeningDef(
        id="fra_burgundy",
        name="Burgundy Opening",
        power="FRANCE",
        phase_hint="S1901M",
        description="Classic French opening contesting Burgundy while claiming Spain and Portugal.",
        orders=("A PAR - BUR", "A MAR - SPA", "F BRE - MAO"),
    ),
    _OpeningDef(
        id="fra_channel",
        name="English Channel",
        power="FRANCE",
        phase_hint="S1901M",
        description="Challenges England in the Channel while advancing toward Belgium and Iberia.",
        orders=("A PAR - PIC", "A MAR - SPA", "F BRE - ENG"),
    ),
    _OpeningDef(
        id="fra_piedmont",
        name="Piedmont Opening",
        power="FRANCE",
        phase_hint="S1901M",
        description="Southern stance pressing Italy via Piedmont alongside Burgundy and MAO.",
        orders=("A PAR - BUR", "A MAR - PIE", "F BRE - MAO"),
    ),
    # GERMANY
    _OpeningDef(
        id="ger_silesian",
        name="Silesian Opening",
        power="GERMANY",
        phase_hint="S1901M",
        description="Positions Berlin east toward Warsaw or Galicia while heading to Denmark.",
        orders=("A BER - SIL", "A MUN - RUH", "F KIE - DEN"),
    ),
    _OpeningDef(
        id="ger_holland",
        name="Holland Opening",
        power="GERMANY",
        phase_hint="S1901M",
        description="Classic western opening targeting Holland and Belgium.",
        orders=("A BER - KIE", "A MUN - RUH", "F KIE - HOL"),
    ),
    _OpeningDef(
        id="ger_danish",
        name="Danish / Burgundy",
        power="GERMANY",
        phase_hint="S1901M",
        description="Fast pressure on Burgundy while moving Kiel north to Denmark.",
        orders=("A BER - KIE", "A MUN - BUR", "F KIE - DEN"),
    ),
    # ITALY
    _OpeningDef(
        id="ita_lepanto",
        name="Lepanto",
        power="ITALY",
        phase_hint="S1901M",
        description="Prepares a convoy to Tunis and eastern Mediterranean against Turkey.",
        orders=("A ROM - APU", "A VEN H", "F NAP - ION"),
    ),
    _OpeningDef(
        id="ita_tyrolian",
        name="Tyrolian Attack",
        power="ITALY",
        phase_hint="S1901M",
        description="Early push into Tyrolia toward Munich or Vienna.",
        orders=("A ROM - VEN", "A VEN - TYR", "F NAP - ION"),
    ),
    _OpeningDef(
        id="ita_piedmont",
        name="Alpine / Piedmont",
        power="ITALY",
        phase_hint="S1901M",
        description="Anti-French opening moving toward Piedmont and Tuscany.",
        orders=("A ROM - TUS", "A VEN - PIE", "F NAP - ION"),
    ),
    # RUSSIA
    _OpeningDef(
        id="rus_northern",
        name="Northern Opening",
        power="RUSSIA",
        phase_hint="S1901M",
        description="Balances north and south while pushing into Galicia and the Black Sea.",
        orders=("A MOS - UKR", "A WAR - GAL", "F SEV - BLA", "F STP/SC - BOT"),
    ),
    _OpeningDef(
        id="rus_southern",
        name="Southern Opening",
        power="RUSSIA",
        phase_hint="S1901M",
        description="Targets Rumania directly with the Sevastopol fleet while contesting Galicia.",
        orders=("A MOS - UKR", "A WAR - GAL", "F SEV - RUM", "F STP/SC - BOT"),
    ),
    _OpeningDef(
        id="rus_octopus",
        name="Octopus",
        power="RUSSIA",
        phase_hint="S1901M",
        description="Flexible opening toward Livonia, Ukraine, and the Black Sea.",
        orders=("A MOS - LVN", "A WAR - UKR", "F SEV - BLA", "F STP/SC - BOT"),
    ),
    # TURKEY
    _OpeningDef(
        id="tur_russian",
        name="Russian Attack",
        power="TURKEY",
        phase_hint="S1901M",
        description="Strong anti-Russian stance aiming for the Black Sea and Armenia.",
        orders=("A CON - BUL", "A SMY - ARM", "F ANK - BLA"),
    ),
    _OpeningDef(
        id="tur_balkan",
        name="Balkan Push",
        power="TURKEY",
        phase_hint="S1901M",
        description="Moves into Bulgaria with immediate follow-up support from Constantinople.",
        orders=("A CON - BUL", "A SMY - CON", "F ANK - BLA"),
    ),
    _OpeningDef(
        id="tur_lepanto_def",
        name="Southern Defense",
        power="TURKEY",
        phase_hint="S1901M",
        description="Takes Bulgaria while sending Smyrna to Syria against a Lepanto convoy.",
        orders=("A CON - BUL", "A SMY - SYR", "F ANK - BLA"),
    ),
)


def _normalize_order(order_str: str) -> str:
    return " ".join(order_str.strip().upper().split())


def get_presets_for_power(legal_orders: PowerLegalOrders) -> list[PresetTemplate]:
    """Return all legal presets for ``legal_orders.power`` in the current phase."""
    presets: list[PresetTemplate] = []
    valid_set = collect_valid_order_strings(legal_orders)

    # Dynamic "Hold All" preset for every Movement phase with units.
    if legal_orders.phase_type == "M" and legal_orders.units:
        hold_orders = [
            unit_legal.hold
            for _, unit_legal in sorted(legal_orders.units.items())
            if unit_legal.hold and unit_legal.hold in valid_set
        ]
        if hold_orders:
            presets.append(
                PresetTemplate(
                    id=f"{legal_orders.power.lower()}_all_hold",
                    name="All Hold",
                    power=legal_orders.power,
                    phase_hint=legal_orders.phase,
                    description="Hold all active units in place.",
                    orders=hold_orders,
                )
            )

    # Classic S1901M openings, strictly validated against legal_orders.
    if legal_orders.phase_type == "M" and legal_orders.phase == "S1901M":
        for opening in _S1901M_OPENINGS:
            if opening.power != legal_orders.power:
                continue
            normalized = [_normalize_order(o) for o in opening.orders]
            if all(order in valid_set for order in normalized):
                presets.append(
                    PresetTemplate(
                        id=opening.id,
                        name=opening.name,
                        power=opening.power,
                        phase_hint=opening.phase_hint,
                        description=opening.description,
                        orders=normalized,
                    )
                )

    return presets


def get_all_presets(
    legal_orders_by_power: dict[PowerName, PowerLegalOrders],
    power: PowerName | None = None,
) -> list[PresetTemplate]:
    """Return validated presets for one power or across all supplied powers."""
    if power is not None:
        legal = legal_orders_by_power.get(power)
        return get_presets_for_power(legal) if legal is not None else []

    result: list[PresetTemplate] = []
    for p in sorted(legal_orders_by_power.keys()):
        result.extend(get_presets_for_power(legal_orders_by_power[p]))
    return result
