# Diplomacy Web

> **Hinweis zur Entstehung (Vibecoding):** Dieses Programm ist durch Vibecoding (KI-gestützte Entwicklung) entstanden. Die Codebasis wurde KI-generiert und anschließend strukturiert auditiert, gehärtet sowie per Unit-Tests und Live-Prüfungen getestet. Die Nutzung erfolgt dennoch auf eigene Verantwortung; vor dem Einsatz auf produktiven Systemen sollte der Code nach eigenem Ermessen geprüft werden.

Self-hosted, rundenbasierte Multiplayer-Implementierung von *Diplomacy* (Edition 2000+) als Single-Process-Anwendung. FastAPI liefert REST-API, WebSockets und das gebaute React-Frontend (`frontend/dist`) über einen Prozess aus; persistiert wird in SQLite (WAL-Modus).

## Voraussetzungen

- Lokal: Python 3.12+, [`uv`](https://docs.astral.sh/uv/), Node.js 20+ (`npm`)
- Container: Docker mit Compose v2

## Lokaler Betrieb (Single-Process)

```bash
# 1. Frontend bauen
cd frontend && npm ci && npm run build && cd ..

# 2. Backend-Abhängigkeiten installieren und Server starten
uv sync
uv run python -m backend.main
```

Danach ist die Anwendung unter `http://127.0.0.1:8000` erreichbar.

### Entwicklungsmodus (optional, zwei Prozesse)

```bash
# Terminal 1: Backend
uv run uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload

# Terminal 2: Vite Dev-Server (mit CORS für localhost:5173)
cd frontend && npm run dev
```

## Container-Betrieb

```bash
docker compose up -d --build
```

Die SQLite-Datenbank wird im benannten Volume `diplomacy_data` unter `/data/diplomacy.db` abgelegt.

Der Container läuft als Non-Root-Benutzer `appuser` (`UID 10001`, `GID 10001`). Benannte Docker-Volumes funktionieren ohne weitere Schritte. Bei Host-Bind-Mounts (z. B. `-v ./data:/data`) muss das Verzeichnis auf dem Host vorab für diese UID/GID schreibbar sein:

```bash
mkdir -p ./data
sudo chown -R 10001:10001 ./data
```

## Umgebungsvariablen

| Variable | Default | Beschreibung |
| --- | --- | --- |
| `DIPLOMACY_HOST` | `127.0.0.1` (`0.0.0.0` im Container) | Host-Binding für Uvicorn |
| `DIPLOMACY_PORT` | `8000` | Server-Port |
| `DIPLOMACY_DB_PATH` | `diplomacy.db` (`/data/diplomacy.db` im Container) | Pfad zur SQLite-Datenbankdatei |
| `DIPLOMACY_FRONTEND_DIST` | `frontend/dist` | Verzeichnis des gebauten Frontends |
| `DIPLOMACY_CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Kommagetrennte erlaubte CORS-Origins |
| `DIPLOMACY_DISCORD_TIMEOUT` | `5.0` | Timeout in Sekunden für optionale Discord-Webhooks |

## Tests & Build-Prüfung

```bash
uv run pytest -v
cd frontend && npx tsc --noEmit && npm run build
```

## Architektur-Regeln

- `backend/engine/adjudicator.py` ist das einzige Modul, das `diplomacy` importiert.
- `backend/schemas/contracts.py` (Pydantic v2) und `frontend/src/types/contracts.ts` sind 1:1 gespiegelt (`snake_case`).
- `frontend/src/assets/map_mapping.json` ist die gemeinsame Zuordnung zwischen Engine-Codes (75 Provinzen + 6 Sonderküsten) und SVG-IDs in `frontend/src/assets/map.svg`.
