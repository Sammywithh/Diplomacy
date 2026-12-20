"""REST API routes and WebSocket endpoint wiring for Diplomacy."""

from __future__ import annotations

import asyncio
import logging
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

from backend.api.discord import send_discord_notification, validate_webhook_url
from backend.api.ws import extract_ws_token, ws_manager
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
    WsClientEvent,
    WsPhaseResolvedEvent,
    WsStateSyncEvent,
)
from pydantic import TypeAdapter

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api")

_ws_client_event_adapter: TypeAdapter[WsClientEvent] = TypeAdapter(WsClientEvent)
_game_locks: dict[str, asyncio.Lock] = {}
_background_tasks: set[asyncio.Task[Any]] = set()


def get_game_lock(request: Request, game_id: str) -> asyncio.Lock:
    """Return a per-game ``asyncio.Lock`` serializing phase transitions."""
    locks: dict[str, asyncio.Lock] = getattr(request.app.state, "game_locks", None)  # type: ignore[assignment]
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
    return eng.to_snapshot(
        game_id=game.id,
        join_code=game.join_code,
        status=game.status,
        turn_number=game.turn_number,
        player_count=game.player_count,
        players=player_infos,
        last_phase_results=last_phase_results,
    )


async def _build_private_state_sync(
    db_path: str,
    game_id: str,
    player_id: str,
) -> WsStateSyncEvent | None:
    """Build an individualized ``state_sync`` exposing ONLY this player's orders."""
    game = await models.get_game(db_path, game_id)
    if game is None:
        return None
    players = await models.list_players(db_path, game_id)
    target = next((p for p in players if p.id == player_id), None)
    if target is None:
        return None

    engine = DiplomacyEngine.from_state(
        game.state,
        victory_centers=victory_centers_for_player_count(game.player_count),
    )
    last_results = await _get_last_phase_results(db_path, game)
    snapshot = _build_snapshot_from_records(
        game, players, last_phase_results=last_results, engine=engine
    )

    legal_orders: dict[PowerName, PowerLegalOrders] = {}
    submitted_orders: dict[PowerName, list[str]] = {}
    if game.status == "ACTIVE" and target.powers:
        for power in target.powers:
            legal_orders[power] = engine.get_legal_orders(power)
        submitted_orders = await models.get_submitted_orders_map(
            db_path,
            game_id=game.id,
            turn_number=game.turn_number,
            powers=target.powers,
        )

    return WsStateSyncEvent(
        state=snapshot,
        legal_orders=legal_orders,
        submitted_orders=submitted_orders,
    )


def _schedule_discord_notification(
    webhook_url: str | None,
    *,
    content: str,
    timeout_seconds: float,
) -> None:
    if not webhook_url:
        return
    task = asyncio.create_task(
        send_discord_notification(
            webhook_url,
            content=content,
            timeout_seconds=timeout_seconds,
        )
    )
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)


async def _resolve_phase_locked(
    db_path: str,
    settings: Settings,
    game: models.GameRecord,
    players: list[models.PlayerRecord],
) -> tuple[models.GameRecord, GameStateSnapshot, WsPhaseResolvedEvent]:
    """Adjudicate the current phase while the caller holds ``get_game_lock(game.id)``."""
    engine = DiplomacyEngine.from_state(
        game.state,
        victory_centers=victory_centers_for_player_count(game.player_count),
    )
    stored_orders = await models.get_submitted_orders_map(
        db_path, game_id=game.id, turn_number=game.turn_number
    )
    result = engine.adjudicate_phase(orders_by_power=stored_orders)

    new_status: GameStatus = "COMPLETED" if result.is_game_done else "ACTIVE"
    new_turn_number = game.turn_number + 1

    updated_game, _ = await models.commit_phase_resolution(
        db_path,
        game_id=game.id,
        resolved_turn_number=game.turn_number,
        resolved_phase=result.previous_phase,
        resolved_phase_type=result.previous_phase_type,
        state_before=result.state_before,
        state_after=result.state_after,
        resolved_orders=result.resolved_orders,
        results=result.results,
        new_status=new_status,
        new_phase=result.new_phase,
        new_turn_number=new_turn_number,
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
        new_phase=result.new_phase,
        turn_number=new_turn_number,
        results=result.results,
        state=snapshot,
    )

    # Notify Discord asynchronously (never blocks or fails adjudication).
    if updated_game.discord_webhook_url:
        if result.winner:
            msg = (
                f"Diplomacy ({updated_game.join_code}): Phase {result.previous_phase} "
                f"ausgewertet. Sieg für {result.winner}."
            )
        elif result.is_game_done:
            msg = (
                f"Diplomacy ({updated_game.join_code}): Phase {result.previous_phase} "
                f"ausgewertet. Partie beendet ({result.new_phase})."
            )
        else:
            msg = (
                f"Diplomacy ({updated_game.join_code}): Phase {result.previous_phase} "
                f"ausgewertet -> neue Phase {result.new_phase}."
            )
        _schedule_discord_notification(
            updated_game.discord_webhook_url,
            content=msg,
            timeout_seconds=settings.discord_timeout_seconds,
        )

    return updated_game, snapshot, resolved_event


async def _after_phase_resolved(
    db_path: str,
    game_id: str,
    resolved_event: WsPhaseResolvedEvent,
) -> None:
    """Broadcast ``phase_resolved`` and push private ``state_sync`` to each client."""
    await ws_manager.broadcast_phase_resolved(game_id, resolved_event)
    await ws_manager.send_per_player(
        game_id,
        lambda pid: _build_private_state_sync(db_path, game_id, pid),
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

    try:
        webhook_url = validate_webhook_url(payload.discord_webhook_url)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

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
        discord_webhook_url=webhook_url,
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

    await ws_manager.send_per_player(
        game.id,
        lambda pid: _build_private_state_sync(db_path, game.id, pid),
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
    settings = _get_settings(request)
    lock = get_game_lock(request, game_id)

    resolved_event: WsPhaseResolvedEvent | None = None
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

        if desired_ready is True and players and all(p.is_ready for p in players):
            _, _, resolved_event = await _resolve_phase_locked(
                db_path, settings, game, players
            )

    # Broadcasts happen after releasing the DB lock.
    await ws_manager.broadcast_orders_updated(
        game.id, payload.power, order_count, updated_player_ready
    )
    if payload.ready is not None and (not rejected or payload.ready is False):
        await ws_manager.broadcast_player_ready_changed(
            game.id, player.id, updated_player_ready
        )
    if resolved_event is not None:
        await _after_phase_resolved(db_path, game.id, resolved_event)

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
    settings = _get_settings(request)
    lock = get_game_lock(request, game_id)

    resolved_event: WsPhaseResolvedEvent | None = None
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

        if new_ready and players and all(p.is_ready for p in players):
            _, snapshot, resolved_event = await _resolve_phase_locked(
                db_path, settings, game, players
            )
            final_ready = False
        else:
            last_results = await _get_last_phase_results(db_path, game)
            snapshot = _build_snapshot_from_records(
                game, players, last_phase_results=last_results
            )
            final_ready = new_ready

    await ws_manager.broadcast_player_ready_changed(game.id, player.id, new_ready)
    if resolved_event is not None:
        await _after_phase_resolved(db_path, game.id, resolved_event)

    return ReadyResponse(
        player_id=player.id,
        is_ready=final_ready,
        phase_resolved=resolved_event is not None,
        state=snapshot,
    )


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
    """Handle authenticated per-game WebSocket sessions."""
    db_path = str(websocket.app.state.settings.db_path)
    token = extract_ws_token(websocket)
    if not token:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Missing token")
        return

    game = await models.get_game(db_path, game_id)
    if game is None:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Game not found")
        return

    player = await models.verify_player_token(db_path, game_id, token)
    if player is None:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION, reason="Invalid token")
        return

    await ws_manager.connect(game_id, player.id, websocket)
    try:
        initial_sync = await _build_private_state_sync(db_path, game_id, player.id)
        if initial_sync is not None:
            await ws_manager.send_event(websocket, initial_sync)

        while True:
            raw_data = await websocket.receive_json()
            try:
                event = _ws_client_event_adapter.validate_python(raw_data)
            except ValidationError:
                await ws_manager.send_error(
                    websocket, "invalid_event", "Unbekanntes oder ungültiges Client-Event."
                )
                continue

            if event.type == "ping":
                continue
            if event.type == "request_sync":
                fresh_sync = await _build_private_state_sync(db_path, game_id, player.id)
                if fresh_sync is not None:
                    await ws_manager.send_event(websocket, fresh_sync)
    except WebSocketDisconnect:
        pass
    except Exception as exc:  # noqa: BLE001 — avoid unhandled task traces on abrupt socket errors
        logger.debug("WebSocket error for game %s: %s", game_id, type(exc).__name__)
    finally:
        ws_manager.disconnect(game_id, websocket)
