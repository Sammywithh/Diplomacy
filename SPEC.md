# SPEC.md — Diplomacy Multiplayer Web App

## 1. Ziel & Scope
Self-hosted, rundenbasiertes Multiplayer-Computerspiel nach den offiziellen *Diplomacy*-Regeln (Edition 2000+).
- **Kommunikation:** Extern über Discord (kein In-Game-Chat). Optionaler Discord-Webhook pro Lobby für Phasen-Benachrichtigungen.
- **Deployment:** Single-Process-Anwendung. Läuft identisch lokal auf dem Rechner eines Spielers oder als Container/systemd-Service auf einem Server.
- **UI-Stil:** Funktional, dunkel/monochromatisch, hoher Kontrast, keine Emoji-Überladung.

## 2. Tech-Stack
- **Backend:** Python 3.12+, FastAPI, Uvicorn, Pydantic v2, WebSockets, SQLite (WAL-Modus via `aiosqlite` oder `sqlite3` mit Transaktionen).
- **Regel-Kern:** Python-Paket `diplomacy` gekapselt hinter einer eigenen Facade (`backend/engine/adjudicator.py`). Kein anderes Modul darf `diplomacy` direkt importieren.
- **Frontend:** React 19 + TypeScript + Vite (Build wird als `frontend/dist` direkt von FastAPI ausgeliefert).
- **Karte:** Interaktive Standardkarte aus `zond/godip` (`variants/classical/svg/map.svg`) als lokales Asset unter `frontend/src/assets/map.svg` inklusive gemeinsamem bidirektionalem ID-Mapping (`frontend/src/assets/map_mapping.json`) und automatisiertem Mapping-Test gegen die Python-Engine.

## 3. Ordnerstruktur
```text
diplomacy/
├── SPEC.md
├── pyproject.toml
├── Dockerfile
├── backend/
│   ├── main.py                  # FastAPI App, Static-Serving von frontend/dist, CLI-Start
│   ├── config.py                # Port, DB-Pfad, Host-Binding
│   ├── db/
│   │   ├── database.py          # SQLite WAL Init & Migrations
│   │   └── models.py            # DB-Zugriffe (games, players, turns, orders)
│   ├── engine/
│   │   ├── adjudicator.py       # Facade um `diplomacy` (Adjudication, Auto-Hold, Civil Disorder)
│   │   ├── map_mapping.py       # Lädt frontend/src/assets/map_mapping.json (kein `diplomacy`-Import)
│   │   ├── legal_orders.py      # Strukturierter Parser für `get_all_possible_orders()`
│   │   ├── presets.py           # Vorgefertigte Eröffnungs- & Befehls-Muster
│   │   └── player_modes.py      # Offizielle 2- bis 7-Spieler-Zuweisungen & Civil Disorder
│   ├── api/
│   │   ├── routes.py            # REST-Endpunkte (Lobby, Join, Orders, Templates, Replay)
│   │   ├── ws.py                # WebSocket Connection Manager pro Spiel
│   │   └── discord.py           # Optionaler Webhook-Versand (async, non-blocking)
│   └── schemas/
│       └── contracts.py         # Pydantic-Modelle (Single Source of Truth für API/WS)
├── frontend/
│   ├── package.json
│   ├── src/
│   │   ├── assets/
│   │   │   ├── map.svg          # Bereinigte godip-Karte
│   │   │   └── map_mapping.json # Gemeinsames bidirektionales Mapping (75 Provinzen + 6 Sonderküsten)
│   │   ├── types/contracts.ts   # 1:1 Mirror der Backend-Schemas
│   │   ├── api/client.ts        # REST + Auto-Reconnect WebSocket Client
│   │   ├── components/
│   │   │   ├── DiplomacyMap.tsx # SVG Pan/Zoom, Layer-Steuerung, Highlighting, Zugpfeile
│   │   │   ├── ActionMenu.tsx   # Kontext-Icons: Hold, Move, Support, Convoy
│   │   │   ├── OrderPanel.tsx   # Aktive Befehle, Auto-Hold-Status, Fertig-Toggle
│   │   │   ├── TemplateBar.tsx  # Vorgefertigte Muster + Text-Notation-Eingabe
│   │   │   ├── LobbyView.tsx    # Erstellung, Spieleranzahl, Join-Code, Discord-Webhook
│   │   │   └── ReplayBar.tsx    # Phasen-Historie (Read-Only Zeitreise)
│   │   └── state/useOrderBuilder.ts # Zustandsmaschine für 1-Klick- & 2-Klick-Befehle
└── tests/
    ├── test_map_svg_mapping.py  # Prüft alle 75 Provinzen + 6 Küsten-IDs zwischen SVG & Engine
    ├── test_player_modes.py     # Prüft 2–7 Spieler-Logik, Random-Shuffle & Civil Disorder
    ├── test_api_ws.py           # Integrationstests für Lobby, Zugabgabe, Phasenwechsel
    └── datc/                    # TDD-Testsuite nach DATC (Sections 6.A bis 6.J)
        ├── conftest.py
        ├── test_6a_basic.py
        ├── test_6b_coastal.py
        ├── test_6c_circular.py
        ├── test_6d_supports.py
        ├── test_6e_head_to_head.py
        ├── test_6f_convoys.py
        ├── test_6g_convoy_adjacent.py
        ├── test_6h_retreats.py
        └── test_6i_6j_builds_disorder.py
```

## 4. Persistenzschema (SQLite WAL — `backend/db/database.py`)
Alle Verbindungen nutzen `PRAGMA journal_mode = WAL`, `foreign_keys = ON`, `synchronous = NORMAL` und `busy_timeout = 5000`.
- `schema_migrations (version, applied_at)`: Idempotente Schema-Versionierung (aktuell Version `1`).
- `games (id, join_code UNIQUE, status, player_count, current_phase, turn_number, discord_webhook_url, state_json, created_at, updated_at)`: Aktueller Spielzustand und Lobby-Metadaten.
- `players (id, game_id FK, name, token_hash, powers_json, is_host, is_ready, joined_at, UNIQUE(game_id, name))`: Spielerzuweisung und Bereitschaftsstatus.
- `turns (id, game_id FK, turn_number, phase, phase_type, state_before_json, state_after_json, orders_json, results_json, resolved_at, UNIQUE(game_id, turn_number))`: Phasen-Historie für Read-Only-Replay.
- `orders (id, game_id FK, turn_number, phase, power, order_slot, unit_loc, order_str, is_auto_hold, updated_at, UNIQUE(game_id, turn_number, power, order_slot))`:
  - `order_slot` erlaubt mehrere `WAIVE`-Befehle derselben Macht in einer Adjustment-Phase (z. B. `WAIVE:0`, `WAIVE:1`) ohne PK-/UNIQUE-Kollision; Einheitenbefehle verwenden die Einheitenposition als Slot.
  - Indizes auf `(game_id, phase, power)` und `(game_id, turn_number, power)`.

## 5. Schnittstellen-Verträge (`contracts.py` & `contracts.ts`)
`backend/schemas/contracts.py` (Pydantic v2) ist Single Source of Truth; `frontend/src/types/contracts.ts` ist der exakte 1:1 TypeScript-Mirror (`snake_case`).
- **Strukturierte `legal_orders` für 1-Klick- & 2-Klick-UI:**
  - `UnitRef`: `unit_type`, `loc`, `svg_id`, `power`
  - `MoveTarget`: `dest`, `svg_id`, `coast: str | None`, `via_convoy: bool` (DATC 6.G), `order_str`
  - `SupportHoldOption`: `supported_unit_type`, `supported_loc`, `supported_svg_id`, `order_str`
  - `SupportMoveOption`: `supported_unit_type`, `supported_from`, `supported_from_svg_id`, `dest`, `dest_svg_id`, `coast: str | None`, `order_str`
  - `ConvoyOption`: `convoyed_from`, `convoyed_from_svg_id`, `dest`, `dest_svg_id`, `order_str`
  - `RetreatOption`: `dest`, `svg_id`, `coast: str | None`, `order_str`
  - `BuildOption`: `unit_type`, `loc`, `svg_id`, `coast: str | None`, `order_str`
  - `DisbandOption`: `unit_type`, `loc`, `svg_id`, `order_str`
  - `UnitLegalOrders`: `unit_type`, `loc`, `svg_id`, `hold`, `moves`, `support_holds`, `support_moves`, `convoys`, `retreats`, `disband`
  - `AdjustmentLegalOrders`: `delta`, `builds`, `disbands`, `waive`
  - `PowerLegalOrders`: `power`, `phase`, `phase_type`, `units`, `adjustment`
- **WebSocket-Protokoll (`type`-Discriminator):**
  - Server → Client (`WsServerEvent`): `state_sync`, `player_joined`, `player_ready_changed`, `orders_updated`, `phase_resolved`, `error`
  - Client → Server (`WsClientEvent`): `ping`, `request_sync`