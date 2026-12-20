"""WebSocket connection manager with per-player private state sync."""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Awaitable, Callable

from fastapi import WebSocket
from pydantic import BaseModel

from backend.schemas.contracts import (
    PlayerInfo,
    PowerName,
    WsErrorEvent,
    WsOrdersUpdatedEvent,
    WsPhaseResolvedEvent,
    WsPlayerJoinedEvent,
    WsPlayerReadyChangedEvent,
)

logger = logging.getLogger(__name__)


def extract_ws_token(websocket: WebSocket) -> str | None:
    """Extract a player token from query param ``?token=...`` or auth headers."""
    token = websocket.query_params.get("token")
    if token and token.strip():
        return token.strip()

    auth_header = websocket.headers.get("authorization")
    if auth_header:
        parts = auth_header.strip().split(" ", 1)
        if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
            return parts[1].strip()

    header_token = websocket.headers.get("x-player-token")
    if header_token and header_token.strip():
        return header_token.strip()

    return None


class ConnectionManager:
    """Tracks active WebSocket connections grouped by ``game_id`` and ``player_id``."""

    def __init__(self) -> None:
        self._games: dict[str, list[tuple[str, WebSocket]]] = defaultdict(list)

    async def connect(self, game_id: str, player_id: str, websocket: WebSocket) -> None:
        """Accept and register an already-authenticated WebSocket connection."""
        await websocket.accept()
        self._games[game_id].append((player_id, websocket))

    def disconnect(self, game_id: str, websocket: WebSocket) -> str | None:
        """Remove a WebSocket connection and return its ``player_id`` if registered."""
        entries = self._games.get(game_id)
        if not entries:
            return None
        removed_player_id: str | None = None
        remaining: list[tuple[str, WebSocket]] = []
        for pid, ws in entries:
            if ws is websocket:
                removed_player_id = pid
            else:
                remaining.append((pid, ws))
        if remaining:
            self._games[game_id] = remaining
        else:
            self._games.pop(game_id, None)
        return removed_player_id

    def connected_player_ids(self, game_id: str) -> set[str]:
        """Return the set of player IDs with at least one open connection."""
        return {pid for pid, _ in self._games.get(game_id, ())}

    def is_player_connected(self, game_id: str, player_id: str) -> bool:
        """Return True if ``player_id`` currently has an open socket for ``game_id``."""
        return any(pid == player_id for pid, _ in self._games.get(game_id, ()))

    async def send_event(self, websocket: WebSocket, event: BaseModel) -> bool:
        """Send a serialized Pydantic event to a single socket. Returns False on failure."""
        try:
            await websocket.send_json(event.model_dump(mode="json"))
            return True
        except Exception as exc:  # noqa: BLE001 — dead client sockets must not break others
            logger.debug("WebSocket send failed: %s", type(exc).__name__)
            return False

    async def send_error(self, websocket: WebSocket, code: str, message: str) -> None:
        """Send a structured ``error`` event to a single WebSocket client."""
        await self.send_event(websocket, WsErrorEvent(code=code, message=message))

    async def send_to_player(self, game_id: str, player_id: str, event: BaseModel) -> None:
        """Send an event to every active socket owned by ``player_id`` in ``game_id``."""
        entries = list(self._games.get(game_id, ()))
        if not entries:
            return
        payload = event.model_dump(mode="json")
        dead: list[WebSocket] = []
        for pid, ws in entries:
            if pid != player_id:
                continue
            try:
                await ws.send_json(payload)
            except Exception:  # noqa: BLE001
                dead.append(ws)
        for ws in dead:
            self.disconnect(game_id, ws)

    async def broadcast(
        self,
        game_id: str,
        event: BaseModel,
        *,
        exclude: WebSocket | None = None,
    ) -> None:
        """Broadcast a public event to all connected clients in ``game_id``."""
        entries = list(self._games.get(game_id, ()))
        if not entries:
            return
        payload = event.model_dump(mode="json")
        dead: list[WebSocket] = []
        for _, ws in entries:
            if exclude is not None and ws is exclude:
                continue
            try:
                await ws.send_json(payload)
            except Exception:  # noqa: BLE001
                dead.append(ws)
        for ws in dead:
            self.disconnect(game_id, ws)

    async def send_per_player(
        self,
        game_id: str,
        builder: Callable[[str], Awaitable[BaseModel | None]],
    ) -> None:
        """Send an individualized event (e.g. private ``state_sync``) per player ID."""
        player_ids = list(self.connected_player_ids(game_id))
        for player_id in player_ids:
            event = await builder(player_id)
            if event is not None:
                await self.send_to_player(game_id, player_id, event)

    async def broadcast_player_joined(self, game_id: str, player: PlayerInfo) -> None:
        await self.broadcast(game_id, WsPlayerJoinedEvent(player=player))

    async def broadcast_player_ready_changed(
        self, game_id: str, player_id: str, is_ready: bool
    ) -> None:
        await self.broadcast(
            game_id,
            WsPlayerReadyChangedEvent(player_id=player_id, is_ready=is_ready),
        )

    async def broadcast_orders_updated(
        self, game_id: str, power: PowerName, order_count: int, is_ready: bool
    ) -> None:
        """Broadcast order count update WITHOUT leaking order strings."""
        await self.broadcast(
            game_id,
            WsOrdersUpdatedEvent(
                power=power,
                order_count=order_count,
                is_ready=is_ready,
            ),
        )

    async def broadcast_phase_resolved(
        self, game_id: str, event: WsPhaseResolvedEvent
    ) -> None:
        await self.broadcast(game_id, event)


ws_manager = ConnectionManager()
