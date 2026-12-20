import rawMapMapping from "../assets/map_mapping.json";
import type {
  MapMapping,
  OrderStatus,
  OrderType,
  PowerName,
  UnitType,
} from "../types/contracts";

export const mapMapping: MapMapping = rawMapMapping;

export const POWER_NAMES: PowerName[] = [
  "AUSTRIA",
  "ENGLAND",
  "FRANCE",
  "GERMANY",
  "ITALY",
  "RUSSIA",
  "TURKEY",
];

export const POWER_COLORS: Record<PowerName, string> = {
  ENGLAND: "var(--power-england)",
  FRANCE: "var(--power-france)",
  GERMANY: "var(--power-germany)",
  ITALY: "var(--power-italy)",
  AUSTRIA: "var(--power-austria)",
  RUSSIA: "var(--power-russia)",
  TURKEY: "var(--power-turkey)",
};

export const POWER_LABELS: Record<PowerName, string> = {
  AUSTRIA: "Oesterreich",
  ENGLAND: "England",
  FRANCE: "Frankreich",
  GERMANY: "Deutschland",
  ITALY: "Italien",
  RUSSIA: "Russland",
  TURKEY: "Tuerkei",
};

export const POWER_SHORT: Record<PowerName, string> = {
  AUSTRIA: "AUT",
  ENGLAND: "ENG",
  FRANCE: "FRA",
  GERMANY: "GER",
  ITALY: "ITA",
  RUSSIA: "RUS",
  TURKEY: "TUR",
};

/** Engine codes for all 19 sea provinces (in standard map.svg). */
export const SEA_PROVINCES: ReadonlySet<string> = new Set([
  "ADR",
  "AEG",
  "BAL",
  "BAR",
  "BLA",
  "BOT",
  "EAS",
  "ENG",
  "HEL",
  "ION",
  "IRI",
  "LYO",
  "MAO",
  "NAO",
  "NTH",
  "NWG",
  "SKA",
  "TYS",
  "WES",
]);

/** Engine codes for all 34 supply centers. */
export const SUPPLY_CENTERS: ReadonlySet<string> = new Set([
  "ANK",
  "BEL",
  "BER",
  "BRE",
  "BUD",
  "BUL",
  "CON",
  "DEN",
  "EDI",
  "GRE",
  "HOL",
  "KIE",
  "LON",
  "LVP",
  "MAR",
  "MOS",
  "MUN",
  "NAP",
  "NWY",
  "PAR",
  "POR",
  "ROM",
  "RUM",
  "SER",
  "SEV",
  "SMY",
  "SPA",
  "STP",
  "SWE",
  "TRI",
  "TUN",
  "VEN",
  "VIE",
  "WAR",
]);

export function normalizeLoc(loc: string): string {
  return loc.trim().toUpperCase();
}

export function baseLoc(loc: string): string {
  const norm = normalizeLoc(loc);
  const slash = norm.indexOf("/");
  return slash >= 0 ? norm.slice(0, slash) : norm;
}

export function coastOf(loc: string): string | null {
  const norm = normalizeLoc(loc);
  const slash = norm.indexOf("/");
  return slash >= 0 ? norm.slice(slash + 1) : null;
}

export function engineLocToSvgId(loc: string): string | null {
  const norm = normalizeLoc(loc);
  if (mapMapping.engine_to_svg[norm]) {
    return mapMapping.engine_to_svg[norm];
  }
  const base = baseLoc(norm);
  return mapMapping.engine_to_svg[base] ?? null;
}

export function svgIdToEngineLoc(svgId: string): string | null {
  return mapMapping.svg_to_engine[svgId] ?? null;
}

export function engineLocToCenterId(loc: string): string | null {
  const norm = normalizeLoc(loc);
  if (mapMapping.center_ids[norm]) {
    return mapMapping.center_ids[norm];
  }
  const base = baseLoc(norm);
  return mapMapping.center_ids[base] ?? null;
}

export function isSpecialCoast(loc: string): boolean {
  return mapMapping.special_coasts.includes(normalizeLoc(loc));
}

export function phaseTypeLabel(phaseType: string): string {
  switch (phaseType) {
    case "M":
      return "Bewegung";
    case "R":
      return "Rueckzug";
    case "A":
      return "Aufbau/Abbau";
    case "C":
      return "Ende";
    default:
      return phaseType;
  }
}

export function formatPhase(phase: string): string {
  const match = /^([SFW])(\d{4})([MRA])$/.exec(phase.trim());
  if (!match) return phase;
  const [, season, year, type] = match;
  const seasonName =
    season === "S" ? "Fruehjahr" : season === "F" ? "Herbst" : "Winter";
  return `${seasonName} ${year} (${phaseTypeLabel(type)})`;
}

export interface ParsedVisualOrder {
  raw: string;
  orderType: OrderType;
  unitType: UnitType | null;
  fromLoc: string | null;
  fromSvgId: string | null;
  toLoc: string | null;
  toSvgId: string | null;
  auxFromLoc: string | null;
  auxFromSvgId: string | null;
  viaConvoy: boolean;
}

/**
 * Parse a Diplomacy order string into structured coordinates for map arrows
 * and draft slot tracking. Handles:
 * - "A PAR H"
 * - "A PAR - BUR" / "A LON - NOR VIA"
 * - "A MAR S A PAR" / "A MAR S A PAR - BUR"
 * - "F ENG C A LON - BRE"
 * - "A PAR R BUR"
 * - "A PAR D"
 * - "A PAR B" / "F STP/NC B"
 * - "WAIVE"
 */
export function parseOrderForVisual(orderStr: string): ParsedVisualOrder {
  const raw = orderStr.trim().replace(/\s+/g, " ").toUpperCase();
  if (!raw || raw === "WAIVE") {
    return {
      raw,
      orderType: "WAIVE",
      unitType: null,
      fromLoc: null,
      fromSvgId: null,
      toLoc: null,
      toSvgId: null,
      auxFromLoc: null,
      auxFromSvgId: null,
      viaConvoy: false,
    };
  }

  const tokens = raw.split(" ");
  const unitType: UnitType | null =
    tokens[0] === "A" || tokens[0] === "F" ? tokens[0] : null;
  const fromLoc = unitType && tokens[1] ? tokens[1] : null;
  const fromSvgId = fromLoc ? engineLocToSvgId(fromLoc) : null;
  const verb = tokens[2] ?? "";

  if (verb === "H" || verb === "HOLD") {
    return {
      raw,
      orderType: "HOLD",
      unitType,
      fromLoc,
      fromSvgId,
      toLoc: null,
      toSvgId: null,
      auxFromLoc: null,
      auxFromSvgId: null,
      viaConvoy: false,
    };
  }

  if (verb === "B" || verb === "BUILD") {
    return {
      raw,
      orderType: "BUILD",
      unitType,
      fromLoc,
      fromSvgId,
      toLoc: null,
      toSvgId: null,
      auxFromLoc: null,
      auxFromSvgId: null,
      viaConvoy: false,
    };
  }

  if (verb === "D" || verb === "DISBAND") {
    return {
      raw,
      orderType: "DISBAND",
      unitType,
      fromLoc,
      fromSvgId,
      toLoc: null,
      toSvgId: null,
      auxFromLoc: null,
      auxFromSvgId: null,
      viaConvoy: false,
    };
  }

  if (verb === "-") {
    const toLoc = tokens[3] ?? null;
    const viaConvoy = tokens.includes("VIA");
    return {
      raw,
      orderType: "MOVE",
      unitType,
      fromLoc,
      fromSvgId,
      toLoc,
      toSvgId: toLoc ? engineLocToSvgId(toLoc) : null,
      auxFromLoc: null,
      auxFromSvgId: null,
      viaConvoy,
    };
  }

  if (verb === "R") {
    const toLoc = tokens[3] ?? null;
    return {
      raw,
      orderType: "RETREAT",
      unitType,
      fromLoc,
      fromSvgId,
      toLoc,
      toSvgId: toLoc ? engineLocToSvgId(toLoc) : null,
      auxFromLoc: null,
      auxFromSvgId: null,
      viaConvoy: false,
    };
  }

  if (verb === "S") {
    // S <unit> <loc> [H | - <dest>]
    const auxFromLoc = tokens[4] ?? null;
    const dashIdx = tokens.indexOf("-", 4);
    if (dashIdx >= 0 && tokens[dashIdx + 1]) {
      const toLoc = tokens[dashIdx + 1];
      return {
        raw,
        orderType: "SUPPORT_MOVE",
        unitType,
        fromLoc,
        fromSvgId,
        toLoc,
        toSvgId: engineLocToSvgId(toLoc),
        auxFromLoc,
        auxFromSvgId: auxFromLoc ? engineLocToSvgId(auxFromLoc) : null,
        viaConvoy: false,
      };
    }
    return {
      raw,
      orderType: "SUPPORT_HOLD",
      unitType,
      fromLoc,
      fromSvgId,
      toLoc: auxFromLoc,
      toSvgId: auxFromLoc ? engineLocToSvgId(auxFromLoc) : null,
      auxFromLoc,
      auxFromSvgId: auxFromLoc ? engineLocToSvgId(auxFromLoc) : null,
      viaConvoy: false,
    };
  }

  if (verb === "C") {
    // C A <from> - <dest>
    const auxFromLoc = tokens[4] ?? null;
    const dashIdx = tokens.indexOf("-", 4);
    const toLoc = dashIdx >= 0 ? (tokens[dashIdx + 1] ?? null) : null;
    return {
      raw,
      orderType: "CONVOY",
      unitType,
      fromLoc,
      fromSvgId,
      toLoc,
      toSvgId: toLoc ? engineLocToSvgId(toLoc) : null,
      auxFromLoc,
      auxFromSvgId: auxFromLoc ? engineLocToSvgId(auxFromLoc) : null,
      viaConvoy: true,
    };
  }

  return {
    raw,
    orderType: "HOLD",
    unitType,
    fromLoc,
    fromSvgId,
    toLoc: null,
    toSvgId: null,
    auxFromLoc: null,
    auxFromSvgId: null,
    viaConvoy: false,
  };
}

/**
 * Derive a unit-level key from `last_phase_results` (which maps e.g. `"A PAR"`
 * or `"F STP/NC"` to result tokens like `["bounce"]`, `["dislodged"]`, `["cut"]`,
 * `["void"]`, `[""]`).
 */
export function interpretResultTokens(tokens: string[] | undefined): OrderStatus {
  if (!tokens || tokens.length === 0) return "SUCCEEDED";
  const joined = tokens.join(" ").toLowerCase().trim();
  if (!joined || joined === "ok" || joined === "succeeded") return "SUCCEEDED";
  if (joined.includes("dislodged")) return "DISLODGED";
  if (joined.includes("no convoy")) return "NO_CONVOY";
  if (joined.includes("bounce")) return "BOUNCED";
  if (joined.includes("cut")) return "CUT";
  if (joined.includes("void")) return "VOID";
  return "SUCCEEDED";
}

export function resultTone(
  status: OrderStatus
): "ok" | "warn" | "danger" | "neutral" {
  switch (status) {
    case "SUCCEEDED":
    case "SUBMITTED":
      return "ok";
    case "BOUNCED":
    case "CUT":
    case "AUTO_HOLD":
    case "PENDING":
      return "warn";
    case "DISLODGED":
    case "VOID":
    case "NO_CONVOY":
      return "danger";
    default:
      return "neutral";
  }
}

export function resultLabel(tokens: string[]): string {
  const status = interpretResultTokens(tokens);
  switch (status) {
    case "SUCCEEDED":
      return "OK";
    case "BOUNCED":
      return "BOUNCE";
    case "CUT":
      return "CUT";
    case "DISLODGED":
      return "DISLODGED";
    case "VOID":
      return "VOID";
    case "NO_CONVOY":
      return "NO CONVOY";
    default:
      return tokens.join(" ").toUpperCase() || "OK";
  }
}

/** Match an order string to a key in `results` dict (engine may key by "A PAR" or "PAR"). */
export function findOrderResult(
  orderStr: string,
  results: Record<string, string[]> | null | undefined
): string[] | undefined {
  if (!results) return undefined;
  const parsed = parseOrderForVisual(orderStr);
  if (parsed.raw in results) return results[parsed.raw];
  if (parsed.unitType && parsed.fromLoc) {
    const unitKey = `${parsed.unitType} ${parsed.fromLoc}`;
    if (unitKey in results) return results[unitKey];
    const baseKey = `${parsed.unitType} ${baseLoc(parsed.fromLoc)}`;
    if (baseKey in results) return results[baseKey];
  }
  if (parsed.fromLoc) {
    if (parsed.fromLoc in results) return results[parsed.fromLoc];
    const base = baseLoc(parsed.fromLoc);
    if (base in results) return results[base];
  }
  return undefined;
}
