"""Async SQLite repository functions built on ``backend.db.database``."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import aiosqlite

from backend.db.database import connect_db
from backend.schemas.contracts import (
    GameStatus,
    PhaseType,
    PowerName,
    TurnSummary,
    VictoryReason,
)


def utc_now_iso() -> str:
    """Return current UTC timestamp as an ISO-8601 string."""
    return datetime.now(timezone.utc).isoformat()


def generate_player_token() -> str:
    """Generate a cryptographically secure URL-safe player token."""
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """Hash a plaintext player token with SHA-256 (never store plaintext)."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def verify_token_hash(token: str, expected_hash: str) -> bool:
    """Constant-time verification of a plaintext token against its SHA-256 hash."""
    return hmac.compare_digest(hash_token(token), expected_hash)


_JOIN_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def generate_join_code(length: int = 6) -> str:
    """Generate an unambiguous uppercase lobby join code."""
    return "".join(secrets.choice(_JOIN_CODE_ALPHABET) for _ in range(length))


class DuplicatePlayerNameError(Exception):
    """Raised when a player name already exists in the same game."""


class DuplicateJoinCodeError(Exception):
    """Raised when a generated join code collides with an existing game."""


@dataclass(frozen=True)
class GameRecord:
    id: str
    join_code: str
    status: GameStatus
    player_count: int
    current_phase: str
    turn_number: int
    state: dict[str, Any]
    created_at: str
    updated_at: str
    victory_reason: VictoryReason | None = None
    winner_player_id: str | None = None
    winner_power: PowerName | None = None
    draw_powers: list[PowerName] = field(default_factory=list)


@dataclass(frozen=True)
class PlayerRecord:
    id: str
    game_id: str
    name: str
    token_hash: str
    powers: list[PowerName]
    is_host: bool
    is_ready: bool
    joined_at: str


@dataclass(frozen=True)
class OrderRecord:
    id: int
    game_id: str
    turn_number: int
    phase: str
    power: PowerName
    order_slot: str
    unit_loc: str | None
    order_str: str
    is_auto_hold: bool
    updated_at: str


@dataclass(frozen=True)
class TurnRecord:
    id: int
    game_id: str
    turn_number: int
    phase: str
    phase_type: PhaseType
    state_before: dict[str, Any]
    state_after: dict[str, Any] | None
    orders: dict[PowerName, list[str]]
    results: dict[str, list[str]]
    resolved_at: str | None


@dataclass(frozen=True)
class OrderWriteItem:
    order_slot: str
    unit_loc: str | None
    order_str: str
    is_auto_hold: bool = False


def _row_to_game(row: aiosqlite.Row) -> GameRecord:
    row_keys = set(row.keys())
    raw_draw = row["draw_powers_json"] if "draw_powers_json" in row_keys else None
    return GameRecord(
        id=str(row["id"]),
        join_code=str(row["join_code"]),
        status=row["status"],
        player_count=int(row["player_count"]),
        current_phase=str(row["current_phase"]),
        turn_number=int(row["turn_number"]),
        state=json.loads(row["state_json"]),
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
        victory_reason=row["victory_reason"] if "victory_reason" in row_keys else None,
        winner_player_id=row["winner_player_id"] if "winner_player_id" in row_keys else None,
        winner_power=row["winner_power"] if "winner_power" in row_keys else None,
        draw_powers=list(json.loads(raw_draw)) if raw_draw else [],
    )


def _row_to_player(row: aiosqlite.Row) -> PlayerRecord:
    return PlayerRecord(
        id=str(row["id"]),
        game_id=str(row["game_id"]),
        name=str(row["name"]),
        token_hash=str(row["token_hash"]),
        powers=list(json.loads(row["powers_json"])),
        is_host=bool(row["is_host"]),
        is_ready=bool(row["is_ready"]),
        joined_at=str(row["joined_at"]),
    )


def _row_to_order(row: aiosqlite.Row) -> OrderRecord:
    return OrderRecord(
        id=int(row["id"]),
        game_id=str(row["game_id"]),
        turn_number=int(row["turn_number"]),
        phase=str(row["phase"]),
        power=row["power"],
        order_slot=str(row["order_slot"]),
        unit_loc=row["unit_loc"],
        order_str=str(row["order_str"]),
        is_auto_hold=bool(row["is_auto_hold"]),
        updated_at=str(row["updated_at"]),
    )


def _row_to_turn(row: aiosqlite.Row) -> TurnRecord:
    state_after_raw = row["state_after_json"]
    return TurnRecord(
        id=int(row["id"]),
        game_id=str(row["game_id"]),
        turn_number=int(row["turn_number"]),
        phase=str(row["phase"]),
        phase_type=row["phase_type"],
        state_before=json.loads(row["state_before_json"]),
        state_after=json.loads(state_after_raw) if state_after_raw is not None else None,
        orders=json.loads(row["orders_json"]),
        results=json.loads(row["results_json"]),
        resolved_at=row["resolved_at"],
    )


# ---------------------------------------------------------------------------
# Games
# ---------------------------------------------------------------------------


async def create_game_with_host(
    db_path: str | Path,
    *,
    host_name: str,
    player_count: int,
    current_phase: str,
    state: dict[str, Any],
    join_code: str | None = None,
    game_id: str | None = None,
    host_player_id: str | None = None,
) -> tuple[GameRecord, PlayerRecord, str]:
    """Create a game lobby and its host player atomically.

    Returns ``(game, host_player, plaintext_host_token)``. Only the SHA-256
    hash of the token is persisted in SQLite.
    """
    now = utc_now_iso()
    gid = game_id or str(uuid.uuid4())
    pid = host_player_id or str(uuid.uuid4())
    plain_token = generate_player_token()
    token_hash = hash_token(plain_token)
    state_json = json.dumps(state)

    async with connect_db(db_path) as conn:
        for attempt in range(10):
            code = join_code.strip().upper() if join_code else generate_join_code()
            try:
                await conn.execute("BEGIN IMMEDIATE")
                await conn.execute(
                    """
                    INSERT INTO games (
                        id, join_code, status, player_count, current_phase,
                        turn_number, state_json,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        gid,
                        code,
                        "LOBBY",
                        player_count,
                        current_phase,
                        0,
                        state_json,
                        now,
                        now,
                    ),
                )
                await conn.execute(
                    """
                    INSERT INTO players (
                        id, game_id, name, token_hash, powers_json,
                        is_host, is_ready, joined_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        pid,
                        gid,
                        host_name,
                        token_hash,
                        json.dumps([]),
                        1,
                        0,
                        now,
                    ),
                )
                await conn.commit()
                break
            except aiosqlite.IntegrityError as exc:
                await conn.rollback()
                if join_code is not None or attempt == 9:
                    raise DuplicateJoinCodeError(f"Join code '{code}' already exists.") from exc
                continue

        game_row = await (
            await conn.execute("SELECT * FROM games WHERE id = ?", (gid,))
        ).fetchone()
        player_row = await (
            await conn.execute("SELECT * FROM players WHERE id = ?", (pid,))
        ).fetchone()
        assert game_row is not None and player_row is not None
        return _row_to_game(game_row), _row_to_player(player_row), plain_token


async def create_game(
    db_path: str | Path,
    *,
    player_count: int,
    current_phase: str,
    state: dict[str, Any],
    join_code: str | None = None,
    status: GameStatus = "LOBBY",
    turn_number: int = 0,
    game_id: str | None = None,
) -> GameRecord:
    """Create a game record directly."""
    now = utc_now_iso()
    gid = game_id or str(uuid.uuid4())
    state_json = json.dumps(state)

    async with connect_db(db_path) as conn:
        for attempt in range(10):
            code = join_code.strip().upper() if join_code else generate_join_code()
            try:
                await conn.execute(
                    """
                    INSERT INTO games (
                        id, join_code, status, player_count, current_phase,
                        turn_number, state_json,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        gid,
                        code,
                        status,
                        player_count,
                        current_phase,
                        turn_number,
                        state_json,
                        now,
                        now,
                    ),
                )
                await conn.commit()
                break
            except aiosqlite.IntegrityError as exc:
                await conn.rollback()
                if join_code is not None or attempt == 9:
                    raise DuplicateJoinCodeError(f"Join code '{code}' already exists.") from exc
                continue

        row = await (await conn.execute("SELECT * FROM games WHERE id = ?", (gid,))).fetchone()
        assert row is not None
        return _row_to_game(row)


async def get_game(db_path: str | Path, game_id: str) -> GameRecord | None:
    """Load a game by its UUID."""
    async with connect_db(db_path) as conn:
        row = await (
            await conn.execute("SELECT * FROM games WHERE id = ?", (game_id,))
        ).fetchone()
        return _row_to_game(row) if row is not None else None


async def get_game_by_join_code(db_path: str | Path, join_code: str) -> GameRecord | None:
    """Load a game by its case-insensitive join code."""
    normalized = join_code.strip().upper()
    async with connect_db(db_path) as conn:
        row = await (
            await conn.execute("SELECT * FROM games WHERE join_code = ?", (normalized,))
        ).fetchone()
        return _row_to_game(row) if row is not None else None


async def update_game_state(
    db_path: str | Path,
    game_id: str,
    *,
    status: GameStatus,
    current_phase: str,
    turn_number: int,
    state: dict[str, Any],
) -> GameRecord | None:
    """Update status, phase, turn number, and serialized engine state."""
    now = utc_now_iso()
    async with connect_db(db_path) as conn:
        cursor = await conn.execute(
            """
            UPDATE games
               SET status = ?,
                   current_phase = ?,
                   turn_number = ?,
                   state_json = ?,
                   updated_at = ?
             WHERE id = ?
            """,
            (status, current_phase, turn_number, json.dumps(state), now, game_id),
        )
        await conn.commit()
        if cursor.rowcount == 0:
            return None
        row = await (
            await conn.execute("SELECT * FROM games WHERE id = ?", (game_id,))
        ).fetchone()
        return _row_to_game(row) if row is not None else None


# ---------------------------------------------------------------------------
# Players
# ---------------------------------------------------------------------------


async def create_player(
    db_path: str | Path,
    *,
    game_id: str,
    name: str,
    powers: list[PowerName] | None = None,
    is_host: bool = False,
    is_ready: bool = False,
    player_id: str | None = None,
    plain_token: str | None = None,
) -> tuple[PlayerRecord, str]:
    """Insert a player and return ``(player, plaintext_token)``.

    Only the SHA-256 ``token_hash`` is stored in the database.
    """
    pid = player_id or str(uuid.uuid4())
    token = plain_token or generate_player_token()
    token_hash = hash_token(token)
    now = utc_now_iso()

    async with connect_db(db_path) as conn:
        try:
            await conn.execute(
                """
                INSERT INTO players (
                    id, game_id, name, token_hash, powers_json,
                    is_host, is_ready, joined_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    pid,
                    game_id,
                    name,
                    token_hash,
                    json.dumps(powers or []),
                    1 if is_host else 0,
                    1 if is_ready else 0,
                    now,
                ),
            )
            await conn.commit()
        except aiosqlite.IntegrityError as exc:
            await conn.rollback()
            raise DuplicatePlayerNameError(
                f"Player name '{name}' is already taken in this game."
            ) from exc

        row = await (
            await conn.execute("SELECT * FROM players WHERE id = ?", (pid,))
        ).fetchone()
        assert row is not None
        return _row_to_player(row), token


async def list_players(db_path: str | Path, game_id: str) -> list[PlayerRecord]:
    """List all players in a game ordered by join time."""
    async with connect_db(db_path) as conn:
        rows = await (
            await conn.execute(
                "SELECT * FROM players WHERE game_id = ? ORDER BY joined_at ASC, rowid ASC",
                (game_id,),
            )
        ).fetchall()
        return [_row_to_player(row) for row in rows]


async def get_player(db_path: str | Path, player_id: str) -> PlayerRecord | None:
    """Fetch a player by ID."""
    async with connect_db(db_path) as conn:
        row = await (
            await conn.execute("SELECT * FROM players WHERE id = ?", (player_id,))
        ).fetchone()
        return _row_to_player(row) if row is not None else None


async def verify_player_token(
    db_path: str | Path,
    game_id: str,
    plain_token: str,
) -> PlayerRecord | None:
    """Verify a plaintext token against stored SHA-256 hashes for ``game_id``."""
    if not plain_token:
        return None
    candidate_hash = hash_token(plain_token)
    async with connect_db(db_path) as conn:
        row = await (
            await conn.execute(
                "SELECT * FROM players WHERE game_id = ? AND token_hash = ?",
                (game_id, candidate_hash),
            )
        ).fetchone()
        if row is None:
            return None
        player = _row_to_player(row)
        if not hmac.compare_digest(candidate_hash, player.token_hash):
            return None
        return player


async def set_player_powers(
    db_path: str | Path,
    player_id: str,
    powers: list[PowerName],
) -> PlayerRecord | None:
    """Update the assigned powers for a single player."""
    async with connect_db(db_path) as conn:
        cursor = await conn.execute(
            "UPDATE players SET powers_json = ? WHERE id = ?",
            (json.dumps(powers), player_id),
        )
        await conn.commit()
        if cursor.rowcount == 0:
            return None
        row = await (
            await conn.execute("SELECT * FROM players WHERE id = ?", (player_id,))
        ).fetchone()
        return _row_to_player(row) if row is not None else None


async def set_player_ready(
    db_path: str | Path,
    player_id: str,
    is_ready: bool,
) -> PlayerRecord | None:
    """Set the ready flag for a single player."""
    async with connect_db(db_path) as conn:
        cursor = await conn.execute(
            "UPDATE players SET is_ready = ? WHERE id = ?",
            (1 if is_ready else 0, player_id),
        )
        await conn.commit()
        if cursor.rowcount == 0:
            return None
        row = await (
            await conn.execute("SELECT * FROM players WHERE id = ?", (player_id,))
        ).fetchone()
        return _row_to_player(row) if row is not None else None


async def reset_all_players_ready(db_path: str | Path, game_id: str) -> None:
    """Reset ``is_ready = 0`` for all players in a game."""
    async with connect_db(db_path) as conn:
        await conn.execute(
            "UPDATE players SET is_ready = 0 WHERE game_id = ?",
            (game_id,),
        )
        await conn.commit()


async def commit_game_start(
    db_path: str | Path,
    *,
    game_id: str,
    player_powers: dict[str, list[PowerName]],
    current_phase: str,
    state: dict[str, Any],
) -> GameRecord:
    """Atomically assign powers, reset ready flags, and move game to ACTIVE."""
    now = utc_now_iso()
    async with connect_db(db_path) as conn:
        await conn.execute("BEGIN IMMEDIATE")
        try:
            for player_id, powers in player_powers.items():
                await conn.execute(
                    "UPDATE players SET powers_json = ?, is_ready = 0 WHERE id = ? AND game_id = ?",
                    (json.dumps(powers), player_id, game_id),
                )
            await conn.execute(
                """
                UPDATE games
                   SET status = 'ACTIVE',
                       current_phase = ?,
                       turn_number = 0,
                       state_json = ?,
                       updated_at = ?
                 WHERE id = ?
                """,
                (current_phase, json.dumps(state), now, game_id),
            )
            await conn.commit()
        except Exception:
            await conn.rollback()
            raise

        row = await (
            await conn.execute("SELECT * FROM games WHERE id = ?", (game_id,))
        ).fetchone()
        assert row is not None
        return _row_to_game(row)


# ---------------------------------------------------------------------------
# Orders
# ---------------------------------------------------------------------------


async def replace_power_orders(
    db_path: str | Path,
    *,
    game_id: str,
    turn_number: int,
    phase: str,
    power: PowerName,
    orders: list[OrderWriteItem],
    ready: bool | None = None,
    player_id: str | None = None,
) -> list[OrderRecord]:
    """Atomically replace all submitted orders for ``(game_id, turn_number, power)``.

    Each order carries an explicit ``order_slot`` (e.g. unit location or
    ``WAIVE:0``, ``WAIVE:1``) so multiple ``WAIVE`` orders coexist cleanly.
    Optionally updates ``players.is_ready`` in the same transaction.
    """
    now = utc_now_iso()
    async with connect_db(db_path) as conn:
        await conn.execute("BEGIN IMMEDIATE")
        try:
            await conn.execute(
                """
                DELETE FROM orders
                 WHERE game_id = ? AND turn_number = ? AND power = ?
                """,
                (game_id, turn_number, power),
            )
            for item in orders:
                await conn.execute(
                    """
                    INSERT INTO orders (
                        game_id, turn_number, phase, power,
                        order_slot, unit_loc, order_str, is_auto_hold, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        game_id,
                        turn_number,
                        phase,
                        power,
                        item.order_slot,
                        item.unit_loc,
                        item.order_str,
                        1 if item.is_auto_hold else 0,
                        now,
                    ),
                )
            if ready is not None and player_id is not None:
                await conn.execute(
                    "UPDATE players SET is_ready = ? WHERE id = ? AND game_id = ?",
                    (1 if ready else 0, player_id, game_id),
                )
            await conn.commit()
        except Exception:
            await conn.rollback()
            raise

        rows = await (
            await conn.execute(
                """
                SELECT * FROM orders
                 WHERE game_id = ? AND turn_number = ? AND power = ?
                 ORDER BY order_slot ASC
                """,
                (game_id, turn_number, power),
            )
        ).fetchall()
        return [_row_to_order(row) for row in rows]


async def list_orders_for_turn(
    db_path: str | Path,
    *,
    game_id: str,
    turn_number: int,
    power: PowerName | None = None,
) -> list[OrderRecord]:
    """Fetch stored orders for a given turn (optionally filtered to one power)."""
    async with connect_db(db_path) as conn:
        if power is not None:
            rows = await (
                await conn.execute(
                    """
                    SELECT * FROM orders
                     WHERE game_id = ? AND turn_number = ? AND power = ?
                     ORDER BY order_slot ASC
                    """,
                    (game_id, turn_number, power),
                )
            ).fetchall()
        else:
            rows = await (
                await conn.execute(
                    """
                    SELECT * FROM orders
                     WHERE game_id = ? AND turn_number = ?
                     ORDER BY power ASC, order_slot ASC
                    """,
                    (game_id, turn_number),
                )
            ).fetchall()
        return [_row_to_order(row) for row in rows]


async def get_submitted_orders_map(
    db_path: str | Path,
    *,
    game_id: str,
    turn_number: int,
    powers: list[PowerName] | None = None,
) -> dict[PowerName, list[str]]:
    """Return ``{power: [order_str, ...]}`` filtered to ``powers`` if provided."""
    if powers is not None and not powers:
        return {}
    rows = await list_orders_for_turn(db_path, game_id=game_id, turn_number=turn_number)
    allowed = set(powers) if powers is not None else None
    grouped: dict[PowerName, list[str]] = {}
    if powers is not None:
        for p in powers:
            grouped[p] = []
    for rec in rows:
        if allowed is not None and rec.power not in allowed:
            continue
        grouped.setdefault(rec.power, []).append(rec.order_str)
    return grouped


# ---------------------------------------------------------------------------
# Turns & Atomic Phase Resolution
# ---------------------------------------------------------------------------


async def save_turn(
    db_path: str | Path,
    *,
    game_id: str,
    turn_number: int,
    phase: str,
    phase_type: PhaseType,
    state_before: dict[str, Any],
    state_after: dict[str, Any] | None,
    orders: dict[PowerName, list[str]],
    results: dict[str, list[str]],
    resolved_at: str | None = None,
) -> TurnRecord:
    """Insert or update a turn history record."""
    resolved_ts = resolved_at if resolved_at is not None else (utc_now_iso() if state_after is not None else None)
    async with connect_db(db_path) as conn:
        await conn.execute(
            """
            INSERT INTO turns (
                game_id, turn_number, phase, phase_type,
                state_before_json, state_after_json, orders_json, results_json, resolved_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(game_id, turn_number) DO UPDATE SET
                phase = excluded.phase,
                phase_type = excluded.phase_type,
                state_before_json = excluded.state_before_json,
                state_after_json = excluded.state_after_json,
                orders_json = excluded.orders_json,
                results_json = excluded.results_json,
                resolved_at = excluded.resolved_at
            """,
            (
                game_id,
                turn_number,
                phase,
                phase_type,
                json.dumps(state_before),
                json.dumps(state_after) if state_after is not None else None,
                json.dumps(orders),
                json.dumps(results),
                resolved_ts,
            ),
        )
        await conn.commit()
        row = await (
            await conn.execute(
                "SELECT * FROM turns WHERE game_id = ? AND turn_number = ?",
                (game_id, turn_number),
            )
        ).fetchone()
        assert row is not None
        return _row_to_turn(row)


async def list_turn_summaries(
    db_path: str | Path,
    game_id: str,
    *,
    resolved_only: bool = True,
) -> list[TurnSummary]:
    """List turn summaries for a game ordered by turn number."""
    query = (
        """
        SELECT turn_number, phase, phase_type, resolved_at
          FROM turns
         WHERE game_id = ? AND resolved_at IS NOT NULL
         ORDER BY turn_number ASC
        """
        if resolved_only
        else """
        SELECT turn_number, phase, phase_type, resolved_at
          FROM turns
         WHERE game_id = ?
         ORDER BY turn_number ASC
        """
    )
    async with connect_db(db_path) as conn:
        rows = await (await conn.execute(query, (game_id,))).fetchall()
        return [
            TurnSummary(
                turn_number=int(row["turn_number"]),
                phase=str(row["phase"]),
                phase_type=row["phase_type"],
                resolved_at=row["resolved_at"],
            )
            for row in rows
        ]


async def get_turn(
    db_path: str | Path,
    game_id: str,
    turn_number: int,
    *,
    resolved_only: bool = True,
) -> TurnRecord | None:
    """Load a single turn record. By default returns only resolved turns."""
    query = (
        """
        SELECT * FROM turns
         WHERE game_id = ? AND turn_number = ? AND resolved_at IS NOT NULL
        """
        if resolved_only
        else """
        SELECT * FROM turns
         WHERE game_id = ? AND turn_number = ?
        """
    )
    async with connect_db(db_path) as conn:
        row = await (await conn.execute(query, (game_id, turn_number))).fetchone()
        return _row_to_turn(row) if row is not None else None


async def commit_phase_resolution(
    db_path: str | Path,
    *,
    game_id: str,
    resolved_turn_number: int,
    resolved_phase: str,
    resolved_phase_type: PhaseType,
    state_before: dict[str, Any],
    state_after: dict[str, Any],
    resolved_orders: dict[PowerName, list[str]],
    results: dict[str, list[str]],
    new_status: GameStatus,
    new_phase: str,
    new_turn_number: int,
    victory_reason: VictoryReason | None = None,
    winner_player_id: str | None = None,
    winner_power: PowerName | None = None,
    draw_powers: list[PowerName] | None = None,
) -> tuple[GameRecord, TurnRecord]:
    """Atomically persist turn history, advance game state, reset ready flags, and delete archived orders.

    All four writes happen inside a single SQLite ``BEGIN IMMEDIATE`` transaction.
    """
    now = utc_now_iso()
    draw_powers_json = json.dumps(draw_powers) if draw_powers else None
    async with connect_db(db_path) as conn:
        await conn.execute("BEGIN IMMEDIATE")
        try:
            await conn.execute(
                """
                INSERT INTO turns (
                    game_id, turn_number, phase, phase_type,
                    state_before_json, state_after_json, orders_json, results_json, resolved_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(game_id, turn_number) DO UPDATE SET
                    phase = excluded.phase,
                    phase_type = excluded.phase_type,
                    state_before_json = excluded.state_before_json,
                    state_after_json = excluded.state_after_json,
                    orders_json = excluded.orders_json,
                    results_json = excluded.results_json,
                    resolved_at = excluded.resolved_at
                """,
                (
                    game_id,
                    resolved_turn_number,
                    resolved_phase,
                    resolved_phase_type,
                    json.dumps(state_before),
                    json.dumps(state_after),
                    json.dumps(resolved_orders),
                    json.dumps(results),
                    now,
                ),
            )
            await conn.execute(
                """
                UPDATE games
                   SET status = ?,
                       current_phase = ?,
                       turn_number = ?,
                       state_json = ?,
                       victory_reason = ?,
                       winner_player_id = ?,
                       winner_power = ?,
                       draw_powers_json = ?,
                       updated_at = ?
                 WHERE id = ?
                """,
                (
                    new_status,
                    new_phase,
                    new_turn_number,
                    json.dumps(state_after),
                    victory_reason,
                    winner_player_id,
                    winner_power,
                    draw_powers_json,
                    now,
                    game_id,
                ),
            )
            await conn.execute(
                "UPDATE players SET is_ready = 0 WHERE game_id = ?",
                (game_id,),
            )
            await conn.execute(
                "DELETE FROM orders WHERE game_id = ? AND turn_number = ?",
                (game_id, resolved_turn_number),
            )
            await conn.commit()
        except Exception:
            await conn.rollback()
            raise

        game_row = await (
            await conn.execute("SELECT * FROM games WHERE id = ?", (game_id,))
        ).fetchone()
        turn_row = await (
            await conn.execute(
                "SELECT * FROM turns WHERE game_id = ? AND turn_number = ?",
                (game_id, resolved_turn_number),
            )
        ).fetchone()
        assert game_row is not None and turn_row is not None
        return _row_to_game(game_row), _row_to_turn(turn_row)


async def commit_game_completion(
    db_path: str | Path,
    *,
    game_id: str,
    turn_number: int,
    state: dict[str, Any],
    victory_reason: VictoryReason,
    winner_player_id: str | None = None,
    winner_power: PowerName | None = None,
    draw_powers: list[PowerName] | None = None,
) -> GameRecord:
    """Atomically mark a game COMPLETED, persist outcome metadata, reset ready flags, and clear pending orders."""
    now = utc_now_iso()
    draw_powers_json = json.dumps(draw_powers) if draw_powers else None
    async with connect_db(db_path) as conn:
        await conn.execute("BEGIN IMMEDIATE")
        try:
            await conn.execute(
                """
                UPDATE games
                   SET status = 'COMPLETED',
                       current_phase = 'COMPLETED',
                       state_json = ?,
                       victory_reason = ?,
                       winner_player_id = ?,
                       winner_power = ?,
                       draw_powers_json = ?,
                       updated_at = ?
                 WHERE id = ?
                """,
                (
                    json.dumps(state),
                    victory_reason,
                    winner_player_id,
                    winner_power,
                    draw_powers_json,
                    now,
                    game_id,
                ),
            )
            await conn.execute(
                "UPDATE players SET is_ready = 0 WHERE game_id = ?",
                (game_id,),
            )
            await conn.execute(
                "DELETE FROM orders WHERE game_id = ? AND turn_number = ?",
                (game_id, turn_number),
            )
            await conn.commit()
        except Exception:
            await conn.rollback()
            raise

        game_row = await (
            await conn.execute("SELECT * FROM games WHERE id = ?", (game_id,))
        ).fetchone()
        assert game_row is not None
        return _row_to_game(game_row)
