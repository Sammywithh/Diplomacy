import { useState, type FormEvent } from "react";
import type { GameStateSnapshot } from "../types/contracts";
import { POWER_COLORS, POWER_SHORT } from "../utils/mapData";
import { IconAlert, IconCheck, IconClose, IconCopy, IconLogout } from "./Icons";

interface LobbyViewProps {
  lobbyState: GameStateSnapshot | null;
  currentPlayerId: string | null;
  busy: boolean;
  error: string | null;
  onCreateGame: (
    hostName: string,
    playerCount: number,
    discordWebhookUrl: string | null
  ) => Promise<void>;
  onJoinGame: (playerName: string, joinCode: string) => Promise<void>;
  onStartGame: () => Promise<void>;
  onLeaveLobby: () => void;
  onDismissError: () => void;
}

export function LobbyView({
  lobbyState,
  currentPlayerId,
  busy,
  error,
  onCreateGame,
  onJoinGame,
  onStartGame,
  onLeaveLobby,
  onDismissError,
}: LobbyViewProps) {
  const [hostName, setHostName] = useState("");
  const [playerCount, setPlayerCount] = useState(7);
  const [webhookUrl, setWebhookUrl] = useState("");
  const [joinName, setJoinName] = useState("");
  const [joinCode, setJoinCode] = useState("");
  const [copied, setCopied] = useState(false);

  const handleCreate = (e: FormEvent) => {
    e.preventDefault();
    const trimmed = hostName.trim();
    if (!trimmed) return;
    const wh = webhookUrl.trim() ? webhookUrl.trim() : null;
    void onCreateGame(trimmed, playerCount, wh);
  };

  const handleJoin = (e: FormEvent) => {
    e.preventDefault();
    const name = joinName.trim();
    const code = joinCode.trim().toUpperCase();
    if (!name || !code) return;
    void onJoinGame(name, code);
  };

  const handleCopyCode = async () => {
    if (!lobbyState) return;
    try {
      await navigator.clipboard.writeText(lobbyState.join_code);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      // Clipboard API may be unavailable on non-HTTPS origins.
    }
  };

  if (lobbyState && lobbyState.status === "LOBBY") {
    const me = lobbyState.players.find((p) => p.id === currentPlayerId);
    const isHost = Boolean(me?.is_host);
    const canStart =
      isHost && lobbyState.players.length === lobbyState.player_count;

    return (
      <main className="lobby-shell">
        <div className="lobby-frame lobby-frame--room">
          <header className="lobby-header">
            <div className="lobby-brand mono">DIPLOMACY</div>
            <button
              type="button"
              className="btn-secondary btn-compact mono"
              onClick={onLeaveLobby}
            >
              <IconLogout />
              <span>Verlassen</span>
            </button>
          </header>

          {error && (
            <div className="inline-error" role="alert">
              <IconAlert />
              <span>{error}</span>
              <button
                type="button"
                className="btn-icon"
                onClick={onDismissError}
                aria-label="Fehlermeldung schliessen"
              >
                <IconClose />
              </button>
            </div>
          )}

          <div className="lobby-meta-row">
            <div className="lobby-code-block">
              <span className="field-label mono">JOIN-CODE</span>
              <div className="lobby-code-value">
                <span className="mono lobby-code">{lobbyState.join_code}</span>
                <button
                  type="button"
                  className="btn-secondary btn-compact mono"
                  onClick={() => void handleCopyCode()}
                >
                  {copied ? <IconCheck /> : <IconCopy />}
                  <span>{copied ? "Kopiert" : "Kopieren"}</span>
                </button>
              </div>
            </div>

            <div className="lobby-count-block">
              <span className="field-label mono">SPIELER</span>
              <div className="mono lobby-count">
                {lobbyState.players.length} / {lobbyState.player_count}
              </div>
            </div>
          </div>

          <section className="lobby-player-section">
            <div className="section-title mono">VERBINDUNGEN</div>
            <table className="compact-table">
              <thead>
                <tr>
                  <th className="mono">NAME</th>
                  <th className="mono">ROLLE</th>
                  <th className="mono">STATUS</th>
                  <th className="mono">MAECHTE</th>
                </tr>
              </thead>
              <tbody>
                {lobbyState.players.map((p) => (
                  <tr key={p.id}>
                    <td>
                      {p.name}
                      {p.id === currentPlayerId ? (
                        <span className="text-muted mono"> (DU)</span>
                      ) : null}
                    </td>
                    <td className="mono text-secondary">
                      {p.is_host ? "HOST" : "SPIELER"}
                    </td>
                    <td className="mono">
                      <span
                        className={`status-dot ${p.connected ? "is-ok" : "is-muted"}`}
                      />
                      <span className={p.connected ? "text-primary" : "text-muted"}>
                        {p.connected ? "ONLINE" : "OFFLINE"}
                      </span>
                    </td>
                    <td className="mono">
                      {p.powers.length === 0 ? (
                        <span className="text-muted">ZUFALL</span>
                      ) : (
                        <span className="swatch-row">
                          {p.powers.map((pw) => (
                            <span key={pw} className="power-inline">
                              <span
                                className="power-swatch"
                                style={{ backgroundColor: POWER_COLORS[pw] }}
                              />
                              {POWER_SHORT[pw]}
                            </span>
                          ))}
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>

          <footer className="lobby-room-footer">
            <span className="mono text-secondary">
              {lobbyState.players.length < lobbyState.player_count
                ? `Warte auf ${lobbyState.player_count - lobbyState.players.length} weitere Spieler`
                : isHost
                  ? "Alle Plaetze belegt"
                  : "Warte auf Host-Start"}
            </span>
            {isHost && (
              <button
                type="button"
                className="btn-primary mono"
                disabled={!canStart || busy}
                onClick={() => void onStartGame()}
              >
                {busy ? "Starte..." : "Spiel starten"}
              </button>
            )}
          </footer>
        </div>
      </main>
    );
  }

  return (
    <main className="lobby-shell">
      <div className="lobby-frame">
        <header className="lobby-header">
          <div className="lobby-brand mono">DIPLOMACY</div>
          <div className="mono text-muted">STANDARD 1901</div>
        </header>

        {error && (
          <div className="inline-error" role="alert">
            <IconAlert />
            <span>{error}</span>
            <button
              type="button"
              className="btn-icon"
              onClick={onDismissError}
              aria-label="Fehlermeldung schliessen"
            >
              ×
            </button>
          </div>
        )}

        <div className="lobby-columns">
          <form className="lobby-col" onSubmit={handleCreate}>
            <h2 className="section-title mono">SPIEL ERSTELLEN</h2>

            <label className="field">
              <span className="field-label mono">NAME</span>
              <input
                type="text"
                className="input-field"
                value={hostName}
                onChange={(e) => setHostName(e.target.value)}
                maxLength={32}
                required
                autoComplete="username"
                placeholder="Spielername"
              />
            </label>

            <label className="field">
              <span className="field-label mono">SPIELERANZAHL (2-7)</span>
              <select
                className="input-field mono"
                value={playerCount}
                onChange={(e) => setPlayerCount(Number(e.target.value))}
              >
                {[7, 6, 5, 4, 3, 2].map((n) => (
                  <option key={n} value={n}>
                    {n} Spieler
                  </option>
                ))}
              </select>
            </label>

            <label className="field">
              <span className="field-label mono">
                DISCORD-WEBHOOK (OPTIONAL)
              </span>
              <input
                type="url"
                className="input-field mono"
                value={webhookUrl}
                onChange={(e) => setWebhookUrl(e.target.value)}
                placeholder="https://discord.com/api/webhooks/..."
              />
            </label>

            <button
              type="submit"
              className="btn-primary mono"
              disabled={busy || !hostName.trim()}
            >
              {busy ? "Erstelle..." : "Lobby erstellen"}
            </button>
          </form>

          <form className="lobby-col" onSubmit={handleJoin}>
            <h2 className="section-title mono">SPIEL BEITRETEN</h2>

            <label className="field">
              <span className="field-label mono">NAME</span>
              <input
                type="text"
                className="input-field"
                value={joinName}
                onChange={(e) => setJoinName(e.target.value)}
                maxLength={32}
                required
                autoComplete="username"
                placeholder="Spielername"
              />
            </label>

            <label className="field">
              <span className="field-label mono">JOIN-CODE</span>
              <input
                type="text"
                className="input-field mono"
                value={joinCode}
                onChange={(e) => setJoinCode(e.target.value.toUpperCase())}
                maxLength={12}
                required
                spellCheck={false}
                placeholder="ABC123"
              />
            </label>

            <button
              type="submit"
              className="btn-secondary mono"
              disabled={busy || !joinName.trim() || !joinCode.trim()}
            >
              {busy ? "Verbinde..." : "Beitreten"}
            </button>
          </form>
        </div>
      </div>
    </main>
  );
}
