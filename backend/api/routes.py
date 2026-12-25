"""REST API routes and WebSocket endpoint wiring for Diplomacy."""

from __future__ import annotations

import asyncio
import logging
import time
import weakref
from typing import Any

from fastapi import (
    APIRouter,
    Body,
    Depends,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from pydantic import BaseModel, ValidationError

from backend.api.ws import _close_socket_safe, extract_ws_token, ws_manager
from backend.config import Settings
from backend.db import models
from backend.engine.adjudicator import (
    DiplomacyEngine,
    compute_order_slots,
    new_game_state,
    normalize_power,
)
from backend.engine.player_modes import (
    assign_powers_to_player_ids,
    victory_centers_for_player_count,
)
from backend.engine.presets import get_all_presets
from backend.schemas.contracts import (
    ClaimVictoryResponse,
    CreateGameRequest,
    CreateGameResponse,
    GameStateSnapshot,
    GameStatus,
    JoinGameRequest,
    JoinGameResponse,
    PlayerInfo,
    PowerLegalOrders,
    PowerName,
    PresetListResponse,
    ReplayTurnResponse,
    StartGameResponse,
    SubmitOrdersRequest,
    SubmitOrdersResponse,
    TurnSummary,
    VictoryReason,
    WsAuthEvent,
    WsClientEvent,
    WsPhaseResolvedEvent,
    WsStateSyncEvent,
)
from pydantic import TypeAdapter

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api")

WS_AUTH_TIMEOUT_SECONDS = 5.0
WS_READ_TIMEOUT_SECONDS = 90.0
WS_SYNC_MIN_INTERVAL_SECONDS = 1.0
_UNSET: Any = object()

_ws_client_event_adapter: TypeAdapter[WsClientEvent] = TypeAdapter(WsClientEvent)
_game_locks: weakref.WeakValueDictionary[str, asyncio.Lock] = weakref.WeakValueDictionary()


def get_game_lock(request: Request, game_id: str) -> asyncio.Lock:
    """Return a per-game ``asyncio.Lock`` serializing phase transitions."""
    locks: weakref.WeakValueDictionary[str, asyncio.Lock] | None = getattr(
        request.app.state, "game_locks", None
    )
    if locks is None:
        locks = _game_locks
        request.app.state.game_locks = locks
    lock = locks.get(game_id)
    if lock is None:
        lock = asyncio.Lock()
        locks[game_id] = lock
    return lock


def _get_settings(request: Request) -> Settings:
    return request.app.state.settings


def _get_db_path(request: Request) -> str:
    return str(_get_settings(request).db_path)


def _extract_http_token(
    authorization: str | None = Header(default=None),
    x_player_token: str | None = Header(default=None),
) -> str | None:
    if authorization:
        parts = authorization.strip().split(" ", 1)
        if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
            return parts[1].strip()
    if x_player_token and x_player_token.strip():
        return x_player_token.strip()
    return None


async def _require_game(db_path: str, game_id: str) -> models.GameRecord:
    game = await models.get_game(db_path, game_id)
    if game is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Spiel nicht gefunden.",
        )
    return game


async def _require_player_auth(
    db_path: str,
    game_id: str,
    token: str | None,
) -> models.PlayerRecord:
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Spieler-Token erforderlich.",
        )
    player = await models.verify_player_token(db_path, game_id, token)
    if player is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Ungültiger Spieler-Token.",
        )
    return player


def _player_to_info(
    rec: models.PlayerRecord,
    connected_ids: set[str],
) -> PlayerInfo:
    return PlayerInfo(
        id=rec.id,
        name=rec.name,
        powers=list(rec.powers),
        is_host=rec.is_host,
        is_ready=rec.is_ready,
        connected=rec.id in connected_ids,
    )


async def _get_last_phase_results(
    db_path: str,
    game: models.GameRecord,
) -> dict[str, list[str]] | None:
    if game.turn_number <= 0:
        return None
    prev_turn = await models.get_turn(
        db_path, game.id, game.turn_number - 1, resolved_only=True
    )
    return prev_turn.results if prev_turn is not None else None


def _is_player_eliminated(engine: DiplomacyEngine, player: models.PlayerRecord) -> bool:
    """Return True iff every power assigned to ``player`` is eliminated."""
    return bool(player.powers) and all(engine.is_power_eliminated(p) for p in player.powers)


def _active_human_players(
    engine: DiplomacyEngine,
    players: list[models.PlayerRecord],
) -> list[models.PlayerRecord]:
    """Return human players who still control at least one non-eliminated power."""
    return [p for p in players if not _is_player_eliminated(engine, p)]


def _leading_power_for_player(
    engine: DiplomacyEngine,
    player: models.PlayerRecord,
) -> PowerName | None:
    """Pick the player's strongest power by (centers, units), tie-break alphabetical."""
    if not player.powers:
        return None
    centers = engine.get_centers()
    units = engine.get_units()
    return max(
        player.powers,
        key=lambda p: (len(centers.get(p, ())), len(units.get(p, ())), tuple(-ord(c) for c in p)),
    )


def _owner_player_id_for_power(
    players: list[models.PlayerRecord],
    power: PowerName | None,
) -> str | None:
    if power is None:
        return None
    for p in players:
        if power in p.powers:
            return p.id
    return None


def _build_snapshot_from_records(
    game: models.GameRecord,
    players: list[models.PlayerRecord],
    *,
    last_phase_results: dict[str, list[str]] | None = None,
    engine: DiplomacyEngine | None = None,
) -> GameStateSnapshot:
    connected_ids = ws_manager.connected_player_ids(game.id)
    player_infos = [_player_to_info(p, connected_ids) for p in players]
    eng = engine or DiplomacyEngine.from_state(
        game.state,
        victory_centers=victory_centers_for_player_count(game.player_count),
    )

    is_completed = game.status == "COMPLETED" or eng.is_game_done()
    winner_override: PowerName | None = None
    draw_powers_override: list[PowerName] | None = None
    winner_player_id: str | None = None
    victory_reason: VictoryReason | None = None
    can_claim_victory = False
    eligible_victory_player_id: str | None = None

    if is_completed:
        winner_override = game.winner_power or eng.get_winner()
        draw_powers_override = (
            list(game.draw_powers) if game.draw_powers else eng.get_draw_powers()
        )
        if winner_override is not None and game.draw_powers:
            draw_powers_override = list(game.draw_powers)
        winner_player_id = game.winner_player_id or _owner_player_id_for_power(
            players, winner_override
        )
        victory_reason = game.victory_reason
        if victory_reason is None:
            if winner_override is not None:
                victory_reason = "SOLO_CENTERS"
            elif draw_powers_override:
                victory_reason = "DRAW"
    elif game.status == "ACTIVE" and len(players) >= 2:
        active = _active_human_players(eng, players)
        if len(active) == 1:
            can_claim_victory = True
            eligible_victory_player_id = active[0].id

    return eng.to_snapshot(
        game_id=game.id,
        join_code=game.join_code,
        status=game.status,
        turn_number=game.turn_number,
        player_count=game.player_count,
        players=player_infos,
        last_phase_results=last_phase_results,
        winner_override=winner_override,
        draw_powers_override=draw_powers_override,
        winner_player_id=winner_player_id,
        victory_reason=victory_reason,
        can_claim_victory=can_claim_victory,
        eligible_victory_player_id=eligible_victory_player_id,
    )


async def _build_private_state_sync(
    db_path: str,
    game_id: str,
    player_id: str,
    *,
    game: models.GameRecord | None = None,
    players: list[models.PlayerRecord] | None = None,
    engine: DiplomacyEngine | None = None,
    last_results: Any = _UNSET,
    snapshot: GameStateSnapshot | None = None,
    possible_orders: dict[str, list[str]] | None = None,
    all_submitted_orders: dict[PowerName, list[str]] | None = None,
) -> WsStateSyncEvent | None:
    """Build an individualized ``state_sync`` exposing ONLY this player's orders."""
    eff_game = game if game is not None else await models.get_game(db_path, game_id)
    if eff_game is None:
        return None
    eff_players = players if players is not None else await models.list_players(db_path, game_id)
    target = next((p for p in eff_players if p.id == player_id), None)
    if target is None:
        return None

    eff_engine = engine if engine is not None else DiplomacyEngine.from_state(
        eff_game.state,
        victory_centers=victory_centers_for_player_count(eff_game.player_count),
    )
    if snapshot is not None:
        eff_snapshot = snapshot
    else:
        eff_last_results = (
            await _get_last_phase_results(db_path, eff_game)
            if last_results is _UNSET
            else last_results
        )
        eff_snapshot = _build_snapshot_from_records(
            eff_game, eff_players, last_phase_results=eff_last_results, engine=eff_engine
        )

    legal_orders: dict[PowerName, PowerLegalOrders] = {}
    submitted_orders: dict[PowerName, list[str]] = {}
    if eff_game.status == "ACTIVE" and target.powers:
        eff_possible = (
            possible_orders
            if possible_orders is not None
            else eff_engine.get_all_possible_orders()
        )
        for power in target.powers:
            legal_orders[power] = eff_engine.get_legal_orders(
                power, possible_orders=eff_possible
            )
        if all_submitted_orders is not None:
            # Strictly filter preloaded orders to target.powers to preserve privacy.
            submitted_orders = {
                p: list(all_submitted_orders.get(p, [])) for p in target.powers
            }
        else:
            submitted_orders = await models.get_submitted_orders_map(
                db_path,
                game_id=eff_game.id,
                turn_number=eff_game.turn_number,
                powers=target.powers,
            )

    return WsStateSyncEvent(
        state=eff_snapshot,
        legal_orders=legal_orders,
        submitted_orders=submitted_orders,
    )


async def _resolve_phase_locked(
    db_path: str,
    game: models.GameRecord,
    players: list[models.PlayerRecord],
) -> tuple[
    models.GameRecord,
    list[models.PlayerRecord],
    DiplomacyEngine,
    GameStateSnapshot,
    WsPhaseResolvedEvent,
]:
    """Adjudicate the current phase while the caller holds ``get_game_lock(game.id)``."""
    engine = DiplomacyEngine.from_state(
        game.state,
        victory_centers=victory_centers_for_player_count(game.player_count),
    )
    stored_orders = await models.get_submitted_orders_map(
        db_path, game_id=game.id, turn_number=game.turn_number
    )
    result = engine.adjudicate_phase(orders_by_power=stored_orders)

    is_done = result.is_game_done
    state_after = result.state_after
    new_phase = result.new_phase
    victory_reason: VictoryReason | None = None
    winner_player_id: str | None = None
    winner_power: PowerName | None = None
    draw_powers: list[PowerName] = []

    if is_done:
        if result.winner is not None:
            winner_power = result.winner
            winner_player_id = _owner_player_id_for_power(players, result.winner)
            victory_reason = "SOLO_CENTERS"
        elif result.draw_powers:
            draw_powers = list(result.draw_powers)
            victory_reason = "DRAW"
    elif (
        game.player_count == 2
        and result.previous_phase.startswith("F")
        and result.new_phase_type != "R"
    ):
        centers = engine.get_centers()
        threshold = victory_centers_for_player_count(2)
        for p in players:
            combined_scs = sum(len(centers.get(pw, ())) for pw in p.powers)
            if combined_scs >= threshold:
                engine.finish_game(p.powers)
                is_done = True
                state_after = engine.export_state()
                new_phase = engine.get_phase()
                winner_player_id = p.id
                winner_power = _leading_power_for_player(engine, p)
                victory_reason = "COALITION_CENTERS"
                draw_powers = []
                break

    new_status: GameStatus = "COMPLETED" if is_done else "ACTIVE"
    new_turn_number = game.turn_number + 1

    updated_game, _ = await models.commit_phase_resolution(
        db_path,
        game_id=game.id,
        resolved_turn_number=game.turn_number,
        resolved_phase=result.previous_phase,
        resolved_phase_type=result.previous_phase_type,
        state_before=result.state_before,
        state_after=state_after,
        resolved_orders=result.resolved_orders,
        results=result.results,
        new_status=new_status,
        new_phase=new_phase,
        new_turn_number=new_turn_number,
        victory_reason=victory_reason,
        winner_player_id=winner_player_id,
        winner_power=winner_power,
        draw_powers=draw_powers,
    )
    updated_players = await models.list_players(db_path, game.id)
    snapshot = _build_snapshot_from_records(
        updated_game,
        updated_players,
        last_phase_results=result.results,
        engine=engine,
    )

    resolved_event = WsPhaseResolvedEvent(
        previous_phase=result.previous_phase,
        new_phase=new_phase,
        turn_number=new_turn_number,
        results=result.results,
        state=snapshot,
    )

    return updated_game, updated_players, engine, snapshot, resolved_event


async def _after_phase_resolved(
    db_path: str,
    game_id: str,
    resolved_event: WsPhaseResolvedEvent,
    *,
    game: models.GameRecord | None = None,
    players: list[models.PlayerRecord] | None = None,
    engine: DiplomacyEngine | None = None,
) -> None:
    """Broadcast ``phase_resolved`` and push private ``state_sync`` to each client."""
    await ws_manager.broadcast_phase_resolved(game_id, resolved_event)
    if not ws_manager.connected_player_ids(game_id):
        return
    eff_game = game if game is not None else await models.get_game(db_path, game_id)
    if eff_game is None:
        return
    eff_players = players if players is not None else await models.list_players(db_path, game_id)
    eff_engine = engine if engine is not None else DiplomacyEngine.from_state(
        eff_game.state,
        victory_centers=victory_centers_for_player_count(eff_game.player_count),
    )
    snapshot = _build_snapshot_from_records(
        eff_game,
        eff_players,
        last_phase_results=resolved_event.results,
        engine=eff_engine,
    )
    possible_orders = (
        eff_engine.get_all_possible_orders() if eff_game.status == "ACTIVE" else None
    )
    all_orders = (
        await models.get_submitted_orders_map(
            db_path, game_id=eff_game.id, turn_number=eff_game.turn_number
        )
        if eff_game.status == "ACTIVE"
        else {}
    )
    await ws_manager.send_per_player(
        game_id,
        lambda pid: _build_private_state_sync(
            db_path,
            game_id,
            pid,
            game=eff_game,
            players=eff_players,
            engine=eff_engine,
            last_results=resolved_event.results,
            snapshot=snapshot,
            possible_orders=possible_orders,
            all_submitted_orders=all_orders,
        ),
    )


# ---------------------------------------------------------------------------
# Request / Response Models specific to routes not in contracts.py
# ---------------------------------------------------------------------------


class ReadyRequest(BaseModel):
    is_ready: bool | None = None
    ready: bool | None = None


class ReadyResponse(BaseModel):
    player_id: str
    is_ready: bool
    phase_resolved: bool
    state: GameStateSnapshot


# ---------------------------------------------------------------------------
# REST Endpoints
# ---------------------------------------------------------------------------


@router.get("/health")
async def health_check() -> dict[str, str]:
    return {"status": "ok"}


@router.post("/games", response_model=CreateGameResponse, status_code=status.HTTP_201_CREATED)
async def create_game(payload: CreateGameRequest, request: Request) -> CreateGameResponse:
    db_path = _get_db_path(request)
    host_name = payload.host_name.strip()
    if not host_name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Spielername darf nicht leer sein.",
        )

    initial_state = new_game_state()
    engine = DiplomacyEngine.from_state(
        initial_state,
        victory_centers=victory_centers_for_player_count(payload.player_count),
    )

    game, host, plain_token = await models.create_game_with_host(
        db_path,
        host_name=host_name,
        player_count=payload.player_count,
        current_phase=engine.get_phase(),
        state=initial_state,
    )
    snapshot = _build_snapshot_from_records(game, [host], engine=engine)
    return CreateGameResponse(
        game_id=game.id,
        join_code=game.join_code,
        player_id=host.id,
        player_token=plain_token,
        state=snapshot,
    )


@router.post("/games/join", response_model=JoinGameResponse)
async def join_game(payload: JoinGameRequest, request: Request) -> JoinGameResponse:
    db_path = _get_db_path(request)
    player_name = payload.player_name.strip()
    if not player_name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Spielername darf nicht leer sein.",
        )

    game = await models.get_game_by_join_code(db_path, payload.join_code)
    if game is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lobby mit diesem Join-Code nicht gefunden.",
        )

    lock = get_game_lock(request, game.id)
    async with lock:
        game = await _require_game(db_path, game.id)
        if game.status != "LOBBY":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Spiel hat bereits begonnen.",
            )
        existing_players = await models.list_players(db_path, game.id)
        if len(existing_players) >= game.player_count:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Lobby ist bereits voll.",
            )
        try:
            player, plain_token = await models.create_player(
                db_path,
                game_id=game.id,
                name=player_name,
                is_host=False,
            )
        except models.DuplicatePlayerNameError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Der Name '{player_name}' ist in dieser Lobby bereits vergeben.",
            ) from exc

        players = await models.list_players(db_path, game.id)
        connected_ids = ws_manager.connected_player_ids(game.id)
        snapshot = _build_snapshot_from_records(game, players)

    await ws_manager.broadcast_player_joined(
        game.id, _player_to_info(player, connected_ids)
    )
    return JoinGameResponse(
        game_id=game.id,
        player_id=player.id,
        player_token=plain_token,
        state=snapshot,
    )


@router.get("/games/{game_id}", response_model=GameStateSnapshot)
async def get_game_state(game_id: str, request: Request) -> GameStateSnapshot:
    """Return public game state without exposing any submitted orders."""
    db_path = _get_db_path(request)
    game = await _require_game(db_path, game_id)
    players = await models.list_players(db_path, game.id)
    last_results = await _get_last_phase_results(db_path, game)
    return _build_snapshot_from_records(game, players, last_phase_results=last_results)


@router.get("/games/{game_id}/sync", response_model=WsStateSyncEvent)
async def get_private_sync(
    game_id: str,
    request: Request,
    response: Response,
    token: str | None = Depends(_extract_http_token),
) -> WsStateSyncEvent:
    """Return private state sync containing only the authenticated player's orders."""
    db_path = _get_db_path(request)
    await _require_game(db_path, game_id)
    player = await _require_player_auth(db_path, game_id, token)
    sync_event = await _build_private_state_sync(db_path, game_id, player.id)
    if sync_event is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Spiel nicht gefunden.")
    response.headers["X-Player-Id"] = player.id
    return sync_event


@router.get("/games/{game_id}/legal-orders", response_model=dict[PowerName, PowerLegalOrders])
async def get_player_legal_orders(
    game_id: str,
    request: Request,
    token: str | None = Depends(_extract_http_token),
) -> dict[PowerName, PowerLegalOrders]:
    """Return structured legal orders for the authenticated player's assigned powers."""
    db_path = _get_db_path(request)
    game = await _require_game(db_path, game_id)
    player = await _require_player_auth(db_path, game_id, token)
    if game.status != "ACTIVE" or not player.powers:
        return {}
    engine = DiplomacyEngine.from_state(
        game.state,
        victory_centers=victory_centers_for_player_count(game.player_count),
    )
    return {power: engine.get_legal_orders(power) for power in player.powers}


@router.post("/games/{game_id}/start", response_model=StartGameResponse)
async def start_game(
    game_id: str,
    request: Request,
    token: str | None = Depends(_extract_http_token),
) -> StartGameResponse:
    db_path = _get_db_path(request)
    lock = get_game_lock(request, game_id)

    async with lock:
        game = await _require_game(db_path, game_id)
        player = await _require_player_auth(db_path, game_id, token)
        if not player.is_host:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Nur der Host darf das Spiel starten.",
            )
        if game.status != "LOBBY":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Spiel befindet sich nicht mehr in der Lobby.",
            )
        players = await models.list_players(db_path, game_id)
        if len(players) != game.player_count:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Es werden {game.player_count} Spieler benötigt "
                    f"(aktuell {len(players)})."
                ),
            )

        player_powers, cd_powers = assign_powers_to_player_ids([p.id for p in players])
        engine = DiplomacyEngine.new_game(
            civil_disorder_powers=cd_powers,
            victory_centers=victory_centers_for_player_count(game.player_count),
        )
        started_game = await models.commit_game_start(
            db_path,
            game_id=game.id,
            player_powers=player_powers,
            current_phase=engine.get_phase(),
            state=engine.export_state(),
        )
        updated_players = await models.list_players(db_path, game.id)
        snapshot = _build_snapshot_from_records(started_game, updated_players, engine=engine)

    if ws_manager.connected_player_ids(game.id):
        possible_orders = engine.get_all_possible_orders()
        await ws_manager.send_per_player(
            game.id,
            lambda pid: _build_private_state_sync(
                db_path,
                game.id,
                pid,
                game=started_game,
                players=updated_players,
                engine=engine,
                last_results=None,
                snapshot=snapshot,
                possible_orders=possible_orders,
                all_submitted_orders={},
            ),
        )
    return StartGameResponse(game_id=game.id, state=snapshot)


@router.post("/games/{game_id}/orders", response_model=SubmitOrdersResponse)
async def submit_orders(
    game_id: str,
    payload: SubmitOrdersRequest,
    request: Request,
    token: str | None = Depends(_extract_http_token),
) -> SubmitOrdersResponse:
    db_path = _get_db_path(request)
    lock = get_game_lock(request, game_id)

    resolved_event: WsPhaseResolvedEvent | None = None
    resolved_game: models.GameRecord | None = None
    resolved_players: list[models.PlayerRecord] | None = None
    resolved_engine: DiplomacyEngine | None = None
    updated_player_ready: bool = False
    order_count = 0
    accepted: list[str] = []
    rejected = []

    async with lock:
        game = await _require_game(db_path, game_id)
        player = await _require_player_auth(db_path, game_id, token)

        if game.status != "ACTIVE":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Befehle können nur in aktiven Partien abgegeben werden.",
            )
        if payload.power not in player.powers:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Die Macht {payload.power} ist diesem Spieler nicht zugewiesen.",
            )

        engine = DiplomacyEngine.from_state(
            game.state,
            victory_centers=victory_centers_for_player_count(game.player_count),
        )
        accepted, rejected = engine.validate_orders(payload.power, payload.orders)

        should_replace_orders = bool(accepted) or not rejected
        desired_ready: bool | None = payload.ready
        if desired_ready is True and rejected:
            desired_ready = None

        if should_replace_orders:
            slots = compute_order_slots(accepted)
            items = [
                models.OrderWriteItem(
                    order_slot=slot,
                    unit_loc=unit_loc,
                    order_str=norm_order,
                    is_auto_hold=False,
                )
                for slot, unit_loc, _, norm_order in slots
            ]
            saved = await models.replace_power_orders(
                db_path,
                game_id=game.id,
                turn_number=game.turn_number,
                phase=game.current_phase,
                power=payload.power,
                orders=items,
                ready=desired_ready,
                player_id=player.id,
            )
            order_count = len(saved)
        else:
            if desired_ready is not None:
                await models.set_player_ready(db_path, player.id, desired_ready)
            existing = await models.list_orders_for_turn(
                db_path,
                game_id=game.id,
                turn_number=game.turn_number,
                power=payload.power,
            )
            order_count = len(existing)

        players = await models.list_players(db_path, game.id)
        current_player = next(p for p in players if p.id == player.id)
        updated_player_ready = current_player.is_ready

        required_players = _active_human_players(engine, players)
        if desired_ready is True and required_players and all(p.is_ready for p in required_players):
            (
                resolved_game,
                resolved_players,
                resolved_engine,
                _,
                resolved_event,
            ) = await _resolve_phase_locked(db_path, game, players)

    # Broadcasts happen after releasing the DB lock.
    await ws_manager.broadcast_orders_updated(
        game.id, payload.power, order_count, updated_player_ready
    )
    if payload.ready is not None and (not rejected or payload.ready is False):
        await ws_manager.broadcast_player_ready_changed(
            game.id, player.id, updated_player_ready
        )
    if resolved_event is not None:
        await _after_phase_resolved(
            db_path,
            game.id,
            resolved_event,
            game=resolved_game,
            players=resolved_players,
            engine=resolved_engine,
        )

    return SubmitOrdersResponse(
        power=payload.power,
        accepted=accepted,
        rejected=rejected,
        is_ready=False if resolved_event is not None else updated_player_ready,
    )


@router.post("/games/{game_id}/ready", response_model=ReadyResponse)
async def toggle_ready(
    game_id: str,
    request: Request,
    payload: ReadyRequest | None = Body(default=None),
    token: str | None = Depends(_extract_http_token),
) -> ReadyResponse:
    db_path = _get_db_path(request)
    lock = get_game_lock(request, game_id)

    resolved_event: WsPhaseResolvedEvent | None = None
    resolved_game: models.GameRecord | None = None
    resolved_players: list[models.PlayerRecord] | None = None
    resolved_engine: DiplomacyEngine | None = None
    new_ready = False

    async with lock:
        game = await _require_game(db_path, game_id)
        player = await _require_player_auth(db_path, game_id, token)

        if game.status != "ACTIVE":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Bereitschaft kann nur in aktiven Partien gesetzt werden.",
            )

        explicit_ready: bool | None = None
        if payload is not None:
            explicit_ready = payload.is_ready if payload.is_ready is not None else payload.ready
        new_ready = (not player.is_ready) if explicit_ready is None else explicit_ready

        await models.set_player_ready(db_path, player.id, new_ready)
        players = await models.list_players(db_path, game.id)

        engine = DiplomacyEngine.from_state(
            game.state,
            victory_centers=victory_centers_for_player_count(game.player_count),
        )
        required_players = _active_human_players(engine, players)

        if new_ready and required_players and all(p.is_ready for p in required_players):
            (
                resolved_game,
                resolved_players,
                resolved_engine,
                snapshot,
                resolved_event,
            ) = await _resolve_phase_locked(db_path, game, players)
            final_ready = False
        else:
            last_results = await _get_last_phase_results(db_path, game)
            snapshot = _build_snapshot_from_records(
                game, players, last_phase_results=last_results, engine=engine
            )
            final_ready = new_ready

    await ws_manager.broadcast_player_ready_changed(game.id, player.id, new_ready)
    if resolved_event is not None:
        await _after_phase_resolved(
            db_path,
            game.id,
            resolved_event,
            game=resolved_game,
            players=resolved_players,
            engine=resolved_engine,
        )

    return ReadyResponse(
        player_id=player.id,
        is_ready=final_ready,
        phase_resolved=resolved_event is not None,
        state=snapshot,
    )


@router.post("/games/{game_id}/claim-victory", response_model=ClaimVictoryResponse)
async def claim_victory(
    game_id: str,
    request: Request,
    token: str | None = Depends(_extract_http_token),
) -> ClaimVictoryResponse:
    """Allow the sole remaining active human player to end the game as a victory."""
    db_path = _get_db_path(request)
    lock = get_game_lock(request, game_id)

    async with lock:
        game = await _require_game(db_path, game_id)
        player = await _require_player_auth(db_path, game_id, token)

        if game.status != "ACTIVE":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Sieg kann nur in einer aktiven Partie beansprucht werden.",
            )

        engine = DiplomacyEngine.from_state(
            game.state,
            victory_centers=victory_centers_for_player_count(game.player_count),
        )
        if engine.is_game_done():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Die Partie ist bereits beendet.",
            )

        players = await models.list_players(db_path, game.id)
        active = _active_human_players(engine, players)
        if len(players) < 2 or len(active) != 1:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Es sind noch gegnerische Spieler aktiv.",
            )
        if active[0].id != player.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Nur der verbliebene aktive Spieler darf den Sieg beanspruchen.",
            )

        leading_power = _leading_power_for_player(engine, player)
        engine.finish_game(player.powers)
        completed_game = await models.commit_game_completion(
            db_path,
            game_id=game.id,
            turn_number=game.turn_number,
            state=engine.export_state(),
            victory_reason="OPPONENTS_ELIMINATED",
            winner_player_id=player.id,
            winner_power=leading_power,
            draw_powers=[],
        )
        updated_players = await models.list_players(db_path, game.id)
        last_results = await _get_last_phase_results(db_path, completed_game)
        snapshot = _build_snapshot_from_records(
            completed_game,
            updated_players,
            last_phase_results=last_results,
            engine=engine,
        )

    if ws_manager.connected_player_ids(game.id):
        await ws_manager.send_per_player(
            game.id,
            lambda pid: _build_private_state_sync(
                db_path,
                game.id,
                pid,
                game=completed_game,
                players=updated_players,
                engine=engine,
                last_results=last_results,
                snapshot=snapshot,
                possible_orders=None,
                all_submitted_orders={},
            ),
        )

    return ClaimVictoryResponse(game_id=completed_game.id, state=snapshot)


@router.get("/games/{game_id}/presets", response_model=PresetListResponse)
async def get_presets(
    game_id: str,
    request: Request,
    power: str | None = Query(default=None),
    token: str | None = Depends(_extract_http_token),
) -> PresetListResponse:
    db_path = _get_db_path(request)
    game = await _require_game(db_path, game_id)
    engine = DiplomacyEngine.from_state(
        game.state,
        victory_centers=victory_centers_for_player_count(game.player_count),
    )
    all_legal = engine.get_all_legal_orders()

    filter_power: PowerName | None = None
    if power is not None:
        try:
            filter_power = normalize_power(power)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc
        presets = get_all_presets(all_legal, power=filter_power)
    elif token:
        player = await models.verify_player_token(db_path, game_id, token)
        if player is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Ungültiger Spieler-Token.",
            )
        scoped_legal = {p: all_legal[p] for p in player.powers if p in all_legal}
        presets = get_all_presets(scoped_legal)
    else:
        presets = get_all_presets(all_legal)

    return PresetListResponse(presets=presets)


@router.get("/games/{game_id}/turns", response_model=list[TurnSummary])
async def list_turns(game_id: str, request: Request) -> list[TurnSummary]:
    """Return resolved turn summaries only (never exposes the in-progress turn)."""
    db_path = _get_db_path(request)
    await _require_game(db_path, game_id)
    return await models.list_turn_summaries(db_path, game_id, resolved_only=True)


@router.get("/games/{game_id}/turns/{turn_number}", response_model=ReplayTurnResponse)
async def get_replay_turn(
    game_id: str,
    turn_number: int,
    request: Request,
) -> ReplayTurnResponse:
    """Return full replay data for an already-resolved turn only."""
    db_path = _get_db_path(request)
    game = await _require_game(db_path, game_id)
    turn = await models.get_turn(db_path, game_id, turn_number, resolved_only=True)
    if turn is None or turn.state_after is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Ausgewerteter Zug nicht gefunden.",
        )

    players = await models.list_players(db_path, game.id)
    connected_ids = ws_manager.connected_player_ids(game.id)
    player_infos = [_player_to_info(p, connected_ids) for p in players]

    vc = victory_centers_for_player_count(game.player_count)
    before_engine = DiplomacyEngine.from_state(turn.state_before, victory_centers=vc)
    after_engine = DiplomacyEngine.from_state(turn.state_after, victory_centers=vc)

    state_before = before_engine.to_snapshot(
        game_id=game.id,
        join_code=game.join_code,
        status="ACTIVE",
        turn_number=turn.turn_number,
        player_count=game.player_count,
        players=player_infos,
    )
    state_after = after_engine.to_snapshot(
        game_id=game.id,
        join_code=game.join_code,
        status=game.status if turn.turn_number == game.turn_number - 1 else "ACTIVE",
        turn_number=turn.turn_number + 1,
        player_count=game.player_count,
        players=player_infos,
        last_phase_results=turn.results,
    )

    return ReplayTurnResponse(
        game_id=game.id,
        turn_number=turn.turn_number,
        phase=turn.phase,
        phase_type=turn.phase_type,
        state_before=state_before,
        state_after=state_after,
        orders=turn.orders,
        results=turn.results,
        resolved_at=turn.resolved_at,
    )


# ---------------------------------------------------------------------------
# WebSocket Handler (mounted at /ws/games/{game_id} in backend/main.py)
# ---------------------------------------------------------------------------


async def websocket_game_endpoint(websocket: WebSocket, game_id: str) -> None:
    """Handle authenticated per-game WebSocket sessions (header or first-message auth)."""
    db_path = str(websocket.app.state.settings.db_path)
    await websocket.accept()

    token = extract_ws_token(websocket)
    if not token:
        try:
            raw_auth = await asyncio.wait_for(
                websocket.receive_json(), timeout=WS_AUTH_TIMEOUT_SECONDS
            )
        except (TimeoutError, WebSocketDisconnect):
            await _close_socket_safe(
                websocket,
                code=status.WS_1008_POLICY_VIOLATION,
                reason="Missing auth frame",
            )
            return
        except Exception:  # noqa: BLE001 — malformed JSON before auth must close immediately
            await _close_socket_safe(
                websocket,
                code=status.WS_1008_POLICY_VIOLATION,
                reason="Invalid auth payload",
            )
            return

        try:
            auth_event = _ws_client_event_adapter.validate_python(raw_auth)
        except ValidationError:
            await _close_socket_safe(
                websocket,
                code=status.WS_1008_POLICY_VIOLATION,
                reason="Invalid auth event",
            )
            return

        if not isinstance(auth_event, WsAuthEvent) or not auth_event.token.strip():
            await _close_socket_safe(
                websocket,
                code=status.WS_1008_POLICY_VIOLATION,
                reason="Auth event required",
            )
            return
        token = auth_event.token.strip()

    game = await models.get_game(db_path, game_id)
    if game is None:
        await _close_socket_safe(
            websocket, code=status.WS_1008_POLICY_VIOLATION, reason="Game not found"
        )
        return

    player = await models.verify_player_token(db_path, game_id, token)
    if player is None:
        await _close_socket_safe(
            websocket, code=status.WS_1008_POLICY_VIOLATION, reason="Invalid token"
        )
        return

    await ws_manager.register(game_id, player.id, websocket)
    try:
        initial_sync = await _build_private_state_sync(db_path, game_id, player.id)
        if initial_sync is not None:
            sent = await ws_manager.send_event(websocket, initial_sync)
            if not sent:
                return

        last_sync_ts: float | None = None
        while True:
            try:
                raw_data = await asyncio.wait_for(
                    websocket.receive_json(), timeout=WS_READ_TIMEOUT_SECONDS
                )
            except TimeoutError:
                await _close_socket_safe(
                    websocket,
                    code=status.WS_1001_GOING_AWAY,
                    reason="Idle timeout",
                )
                break

            try:
                event = _ws_client_event_adapter.validate_python(raw_data)
            except ValidationError:
                await ws_manager.send_error(
                    websocket, "invalid_event", "Unbekanntes oder ungültiges Client-Event."
                )
                continue

            if event.type in ("ping", "auth"):
                continue
            if event.type == "request_sync":
                now = time.monotonic()
                if (
                    last_sync_ts is not None
                    and (now - last_sync_ts) < WS_SYNC_MIN_INTERVAL_SECONDS
                ):
                    continue
                last_sync_ts = now
                fresh_sync = await _build_private_state_sync(db_path, game_id, player.id)
                if fresh_sync is not None:
                    sent = await ws_manager.send_event(websocket, fresh_sync)
                    if not sent:
                        break
    except WebSocketDisconnect:
        pass
    except Exception as exc:  # noqa: BLE001 — avoid unhandled task traces on abrupt socket errors
        logger.debug("WebSocket error for game %s: %s", game_id, type(exc).__name__)
    finally:
        ws_manager.disconnect(game_id, websocket)
