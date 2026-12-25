import { useEffect } from "react";
import type {
  GameStateSnapshot,
  PlayerInfo,
  PowerName,
  TurnSummary,
  VictoryReason,
} from "../types/contracts";
import {
  POWER_COLORS,
  POWER_LABELS,
  POWER_NAMES,
  POWER_SHORT,
  formatPhase,
} from "../utils/mapData";

function victoryReasonLabel(
  reason: VictoryReason | null,
  playerCount: number
): string {
  switch (reason) {
    case "SOLO_CENTERS":
      return playerCount === 2
        ? "Solo-Sieg (24+ Versorgungszentren)"
        : "Solo-Sieg (18+ Versorgungszentren)";
    case "COALITION_CENTERS":
      return "Koalitions-Sieg (24+ Versorgungszentren)";
    case "OPPONENTS_ELIMINATED":
      return "Alle Gegner besiegt";
    case "DRAW":
      return "Unentschieden";
    default:
      return "Partie abgeschlossen";
  }
}

function countCenters(snapshot: GameStateSnapshot, power: PowerName): number {
  return snapshot.centers[power]?.length ?? 0;
}

function countUnits(snapshot: GameStateSnapshot, power: PowerName): number {
  return snapshot.units[power]?.length ?? 0;
}

function isPowerEliminated(snapshot: GameStateSnapshot, power: PowerName): boolean {
  const retreats = Object.keys(snapshot.retreats[power] ?? {}).length;
  return countCenters(snapshot, power) === 0 && countUnits(snapshot, power) === 0 && retreats === 0;
}

interface ClaimVictoryModalProps {
  submitting: boolean;
  onClaim: () => Promise<void>;
  onContinue: () => void;
}

export function ClaimVictoryModal({
  submitting,
  onClaim,
  onContinue,
}: ClaimVictoryModalProps) {
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !submitting) {
        onContinue();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [onContinue, submitting]);

  return (
    <div className="modal-backdrop" role="presentation">
      <div
        className="modal-dialog modal-dialog--compact"
        role="dialog"
        aria-modal="true"
        aria-labelledby="claim-victory-title"
      >
        <header className="modal-header">
          <h2 id="claim-victory-title" className="modal-title mono">
            ALLE GEGNER BESIEGT
          </h2>
        </header>

        <div className="modal-body">
          <p className="modal-copy">
            Alle gegnerischen Spieler haben keine Einheiten und keine Versorgungszentren mehr.
            Die Partie kann jetzt als Sieg beendet oder regulär weitergespielt werden.
          </p>
        </div>

        <footer className="modal-footer">
          <button
            type="button"
            className="btn-secondary mono"
            disabled={submitting}
            onClick={onContinue}
          >
            Weiterspielen
          </button>
          <button
            type="button"
            className="btn-primary mono"
            disabled={submitting}
            onClick={() => void onClaim()}
          >
            {submitting ? "Beende..." : "Partie als Sieg beenden"}
          </button>
        </footer>
      </div>
    </div>
  );
}

interface EndgameModalProps {
  snapshot: GameStateSnapshot;
  turns: TurnSummary[];
  onClose: () => void;
  onLeaveGame: () => void;
}

interface PlayerStanding {
  player: PlayerInfo;
  totalSc: number;
  totalUnits: number;
  eliminated: boolean;
  isWinner: boolean;
}

export function EndgameModal({
  snapshot,
  turns,
  onClose,
  onLeaveGame,
}: EndgameModalProps) {
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [onClose]);

  const isMultiPower = snapshot.players.some((p) => p.powers.length > 1);
  const winnerPlayer = snapshot.winner_player_id
    ? snapshot.players.find((p) => p.id === snapshot.winner_player_id) ?? null
    : snapshot.winner
      ? snapshot.players.find((p) => p.powers.includes(snapshot.winner!)) ?? null
      : null;

  const lastTurn =
    turns.length > 0
      ? [...turns].sort((a, b) => a.turn_number - b.turn_number)[turns.length - 1]
      : null;

  const assignedPowers = new Set<PowerName>(
    snapshot.players.flatMap((p) => p.powers)
  );
  const cdPowers = POWER_NAMES.filter(
    (pw) => !assignedPowers.has(pw) && Boolean(snapshot.civil_disorder[pw])
  );
  const unassignedRemaining = POWER_NAMES.filter(
    (pw) => !assignedPowers.has(pw) && !cdPowers.includes(pw)
  );
  const neutralPowerRows = [...cdPowers, ...unassignedRemaining];

  const winningPowers: PowerName[] = winnerPlayer &&
    (snapshot.victory_reason === "COALITION_CENTERS" ||
      snapshot.victory_reason === "OPPONENTS_ELIMINATED")
    ? winnerPlayer.powers
    : snapshot.winner
      ? [snapshot.winner]
      : snapshot.draw_powers;

  const playerStandings: PlayerStanding[] = snapshot.players
    .map((player) => {
      const totalSc = player.powers.reduce(
        (sum, pw) => sum + countCenters(snapshot, pw),
        0
      );
      const totalUnits = player.powers.reduce(
        (sum, pw) => sum + countUnits(snapshot, pw),
        0
      );
      const eliminated =
        player.powers.length > 0 &&
        player.powers.every((pw) => isPowerEliminated(snapshot, pw));
      const isWinner =
        (winnerPlayer !== null && player.id === winnerPlayer.id) ||
        (winnerPlayer === null &&
          snapshot.draw_powers.some((pw) => player.powers.includes(pw)));
      return { player, totalSc, totalUnits, eliminated, isWinner };
    })
    .sort((a, b) => {
      if (a.isWinner !== b.isWinner) return a.isWinner ? -1 : 1;
      if (a.totalSc !== b.totalSc) return b.totalSc - a.totalSc;
      if (a.totalUnits !== b.totalUnits) return b.totalUnits - a.totalUnits;
      return a.player.name.localeCompare(b.player.name);
    });

  const headline = winnerPlayer
    ? `SIEGER: ${winnerPlayer.name}`
    : snapshot.winner
      ? `SIEGER: ${POWER_LABELS[snapshot.winner].toUpperCase()}`
      : snapshot.draw_powers.length > 0
        ? "UNENTSCHIEDEN"
        : "SPIEL BEENDET";

  return (
    <div className="modal-backdrop" role="presentation">
      <div
        className="modal-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="endgame-title"
      >
        <header className="modal-header">
          <h2 id="endgame-title" className="modal-title mono">
            SPIEL BEENDET
          </h2>
          <span className="modal-meta mono">
            {lastTurn ? `${formatPhase(lastTurn.phase)} | ` : ""}
            ZUG #{snapshot.turn_number}
          </span>
        </header>

        <div className="modal-body">
          <div className="endgame-summary">
            <div className="endgame-winner mono">{headline}</div>
            <div className="endgame-reason mono">
              {victoryReasonLabel(
                snapshot.victory_reason,
                snapshot.player_count
              ).toUpperCase()}
            </div>
            {winningPowers.length > 0 && (
              <div className="swatch-row mono">
                {winningPowers.map((pw) => (
                  <span key={pw} className="power-inline text-secondary">
                    <span
                      className="power-swatch"
                      style={{ backgroundColor: POWER_COLORS[pw] }}
                    />
                    {POWER_LABELS[pw]}
                  </span>
                ))}
              </div>
            )}
          </div>

          <div className="endgame-table-wrap">
            <table className="compact-table endgame-table">
              <thead>
                <tr>
                  <th className="mono">SPIELER</th>
                  <th className="mono">MÄCHTE</th>
                  <th className="mono col-num">SC</th>
                  <th className="mono col-num">EINH.</th>
                  <th className="mono">STATUS</th>
                </tr>
              </thead>
              <tbody>
                {playerStandings.map(({ player, totalSc, totalUnits, eliminated, isWinner }) => (
                  <tr key={player.id}>
                    <td>{player.name}</td>
                    <td className="mono">
                      <span className="swatch-row">
                        {player.powers.map((pw) => (
                          <span key={pw} className="power-inline">
                            <span
                              className="power-swatch"
                              style={{ backgroundColor: POWER_COLORS[pw] }}
                            />
                            {isMultiPower
                              ? `${POWER_SHORT[pw]} ${countCenters(snapshot, pw)}`
                              : POWER_LABELS[pw]}
                          </span>
                        ))}
                      </span>
                    </td>
                    <td className="mono col-num">{totalSc}</td>
                    <td className="mono col-num">{totalUnits}</td>
                    <td
                      className={`mono ${
                        isWinner
                          ? "tone-ok"
                          : eliminated
                            ? "text-muted"
                            : "text-secondary"
                      }`}
                    >
                      {isWinner
                        ? snapshot.draw_powers.length > 0 && winnerPlayer === null
                          ? "REMIS"
                          : "SIEGER"
                        : eliminated
                          ? "ELIMINIERT"
                          : "AKTIV"}
                    </td>
                  </tr>
                ))}

                {neutralPowerRows.map((pw) => {
                  const sc = countCenters(snapshot, pw);
                  const units = countUnits(snapshot, pw);
                  const isCd = Boolean(snapshot.civil_disorder[pw]);
                  return (
                    <tr key={`neutral-${pw}`}>
                      <td className="text-muted mono">
                        {isCd ? "CIVIL DISORDER" : "OHNE SPIELER"}
                      </td>
                      <td className="mono text-muted">
                        <span className="power-inline">
                          <span
                            className="power-swatch"
                            style={{ backgroundColor: POWER_COLORS[pw] }}
                          />
                          {POWER_LABELS[pw]}
                        </span>
                      </td>
                      <td className="mono col-num text-muted">{sc}</td>
                      <td className="mono col-num text-muted">{units}</td>
                      <td className="mono text-muted">
                        {isPowerEliminated(snapshot, pw) ? "ELIMINIERT" : "INAKTIV"}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>

        <footer className="modal-footer">
          <button
            type="button"
            className="btn-secondary mono"
            onClick={onClose}
          >
            Karte & Historie ansehen
          </button>
          <button
            type="button"
            className="btn-primary mono"
            onClick={onLeaveGame}
          >
            Zurück zur Lobby
          </button>
        </footer>
      </div>
    </div>
  );
}
