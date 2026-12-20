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
- **Karte:** Interaktive Standardkarte aus `zond/godip` (`variants/classical/svg/map.svg`) als lokales Asset unter `frontend/src/assets/map.svg` inklusive automatisiertem ID-Mapping-Test gegen die Python-Engine.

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
│   │   ├── assets/map.svg       # Bereinigte godip-Karte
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