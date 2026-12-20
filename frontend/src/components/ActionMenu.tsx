import type { PhaseType, UnitLegalOrders } from "../types/contracts";
import {
  IconClose,
  IconConvoy,
  IconDisband,
  IconHold,
  IconMove,
  IconRetreat,
  IconSupport,
} from "./Icons";

interface ActionMenuProps {
  unit: UnitLegalOrders;
  phaseType: PhaseType;
  x: number;
  y: number;
  onHold: () => void;
  onMove: () => void;
  onSupport: () => void;
  onConvoy: () => void;
  onRetreat: () => void;
  onDisband: () => void;
  onClose: () => void;
}

export function ActionMenu({
  unit,
  phaseType,
  x,
  y,
  onHold,
  onMove,
  onSupport,
  onConvoy,
  onRetreat,
  onDisband,
  onClose,
}: ActionMenuProps) {
  const canHold = Boolean(unit.hold);
  const canMove = unit.moves.length > 0;
  const canSupport =
    unit.support_holds.length > 0 || unit.support_moves.length > 0;
  const canConvoy = unit.convoys.length > 0;
  const canRetreat = unit.retreats.length > 0;
  const canDisband = Boolean(unit.disband);

  return (
    <div
      className="action-menu"
      style={{ left: `${x}px`, top: `${y}px` }}
      role="toolbar"
      aria-label={`Befehle fuer ${unit.unit_type} ${unit.loc}`}
      onPointerDown={(e) => e.stopPropagation()}
    >
      <span className="action-menu-loc mono">
        {unit.unit_type} {unit.loc}
      </span>

      {phaseType === "R" ? (
        <>
          <button
            type="button"
            className="action-menu-btn"
            disabled={!canRetreat}
            onClick={onRetreat}
            title="Rueckzug"
            aria-label="Rueckzug"
          >
            <IconRetreat />
          </button>
          <button
            type="button"
            className="action-menu-btn action-menu-btn--danger"
            disabled={!canDisband}
            onClick={onDisband}
            title="Aufloesen"
            aria-label="Aufloesen"
          >
            <IconDisband />
          </button>
        </>
      ) : (
        <>
          <button
            type="button"
            className="action-menu-btn"
            disabled={!canHold}
            onClick={onHold}
            title="Halten (1-Klick)"
            aria-label="Halten"
          >
            <IconHold />
          </button>
          <button
            type="button"
            className="action-menu-btn"
            disabled={!canMove}
            onClick={onMove}
            title="Bewegen"
            aria-label="Bewegen"
          >
            <IconMove />
          </button>
          <button
            type="button"
            className="action-menu-btn"
            disabled={!canSupport}
            onClick={onSupport}
            title="Unterstuetzen (2-Klick)"
            aria-label="Unterstuetzen"
          >
            <IconSupport />
          </button>
          <button
            type="button"
            className="action-menu-btn"
            disabled={!canConvoy}
            onClick={onConvoy}
            title="Konvoi (2-Klick)"
            aria-label="Konvoi"
          >
            <IconConvoy />
          </button>
        </>
      )}

      <button
        type="button"
        className="action-menu-btn action-menu-close"
        onClick={onClose}
        title="Schliessen"
        aria-label="Schliessen"
      >
        <IconClose />
      </button>
    </div>
  );
}
