import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ApiError,
  DiplomacyWsClient,
  apiClient,
  clearSession,
  loadLastSession,
  saveSession,
  type StoredSession,
  type WsConnectionStatus,
} from "./api/client";
import { DiplomacyMap } from "./components/DiplomacyMap";
import { ClaimVictoryModal, EndgameModal } from "./components/EndgameModal";
import {
  IconAlert,
  IconCheck,
  IconClose,
  IconLink,
  IconLogout,
  IconRefresh,
} from "./components/Icons";
import { LobbyView } from "./components/LobbyView";
import { OrderPanel } from "./components/OrderPanel";
import { ReplayBar } from "./components/ReplayBar";
import { TemplateBar } from "./components/TemplateBar";
import { useOrderBuilder } from "./state/useOrderBuilder";
import type {
  GameStateSnapshot,
  PowerLegalOrders,
  PowerName,
  PresetTemplate,
  ReplayTurnResponse,
  TurnSummary,
  WsServerEvent,
} from "./types/contracts";
import { POWER_COLORS, POWER_LABELS, POWER_SHORT, formatPhase } from "./utils/mapData";

function wsStatusLabel(status: WsConnectionStatus): string {
  switch (status) {
    case "open":
      return "LIVE";
    case "connecting":
      return "VERBINDE";
    case "reconnecting":
      return "RECONNECT";
    default:
      return "OFFLINE";
  }
}

function parseRejoinHash(): { gameId: string; playerToken: string } | null {
  try {
    const hash = window.location.hash;
    if (!hash.startsWith("#rejoin=")) return null;
    const raw = hash.slice("#rejoin=".length);
    const sep = raw.indexOf(":");
    if (sep <= 0) return null;
    const gameId = decodeURIComponent(raw.slice(0, sep)).trim();
    const playerToken = decodeURIComponent(raw.slice(sep + 1)).trim();
    if (!gameId || !playerToken) return null;
    return { gameId, playerToken };
  } catch {
    return null;
  }
}

function loadInitialSession(): StoredSession | null {
  const fromHash = parseRejoinHash();
  if (fromHash) {
    const initial: StoredSession = {
      game_id: fromHash.gameId,
      join_code: "",
      player_id: "",
      player_token: fromHash.playerToken,
      player_name: "",
    };
    saveSession(initial);
    window.history.replaceState(
      null,
      "",
      `${window.location.pathname}${window.location.search}`
    );
    return initial;
  }
  return loadLastSession();
}

function resolvePlayerIdFromSync(
  sync: { state: GameStateSnapshot; legal_orders: Partial<Record<PowerName, PowerLegalOrders>> },
  headerPlayerId: string | null,
  fallbackPlayerId: string
): string {
  if (headerPlayerId && headerPlayerId.trim()) {
    return headerPlayerId.trim();
  }
  if (fallbackPlayerId && fallbackPlayerId.trim()) {
    return fallbackPlayerId.trim();
  }
  if (sync.state.status !== "LOBBY") {
    const legalPowerKeys = Object.keys(sync.legal_orders) as PowerName[];
    if (legalPowerKeys.length > 0) {
      const match = sync.state.players.find((p) =>
        legalPowerKeys.every((pw) => p.powers.includes(pw)) &&
        p.powers.length === legalPowerKeys.length
      );
      if (match) return match.id;
    }
  }
  return "";
}

export function App() {
  const [session, setSession] = useState<StoredSession | null>(() =>
    loadInitialSession()
  );
  const [gameState, setGameState] = useState<GameStateSnapshot | null>(null);
  const [legalOrders, setLegalOrders] = useState<
    Partial<Record<PowerName, PowerLegalOrders>>
  >({});
  const [presets, setPresets] = useState<PresetTemplate[]>([]);
  const [turns, setTurns] = useState<TurnSummary[]>([]);
  const [replayTurnNumber, setReplayTurnNumber] = useState<number | null>(null);
  const [replayTurn, setReplayTurn] = useState<ReplayTurnResponse | null>(null);
  const [replayLoading, setReplayLoading] = useState(false);

  const [wsStatus, setWsStatus] = useState<WsConnectionStatus>("closed");
  const [busy, setBusy] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedPower, setSelectedPower] = useState<PowerName | null>(null);
  const [rejoinCopied, setRejoinCopied] = useState(false);
  const [claimPromptDismissed, setClaimPromptDismissed] = useState(false);
  const [endgameModalDismissed, setEndgameModalDismissed] = useState(false);

  const prevCanClaimRef = useRef(false);
  const prevStatusRef = useRef<string | null>(null);
  const prevGameIdRef = useRef<string | null>(null);

  const wsRef = useRef<DiplomacyWsClient | null>(null);
  const sessionRef = useRef<StoredSession | null>(session);
  sessionRef.current = session;

  const me = useMemo(
    () => gameState?.players.find((p) => p.id === session?.player_id) ?? null,
    [gameState?.players, session?.player_id]
  );

  const myPowers = useMemo<PowerName[]>(() => me?.powers ?? [], [me?.powers]);

  const isSoleSurvivor =
    gameState?.status === "ACTIVE" &&
    gameState.can_claim_victory &&
    session !== null &&
    Boolean(session.player_id) &&
    gameState.eligible_victory_player_id === session.player_id;

  useEffect(() => {
    const gid = gameState?.game_id ?? null;
    const status = gameState?.status ?? null;
    const canClaim = Boolean(gameState?.can_claim_victory);

    if (gid !== prevGameIdRef.current) {
      prevGameIdRef.current = gid;
      setClaimPromptDismissed(false);
      setEndgameModalDismissed(false);
    } else {
      if (canClaim && !prevCanClaimRef.current) {
        setClaimPromptDismissed(false);
      }
      if (status === "COMPLETED" && prevStatusRef.current !== "COMPLETED") {
        setEndgameModalDismissed(false);
      }
    }
    prevCanClaimRef.current = canClaim;
    prevStatusRef.current = status;
  }, [gameState?.can_claim_victory, gameState?.game_id, gameState?.status]);

  useEffect(() => {
    if (myPowers.length > 0 && (!selectedPower || !myPowers.includes(selectedPower))) {
      setSelectedPower(myPowers[0]);
    }
  }, [myPowers, selectedPower]);

  const isReplay = replayTurn !== null;
  const displaySnapshot = replayTurn ? replayTurn.state_before : gameState;

  const orderBuilder = useOrderBuilder({
    legalOrders,
    myPowers,
    phaseType: gameState?.phase_type ?? "M",
    readOnly: isReplay || gameState?.status !== "ACTIVE",
  });

  const syncFromServerRef = useRef(orderBuilder.syncFromServer);
  syncFromServerRef.current = orderBuilder.syncFromServer;

  const loadAuxData = useCallback(
    async (gameId: string, token: string, status: string) => {
      if (status === "LOBBY") {
        setPresets([]);
        setTurns([]);
        return;
      }
      try {
        const [presetRes, turnsRes] = await Promise.all([
          apiClient.getPresets(gameId, undefined, token).catch(() => ({ presets: [] })),
          apiClient.getTurns(gameId, token).catch(() => []),
        ]);
        setPresets(presetRes.presets);
        setTurns(turnsRes);
      } catch {
        // Non-fatal auxiliary metadata load.
      }
    },
    []
  );

  const handleWsEvent = useCallback(
    (event: WsServerEvent) => {
      switch (event.type) {
        case "state_sync": {
          setGameState(event.state);
          setLegalOrders(event.legal_orders);
          syncFromServerRef.current(event.submitted_orders);
          const currentSession = sessionRef.current;
          if (currentSession) {
            void loadAuxData(
              currentSession.game_id,
              currentSession.player_token,
              event.state.status
            );
          }
          break;
        }
        case "player_joined":
          setGameState((prev) => {
            if (!prev) return prev;
            const exists = prev.players.some((p) => p.id === event.player.id);
            return {
              ...prev,
              players: exists
                ? prev.players.map((p) =>
                    p.id === event.player.id ? event.player : p
                  )
                : [...prev.players, event.player],
            };
          });
          break;
        case "player_ready_changed":
          setGameState((prev) => {
            if (!prev) return prev;
            return {
              ...prev,
              players: prev.players.map((p) =>
                p.id === event.player_id ? { ...p, is_ready: event.is_ready } : p
              ),
            };
          });
          break;
        case "orders_updated":
          setGameState((prev) => {
            if (!prev) return prev;
            return {
              ...prev,
              players: prev.players.map((p) =>
                p.powers.includes(event.power)
                  ? { ...p, is_ready: event.is_ready }
                  : p
              ),
            };
          });
          break;
        case "phase_resolved": {
          setGameState(event.state);
          setReplayTurnNumber(null);
          setReplayTurn(null);
          const currentSession = sessionRef.current;
          if (currentSession) {
            void loadAuxData(
              currentSession.game_id,
              currentSession.player_token,
              event.state.status
            );
          }
          break;
        }
        case "error":
          setError(`${event.code}: ${event.message}`);
          break;
      }
    },
    [loadAuxData]
  );

  // Restore session and open WebSocket connection.
  useEffect(() => {
    const onHashChange = () => {
      const fromHash = parseRejoinHash();
      if (!fromHash) return;
      const next: StoredSession = {
        game_id: fromHash.gameId,
        join_code: "",
        player_id: "",
        player_token: fromHash.playerToken,
        player_name: "",
      };
      saveSession(next);
      window.history.replaceState(
        null,
        "",
        `${window.location.pathname}${window.location.search}`
      );
      setReplayTurnNumber(null);
      setReplayTurn(null);
      setError(null);
      setSession(next);
    };
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  const sessionGameId = session?.game_id ?? null;
  const sessionPlayerToken = session?.player_token ?? null;

  useEffect(() => {
    if (!sessionGameId || !sessionPlayerToken) {
      if (wsRef.current) {
        wsRef.current.disconnect();
        wsRef.current = null;
      }
      setWsStatus("closed");
      return;
    }

    let cancelled = false;

    const bootstrap = async () => {
      setBusy(true);
      try {
        const { sync, playerId } = await apiClient.getSyncWithMeta(
          sessionGameId,
          sessionPlayerToken
        );
        if (cancelled) return;
        const current = sessionRef.current;
        const fallbackPlayerId =
          current && current.game_id === sessionGameId && current.player_token === sessionPlayerToken
            ? current.player_id
            : "";
        const fallbackJoinCode =
          current && current.game_id === sessionGameId && current.player_token === sessionPlayerToken
            ? current.join_code
            : "";
        const fallbackPlayerName =
          current && current.game_id === sessionGameId && current.player_token === sessionPlayerToken
            ? current.player_name
            : "";
        const resolvedPlayerId = resolvePlayerIdFromSync(
          sync,
          playerId,
          fallbackPlayerId
        );
        const matchedPlayer = sync.state.players.find(
          (p) => p.id === resolvedPlayerId
        );
        const nextJoinCode = sync.state.join_code || fallbackJoinCode;
        const nextPlayerName = matchedPlayer?.name || fallbackPlayerName;
        if (
          current &&
          current.game_id === sessionGameId &&
          current.player_token === sessionPlayerToken &&
          (resolvedPlayerId !== current.player_id ||
            nextJoinCode !== current.join_code ||
            nextPlayerName !== current.player_name)
        ) {
          const updatedSession: StoredSession = {
            game_id: sessionGameId,
            player_token: sessionPlayerToken,
            player_id: resolvedPlayerId,
            join_code: nextJoinCode,
            player_name: nextPlayerName,
          };
          saveSession(updatedSession);
          setSession(updatedSession);
        }
        setGameState(sync.state);
        setLegalOrders(sync.legal_orders);
        syncFromServerRef.current(sync.submitted_orders);
        void loadAuxData(sessionGameId, sessionPlayerToken, sync.state.status);
      } catch (err) {
        if (cancelled) return;
        if (err instanceof ApiError && (err.status === 401 || err.status === 404)) {
          clearSession(sessionGameId);
          setSession(null);
          setGameState(null);
          setError("Gespeicherte Sitzung ist ungültig oder abgelaufen.");
        } else {
          setError(
            err instanceof Error
              ? err.message
              : "Spielzustand konnte nicht geladen werden."
          );
        }
      } finally {
        if (!cancelled) setBusy(false);
      }
    };

    void bootstrap();

    const ws = new DiplomacyWsClient(sessionGameId, sessionPlayerToken, {
      onEvent: handleWsEvent,
      onStatusChange: setWsStatus,
    });
    wsRef.current = ws;
    ws.connect();

    return () => {
      cancelled = true;
      ws.disconnect();
      wsRef.current = null;
    };
  }, [handleWsEvent, loadAuxData, sessionGameId, sessionPlayerToken]);

  const handleCreateGame = async (hostName: string, playerCount: number) => {
    setBusy(true);
    setError(null);
    try {
      const res = await apiClient.createGame({
        host_name: hostName,
        player_count: playerCount,
      });
      const nextSession: StoredSession = {
        game_id: res.game_id,
        join_code: res.join_code,
        player_id: res.player_id,
        player_token: res.player_token,
        player_name: hostName,
      };
      saveSession(nextSession);
      setGameState(res.state);
      setSession(nextSession);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Lobby konnte nicht erstellt werden.");
    } finally {
      setBusy(false);
    }
  };

  const handleJoinGame = async (playerName: string, joinCode: string) => {
    setBusy(true);
    setError(null);
    try {
      const res = await apiClient.joinGame({
        player_name: playerName,
        join_code: joinCode,
      });
      const nextSession: StoredSession = {
        game_id: res.game_id,
        join_code: joinCode,
        player_id: res.player_id,
        player_token: res.player_token,
        player_name: playerName,
      };
      saveSession(nextSession);
      setGameState(res.state);
      setSession(nextSession);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Beitritt fehlgeschlagen.");
    } finally {
      setBusy(false);
    }
  };

  const handleRejoinWithToken = async (
    gameId: string,
    playerToken: string
  ) => {
    const trimmedGameId = gameId.trim();
    const trimmedToken = playerToken.trim();
    if (!trimmedGameId || !trimmedToken) return;
    setBusy(true);
    setError(null);
    try {
      const { sync, playerId } = await apiClient.getSyncWithMeta(
        trimmedGameId,
        trimmedToken
      );
      const resolvedPlayerId = resolvePlayerIdFromSync(sync, playerId, "");
      const matchedPlayer = sync.state.players.find(
        (p) => p.id === resolvedPlayerId
      );
      const nextSession: StoredSession = {
        game_id: trimmedGameId,
        join_code: sync.state.join_code,
        player_id: resolvedPlayerId,
        player_token: trimmedToken,
        player_name: matchedPlayer?.name ?? "",
      };
      saveSession(nextSession);
      setGameState(sync.state);
      setLegalOrders(sync.legal_orders);
      syncFromServerRef.current(sync.submitted_orders);
      setSession(nextSession);
      void loadAuxData(trimmedGameId, trimmedToken, sync.state.status);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Wiederbeitritt mit Token fehlgeschlagen."
      );
    } finally {
      setBusy(false);
    }
  };

  const handleCopyRejoinLink = async () => {
    if (!session) return;
    const url = `${window.location.origin}${window.location.pathname}#rejoin=${encodeURIComponent(session.game_id)}:${encodeURIComponent(session.player_token)}`;
    try {
      await navigator.clipboard.writeText(url);
      setRejoinCopied(true);
      window.setTimeout(() => setRejoinCopied(false), 1500);
    } catch {
      try {
        const textarea = document.createElement("textarea");
        textarea.value = url;
        textarea.style.position = "fixed";
        textarea.style.opacity = "0";
        document.body.appendChild(textarea);
        textarea.select();
        document.execCommand("copy");
        document.body.removeChild(textarea);
        setRejoinCopied(true);
        window.setTimeout(() => setRejoinCopied(false), 1500);
      } catch {
        setError("Rejoin-Link konnte nicht in die Zwischenablage kopiert werden.");
      }
    }
  };

  const handleStartGame = async () => {
    if (!session) return;
    setBusy(true);
    setError(null);
    try {
      const res = await apiClient.startGame(session.game_id, session.player_token);
      setGameState(res.state);
      void loadAuxData(session.game_id, session.player_token, res.state.status);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Spielstart fehlgeschlagen.");
    } finally {
      setBusy(false);
    }
  };

  const handleLeaveGame = () => {
    if (session) {
      clearSession(session.game_id);
    } else {
      clearSession();
    }
    wsRef.current?.disconnect();
    wsRef.current = null;
    setSession(null);
    setGameState(null);
    setLegalOrders({});
    setPresets([]);
    setTurns([]);
    setReplayTurnNumber(null);
    setReplayTurn(null);
    setError(null);
  };

  const handleSavePowerOrders = async (power: PowerName) => {
    if (!session) return;
    const orders = orderBuilder.draftOrders[power] ?? [];
    setSubmitting(true);
    setError(null);
    try {
      const res = await apiClient.submitOrders(
        session.game_id,
        session.player_token,
        { power, orders }
      );
      if (res.rejected.length > 0) {
        const msg = res.rejected
          .map((r) => `${r.order_str}: ${r.reason}`)
          .join(" | ");
        setError(`Befehl abgelehnt: ${msg}`);
      }
      orderBuilder.markSaved(power, res.accepted);
      setGameState((prev) => {
        if (!prev) return prev;
        return {
          ...prev,
          players: prev.players.map((p) =>
            p.id === session.player_id ? { ...p, is_ready: res.is_ready } : p
          ),
        };
      });
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Befehle konnten nicht gespeichert werden."
      );
    } finally {
      setSubmitting(false);
    }
  };

  const handleSaveAllOrders = async (): Promise<boolean> => {
    if (!session) return false;
    const dirtyList = Array.from(orderBuilder.dirtyPowers);
    if (dirtyList.length === 0) return true;
    setSubmitting(true);
    setError(null);
    let ok = true;
    try {
      for (const power of dirtyList) {
        const orders = orderBuilder.draftOrders[power] ?? [];
        const res = await apiClient.submitOrders(
          session.game_id,
          session.player_token,
          { power, orders }
        );
        orderBuilder.markSaved(power, res.accepted);
        if (res.rejected.length > 0) {
          ok = false;
          const msg = res.rejected
            .map((r) => `${r.order_str}: ${r.reason}`)
            .join(" | ");
          setError(`Befehl abgelehnt (${power}): ${msg}`);
        }
      }
    } catch (err) {
      ok = false;
      setError(
        err instanceof Error ? err.message : "Speichern fehlgeschlagen."
      );
    } finally {
      setSubmitting(false);
    }
    return ok;
  };

  const handleToggleReady = async () => {
    if (!session || !gameState) return;
    const targetReady = !(me?.is_ready ?? false);
    if (targetReady && orderBuilder.dirtyPowers.size > 0) {
      const savedOk = await handleSaveAllOrders();
      if (!savedOk) return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const res = await apiClient.toggleReady(
        session.game_id,
        session.player_token,
        targetReady
      );
      setGameState(res.state);
      if (res.phase_resolved) {
        void loadAuxData(session.game_id, session.player_token, res.state.status);
      }
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Bereit-Status konnte nicht geändert werden."
      );
    } finally {
      setSubmitting(false);
    }
  };

  const handleSelectReplayTurn = async (turnNumber: number | null) => {
    if (turnNumber === null || !session) {
      setReplayTurnNumber(null);
      setReplayTurn(null);
      return;
    }
    setReplayLoading(true);
    setError(null);
    try {
      const data = await apiClient.getReplayTurn(
        session.game_id,
        turnNumber,
        session.player_token
      );
      setReplayTurnNumber(turnNumber);
      setReplayTurn(data);
      orderBuilder.resetBuilder();
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Replay-Phase konnte nicht geladen werden."
      );
    } finally {
      setReplayLoading(false);
    }
  };

  const handleManualSync = async () => {
    if (!session) return;
    try {
      const sync = await apiClient.getSync(session.game_id, session.player_token);
      setGameState(sync.state);
      setLegalOrders(sync.legal_orders);
      orderBuilder.syncFromServer(sync.submitted_orders);
      void loadAuxData(session.game_id, session.player_token, sync.state.status);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sync fehlgeschlagen.");
    }
  };

  const handleClaimVictory = async () => {
    if (!session) return;
    setSubmitting(true);
    setError(null);
    try {
      const res = await apiClient.claimVictory(session.game_id, session.player_token);
      setGameState(res.state);
      setLegalOrders({});
      setClaimPromptDismissed(true);
      setEndgameModalDismissed(false);
      void loadAuxData(session.game_id, session.player_token, res.state.status);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Sieg konnte nicht beansprucht werden."
      );
    } finally {
      setSubmitting(false);
    }
  };

  // Lobby or waiting room
  if (!session || !gameState || gameState.status === "LOBBY") {
    return (
      <LobbyView
        lobbyState={gameState}
        currentPlayerId={session?.player_id ?? null}
        busy={busy}
        error={error}
        onCreateGame={handleCreateGame}
        onJoinGame={handleJoinGame}
        onRejoinWithToken={handleRejoinWithToken}
        onStartGame={handleStartGame}
        onLeaveLobby={handleLeaveGame}
        onDismissError={() => setError(null)}
      />
    );
  }

  return (
    <div className="workspace">
      <header className="topbar">
        <div className="topbar-left">
          <span className="topbar-brand mono">DIPLOMACY</span>
          <span className="topbar-sep" />
          <span className="topbar-phase mono">
            {formatPhase(displaySnapshot?.phase ?? gameState.phase)}
          </span>
          <span className="topbar-turn mono">
            ZUG #{displaySnapshot?.turn_number ?? gameState.turn_number}
          </span>
          <span className="topbar-sep" />
          <span className="topbar-powers mono">
            {myPowers.map((pw) => (
              <span key={pw} className="power-inline">
                <span
                  className="power-swatch"
                  style={{ backgroundColor: POWER_COLORS[pw] }}
                />
                {POWER_SHORT[pw]}
              </span>
            ))}
          </span>
        </div>

        <div className="topbar-right">
          <span className="topbar-conn mono">
            <span
              className={`status-dot ${
                wsStatus === "open"
                  ? "is-ok"
                  : wsStatus === "reconnecting" || wsStatus === "connecting"
                    ? "is-warn"
                    : "is-danger"
              }`}
            />
            {wsStatusLabel(wsStatus)}
          </span>
          <button
            type="button"
            className="btn-secondary btn-compact mono topbar-rejoin-btn"
            onClick={() => void handleCopyRejoinLink()}
            title="Rejoin-Link kopieren"
            aria-label="Rejoin-Link kopieren"
          >
            {rejoinCopied ? <IconCheck /> : <IconLink />}
            <span>{rejoinCopied ? "Link kopiert" : "Rejoin-Link kopieren"}</span>
          </button>
          <button
            type="button"
            className="btn-icon"
            onClick={() => void handleManualSync()}
            title="Synchronisieren"
            aria-label="Synchronisieren"
          >
            <IconRefresh />
          </button>
          <button
            type="button"
            className="btn-icon"
            onClick={handleLeaveGame}
            title="Spiel verlassen"
            aria-label="Spiel verlassen"
          >
            <IconLogout />
          </button>
        </div>
      </header>

      {error && (
        <div className="workspace-error" role="alert">
          <IconAlert />
          <span className="mono">{error}</span>
          <button
            type="button"
            className="btn-icon"
            onClick={() => setError(null)}
            aria-label="Fehler schließen"
          >
            <IconClose />
          </button>
        </div>
      )}

      {gameState.status === "COMPLETED" && (
        <div className="workspace-banner mono">
          <span>
            {(() => {
              const winnerPlayer = gameState.winner_player_id
                ? gameState.players.find((p) => p.id === gameState.winner_player_id)
                : null;
              if (winnerPlayer) {
                return `SPIEL BEENDET — SIEGER: ${winnerPlayer.name.toUpperCase()}`;
              }
              if (gameState.winner) {
                return `SPIEL BEENDET — SIEGER: ${POWER_LABELS[gameState.winner].toUpperCase()}`;
              }
              if (gameState.draw_powers.length > 0) {
                return `SPIEL BEENDET — UNENTSCHIEDEN: ${gameState.draw_powers.map((p) => POWER_SHORT[p]).join(", ")}`;
              }
              return "SPIEL BEENDET";
            })()}
          </span>
          <button
            type="button"
            className="btn-secondary btn-compact mono"
            onClick={() => setEndgameModalDismissed(false)}
          >
            Endstand anzeigen
          </button>
        </div>
      )}

      <main className="workspace-main">
        <div className="map-column">
          <ReplayBar
            turns={turns}
            activeTurnNumber={replayTurnNumber}
            livePhase={gameState.phase}
            loading={replayLoading}
            onSelectTurn={(t) => void handleSelectReplayTurn(t)}
          />

          {displaySnapshot && (
            <DiplomacyMap
              snapshot={displaySnapshot}
              myPowers={myPowers}
              builder={orderBuilder.builder}
              selectedUnitLegal={orderBuilder.selectedUnitLegal}
              highlights={orderBuilder.highlights}
              draftOrders={orderBuilder.draftOrders}
              replayOrders={replayTurn ? replayTurn.orders : null}
              orderResults={replayTurn ? replayTurn.results : null}
              modeHint={orderBuilder.modeHint}
              readOnly={isReplay || gameState.status !== "ACTIVE"}
              onProvinceClick={orderBuilder.handleProvinceClick}
              onActionHold={orderBuilder.startHold}
              onActionMove={orderBuilder.startMoveMode}
              onActionSupport={orderBuilder.startSupportMode}
              onActionConvoy={orderBuilder.startConvoyMode}
              onActionRetreat={orderBuilder.startRetreatMode}
              onActionDisband={orderBuilder.startDisband}
              onCloseMenu={orderBuilder.resetBuilder}
              onPickSubChoice={orderBuilder.pickSubChoice}
              onCancelSubPicker={orderBuilder.cancelSubPicker}
            />
          )}

          {!isReplay && gameState.status === "ACTIVE" && (
            <TemplateBar
              myPowers={myPowers}
              selectedPower={selectedPower}
              onSelectPower={setSelectedPower}
              presets={presets}
              disabled={submitting}
              onApplyPreset={orderBuilder.applyPreset}
              onSubmitNotation={orderBuilder.commitOrder}
            />
          )}
        </div>

        <OrderPanel
          snapshot={gameState}
          myPlayerId={session.player_id}
          myPowers={myPowers}
          legalOrders={legalOrders}
          draftOrders={orderBuilder.draftOrders}
          dirtyPowers={orderBuilder.dirtyPowers}
          uncommandedByPower={orderBuilder.uncommandedByPower}
          replayTurn={replayTurn}
          isReady={me?.is_ready ?? false}
          submitting={submitting}
          canClaimVictory={Boolean(isSoleSurvivor)}
          onEditUnit={orderBuilder.selectUnitForEdit}
          onRemoveOrder={orderBuilder.removeOrderAt}
          onClearPower={orderBuilder.clearPowerDraft}
          onAddWaive={orderBuilder.addWaive}
          onSavePowerOrders={handleSavePowerOrders}
          onSaveAllOrders={async () => {
            await handleSaveAllOrders();
          }}
          onToggleReady={handleToggleReady}
          onClaimVictory={handleClaimVictory}
        />
      </main>

      {isSoleSurvivor && !claimPromptDismissed && (
        <ClaimVictoryModal
          submitting={submitting}
          onClaim={handleClaimVictory}
          onContinue={() => setClaimPromptDismissed(true)}
        />
      )}

      {gameState.status === "COMPLETED" && !endgameModalDismissed && (
        <EndgameModal
          snapshot={gameState}
          turns={turns}
          onClose={() => setEndgameModalDismissed(true)}
          onLeaveGame={handleLeaveGame}
        />
      )}
    </div>
  );
}
