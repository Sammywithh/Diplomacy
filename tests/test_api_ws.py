"""Integration tests for REST API, WebSockets, and SQLite repository."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from contextlib import ExitStack
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from backend.api import routes as api_routes
from backend.api.ws import MAX_CONNECTIONS_PER_PLAYER, ws_manager
from backend.config import DEFAULT_CORS_ORIGINS, Settings
from backend.db import database, models
from backend.engine.adjudicator import new_game_state
from backend.main import create_app


def _make_app(tmp_path: Path, *, frontend_dist: Path | None = None) -> tuple[Any, Path]:
    db_path = tmp_path / "test_diplomacy.db"
    dist_dir = frontend_dist if frontend_dist is not None else (tmp_path / "no_dist")
    cfg = Settings(
        host="127.0.0.1",
        port=8000,
        db_path=db_path,
        frontend_dist_dir=dist_dir,
    )
    return create_app(cfg), db_path


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _create_and_start_2p_game(client: TestClient) -> dict[str, Any]:
    create_payload: dict[str, Any] = {"host_name": "Alice", "player_count": 2}
    r_create = client.post("/api/games", json=create_payload)
    assert r_create.status_code == 201, r_create.text
    host = r_create.json()

    r_join = client.post(
        "/api/games/join",
        json={"player_name": "Bob", "join_code": host["join_code"].lower()},
    )
    assert r_join.status_code == 200, r_join.text
    guest = r_join.json()

    r_start = client.post(
        f"/api/games/{host['game_id']}/start",
        headers=_auth_header(host["player_token"]),
    )
    assert r_start.status_code == 200, r_start.text
    state = r_start.json()["state"]

    host_player = next(p for p in state["players"] if p["id"] == host["player_id"])
    guest_player = next(p for p in state["players"] if p["id"] == guest["player_id"])

    return {
        "game_id": host["game_id"],
        "join_code": host["join_code"],
        "host": host,
        "guest": guest,
        "host_powers": host_player["powers"],
        "guest_powers": guest_player["powers"],
        "state": state,
    }


def _pick_valid_move_order(legal_orders: dict[str, Any], power: str) -> str:
    unit_orders = legal_orders[power]["units"]
    for unit_info in unit_orders.values():
        if unit_info["moves"]:
            return unit_info["moves"][0]["order_str"]
        if unit_info["hold"]:
            return unit_info["hold"]
    raise AssertionError(f"No legal order found for {power}")


# ---------------------------------------------------------------------------
# Lobby, Auth, Token Hashing & Start
# ---------------------------------------------------------------------------


def test_lobby_lifecycle_and_token_hashing(tmp_path: Path) -> None:
    app, db_path = _make_app(tmp_path)
    with TestClient(app) as client:
        # Health check
        assert client.get("/api/health").json() == {"status": "ok"}

        # Empty host name rejected
        assert (
            client.post("/api/games", json={"host_name": "   ", "player_count": 2}).status_code
            == 400
        )

        # Valid lobby creation
        r_create = client.post("/api/games", json={"host_name": "Alice", "player_count": 2})
        assert r_create.status_code == 201
        created = r_create.json()
        game_id = created["game_id"]
        join_code = created["join_code"]
        host_token = created["player_token"]
        assert created["state"]["status"] == "LOBBY"

        # Plaintext token must NEVER be stored in SQLite (only SHA-256 hash)
        conn = sqlite3.connect(db_path)
        try:
            stored_hash = conn.execute(
                "SELECT token_hash FROM players WHERE id = ?",
                (created["player_id"],),
            ).fetchone()[0]
        finally:
            conn.close()
        assert stored_hash != host_token
        assert stored_hash == models.hash_token(host_token)
        assert len(stored_hash) == 64

        # Host cannot start before lobby is full
        r_early_start = client.post(
            f"/api/games/{game_id}/start",
            headers=_auth_header(host_token),
        )
        assert r_early_start.status_code == 400

        # Wrong join code -> 404
        r_wrong_code = client.post(
            "/api/games/join",
            json={"player_name": "Bob", "join_code": "ZZZZZZ"},
        )
        assert r_wrong_code.status_code == 404

        # Duplicate name -> 409
        r_dup = client.post(
            "/api/games/join",
            json={"player_name": "Alice", "join_code": join_code},
        )
        assert r_dup.status_code == 409

        # Valid join (case-insensitive join code)
        r_join = client.post(
            "/api/games/join",
            json={"player_name": "Bob", "join_code": join_code.lower()},
        )
        assert r_join.status_code == 200
        guest = r_join.json()

        # Full lobby -> 409
        r_full = client.post(
            "/api/games/join",
            json={"player_name": "Charlie", "join_code": join_code},
        )
        assert r_full.status_code == 409

        # Non-host cannot start -> 403
        r_non_host_start = client.post(
            f"/api/games/{game_id}/start",
            headers=_auth_header(guest["player_token"]),
        )
        assert r_non_host_start.status_code == 403

        # Missing/invalid token -> 401
        assert client.post(f"/api/games/{game_id}/start").status_code == 401
        assert (
            client.post(
                f"/api/games/{game_id}/start",
                headers=_auth_header("invalid-token"),
            ).status_code
            == 401
        )

        # Host starts game
        r_start = client.post(
            f"/api/games/{game_id}/start",
            headers=_auth_header(host_token),
        )
        assert r_start.status_code == 200
        state = r_start.json()["state"]
        assert state["status"] == "ACTIVE"
        assert state["phase"] == "S1901M"

        # All 7 powers are either assigned (no overlap) or marked civil_disorder
        assigned: list[str] = []
        for p in state["players"]:
            assert len(p["powers"]) >= 1
            assigned.extend(p["powers"])
        assert len(assigned) == len(set(assigned))
        cd_powers = [pw for pw, flag in state["civil_disorder"].items() if flag]
        assert set(assigned).isdisjoint(cd_powers)
        assert len(assigned) + len(cd_powers) == 7

        # Cannot start again -> 409
        assert (
            client.post(
                f"/api/games/{game_id}/start",
                headers=_auth_header(host_token),
            ).status_code
            == 409
        )


# ---------------------------------------------------------------------------
# Legal Orders, Presets, Validation & Strict Order Privacy
# ---------------------------------------------------------------------------


def test_legal_orders_presets_validation_and_privacy(tmp_path: Path) -> None:
    app, _ = _make_app(tmp_path)
    with TestClient(app) as client:
        game = _create_and_start_2p_game(client)
        game_id = game["game_id"]
        host_token = game["host"]["player_token"]
        guest_token = game["guest"]["player_token"]
        host_power = game["host_powers"][0]
        guest_power = game["guest_powers"][0]

        # Auth required for /sync and /legal-orders
        assert client.get(f"/api/games/{game_id}/sync").status_code == 401
        assert client.get(f"/api/games/{game_id}/legal-orders").status_code == 401

        # X-Player-Token header works as well as Bearer
        r_legal_host = client.get(
            f"/api/games/{game_id}/legal-orders",
            headers={"X-Player-Token": host_token},
        )
        assert r_legal_host.status_code == 200
        host_legal = r_legal_host.json()
        assert set(host_legal.keys()) == set(game["host_powers"])

        # Presets endpoint returns validated templates for player's power
        r_presets = client.get(
            f"/api/games/{game_id}/presets",
            params={"power": host_power.lower()},
        )
        assert r_presets.status_code == 200
        presets = r_presets.json()["presets"]
        assert len(presets) >= 1
        assert all(p["power"] == host_power for p in presets)

        # Guest cannot submit orders for host's power
        secret_order = _pick_valid_move_order(host_legal, host_power)
        r_forbid = client.post(
            f"/api/games/{game_id}/orders",
            headers=_auth_header(guest_token),
            json={"power": host_power, "orders": [secret_order]},
        )
        assert r_forbid.status_code == 403

        # Host submits 1 valid + 1 invalid order
        r_submit = client.post(
            f"/api/games/{game_id}/orders",
            headers=_auth_header(host_token),
            json={"power": host_power, "orders": [secret_order, "A ZZZ - YYY"], "ready": True},
        )
        assert r_submit.status_code == 200
        body = r_submit.json()
        assert body["accepted"] == [secret_order]
        assert len(body["rejected"]) == 1
        # ready=True must NOT take effect when orders were rejected
        assert body["is_ready"] is False

        # Host submits all-invalid batch -> previous valid order must remain preserved
        r_bad_only = client.post(
            f"/api/games/{game_id}/orders",
            headers=_auth_header(host_token),
            json={"power": host_power, "orders": ["NOT AN ORDER"]},
        )
        assert r_bad_only.status_code == 200
        assert r_bad_only.json()["accepted"] == []
        assert len(r_bad_only.json()["rejected"]) == 1

        # Host sees own secret order in /sync
        r_host_sync = client.get(
            f"/api/games/{game_id}/sync",
            headers=_auth_header(host_token),
        )
        assert r_host_sync.status_code == 200
        assert secret_order in r_host_sync.json()["submitted_orders"][host_power]

        # PRIVACY: Guest must NEVER see host's order in /sync, public state, or /turns
        r_guest_sync = client.get(
            f"/api/games/{game_id}/sync",
            headers=_auth_header(guest_token),
        )
        assert r_guest_sync.status_code == 200
        guest_sync_json = r_guest_sync.json()
        assert host_power not in guest_sync_json["submitted_orders"]
        assert secret_order not in str(guest_sync_json)

        r_public = client.get(f"/api/games/{game_id}")
        assert r_public.status_code == 200
        assert secret_order not in str(r_public.json())

        # Unresolved turn 0 must NOT be exposed in replay endpoints
        assert client.get(f"/api/games/{game_id}/turns").json() == []
        assert client.get(f"/api/games/{game_id}/turns/0").status_code == 404

        # Guest submitting empty order list clears cleanly
        r_clear = client.post(
            f"/api/games/{game_id}/orders",
            headers=_auth_header(guest_token),
            json={"power": guest_power, "orders": []},
        )
        assert r_clear.status_code == 200
        assert r_clear.json()["accepted"] == []
        assert r_clear.json()["rejected"] == []


# ---------------------------------------------------------------------------
# Multi-WAIVE Slot Persistence (DB Level)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_multiple_waive_orders_without_slot_collision(tmp_path: Path) -> None:
    db_path = tmp_path / "waive.db"
    await database.init_db(db_path)

    game, _, _ = await models.create_game_with_host(
        db_path,
        host_name="Alice",
        player_count=2,
        current_phase="W1901A",
        state={"name": "W1901A"},
    )
    items = [
        models.OrderWriteItem(order_slot="WAIVE:0", unit_loc=None, order_str="WAIVE"),
        models.OrderWriteItem(order_slot="WAIVE:1", unit_loc=None, order_str="WAIVE"),
        models.OrderWriteItem(order_slot="WAIVE:2", unit_loc=None, order_str="WAIVE"),
    ]
    saved = await models.replace_power_orders(
        db_path,
        game_id=game.id,
        turn_number=2,
        phase="W1901A",
        power="FRANCE",
        orders=items,
    )
    assert len(saved) == 3
    assert [r.order_slot for r in saved] == ["WAIVE:0", "WAIVE:1", "WAIVE:2"]
    assert all(r.order_str == "WAIVE" for r in saved)

    orders_map = await models.get_submitted_orders_map(
        db_path, game_id=game.id, turn_number=2, powers=["FRANCE"]
    )
    assert orders_map == {"FRANCE": ["WAIVE", "WAIVE", "WAIVE"]}


# ---------------------------------------------------------------------------
# WebSocket Events, Privacy & Phase Resolution / Replay
# ---------------------------------------------------------------------------


def test_websocket_events_privacy_and_replay(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(api_routes, "WS_AUTH_TIMEOUT_SECONDS", 0.15)
    app, _ = _make_app(tmp_path)
    with TestClient(app) as client:
        # Create lobby and connect host WS BEFORE guest joins
        r_create = client.post("/api/games", json={"host_name": "Alice", "player_count": 2})
        host = r_create.json()
        game_id = host["game_id"]

        # Missing auth frame / invalid token rejected on WS with 1008
        with client.websocket_connect(f"/ws/games/{game_id}") as ws_no_auth:
            with pytest.raises(WebSocketDisconnect) as exc_info:
                ws_no_auth.receive_json()
            assert exc_info.value.code == 1008
        with client.websocket_connect(f"/ws/games/{game_id}") as ws_bad:
            ws_bad.send_json({"type": "auth", "token": "bad"})
            with pytest.raises(WebSocketDisconnect) as exc_info:
                ws_bad.receive_json()
            assert exc_info.value.code == 1008

        with client.websocket_connect(f"/ws/games/{game_id}") as ws_host:
            ws_host.send_json({"type": "auth", "token": host["player_token"]})
            initial = ws_host.receive_json()
            assert initial["type"] == "state_sync"
            assert initial["state"]["status"] == "LOBBY"

            # ping & invalid event handling
            ws_host.send_json({"type": "ping"})
            ws_host.send_json({"type": "unknown_garbage"})
            err = ws_host.receive_json()
            assert err["type"] == "error"

            # Bob joins -> Alice receives player_joined
            r_join = client.post(
                "/api/games/join",
                json={"player_name": "Bob", "join_code": host["join_code"]},
            )
            guest = r_join.json()
            joined_evt = ws_host.receive_json()
            assert joined_evt["type"] == "player_joined"
            assert joined_evt["player"]["name"] == "Bob"

            with client.websocket_connect(f"/ws/games/{game_id}") as ws_guest:
                ws_guest.send_json({"type": "auth", "token": guest["player_token"]})
                guest_initial = ws_guest.receive_json()
                assert guest_initial["type"] == "state_sync"

                # Start game -> both receive individualized state_sync
                r_start = client.post(
                    f"/api/games/{game_id}/start",
                    headers=_auth_header(host["player_token"]),
                )
                assert r_start.status_code == 200
                host_sync = ws_host.receive_json()
                guest_sync = ws_guest.receive_json()
                assert host_sync["type"] == "state_sync"
                assert guest_sync["type"] == "state_sync"
                assert host_sync["state"]["status"] == "ACTIVE"
                host_power = list(host_sync["legal_orders"].keys())[0]
                secret_order = _pick_valid_move_order(host_sync["legal_orders"], host_power)

                # Host submits secret order -> guest receives orders_updated WITHOUT order string
                r_order = client.post(
                    f"/api/games/{game_id}/orders",
                    headers=_auth_header(host["player_token"]),
                    json={"power": host_power, "orders": [secret_order]},
                )
                assert r_order.status_code == 200
                assert r_order.json()["accepted"] == [secret_order]

                host_upd = ws_host.receive_json()
                guest_upd = ws_guest.receive_json()
                assert host_upd["type"] == "orders_updated"
                assert guest_upd == {
                    "type": "orders_updated",
                    "power": host_power,
                    "order_count": 1,
                    "is_ready": False,
                }
                assert secret_order not in str(guest_upd)

                # request_sync does NOT leak Alice's order to Bob
                ws_guest.send_json({"type": "request_sync"})
                guest_resync = ws_guest.receive_json()
                assert guest_resync["type"] == "state_sync"
                assert secret_order not in str(guest_resync)

                # Alice toggles ready
                r_ready_a = client.post(
                    f"/api/games/{game_id}/ready",
                    headers=_auth_header(host["player_token"]),
                )
                assert r_ready_a.status_code == 200
                assert r_ready_a.json()["is_ready"] is True
                assert r_ready_a.json()["phase_resolved"] is False
                assert ws_host.receive_json()["type"] == "player_ready_changed"
                assert ws_guest.receive_json()["type"] == "player_ready_changed"

                # Bob readies -> triggers phase resolution!
                r_ready_b = client.post(
                    f"/api/games/{game_id}/ready",
                    headers=_auth_header(guest["player_token"]),
                    json={"is_ready": True},
                )
                assert r_ready_b.status_code == 200
                assert r_ready_b.json()["phase_resolved"] is True
                assert r_ready_b.json()["is_ready"] is False
                assert r_ready_b.json()["state"]["phase"] == "F1901M"
                assert r_ready_b.json()["state"]["turn_number"] == 1

                # Both receive player_ready_changed, phase_resolved, and fresh state_sync
                assert ws_host.receive_json()["type"] == "player_ready_changed"
                host_resolved = ws_host.receive_json()
                assert host_resolved["type"] == "phase_resolved"
                assert host_resolved["previous_phase"] == "S1901M"
                assert host_resolved["new_phase"] == "F1901M"
                assert host_resolved["turn_number"] == 1
                host_next_sync = ws_host.receive_json()
                assert host_next_sync["type"] == "state_sync"
                assert host_next_sync["state"]["phase"] == "F1901M"

                assert ws_guest.receive_json()["type"] == "player_ready_changed"
                guest_resolved = ws_guest.receive_json()
                assert guest_resolved["type"] == "phase_resolved"
                assert ws_guest.receive_json()["type"] == "state_sync"

        # Replay endpoints now expose turn 0 (with full resolved orders) but NOT turn 1
        turns = client.get(f"/api/games/{game_id}/turns").json()
        assert len(turns) == 1
        assert turns[0]["turn_number"] == 0
        assert turns[0]["phase"] == "S1901M"

        r_replay = client.get(f"/api/games/{game_id}/turns/0")
        assert r_replay.status_code == 200
        replay = r_replay.json()
        assert replay["phase"] == "S1901M"
        assert replay["state_before"]["phase"] == "S1901M"
        assert replay["state_after"]["phase"] == "F1901M"
        assert secret_order in replay["orders"][host_power]

        assert client.get(f"/api/games/{game_id}/turns/1").status_code == 404


def test_ws_rejects_query_token_without_auth_frame(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(api_routes, "WS_AUTH_TIMEOUT_SECONDS", 0.15)
    app, _ = _make_app(tmp_path)
    with TestClient(app) as client:
        r_create = client.post("/api/games", json={"host_name": "Alice", "player_count": 2})
        assert r_create.status_code == 201
        host = r_create.json()
        game_id = host["game_id"]

        # Valid token in query string MUST be ignored; without auth frame server closes with 1008.
        with client.websocket_connect(
            f"/ws/games/{game_id}?token={host['player_token']}"
        ) as ws:
            with pytest.raises(WebSocketDisconnect) as exc_info:
                ws.receive_json()
            assert exc_info.value.code == 1008


def test_ws_first_message_auth_and_header_fallback(tmp_path: Path) -> None:
    app, _ = _make_app(tmp_path)
    with TestClient(app) as client:
        r_create = client.post("/api/games", json={"host_name": "Alice", "player_count": 2})
        assert r_create.status_code == 201
        host = r_create.json()
        game_id = host["game_id"]
        host_token = host["player_token"]

        # 1. Valid first-message auth succeeds and receives state_sync immediately.
        with client.websocket_connect(f"/ws/games/{game_id}") as ws_first:
            ws_first.send_json({"type": "auth", "token": host_token})
            initial = ws_first.receive_json()
            assert initial["type"] == "state_sync"
            assert initial["state"]["game_id"] == game_id

            # request_sync throttling: second request within 1.0s is ignored.
            ws_first.send_json({"type": "request_sync"})
            ws_first.send_json({"type": "request_sync"})
            ws_first.send_json({"type": "unknown_marker"})
            assert ws_first.receive_json()["type"] == "state_sync"
            assert ws_first.receive_json()["type"] == "error"

        # 2. Header auth (Bearer) continues to work without an auth frame.
        with client.websocket_connect(
            f"/ws/games/{game_id}",
            headers=_auth_header(host_token),
        ) as ws_header:
            initial_hdr = ws_header.receive_json()
            assert initial_hdr["type"] == "state_sync"
            assert initial_hdr["state"]["game_id"] == game_id

        # 3. Wrong first event -> closed with 1008.
        with client.websocket_connect(f"/ws/games/{game_id}") as ws_wrong_evt:
            ws_wrong_evt.send_json({"type": "ping"})
            with pytest.raises(WebSocketDisconnect) as exc_info:
                ws_wrong_evt.receive_json()
            assert exc_info.value.code == 1008

        # 4. Well-formed but invalid token -> closed with 1008.
        with client.websocket_connect(f"/ws/games/{game_id}") as ws_invalid_tok:
            ws_invalid_tok.send_json({"type": "auth", "token": "x" * 32})
            with pytest.raises(WebSocketDisconnect) as exc_info:
                ws_invalid_tok.receive_json()
            assert exc_info.value.code == 1008

        # 5. Too-short token fails WsAuthEvent validation -> closed with 1008.
        with client.websocket_connect(f"/ws/games/{game_id}") as ws_short_tok:
            ws_short_tok.send_json({"type": "auth", "token": "short"})
            with pytest.raises(WebSocketDisconnect) as exc_info:
                ws_short_tok.receive_json()
            assert exc_info.value.code == 1008


def test_ws_connection_limit_evicts_oldest_socket(tmp_path: Path) -> None:
    app, _ = _make_app(tmp_path)
    with TestClient(app) as client:
        r_create = client.post("/api/games", json={"host_name": "Alice", "player_count": 2})
        assert r_create.status_code == 201
        host = r_create.json()
        game_id = host["game_id"]
        host_token = host["player_token"]

        with ExitStack() as stack:
            sockets = []
            for _ in range(MAX_CONNECTIONS_PER_PLAYER + 1):
                ws = stack.enter_context(client.websocket_connect(f"/ws/games/{game_id}"))
                ws.send_json({"type": "auth", "token": host_token})
                initial = ws.receive_json()
                assert initial["type"] == "state_sync"
                sockets.append(ws)

            # Exactly MAX_CONNECTIONS_PER_PLAYER sockets remain registered.
            assert len(ws_manager._games.get(game_id, ())) == MAX_CONNECTIONS_PER_PLAYER

            # Oldest socket must be closed with 1008.
            with pytest.raises(WebSocketDisconnect) as exc_info:
                sockets[0].receive_json()
            assert exc_info.value.code == 1008

            # Newer sockets stay active and receive broadcasts.
            r_join = client.post(
                "/api/games/join",
                json={"player_name": "Bob", "join_code": host["join_code"]},
            )
            assert r_join.status_code == 200
            for ws in sockets[1:]:
                evt = ws.receive_json()
                assert evt["type"] == "player_joined"
                assert evt["player"]["name"] == "Bob"


# ---------------------------------------------------------------------------
# Concurrent Ready Requests (Exactly-Once Phase Resolution)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_parallel_ready_requests_resolve_exactly_once(tmp_path: Path) -> None:
    app, db_path = _make_app(tmp_path)
    await database.init_db(db_path)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        r_create = await ac.post("/api/games", json={"host_name": "Alice", "player_count": 2})
        host = r_create.json()
        r_join = await ac.post(
            "/api/games/join",
            json={"player_name": "Bob", "join_code": host["join_code"]},
        )
        guest = r_join.json()
        game_id = host["game_id"]

        r_start = await ac.post(
            f"/api/games/{game_id}/start",
            headers=_auth_header(host["player_token"]),
        )
        assert r_start.status_code == 200

        # Mark Alice ready first
        r_a = await ac.post(
            f"/api/games/{game_id}/ready",
            headers=_auth_header(host["player_token"]),
            json={"is_ready": True},
        )
        assert r_a.status_code == 200
        assert r_a.json()["phase_resolved"] is False

        # Fire 5 concurrent ready requests for Bob!
        responses = await asyncio.gather(
            *[
                ac.post(
                    f"/api/games/{game_id}/ready",
                    headers=_auth_header(guest["player_token"]),
                    json={"is_ready": True},
                )
                for _ in range(5)
            ]
        )
        assert all(r.status_code == 200 for r in responses)
        resolved_count = sum(1 for r in responses if r.json()["phase_resolved"])
        assert resolved_count == 1

        # Verify turn_number advanced exactly once (0 -> 1)
        state = (await ac.get(f"/api/games/{game_id}")).json()
        assert state["turn_number"] == 1
        assert state["phase"] == "F1901M"

        turns = (await ac.get(f"/api/games/{game_id}/turns")).json()
        assert len(turns) == 1


# ---------------------------------------------------------------------------
# Schema Migration (v1 -> v2)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_init_db_migrates_legacy_discord_webhook_column_idempotently(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "legacy_v1.db"
    game_id = "legacy-game-0001"
    state_json = json.dumps(new_game_state())

    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE schema_migrations (
                version INTEGER PRIMARY KEY,
                applied_at TEXT NOT NULL
            );
            CREATE TABLE games (
                id TEXT PRIMARY KEY,
                join_code TEXT NOT NULL UNIQUE,
                status TEXT NOT NULL,
                player_count INTEGER NOT NULL,
                current_phase TEXT NOT NULL,
                turn_number INTEGER NOT NULL DEFAULT 0,
                discord_webhook_url TEXT,
                state_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        conn.execute(
            "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
            (1, "2026-01-01T00:00:00+00:00"),
        )
        conn.execute(
            """
            INSERT INTO games (
                id, join_code, status, player_count, current_phase,
                turn_number, discord_webhook_url, state_json,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                game_id,
                "LEG123",
                "LOBBY",
                7,
                "S1901M",
                0,
                "https://discord.com/api/webhooks/1/abc",
                state_json,
                "2026-01-01T00:00:00+00:00",
                "2026-01-01T00:00:00+00:00",
            ),
        )
        conn.commit()
    finally:
        conn.close()

    # First migration run
    await database.init_db(db_path)

    def _inspect_schema() -> tuple[set[str], set[int]]:
        inspect_conn = sqlite3.connect(db_path)
        try:
            cols = {row[1] for row in inspect_conn.execute("PRAGMA table_info(games)")}
            versions = {
                row[0] for row in inspect_conn.execute("SELECT version FROM schema_migrations")
            }
            return cols, versions
        finally:
            inspect_conn.close()

    cols, versions = _inspect_schema()
    assert "discord_webhook_url" not in cols
    assert {1, 2}.issubset(versions)

    game = await models.get_game(db_path, game_id)
    assert game is not None
    assert game.join_code == "LEG123"
    assert game.status == "LOBBY"
    assert game.player_count == 7
    assert game.current_phase == "S1901M"
    assert game.turn_number == 0

    # Second run must be idempotent
    await database.init_db(db_path)
    cols_after, versions_after = _inspect_schema()
    assert "discord_webhook_url" not in cols_after
    assert {1, 2}.issubset(versions_after)
    assert await models.get_game(db_path, game_id) == game


# ---------------------------------------------------------------------------
# SPA Static Serving & Path Traversal Protection
# ---------------------------------------------------------------------------


def test_spa_serving_and_path_traversal_protection(tmp_path: Path) -> None:
    dist_dir = tmp_path / "dist"
    assets_dir = dist_dir / "assets"
    assets_dir.mkdir(parents=True)
    (dist_dir / "index.html").write_text("<html><body>SPA_OK</body></html>", encoding="utf-8")
    (assets_dir / "bundle.js").write_text("console.log('ok');", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("TOP_SECRET", encoding="utf-8")

    app, _ = _make_app(tmp_path, frontend_dist=dist_dir)
    with TestClient(app) as client:
        r_root = client.get("/")
        assert r_root.status_code == 200
        assert "SPA_OK" in r_root.text

        r_route = client.get("/game/some-uuid")
        assert r_route.status_code == 200
        assert "SPA_OK" in r_route.text

        r_asset = client.get("/assets/bundle.js")
        assert r_asset.status_code == 200
        assert "console.log" in r_asset.text

        r_api_404 = client.get("/api/does-not-exist")
        assert r_api_404.status_code == 404

        r_trav = client.get("/%2e%2e/secret.txt")
        assert r_trav.status_code == 404
        assert "TOP_SECRET" not in r_trav.text

        from backend.main import _safe_resolve_under

        assert _safe_resolve_under(dist_dir, "../secret.txt") is None
        assert _safe_resolve_under(dist_dir, "assets/../../secret.txt") is None
        assert _safe_resolve_under(dist_dir, "assets/bundle.js") == (assets_dir / "bundle.js").resolve()


def test_sync_exposes_x_player_id_header(tmp_path: Path) -> None:
    app, _ = _make_app(tmp_path)
    with TestClient(app) as client:
        r_create = client.post(
            "/api/games",
            json={"host_name": "Alice", "player_count": 2},
        )
        assert r_create.status_code == 201
        host = r_create.json()
        game_id = host["game_id"]

        # LOBBY state
        r_sync_lobby = client.get(
            f"/api/games/{game_id}/sync",
            headers=_auth_header(host["player_token"]),
        )
        assert r_sync_lobby.status_code == 200
        assert r_sync_lobby.headers.get("X-Player-Id") == host["player_id"]

        # Join guest and start -> ACTIVE state
        r_join = client.post(
            "/api/games/join",
            json={"player_name": "Bob", "join_code": host["join_code"]},
        )
        assert r_join.status_code == 200
        guest = r_join.json()

        r_start = client.post(
            f"/api/games/{game_id}/start",
            headers=_auth_header(host["player_token"]),
        )
        assert r_start.status_code == 200

        r_sync_host = client.get(
            f"/api/games/{game_id}/sync",
            headers=_auth_header(host["player_token"]),
        )
        assert r_sync_host.status_code == 200
        assert r_sync_host.headers.get("X-Player-Id") == host["player_id"]

        r_sync_guest = client.get(
            f"/api/games/{game_id}/sync",
            headers=_auth_header(guest["player_token"]),
        )
        assert r_sync_guest.status_code == 200
        assert r_sync_guest.headers.get("X-Player-Id") == guest["player_id"]


# ---------------------------------------------------------------------------
# Security Hardening: Input Limits, Headers, CORS & Order Cleanup
# ---------------------------------------------------------------------------


_EXPECTED_CSP = (
    "default-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; font-src 'self' data:; "
    "connect-src 'self' ws: wss:; frame-ancestors 'none'"
)


def _assert_security_headers(headers: Any) -> None:
    assert headers.get("x-content-type-options") == "nosniff"
    assert headers.get("x-frame-options") == "DENY"
    assert headers.get("referrer-policy") == "no-referrer"
    assert headers.get("content-security-policy") == _EXPECTED_CSP


def test_pydantic_input_length_and_count_limits(tmp_path: Path) -> None:
    app, _ = _make_app(tmp_path)
    with TestClient(app) as client:
        # host_name > 32 chars -> 422
        assert (
            client.post(
                "/api/games", json={"host_name": "A" * 33, "player_count": 2}
            ).status_code
            == 422
        )

        # player_name > 32 chars -> 422
        assert (
            client.post(
                "/api/games/join", json={"player_name": "B" * 33, "join_code": "ABCDEF"}
            ).status_code
            == 422
        )

        # join_code shorter than 4 or longer than 12 chars -> 422
        assert (
            client.post(
                "/api/games/join", json={"player_name": "Bob", "join_code": "ABC"}
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/api/games/join", json={"player_name": "Bob", "join_code": "A" * 13}
            ).status_code
            == 422
        )

        game = _create_and_start_2p_game(client)
        game_id = game["game_id"]
        host_token = game["host"]["player_token"]
        host_power = game["host_powers"][0]

        # Single order string > 64 chars -> 422
        assert (
            client.post(
                f"/api/games/{game_id}/orders",
                headers=_auth_header(host_token),
                json={"power": host_power, "orders": ["A" * 65]},
            ).status_code
            == 422
        )

        # More than 64 orders in SubmitOrdersRequest -> 422
        assert (
            client.post(
                f"/api/games/{game_id}/orders",
                headers=_auth_header(host_token),
                json={"power": host_power, "orders": ["A PAR H"] * 65},
            ).status_code
            == 422
        )


def test_security_headers_and_spa_index_cache_control(tmp_path: Path) -> None:
    dist_dir = tmp_path / "dist"
    assets_dir = dist_dir / "assets"
    assets_dir.mkdir(parents=True)
    (dist_dir / "index.html").write_text("<html><body>SEC_SPA</body></html>", encoding="utf-8")
    (assets_dir / "app.js").write_text("console.log('sec');", encoding="utf-8")

    app, _ = _make_app(tmp_path, frontend_dist=dist_dir)
    with TestClient(app) as client:
        r_api = client.get("/api/health")
        assert r_api.status_code == 200
        _assert_security_headers(r_api.headers)

        r_root = client.get("/")
        assert r_root.status_code == 200
        _assert_security_headers(r_root.headers)
        assert r_root.headers.get("cache-control") == "no-cache"

        r_index = client.get("/index.html")
        assert r_index.status_code == 200
        _assert_security_headers(r_index.headers)
        assert r_index.headers.get("cache-control") == "no-cache"

        r_fallback = client.get("/game/some-game-id")
        assert r_fallback.status_code == 200
        _assert_security_headers(r_fallback.headers)
        assert r_fallback.headers.get("cache-control") == "no-cache"

        r_asset = client.get("/assets/app.js")
        assert r_asset.status_code == 200
        _assert_security_headers(r_asset.headers)
        assert r_asset.headers.get("cache-control") != "no-cache"


def test_cors_disabled_when_env_empty_and_defaults_when_unset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Unset env var falls back to DEFAULT_CORS_ORIGINS
    monkeypatch.delenv("DIPLOMACY_CORS_ORIGINS", raising=False)
    monkeypatch.setenv("DIPLOMACY_DB_PATH", str(tmp_path / "default_cors.db"))
    monkeypatch.setenv("DIPLOMACY_FRONTEND_DIST", str(tmp_path / "no_dist"))
    default_cfg = Settings.from_env()
    assert default_cfg.cors_origins == DEFAULT_CORS_ORIGINS

    with TestClient(create_app(default_cfg)) as default_client:
        r_default = default_client.get(
            "/api/health", headers={"Origin": DEFAULT_CORS_ORIGINS[0]}
        )
        assert r_default.status_code == 200
        assert r_default.headers.get("access-control-allow-origin") == DEFAULT_CORS_ORIGINS[0]

    # Explicit empty env var disables CORSMiddleware
    monkeypatch.setenv("DIPLOMACY_CORS_ORIGINS", "")
    monkeypatch.setenv("DIPLOMACY_DB_PATH", str(tmp_path / "empty_cors.db"))
    empty_cfg = Settings.from_env()
    assert empty_cfg.cors_origins == ()

    with TestClient(create_app(empty_cfg)) as empty_client:
        r_get = empty_client.get(
            "/api/health", headers={"Origin": DEFAULT_CORS_ORIGINS[0]}
        )
        assert r_get.status_code == 200
        assert "access-control-allow-origin" not in r_get.headers
        _assert_security_headers(r_get.headers)

        r_preflight = empty_client.options(
            "/api/health",
            headers={
                "Origin": DEFAULT_CORS_ORIGINS[0],
                "Access-Control-Request-Method": "GET",
            },
        )
        assert "access-control-allow-origin" not in r_preflight.headers


@pytest.mark.asyncio
async def test_commit_phase_resolution_cleans_resolved_turn_orders_only(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "orders_cleanup.db"
    await database.init_db(db_path)

    state_before = new_game_state()
    state_after = {**state_before, "name": "F1901M"}
    game, _, _ = await models.create_game_with_host(
        db_path,
        host_name="Alice",
        player_count=2,
        current_phase="S1901M",
        state=state_before,
    )

    await models.replace_power_orders(
        db_path,
        game_id=game.id,
        turn_number=0,
        phase="S1901M",
        power="FRANCE",
        orders=[models.OrderWriteItem(order_slot="PAR", unit_loc="PAR", order_str="A PAR - BUR")],
    )
    # Seed a next-turn order row to verify cleanup only targets resolved_turn_number.
    await models.replace_power_orders(
        db_path,
        game_id=game.id,
        turn_number=1,
        phase="F1901M",
        power="FRANCE",
        orders=[models.OrderWriteItem(order_slot="BUR", unit_loc="BUR", order_str="A BUR H")],
    )

    _, archived_turn = await models.commit_phase_resolution(
        db_path,
        game_id=game.id,
        resolved_turn_number=0,
        resolved_phase="S1901M",
        resolved_phase_type="M",
        state_before=state_before,
        state_after=state_after,
        resolved_orders={"FRANCE": ["A PAR - BUR"]},
        results={"FRANCE": ["A PAR - BUR: ok"]},
        new_status="ACTIVE",
        new_phase="F1901M",
        new_turn_number=1,
    )

    assert archived_turn.orders == {"FRANCE": ["A PAR - BUR"]}
    stored_turn = await models.get_turn(db_path, game.id, 0)
    assert stored_turn is not None
    assert stored_turn.orders == {"FRANCE": ["A PAR - BUR"]}

    conn = sqlite3.connect(db_path)
    try:
        turn0_count = conn.execute(
            "SELECT COUNT(*) FROM orders WHERE game_id = ? AND turn_number = 0",
            (game.id,),
        ).fetchone()[0]
        turn1_rows = conn.execute(
            "SELECT order_str FROM orders WHERE game_id = ? AND turn_number = 1",
            (game.id,),
        ).fetchall()
    finally:
        conn.close()

    assert turn0_count == 0
    assert [row[0] for row in turn1_rows] == ["A BUR H"]


# ---------------------------------------------------------------------------
# Coalition Victory (2p), Single-Power Victory (3p/4p), Elimination & Claim Victory
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_schema_v2_to_v3_migration_is_idempotent(tmp_path: Path) -> None:
    db_path = tmp_path / "v2.db"
    state_json = json.dumps(new_game_state())
    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE schema_migrations (
                version INTEGER PRIMARY KEY,
                applied_at TEXT NOT NULL
            );
            CREATE TABLE games (
                id TEXT PRIMARY KEY,
                join_code TEXT NOT NULL UNIQUE,
                status TEXT NOT NULL,
                player_count INTEGER NOT NULL,
                current_phase TEXT NOT NULL,
                turn_number INTEGER NOT NULL DEFAULT 0,
                state_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        conn.execute(
            "INSERT INTO schema_migrations (version, applied_at) VALUES (2, '2026-01-01T00:00:00+00:00')"
        )
        conn.execute(
            """
            INSERT INTO games (id, join_code, status, player_count, current_phase, turn_number, state_json, created_at, updated_at)
            VALUES ('g-v2', 'MIGV20', 'ACTIVE', 2, 'S1901M', 0, ?, '2026-01-01', '2026-01-01')
            """,
            (state_json,),
        )
        conn.commit()
    finally:
        conn.close()

    await database.init_db(db_path)
    await database.init_db(db_path)

    conn = sqlite3.connect(db_path)
    try:
        cols = {row[1] for row in conn.execute("PRAGMA table_info(games)")}
        versions = {row[0] for row in conn.execute("SELECT version FROM schema_migrations")}
    finally:
        conn.close()

    assert {"victory_reason", "winner_player_id", "winner_power", "draw_powers_json"}.issubset(cols)
    assert {2, 3}.issubset(versions)


def test_two_player_coalition_victory_and_18sc_does_not_end_early(tmp_path: Path) -> None:
    """In 2p mode, a single power at 18 SCs (<24 combined) continues; 24 combined ends as COALITION_CENTERS."""
    from backend.engine.adjudicator import DiplomacyEngine

    app, db_path = _make_app(tmp_path)
    with TestClient(app) as client:
        game = _create_and_start_2p_game(client)
        game_id = game["game_id"]
        host_id = game["host"]["player_id"]
        host_tok = game["host"]["player_token"]
        guest_tok = game["guest"]["player_token"]
        p0, p1, p2 = game["host_powers"][:3]
        opp0 = game["guest_powers"][0]

        # 1) One power reaches 18 SCs, combined = 18 (<24) -> MUST stay ACTIVE.
        sc_17 = [
            "LON", "EDI", "LVP", "BRE", "PAR", "MAR", "SPA", "POR",
            "BEL", "HOL", "DEN", "NWY", "SWE", "KIE", "BER", "MUN", "TUN",
        ]
        eng1 = DiplomacyEngine.create_custom_position(
            phase="F1905M",
            units={p0: ["A BUL"], opp0: ["A SMY"]},
            centers={p0: sc_17, opp0: ["SMY"]},
            victory_centers=24,
            clear_default_centers=True,
        )
        asyncio.run(
            models.update_game_state(
                db_path,
                game_id,
                status="ACTIVE",
                current_phase="F1905M",
                turn_number=10,
                state=eng1.export_state(),
            )
        )
        assert client.post(
            f"/api/games/{game_id}/orders",
            headers=_auth_header(host_tok),
            json={"power": p0, "orders": ["A BUL - SER"], "ready": True},
        ).status_code == 200
        r_res1 = client.post(
            f"/api/games/{game_id}/ready",
            headers=_auth_header(guest_tok),
            json={"is_ready": True},
        )
        assert r_res1.status_code == 200
        st1 = r_res1.json()["state"]
        assert len(st1["centers"][p0]) == 18
        assert st1["status"] == "ACTIVE"
        assert st1["victory_reason"] is None

        # 2) Combined centers across p0 + p1 + p2 reach 24 in Fall -> COMPLETED COALITION_CENTERS!
        sc_p0 = ["LON", "EDI", "LVP", "BRE", "PAR", "MAR", "SPA", "POR", "BEL", "HOL"]  # 10
        sc_p1 = ["DEN", "NWY", "SWE", "KIE", "BER", "MUN", "TUN", "ROM"]  # 8
        sc_p2 = ["NAP", "VEN", "TRI", "VIE", "BUD"]  # 5 -> total 23, moving into SER makes 24
        eng2 = DiplomacyEngine.create_custom_position(
            phase="F1906M",
            units={p0: ["A BUL"], opp0: ["A SMY"]},
            centers={p0: sc_p0, p1: sc_p1, p2: sc_p2, opp0: ["SMY"]},
            victory_centers=24,
            clear_default_centers=True,
        )
        asyncio.run(
            models.update_game_state(
                db_path,
                game_id,
                status="ACTIVE",
                current_phase="F1906M",
                turn_number=12,
                state=eng2.export_state(),
            )
        )
        assert client.post(
            f"/api/games/{game_id}/orders",
            headers=_auth_header(host_tok),
            json={"power": p0, "orders": ["A BUL - SER"], "ready": True},
        ).status_code == 200
        r_res2 = client.post(
            f"/api/games/{game_id}/ready",
            headers=_auth_header(guest_tok),
            json={"is_ready": True},
        )
        assert r_res2.status_code == 200
        st2 = r_res2.json()["state"]
        assert st2["status"] == "COMPLETED"
        assert st2["victory_reason"] == "COALITION_CENTERS"
        assert st2["winner_player_id"] == host_id
        assert st2["winner"] == p0

        # Persists across fresh reload
        reloaded = client.get(f"/api/games/{game_id}").json()
        assert reloaded["status"] == "COMPLETED"
        assert reloaded["victory_reason"] == "COALITION_CENTERS"
        assert reloaded["winner_player_id"] == host_id
        assert reloaded["winner"] == p0


def test_three_player_mode_keeps_single_power_18sc_rule(tmp_path: Path) -> None:
    """In 3p mode, combined >= 18 across two assigned powers must NOT win; single power 18 wins."""
    from backend.engine.adjudicator import DiplomacyEngine

    app, db_path = _make_app(tmp_path)
    with TestClient(app) as client:
        r_create = client.post("/api/games", json={"host_name": "P1", "player_count": 3})
        p1 = r_create.json()
        game_id = p1["game_id"]
        p2 = client.post("/api/games/join", json={"player_name": "P2", "join_code": p1["join_code"]}).json()
        p3 = client.post("/api/games/join", json={"player_name": "P3", "join_code": p1["join_code"]}).json()
        started = client.post(
            f"/api/games/{game_id}/start",
            headers=_auth_header(p1["player_token"]),
        ).json()["state"]

        players = {p["id"]: p for p in started["players"]}
        h_powers = players[p1["player_id"]]["powers"]
        o1 = players[p2["player_id"]]["powers"][0]
        o2 = players[p3["player_id"]]["powers"][0]

        eng = DiplomacyEngine.create_custom_position(
            phase="F1905M",
            units={h_powers[0]: ["A BUL"], o1: ["A SMY"], o2: ["A ANK"]},
            centers={
                h_powers[0]: ["LON", "EDI", "LVP", "BRE", "PAR", "MAR", "SPA", "POR", "BEL", "HOL"],  # 10 -> 11
                h_powers[1]: ["DEN", "NWY", "SWE", "KIE", "BER", "MUN", "TUN", "ROM", "NAP"],  # 9 -> combined 20
                o1: ["SMY"],
                o2: ["ANK"],
            },
            victory_centers=18,
            clear_default_centers=True,
        )
        asyncio.run(
            models.update_game_state(
                db_path,
                game_id,
                status="ACTIVE",
                current_phase="F1905M",
                turn_number=10,
                state=eng.export_state(),
            )
        )
        client.post(
            f"/api/games/{game_id}/orders",
            headers=_auth_header(p1["player_token"]),
            json={"power": h_powers[0], "orders": ["A BUL - SER"], "ready": True},
        )
        client.post(f"/api/games/{game_id}/ready", headers=_auth_header(p2["player_token"]), json={"is_ready": True})
        res = client.post(f"/api/games/{game_id}/ready", headers=_auth_header(p3["player_token"]), json={"is_ready": True})
        assert res.status_code == 200
        assert res.json()["state"]["status"] == "ACTIVE"
        assert res.json()["state"]["victory_reason"] is None


def test_claim_victory_elimination_cd_and_ready_skip(tmp_path: Path) -> None:
    """Sole remaining human player can claim victory even with CD powers alive, and skip eliminated ready checks."""
    from backend.engine.adjudicator import DiplomacyEngine

    app, db_path = _make_app(tmp_path)
    with TestClient(app) as client:
        game = _create_and_start_2p_game(client)
        game_id = game["game_id"]
        host_id = game["host"]["player_id"]
        host_tok = game["host"]["player_token"]
        guest_tok = game["guest"]["player_token"]
        host_p0 = game["host_powers"][0]
        guest_p0 = game["guest_powers"][0]
        cd_powers = [pw for pw, flag in game["state"]["civil_disorder"].items() if flag]

        # 1) While opponent still has a unit/SC -> claim-victory must return 409
        r_early = client.post(
            f"/api/games/{game_id}/claim-victory",
            headers=_auth_header(host_tok),
        )
        assert r_early.status_code == 409

        # 2) Eliminate opponent completely, keep Civil Disorder power alive with units/SCs
        units_map: dict[str, list[str]] = {host_p0: ["A PAR"]}
        centers_map: dict[str, list[str]] = {host_p0: ["PAR", "BRE", "MAR"]}
        for cd in cd_powers:
            units_map[cd] = ["A MOS"]
            centers_map[cd] = ["MOS", "WAR", "STP", "SEV"]
        eng = DiplomacyEngine.create_custom_position(
            phase="S1904M",
            units=units_map,
            centers=centers_map,
            civil_disorder=cd_powers,
            victory_centers=24,
            clear_default_centers=True,
        )
        asyncio.run(
            models.update_game_state(
                db_path,
                game_id,
                status="ACTIVE",
                current_phase="S1904M",
                turn_number=6,
                state=eng.export_state(),
            )
        )

        # Snapshot advertises can_claim_victory for host only
        pub = client.get(f"/api/games/{game_id}").json()
        assert pub["can_claim_victory"] is True
        assert pub["eligible_victory_player_id"] == host_id

        # Eliminated player gets 403 on claim-victory
        assert client.post(
            f"/api/games/{game_id}/claim-victory",
            headers=_auth_header(guest_tok),
        ).status_code == 403

        # Continuing to play: host hitting ready resolves immediately without guest!
        r_ready = client.post(
            f"/api/games/{game_id}/ready",
            headers=_auth_header(host_tok),
            json={"is_ready": True},
        )
        assert r_ready.status_code == 200
        assert r_ready.json()["phase_resolved"] is True
        assert r_ready.json()["state"]["phase"] == "F1904M"
        assert r_ready.json()["state"]["can_claim_victory"] is True

        # Now connect both WebSockets and claim victory
        with client.websocket_connect(f"/ws/games/{game_id}") as ws_host:
            ws_host.send_json({"type": "auth", "token": host_tok})
            assert ws_host.receive_json()["type"] == "state_sync"

            with client.websocket_connect(f"/ws/games/{game_id}") as ws_guest:
                ws_guest.send_json({"type": "auth", "token": guest_tok})
                assert ws_guest.receive_json()["type"] == "state_sync"

                r_claim = client.post(
                    f"/api/games/{game_id}/claim-victory",
                    headers=_auth_header(host_tok),
                )
                assert r_claim.status_code == 200
                claimed = r_claim.json()["state"]
                assert claimed["status"] == "COMPLETED"
                assert claimed["victory_reason"] == "OPPONENTS_ELIMINATED"
                assert claimed["winner_player_id"] == host_id
                assert claimed["winner"] == host_p0
                assert claimed["can_claim_victory"] is False

                host_evt = ws_host.receive_json()
                guest_evt = ws_guest.receive_json()
                assert host_evt["type"] == "state_sync"
                assert host_evt["state"]["status"] == "COMPLETED"
                assert guest_evt["type"] == "state_sync"
                assert guest_evt["state"]["victory_reason"] == "OPPONENTS_ELIMINATED"

        # Persists cleanly across fresh reload
        reloaded = client.get(f"/api/games/{game_id}").json()
        assert reloaded["status"] == "COMPLETED"
        assert reloaded["victory_reason"] == "OPPONENTS_ELIMINATED"
        assert reloaded["winner_player_id"] == host_id
        assert reloaded["winner"] == host_p0

        # Claiming again returns 409
        assert client.post(
            f"/api/games/{game_id}/claim-victory",
            headers=_auth_header(host_tok),
        ).status_code == 409
