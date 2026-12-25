"""Pydantic v2 contracts — Single Source of Truth for REST API and WebSocket events.

Frontend TypeScript mirror lives at ``frontend/src/types/contracts.ts``.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field

PowerName = Literal[
    "AUSTRIA",
    "ENGLAND",
    "FRANCE",
    "GERMANY",
    "ITALY",
    "RUSSIA",
    "TURKEY",
]
UnitType = Literal["A", "F"]
PhaseType = Literal["M", "R", "A", "C"]
GameStatus = Literal["LOBBY", "ACTIVE", "COMPLETED"]
VictoryReason = Literal[
    "SOLO_CENTERS",
    "COALITION_CENTERS",
    "OPPONENTS_ELIMINATED",
    "DRAW",
]
OrderType = Literal[
    "HOLD",
    "MOVE",
    "SUPPORT_HOLD",
    "SUPPORT_MOVE",
    "CONVOY",
    "RETREAT",
    "DISBAND",
    "BUILD",
    "WAIVE",
]
OrderStatus = Literal[
    "PENDING",
    "SUBMITTED",
    "AUTO_HOLD",
    "SUCCEEDED",
    "BOUNCED",
    "CUT",
    "DISLODGED",
    "VOID",
    "NO_CONVOY",
]


# ---------------------------------------------------------------------------
# Structured legal_orders (1-click & 2-click UI)
# ---------------------------------------------------------------------------


class UnitRef(BaseModel):
    unit_type: UnitType
    loc: str
    svg_id: str
    power: PowerName


class MoveTarget(BaseModel):
    """1-click move destination for a unit (supports special coasts and DATC 6.G VIA)."""

    dest: str
    svg_id: str
    coast: str | None = None
    via_convoy: bool = False
    order_str: str


class SupportHoldOption(BaseModel):
    """1-click support-hold targeting an adjacent unit."""

    supported_unit_type: UnitType
    supported_loc: str
    supported_svg_id: str
    order_str: str


class SupportMoveOption(BaseModel):
    """2-click support-move: select supported unit, then destination province."""

    supported_unit_type: UnitType
    supported_from: str
    supported_from_svg_id: str
    dest: str
    dest_svg_id: str
    coast: str | None = None
    order_str: str


class ConvoyOption(BaseModel):
    """2-click convoy: select army origin, then destination coast."""

    convoyed_from: str
    convoyed_from_svg_id: str
    dest: str
    dest_svg_id: str
    order_str: str


class RetreatOption(BaseModel):
    dest: str
    svg_id: str
    coast: str | None = None
    order_str: str


class BuildOption(BaseModel):
    unit_type: UnitType
    loc: str
    svg_id: str
    coast: str | None = None
    order_str: str


class DisbandOption(BaseModel):
    unit_type: UnitType
    loc: str
    svg_id: str
    order_str: str


class UnitLegalOrders(BaseModel):
    unit_type: UnitType
    loc: str
    svg_id: str
    hold: str | None = None
    moves: list[MoveTarget] = Field(default_factory=list)
    support_holds: list[SupportHoldOption] = Field(default_factory=list)
    support_moves: list[SupportMoveOption] = Field(default_factory=list)
    convoys: list[ConvoyOption] = Field(default_factory=list)
    retreats: list[RetreatOption] = Field(default_factory=list)
    disband: str | None = None


class AdjustmentLegalOrders(BaseModel):
    delta: int
    builds: list[BuildOption] = Field(default_factory=list)
    disbands: list[DisbandOption] = Field(default_factory=list)
    waive: str | None = None


class PowerLegalOrders(BaseModel):
    power: PowerName
    phase: str
    phase_type: PhaseType
    units: dict[str, UnitLegalOrders] = Field(default_factory=dict)
    adjustment: AdjustmentLegalOrders | None = None


# ---------------------------------------------------------------------------
# Players, Game State, Lobby, Orders, Presets & Replay
# ---------------------------------------------------------------------------


class PlayerInfo(BaseModel):
    id: str
    name: str
    powers: list[PowerName] = Field(default_factory=list)
    is_host: bool = False
    is_ready: bool = False
    connected: bool = False


class GameStateSnapshot(BaseModel):
    game_id: str
    join_code: str
    status: GameStatus
    phase: str
    phase_type: PhaseType
    turn_number: int
    player_count: int
    units: dict[PowerName, list[UnitRef]] = Field(default_factory=dict)
    centers: dict[PowerName, list[str]] = Field(default_factory=dict)
    homes: dict[PowerName, list[str]] = Field(default_factory=dict)
    influence: dict[PowerName, list[str]] = Field(default_factory=dict)
    retreats: dict[PowerName, dict[str, list[str]]] = Field(default_factory=dict)
    civil_disorder: dict[PowerName, bool] = Field(default_factory=dict)
    builds: dict[PowerName, int] = Field(default_factory=dict)
    players: list[PlayerInfo] = Field(default_factory=list)
    last_phase_results: dict[str, list[str]] | None = None
    winner: PowerName | None = None
    draw_powers: list[PowerName] = Field(default_factory=list)
    winner_player_id: str | None = None
    victory_reason: VictoryReason | None = None
    can_claim_victory: bool = False
    eligible_victory_player_id: str | None = None


class CreateGameRequest(BaseModel):
    host_name: str = Field(min_length=1, max_length=32)
    player_count: int = Field(ge=2, le=7)


class CreateGameResponse(BaseModel):
    game_id: str
    join_code: str
    player_id: str
    player_token: str
    state: GameStateSnapshot


class JoinGameRequest(BaseModel):
    player_name: str = Field(min_length=1, max_length=32)
    join_code: str = Field(min_length=4, max_length=12)


class JoinGameResponse(BaseModel):
    game_id: str
    player_id: str
    player_token: str
    state: GameStateSnapshot


class StartGameResponse(BaseModel):
    game_id: str
    state: GameStateSnapshot


class ClaimVictoryResponse(BaseModel):
    game_id: str
    state: GameStateSnapshot


class OrderEntry(BaseModel):
    power: PowerName
    order_slot: str
    unit_loc: str | None = None
    order_type: OrderType
    order_str: str
    is_auto_hold: bool = False
    result: OrderStatus | None = None


class OrderValidationError(BaseModel):
    order_str: str
    reason: str


class SubmitOrdersRequest(BaseModel):
    power: PowerName
    orders: list[Annotated[str, Field(max_length=64)]] = Field(max_length=64)
    ready: bool | None = None


class SubmitOrdersResponse(BaseModel):
    power: PowerName
    accepted: list[str] = Field(default_factory=list)
    rejected: list[OrderValidationError] = Field(default_factory=list)
    is_ready: bool = False


class PresetTemplate(BaseModel):
    id: str
    name: str
    power: PowerName
    phase_hint: str | None = None
    description: str
    orders: list[str] = Field(default_factory=list)


class PresetListResponse(BaseModel):
    presets: list[PresetTemplate] = Field(default_factory=list)


class TurnSummary(BaseModel):
    turn_number: int
    phase: str
    phase_type: PhaseType
    resolved_at: str | None = None


class ReplayTurnResponse(BaseModel):
    game_id: str
    turn_number: int
    phase: str
    phase_type: PhaseType
    state_before: GameStateSnapshot
    state_after: GameStateSnapshot | None = None
    orders: dict[PowerName, list[str]] = Field(default_factory=dict)
    results: dict[str, list[str]] = Field(default_factory=dict)
    resolved_at: str | None = None


# ---------------------------------------------------------------------------
# WebSocket Protocol (Discriminated Unions on `type`)
# ---------------------------------------------------------------------------


class WsStateSyncEvent(BaseModel):
    type: Literal["state_sync"] = "state_sync"
    state: GameStateSnapshot
    legal_orders: dict[PowerName, PowerLegalOrders] = Field(default_factory=dict)
    submitted_orders: dict[PowerName, list[str]] = Field(default_factory=dict)


class WsPlayerJoinedEvent(BaseModel):
    type: Literal["player_joined"] = "player_joined"
    player: PlayerInfo


class WsPlayerReadyChangedEvent(BaseModel):
    type: Literal["player_ready_changed"] = "player_ready_changed"
    player_id: str
    is_ready: bool


class WsOrdersUpdatedEvent(BaseModel):
    type: Literal["orders_updated"] = "orders_updated"
    power: PowerName
    order_count: int
    is_ready: bool


class WsPhaseResolvedEvent(BaseModel):
    type: Literal["phase_resolved"] = "phase_resolved"
    previous_phase: str
    new_phase: str
    turn_number: int
    results: dict[str, list[str]] = Field(default_factory=dict)
    state: GameStateSnapshot


class WsErrorEvent(BaseModel):
    type: Literal["error"] = "error"
    code: str
    message: str


WsServerEvent = Annotated[
    WsStateSyncEvent
    | WsPlayerJoinedEvent
    | WsPlayerReadyChangedEvent
    | WsOrdersUpdatedEvent
    | WsPhaseResolvedEvent
    | WsErrorEvent,
    Field(discriminator="type"),
]


class WsAuthEvent(BaseModel):
    type: Literal["auth"] = "auth"
    token: str = Field(min_length=16, max_length=128)


class WsPingEvent(BaseModel):
    type: Literal["ping"] = "ping"


class WsRequestSyncEvent(BaseModel):
    type: Literal["request_sync"] = "request_sync"


WsClientEvent = Annotated[
    WsAuthEvent | WsPingEvent | WsRequestSyncEvent,
    Field(discriminator="type"),
]
