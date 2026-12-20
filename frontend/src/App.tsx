import rawMapMapping from "./assets/map_mapping.json";
import type { MapMapping } from "./types/contracts";

const mapMapping: MapMapping = rawMapMapping;

export function App() {
  const locationCount = Object.keys(mapMapping.engine_to_svg).length;
  const coastCount = mapMapping.special_coasts.length;

  return (
    <main
      style={{
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        height: "100%",
        backgroundColor: "var(--bg-canvas)",
        color: "var(--text-primary)",
        fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
        fontSize: "13px",
      }}
    >
      <section
        style={{
          border: "1px solid var(--border-subtle)",
          backgroundColor: "var(--bg-surface)",
          padding: "16px 20px",
          borderRadius: "2px",
        }}
      >
        <div style={{ color: "var(--text-primary)", marginBottom: "6px" }}>
          Diplomacy — Phase 1 Bootstrap
        </div>
        <div style={{ color: "var(--text-secondary)" }}>
          Mapped locations: {locationCount} ({coastCount} special coasts)
        </div>
      </section>
    </main>
  );
}
