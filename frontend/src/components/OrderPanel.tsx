import { useState } from "react";
import type {
  GameStateSnapshot,
  PowerLegalOrders,
  PowerName,
  ReplayTurnResponse,
  UnitLegalOrders,
} from "../types/contracts";
import {
  POWER_COLORS,
  POWER_LABELS,
  POWER_SHORT,
  interpretResultTokens,
  parseOrderForVisual,
  resultLabel,
  resultTone,
} from "../utils/mapData";
import { IconCheck, IconEdit, IconTrash, IconWaive } from "./Icons";

type PanelTab = "orders" | "players" | "results";

interface OrderPanelProps {
  snapshot: GameStateSnapshot;
  myPlayerId: string | null;
  myPowers: PowerName[];
  legalOrders: Partial<Record<PowerName, PowerLegalOrders>>;
  draftOrders: Partial<Record<PowerName, string[]>>;
  dirtyPowers: Set<PowerName>;
  uncommandedByPower: Partial<Record<PowerName, UnitLegalOrders[]>>;
  replayTurn: ReplayTurnResponse | null;
  isReady: boolean;
  submitting: boolean;
  canClaimVictory: boolean;
  onEditUnit: (power: PowerName, loc: string) => void;
  onRemoveOrder: (power: PowerName, index: number) => void;
  onClearPower: (power: PowerName) => void;
  onAddWaive: (power: PowerName) => void;
  onSavePowerOrders: (power: PowerName) => Promise<void>;
  onSaveAllOrders: () => Promise<void>;
  onToggleReady: () => Promise<void>;
  onClaimVictory: () => Promise<void>;
}

export function OrderPanel({
  snapshot,
  myPlayerId,
  myPowers,
  legalOrders,
  draftOrders,
  dirtyPowers,
  uncommandedByPower,
  replayTurn,
  isReady,
  submitting,
  canClaimVictory,
  onEditUnit,
  onRemoveOrder,
  onClearPower,
  onAddWaive,
  onSavePowerOrders,
  onSaveAllOrders,
  onToggleReady,
  onClaimVictory,
}: OrderPanelProps) {
  const [tab, setTab] = useState<PanelTab>("orders");
  const isReplay = replayTurn !== null;
  const isCompleted = snapshot.status === "COMPLETED";

  const activeResults = isReplay
    ? replayTurn.results
    : snapshot.last_phase_results;
  const resultEntries = activeResults ? Object.entries(activeResults) : [];

  const totalCenters = (power: PowerName): number =>
    snapshot.centers[power]?.length ?? 0;

  const totalUnits = (power: PowerName): number =>
    snapshot.units[power]?.length ?? 0;

  return (
    <aside className="order-panel" aria-label="Befehle und Status">
      <nav className="panel-tabs" role="tablist">
        <button
          type="button"
          role="tab"
          aria-selected={tab === "orders"}
          className={`panel-tab mono ${tab === "orders" ? "is-active" : ""}`}
          onClick={() => setTab("orders")}
        >
          {isReplay ? "ZÜGE" : "BEFEHLE"}
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "results"}
          className={`panel-tab mono ${tab === "results" ? "is-active" : ""}`}
          onClick={() => setTab("results")}
        >
          ERGEBNIS{resultEntries.length > 0 ? ` (${resultEntries.length})` : ""}
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "players"}
          className={`panel-tab mono ${tab === "players" ? "is-active" : ""}`}
          onClick={() => setTab("players")}
        >
          SPIELER ({snapshot.players.length})
        </button>
      </nav>

      <div className="panel-body">
        {tab === "orders" && isReplay && (
          <div className="panel-section-list">
            <div className="replay-notice mono">
              REPLAY #{replayTurn.turn_number} - {replayTurn.phase} (READ-ONLY)
            </div>
            {Object.entries(replayTurn.orders).map(([powerKey, orders]) => {
              const power = powerKey as PowerName;
              if (!orders || orders.length === 0) return null;
              return (
                <section key={power} className="power-group">
                  <header className="power-group-header">
                    <span className="power-inline">
                      <span
                        className="power-swatch"
                        style={{ backgroundColor: POWER_COLORS[power] }}
                      />
                      <span className="power-group-name mono">
                        {POWER_LABELS[power].toUpperCase()}
                      </span>
                    </span>
                    <span className="mono text-muted">{orders.length}</span>
                  </header>
                  <ul className="order-list">
                    {orders.map((orderStr, idx) => (
                      <li key={`${orderStr}-${idx}`} className="order-row">
                        <span className="order-str mono">{orderStr}</span>
                      </li>
                    ))}
                  </ul>
                </section>
              );
            })}
          </div>
        )}

        {tab === "orders" && !isReplay && (
          <div className="panel-section-list">
            {myPowers.length === 0 ? (
              <div className="panel-empty mono text-muted">
                Keine Macht zugewiesen
              </div>
            ) : (
              myPowers.map((power) => {
                const pl = legalOrders[power];
                const draft = draftOrders[power] ?? [];
                const uncommanded = uncommandedByPower[power] ?? [];
                const adj = pl?.adjustment ?? null;
                const isDirty = dirtyPowers.has(power);
                const buildDelta = adj?.delta ?? 0;
                const canWaive =
                  snapshot.phase_type === "A" &&
                  buildDelta > 0 &&
                  draft.length < buildDelta;

                return (
                  <section key={power} className="power-group">
                    <header className="power-group-header">
                      <span className="power-inline">
                        <span
                          className="power-swatch"
                          style={{ backgroundColor: POWER_COLORS[power] }}
                        />
                        <span className="power-group-name mono">
                          {POWER_LABELS[power].toUpperCase()}
                        </span>
                      </span>
                      <span className="power-stats mono text-secondary">
                        SC {totalCenters(power)} / E {totalUnits(power)}
                      </span>
                    </header>

                    {snapshot.phase_type === "A" && adj && (
                      <div className="adjustment-bar mono">
                        <span>
                          {adj.delta > 0
                            ? `AUFBAU: +${adj.delta} (${draft.length}/${adj.delta})`
                            : adj.delta < 0
                              ? `ABBAU: ${adj.delta} (${draft.length}/${Math.abs(adj.delta)})`
                              : "KEINE ÄNDERUNG"}
                        </span>
                        {canWaive && !isCompleted && (
                          <button
                            type="button"
                            className="btn-secondary btn-compact mono"
                            onClick={() => onAddWaive(power)}
                          >
                            <IconWaive />
                            <span>WAIVE</span>
                          </button>
                        )}
                      </div>
                    )}

                    <ul className="order-list">
                      {draft.map((orderStr, idx) => {
                        const parsed = parseOrderForVisual(orderStr);
                        const canEdit =
                          !isCompleted &&
                          snapshot.phase_type !== "A" &&
                          parsed.fromLoc !== null;
                        return (
                          <li
                            key={`${orderStr}-${idx}`}
                            className="order-row"
                          >
                            <span className="order-str mono">{orderStr}</span>
                            {!isCompleted && (
                              <span className="order-actions">
                                {canEdit && parsed.fromLoc && (
                                  <button
                                    type="button"
                                    className="btn-icon"
                                    onClick={() =>
                                      onEditUnit(power, parsed.fromLoc!)
                                    }
                                    title="Befehl ändern"
                                    aria-label={`Befehl für ${parsed.fromLoc} ändern`}
                                  >
                                    <IconEdit />
                                  </button>
                                )}
                                <button
                                  type="button"
                                  className="btn-icon"
                                  onClick={() => onRemoveOrder(power, idx)}
                                  title="Befehl entfernen"
                                  aria-label={`Befehl ${orderStr} entfernen`}
                                >
                                  <IconTrash />
                                </button>
                              </span>
                            )}
                          </li>
                        );
                      })}

                      {uncommanded.map((unit) => (
                        <li
                          key={`auto-${unit.loc}`}
                          className="order-row order-row--auto"
                        >
                          <span className="order-str mono">
                            {unit.unit_type} {unit.loc}{" "}
                            <span className="auto-tag">
                              {snapshot.phase_type === "R"
                                ? "AUTO-AUFLÖSEN"
                                : "AUTO-HALTEN"}
                            </span>
                          </span>
                          {!isCompleted && (
                            <span className="order-actions">
                              <button
                                type="button"
                                className="btn-icon"
                                onClick={() => onEditUnit(power, unit.loc)}
                                title={`Befehl für ${unit.unit_type} ${unit.loc} setzen`}
                                aria-label={`Befehl für ${unit.unit_type} ${unit.loc} setzen`}
                              >
                                <IconEdit />
                              </button>
                            </span>
                          )}
                        </li>
                      ))}

                      {draft.length === 0 &&
                        uncommanded.length === 0 &&
                        snapshot.phase_type !== "A" && (
                          <li className="order-row text-muted mono">
                            Keine aktiven Einheiten
                          </li>
                        )}
                    </ul>

                    {!isCompleted && (
                      <div className="power-group-footer">
                        <span
                          className={`mono save-state ${isDirty ? "is-warn" : "is-muted"}`}
                        >
                          {isDirty ? "ENTWURF UNGESPEICHERT" : "GESPEICHERT"}
                        </span>
                        <div className="power-group-btns">
                          {draft.length > 0 && (
                            <button
                              type="button"
                              className="btn-ghost btn-compact mono"
                              disabled={submitting}
                              onClick={() => onClearPower(power)}
                            >
                              Leeren
                            </button>
                          )}
                          <button
                            type="button"
                            className="btn-secondary btn-compact mono"
                            disabled={submitting || !isDirty}
                            onClick={() => void onSavePowerOrders(power)}
                          >
                            Speichern
                          </button>
                        </div>
                      </div>
                    )}
                  </section>
                );
              })
            )}
          </div>
        )}

        {tab === "results" && (
          <div className="panel-section-list">
            {resultEntries.length === 0 ? (
              <div className="panel-empty mono text-muted">
                Noch keine ausgewerteten Ergebnisse
              </div>
            ) : (
              <ul className="result-list">
                {resultEntries.map(([key, tokens]) => {
                  const status = interpretResultTokens(tokens);
                  const tone = resultTone(status);
                  return (
                    <li key={key} className="result-row">
                      <span className="mono result-key">{key}</span>
                      <span className={`mono result-status tone-${tone}`}>
                        {resultLabel(tokens)}
                      </span>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        )}

        {tab === "players" && (
          <div className="panel-section-list">
            <ul className="player-roster">
              {snapshot.players.map((p) => {
                const isMe = p.id === myPlayerId;
                return (
                  <li key={p.id} className="player-row">
                    <div className="player-row-top">
                      <span className="player-name">
                        <span
                          className={`status-dot ${p.is_ready ? "is-ok" : p.connected ? "is-warn" : "is-muted"}`}
                        />
                        {p.name}
                        {isMe ? (
                          <span className="text-muted mono"> (DU)</span>
                        ) : null}
                      </span>
                      <span
                        className={`mono player-ready-label ${p.is_ready ? "tone-ok" : "text-muted"}`}
                      >
                        {p.is_ready ? "BEREIT" : "OFFEN"}
                      </span>
                    </div>
                    <div className="player-row-powers mono">
                      {p.powers.map((pw) => (
                        <span key={pw} className="power-inline">
                          <span
                            className="power-swatch"
                            style={{ backgroundColor: POWER_COLORS[pw] }}
                          />
                          {POWER_SHORT[pw]} {totalCenters(pw)}
                        </span>
                      ))}
                    </div>
                  </li>
                );
              })}
            </ul>

            {Object.entries(snapshot.civil_disorder)
              .filter(([, active]) => active)
              .map(([pw]) => {
                const power = pw as PowerName;
                return (
                  <div key={power} className="disorder-row mono">
                    <span className="power-inline">
                      <span
                        className="power-swatch"
                        style={{ backgroundColor: POWER_COLORS[power] }}
                      />
                      {POWER_SHORT[power]}
                    </span>
                    <span className="text-muted">CIVIL DISORDER</span>
                  </div>
                );
              })}
          </div>
        )}
      </div>

      {!isReplay && !isCompleted && (
        <footer className="panel-footer">
          {canClaimVictory && (
            <button
              type="button"
              className="btn-secondary mono panel-footer-btn"
              disabled={submitting}
              onClick={() => void onClaimVictory()}
            >
              Sieg beanspruchen
            </button>
          )}
          {dirtyPowers.size > 0 && (
            <button
              type="button"
              className="btn-secondary mono panel-footer-btn"
              disabled={submitting}
              onClick={() => void onSaveAllOrders()}
            >
              Alle Entwürfe speichern ({dirtyPowers.size})
            </button>
          )}
          <button
            type="button"
            className={`${isReady ? "btn-ready-active" : "btn-primary"} mono panel-footer-btn`}
            disabled={submitting}
            onClick={() => void onToggleReady()}
          >
            {isReady ? (
              <>
                <IconCheck />
                <span>Bereit (Klick zum Aufheben)</span>
              </>
            ) : (
              <span>Bereit melden</span>
            )}
          </button>
        </footer>
      )}
    </aside>
  );
}
