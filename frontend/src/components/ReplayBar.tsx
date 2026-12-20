import type { TurnSummary } from "../types/contracts";
import { IconChevronLeft, IconChevronRight, IconHistory } from "./Icons";

interface ReplayBarProps {
  turns: TurnSummary[];
  activeTurnNumber: number | null;
  livePhase: string;
  loading: boolean;
  onSelectTurn: (turnNumber: number | null) => void;
}

export function ReplayBar({
  turns,
  activeTurnNumber,
  livePhase,
  loading,
  onSelectTurn,
}: ReplayBarProps) {
  const isReplay = activeTurnNumber !== null;
  const sorted = [...turns].sort((a, b) => a.turn_number - b.turn_number);
  const currentIdx = isReplay
    ? sorted.findIndex((t) => t.turn_number === activeTurnNumber)
    : -1;

  const canPrev = isReplay ? currentIdx > 0 : sorted.length > 0;
  const canNext = isReplay && currentIdx >= 0;

  const handlePrev = () => {
    if (sorted.length === 0) return;
    if (!isReplay) {
      onSelectTurn(sorted[sorted.length - 1].turn_number);
    } else if (currentIdx > 0) {
      onSelectTurn(sorted[currentIdx - 1].turn_number);
    }
  };

  const handleNext = () => {
    if (!isReplay) return;
    if (currentIdx < sorted.length - 1) {
      onSelectTurn(sorted[currentIdx + 1].turn_number);
    } else {
      onSelectTurn(null);
    }
  };

  return (
    <div className="replay-bar" role="region" aria-label="Phasen-Historie">
      <div className="replay-bar-group">
        <IconHistory className="replay-bar-icon" />
        <span className="replay-bar-label mono">
          {isReplay ? "REPLAY (READ-ONLY)" : "HISTORIE"}
        </span>
      </div>

      <div className="replay-bar-controls">
        <button
          type="button"
          className="btn-icon"
          onClick={handlePrev}
          disabled={!canPrev || loading}
          title="Vorherige Phase"
          aria-label="Vorherige Phase"
        >
          <IconChevronLeft />
        </button>

        <select
          className="replay-select mono"
          value={activeTurnNumber === null ? "LIVE" : String(activeTurnNumber)}
          disabled={loading || sorted.length === 0}
          onChange={(e) => {
            const v = e.target.value;
            onSelectTurn(v === "LIVE" ? null : Number(v));
          }}
          aria-label="Phase auswaehlen"
        >
          {sorted.map((t) => (
            <option key={t.turn_number} value={String(t.turn_number)}>
              #{t.turn_number} {t.phase}
            </option>
          ))}
          <option value="LIVE">LIVE - {livePhase}</option>
        </select>

        <button
          type="button"
          className="btn-icon"
          onClick={handleNext}
          disabled={!canNext || loading}
          title="Naechste Phase"
          aria-label="Naechste Phase"
        >
          <IconChevronRight />
        </button>

        {isReplay && (
          <button
            type="button"
            className="btn-secondary btn-compact mono"
            onClick={() => onSelectTurn(null)}
            disabled={loading}
          >
            LIVE
          </button>
        )}
      </div>
    </div>
  );
}
