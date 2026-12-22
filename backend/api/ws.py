"""WebSocket connection manager with per-player private state sync."""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import WebSocket, status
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

MAX_CONNECTIONS_PER_PLAYER = 4
WS_SEND_TIMEOUT_SECONDS = 5.0
WS_CLOSE_TIMEOUT_SECONDS = 2.0


async def _close_socket_safe(
    websocket: WebSocket,
    *,
    code: int,
    reason: str = "",
) -> None:
    """Close a WebSocket with a bounded timeout so dead TCP sockets cannot stall callers."""
    try:
        await asyncio.wait_for(
            websocket.close(code=code, reason=reason),
            timeout=WS_CLOSE_TIMEOUT_SECONDS,
        )
    except Exception:  # noqa: BLE001 — half-open/dead TCP sockets must never stall callers
        pass


async def _send_json_safe(websocket: WebSocket, payload: dict[str, Any]) -> bool:
    """Send a JSON payload with a bounded timeout. Returns False on failure or timeout."""
    try:
        await asyncio.wait_for(
            websocket.send_json(payload),
            timeout=WS_SEND_TIMEOUT_SECONDS,
        )
        return True
    except Exception as exc:  # noqa: BLE001 — dead/hanging client sockets must not break others
        logger.debug("WebSocket send failed: %s", type(exc).__name__)
        return False


def extract_ws_token(websocket: WebSocket) -> str | None:
    """Extract a player token from HTTP auth headers only (Bearer or X-Player-Token)."""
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

    async def register(self, game_id: str, player_id: str, websocket: WebSocket) -> None:
        """Register an already-accepted, authenticated socket and enforce per-player limits."""
        self._games[game_id].append((player_id, websocket))
        player_sockets = [ws for pid, ws in self._games[game_id] if pid == player_id]
        if len(player_sockets) > MAX_CONNECTIONS_PER_PLAYER:
            evicted = player_sockets[:-MAX_CONNECTIONS_PER_PLAYER]
            for ws in evicted:
                self.disconnect(game_id, ws)
            await asyncio.gather(
                *(
                    _close_socket_safe(
                        ws,
                        code=status.WS_1008_POLICY_VIOLATION,
                        reason="Connection limit exceeded",
                    )
                    for ws in evicted
                )
            )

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
        return await _send_json_safe(websocket, event.model_dump(mode="json"))

    async def send_error(self, websocket: WebSocket, code: str, message: str) -> None:
        """Send a structured ``error`` event to a single WebSocket client."""
        await self.send_event(websocket, WsErrorEvent(code=code, message=message))

    async def send_to_player(self, game_id: str, player_id: str, event: BaseModel) -> None:
        """Send an event in parallel to every active socket owned by ``player_id``."""
        targets = [ws for pid, ws in self._games.get(game_id, ()) if pid == player_id]
        if not targets:
            return
        payload = event.model_dump(mode="json")
        results = await asyncio.gather(*(_send_json_safe(ws, payload) for ws in targets))
        dead = [ws for ws, ok in zip(targets, results, strict=True) if not ok]
        if dead:
            for ws in dead:
                self.disconnect(game_id, ws)
            await asyncio.gather(
                *(_close_socket_safe(ws, code=status.WS_1001_GOING_AWAY) for ws in dead)
            )

    async def broadcast(
        self,
        game_id: str,
        event: BaseModel,
        *,
        exclude: WebSocket | None = None,
    ) -> None:
        """Broadcast a public event in parallel to all connected clients in ``game_id``."""
        targets = [
            ws
            for _, ws in self._games.get(game_id, ())
            if exclude is None or ws is not exclude
        ]
        if not targets:
            return
        payload = event.model_dump(mode="json")
        results = await asyncio.gather(*(_send_json_safe(ws, payload) for ws in targets))
        dead = [ws for ws, ok in zip(targets, results, strict=True) if not ok]
        if dead:
            for ws in dead:
                self.disconnect(game_id, ws)
            await asyncio.gather(
                *(_close_socket_safe(ws, code=status.WS_1001_GOING_AWAY) for ws in dead)
            )

    async def close_all(self) -> None:
        """Close all registered sockets with code 1001 and clear internal tracking state."""
        sockets = [ws for entries in self._games.values() for _, ws in entries]
        self._games.clear()
        if sockets:
            await asyncio.gather(
                *(
                    _close_socket_safe(
                        ws,
                        code=status.WS_1001_GOING_AWAY,
                        reason="Server shutdown",
                    )
                    for ws in sockets
                )
            )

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
