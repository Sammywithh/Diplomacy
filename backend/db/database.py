"""SQLite WAL connection helper and idempotent schema initialization."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

import aiosqlite

SCHEMA_VERSION = 3

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS games (
    id TEXT PRIMARY KEY,
    join_code TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL,
    player_count INTEGER NOT NULL,
    current_phase TEXT NOT NULL,
    turn_number INTEGER NOT NULL DEFAULT 0,
    state_json TEXT NOT NULL,
    victory_reason TEXT,
    winner_player_id TEXT,
    winner_power TEXT,
    draw_powers_json TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS players (
    id TEXT PRIMARY KEY,
    game_id TEXT NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    token_hash TEXT NOT NULL,
    powers_json TEXT NOT NULL,
    is_host INTEGER NOT NULL DEFAULT 0,
    is_ready INTEGER NOT NULL DEFAULT 0,
    joined_at TEXT NOT NULL,
    UNIQUE(game_id, name)
);

CREATE TABLE IF NOT EXISTS turns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    game_id TEXT NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    turn_number INTEGER NOT NULL,
    phase TEXT NOT NULL,
    phase_type TEXT NOT NULL,
    state_before_json TEXT NOT NULL,
    state_after_json TEXT,
    orders_json TEXT NOT NULL DEFAULT '{}',
    results_json TEXT NOT NULL DEFAULT '{}',
    resolved_at TEXT,
    UNIQUE(game_id, turn_number)
);

CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    game_id TEXT NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    turn_number INTEGER NOT NULL,
    phase TEXT NOT NULL,
    power TEXT NOT NULL,
    order_slot TEXT NOT NULL,
    unit_loc TEXT,
    order_str TEXT NOT NULL,
    is_auto_hold INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL,
    UNIQUE(game_id, turn_number, power, order_slot)
);

CREATE INDEX IF NOT EXISTS idx_players_game_id
    ON players(game_id);

CREATE INDEX IF NOT EXISTS idx_turns_game_turn
    ON turns(game_id, turn_number);

CREATE INDEX IF NOT EXISTS idx_orders_game_phase_power
    ON orders(game_id, phase, power);

CREATE INDEX IF NOT EXISTS idx_orders_game_turn_power
    ON orders(game_id, turn_number, power);
"""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@asynccontextmanager
async def connect_db(db_path: str | Path) -> AsyncIterator[aiosqlite.Connection]:
    """Open an async SQLite connection configured with safe pragmas."""
    path_str = str(db_path)
    conn = await aiosqlite.connect(path_str)
    try:
        conn.row_factory = aiosqlite.Row
        await conn.execute("PRAGMA foreign_keys = ON;")
        await conn.execute("PRAGMA synchronous = NORMAL;")
        await conn.execute("PRAGMA busy_timeout = 5000;")
        yield conn
    finally:
        await conn.close()


async def init_db(db_path: str | Path) -> None:
    """Create database directories if needed and apply the schema idempotently."""
    path_str = str(db_path)
    if path_str != ":memory:":
        Path(path_str).parent.mkdir(parents=True, exist_ok=True)

    async with connect_db(path_str) as conn:
        await conn.execute("PRAGMA journal_mode = WAL;")
        await conn.executescript(SCHEMA_SQL)
        cursor = await conn.execute("PRAGMA table_info(games)")
        columns = {row["name"] for row in await cursor.fetchall()}
        if "discord_webhook_url" in columns:
            await conn.execute("ALTER TABLE games DROP COLUMN discord_webhook_url")
        now = _utc_now_iso()
        await conn.execute(
            "INSERT OR IGNORE INTO schema_migrations (version, applied_at) VALUES (?, ?)",
            (2, now),
        )
        for col in ("victory_reason", "winner_player_id", "winner_power", "draw_powers_json"):
            if col not in columns:
                await conn.execute(f"ALTER TABLE games ADD COLUMN {col} TEXT")
        await conn.execute(
            "INSERT OR IGNORE INTO schema_migrations (version, applied_at) VALUES (?, ?)",
            (SCHEMA_VERSION, now),
        )
        await conn.commit()
