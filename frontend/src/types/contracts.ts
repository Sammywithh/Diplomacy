/**
 * TypeScript 1:1 mirror of `backend/schemas/contracts.py`.
 * Keep all field names (snake_case), literal unions, and optionality identical.
 */

export type PowerName =
  | "AUSTRIA"
  | "ENGLAND"
  | "FRANCE"
  | "GERMANY"
  | "ITALY"
  | "RUSSIA"
  | "TURKEY";

export type UnitType = "A" | "F";

export type PhaseType = "M" | "R" | "A" | "C";

export type GameStatus = "LOBBY" | "ACTIVE" | "COMPLETED";

export type VictoryReason =
  | "SOLO_CENTERS"
  | "COALITION_CENTERS"
  | "OPPONENTS_ELIMINATED"
  | "DRAW";

export type OrderType =
  | "HOLD"
  | "MOVE"
  | "SUPPORT_HOLD"
  | "SUPPORT_MOVE"
  | "CONVOY"
  | "RETREAT"
  | "DISBAND"
  | "BUILD"
  | "WAIVE";

export type OrderStatus =
  | "PENDING"
  | "SUBMITTED"
  | "AUTO_HOLD"
  | "SUCCEEDED"
  | "BOUNCED"
  | "CUT"
  | "DISLODGED"
  | "VOID"
  | "NO_CONVOY";

// ---------------------------------------------------------------------------
// Shared SVG mapping (`frontend/src/assets/map_mapping.json`)
// ---------------------------------------------------------------------------

export interface MapMapping {
  special_coasts: string[];
  impassable: Record<string, string>;
  aliases: Record<string, string>;
  engine_to_svg: Record<string, string>;
  svg_to_engine: Record<string, string>;
  center_ids: Record<string, string>;
}

// ---------------------------------------------------------------------------
// Structured legal_orders (1-click & 2-click UI)
// ---------------------------------------------------------------------------

export interface UnitRef {
  unit_type: UnitType;
  loc: string;
  svg_id: string;
  power: PowerName;
}

export interface MoveTarget {
  dest: string;
  svg_id: string;
  coast: string | null;
  via_convoy: boolean;
  order_str: string;
}

export interface SupportHoldOption {
  supported_unit_type: UnitType;
  supported_loc: string;
  supported_svg_id: string;
  order_str: string;
}

export interface SupportMoveOption {
  supported_unit_type: UnitType;
  supported_from: string;
  supported_from_svg_id: string;
  dest: string;
  dest_svg_id: string;
  coast: string | null;
  order_str: string;
}

export interface ConvoyOption {
  convoyed_from: string;
  convoyed_from_svg_id: string;
  dest: string;
  dest_svg_id: string;
  order_str: string;
}

export interface RetreatOption {
  dest: string;
  svg_id: string;
  coast: string | null;
  order_str: string;
}

export interface BuildOption {
  unit_type: UnitType;
  loc: string;
  svg_id: string;
  coast: string | null;
  order_str: string;
}

export interface DisbandOption {
  unit_type: UnitType;
  loc: string;
  svg_id: string;
  order_str: string;
}

export interface UnitLegalOrders {
  unit_type: UnitType;
  loc: string;
  svg_id: string;
  hold: string | null;
  moves: MoveTarget[];
  support_holds: SupportHoldOption[];
  support_moves: SupportMoveOption[];
  convoys: ConvoyOption[];
  retreats: RetreatOption[];
  disband: string | null;
}

export interface AdjustmentLegalOrders {
  delta: number;
  builds: BuildOption[];
  disbands: DisbandOption[];
  waive: string | null;
}

export interface PowerLegalOrders {
  power: PowerName;
  phase: string;
  phase_type: PhaseType;
  units: Record<string, UnitLegalOrders>;
  adjustment: AdjustmentLegalOrders | null;
}

// ---------------------------------------------------------------------------
// Players, Game State, Lobby, Orders, Presets & Replay
// ---------------------------------------------------------------------------

export interface PlayerInfo {
  id: string;
  name: string;
  powers: PowerName[];
  is_host: boolean;
  is_ready: boolean;
  connected: boolean;
}

export interface GameStateSnapshot {
  game_id: string;
  join_code: string;
  status: GameStatus;
  phase: string;
  phase_type: PhaseType;
  turn_number: number;
  player_count: number;
  units: Partial<Record<PowerName, UnitRef[]>>;
  centers: Partial<Record<PowerName, string[]>>;
  homes: Partial<Record<PowerName, string[]>>;
  influence: Partial<Record<PowerName, string[]>>;
  retreats: Partial<Record<PowerName, Record<string, string[]>>>;
  civil_disorder: Partial<Record<PowerName, boolean>>;
  builds: Partial<Record<PowerName, number>>;
  players: PlayerInfo[];
  last_phase_results: Record<string, string[]> | null;
  winner: PowerName | null;
  draw_powers: PowerName[];
  winner_player_id: string | null;
  victory_reason: VictoryReason | null;
  can_claim_victory: boolean;
  eligible_victory_player_id: string | null;
}

export interface CreateGameRequest {
  host_name: string;
  player_count: number;
}

export interface CreateGameResponse {
  game_id: string;
  join_code: string;
  player_id: string;
  player_token: string;
  state: GameStateSnapshot;
}

export interface JoinGameRequest {
  player_name: string;
  join_code: string;
}

export interface JoinGameResponse {
  game_id: string;
  player_id: string;
  player_token: string;
  state: GameStateSnapshot;
}

export interface StartGameResponse {
  game_id: string;
  state: GameStateSnapshot;
}

export interface ClaimVictoryResponse {
  game_id: string;
  state: GameStateSnapshot;
}

export interface OrderEntry {
  power: PowerName;
  order_slot: string;
  unit_loc: string | null;
  order_type: OrderType;
  order_str: string;
  is_auto_hold: boolean;
  result: OrderStatus | null;
}

export interface OrderValidationError {
  order_str: string;
  reason: string;
}

export interface SubmitOrdersRequest {
  power: PowerName;
  orders: string[];
  ready?: boolean | null;
}

export interface SubmitOrdersResponse {
  power: PowerName;
  accepted: string[];
  rejected: OrderValidationError[];
  is_ready: boolean;
}

export interface PresetTemplate {
  id: string;
  name: string;
  power: PowerName;
  phase_hint: string | null;
  description: string;
  orders: string[];
}

export interface PresetListResponse {
  presets: PresetTemplate[];
}

export interface TurnSummary {
  turn_number: number;
  phase: string;
  phase_type: PhaseType;
  resolved_at: string | null;
}

export interface ReplayTurnResponse {
  game_id: string;
  turn_number: number;
  phase: string;
  phase_type: PhaseType;
  state_before: GameStateSnapshot;
  state_after: GameStateSnapshot | null;
  orders: Partial<Record<PowerName, string[]>>;
  results: Record<string, string[]>;
  resolved_at: string | null;
}

// ---------------------------------------------------------------------------
// WebSocket Protocol (Discriminated Unions on `type`)
// ---------------------------------------------------------------------------

export interface WsStateSyncEvent {
  type: "state_sync";
  state: GameStateSnapshot;
  legal_orders: Partial<Record<PowerName, PowerLegalOrders>>;
  submitted_orders: Partial<Record<PowerName, string[]>>;
}

export interface WsPlayerJoinedEvent {
  type: "player_joined";
  player: PlayerInfo;
}

export interface WsPlayerReadyChangedEvent {
  type: "player_ready_changed";
  player_id: string;
  is_ready: boolean;
}

export interface WsOrdersUpdatedEvent {
  type: "orders_updated";
  power: PowerName;
  order_count: number;
  is_ready: boolean;
}

export interface WsPhaseResolvedEvent {
  type: "phase_resolved";
  previous_phase: string;
  new_phase: string;
  turn_number: number;
  results: Record<string, string[]>;
  state: GameStateSnapshot;
}

export interface WsErrorEvent {
  type: "error";
  code: string;
  message: string;
}

export type WsServerEvent =
  | WsStateSyncEvent
  | WsPlayerJoinedEvent
  | WsPlayerReadyChangedEvent
  | WsOrdersUpdatedEvent
  | WsPhaseResolvedEvent
  | WsErrorEvent;

export interface WsAuthEvent {
  type: "auth";
  token: string;
}

export interface WsPingEvent {
  type: "ping";
}

export interface WsRequestSyncEvent {
  type: "request_sync";
}

export type WsClientEvent = WsAuthEvent | WsPingEvent | WsRequestSyncEvent;
