import { useState, type FormEvent } from "react";
import type { PowerName, PresetTemplate } from "../types/contracts";
import { POWER_COLORS, POWER_SHORT } from "../utils/mapData";

interface TemplateBarProps {
  myPowers: PowerName[];
  selectedPower: PowerName | null;
  onSelectPower: (power: PowerName) => void;
  presets: PresetTemplate[];
  disabled: boolean;
  onApplyPreset: (power: PowerName, orders: string[]) => void;
  onSubmitNotation: (power: PowerName, orderStr: string) => void;
}

export function TemplateBar({
  myPowers,
  selectedPower,
  onSelectPower,
  presets,
  disabled,
  onApplyPreset,
  onSubmitNotation,
}: TemplateBarProps) {
  const [notation, setNotation] = useState("");
  const activePower = selectedPower ?? myPowers[0] ?? null;
  const powerPresets = activePower
    ? presets.filter((p) => p.power === activePower)
    : [];

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!activePower || !notation.trim() || disabled) return;
    onSubmitNotation(activePower, notation.trim().toUpperCase());
    setNotation("");
  };

  return (
    <div className="template-bar">
      <div className="template-bar-presets">
        {myPowers.length > 1 && (
          <div className="template-power-switch" role="tablist">
            {myPowers.map((p) => (
              <button
                key={p}
                type="button"
                role="tab"
                aria-selected={p === activePower}
                className={`template-power-btn mono ${p === activePower ? "is-active" : ""}`}
                onClick={() => onSelectPower(p)}
              >
                <span
                  className="power-swatch"
                  style={{ backgroundColor: POWER_COLORS[p] }}
                />
                {POWER_SHORT[p]}
              </button>
            ))}
          </div>
        )}

        <span className="template-label mono">MUSTER</span>

        {powerPresets.length === 0 ? (
          <span className="template-empty mono">Keine Vorlagen</span>
        ) : (
          <div className="template-list">
            {powerPresets.map((preset) => (
              <button
                key={preset.id}
                type="button"
                className="btn-template mono"
                disabled={disabled}
                title={preset.description || preset.orders.join(", ")}
                onClick={() => onApplyPreset(preset.power, preset.orders)}
              >
                {preset.name}
              </button>
            ))}
          </div>
        )}
      </div>

      <form className="template-notation-form" onSubmit={handleSubmit}>
        <input
          type="text"
          className="input-field input-notation mono"
          value={notation}
          disabled={disabled || !activePower}
          onChange={(e) => setNotation(e.target.value)}
          placeholder="Notation: A PAR - BUR"
          aria-label="Befehl in Text-Notation eingeben"
          spellCheck={false}
          autoComplete="off"
        />
        <button
          type="submit"
          className="btn-secondary btn-compact mono"
          disabled={disabled || !activePower || !notation.trim()}
        >
          +
        </button>
      </form>
    </div>
  );
}
