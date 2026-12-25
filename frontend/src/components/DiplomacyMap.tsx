import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type PointerEvent as ReactPointerEvent,
} from "react";
import mapSvgRaw from "../assets/map.svg?raw";
import type {
  GameStateSnapshot,
  PhaseType,
  PowerName,
  UnitLegalOrders,
  UnitRef,
} from "../types/contracts";
import type {
  HighlightTargets,
  OrderBuilderState,
  SubPickerState,
} from "../state/useOrderBuilder";
import {
  POWER_COLORS,
  SEA_PROVINCES,
  SUPPLY_CENTERS,
  baseLoc,
  engineLocToCenterId,
  engineLocToSvgId,
  findOrderResult,
  interpretResultTokens,
  mapMapping,
  parseOrderForVisual,
  resultTone,
  svgIdToEngineLoc,
} from "../utils/mapData";
import { ActionMenu } from "./ActionMenu";
import { IconClose, IconMinus, IconPlus, IconReset } from "./Icons";

interface Point {
  x: number;
  y: number;
}

const SVG_WIDTH = 1524;
const SVG_HEIGHT = 1357;
const MIN_SCALE = 0.6;
const MAX_SCALE = 4.5;
const DRAG_THRESHOLD_PX = 5;

function parsePathStart(d: string | null): Point | null {
  if (!d) return null;
  const match = /[mM]\s*(-?[\d.]+)[,\s]+(-?[\d.]+)/.exec(d);
  if (!match) return null;
  return { x: Number(match[1]), y: Number(match[2]) };
}

function getSvgElementByIdSafe(
  svg: SVGSVGElement,
  id: string
): Element | null {
  return svg.getElementById(id);
}

function readCenterPoints(svg: SVGSVGElement): Record<string, Point> {
  const points: Record<string, Point> = {};
  for (const [engineLoc, centerId] of Object.entries(mapMapping.center_ids)) {
    const el = getSvgElementByIdSafe(svg, centerId);
    if (!el) continue;
    let pt: Point | null = null;
    if (typeof (el as SVGGraphicsElement).getBBox === "function") {
      try {
        const box = (el as SVGGraphicsElement).getBBox();
        if (box.width > 0 || box.height > 0) {
          pt = { x: box.x + box.width / 2, y: box.y + box.height / 2 };
        }
      } catch {
        pt = null;
      }
    }
    if (!pt) {
      pt = parsePathStart(el.getAttribute("d"));
    }
    if (pt) {
      points[engineLoc] = pt;
    }
  }
  return points;
}

interface DiplomacyMapProps {
  snapshot: GameStateSnapshot;
  myPowers: PowerName[];
  builder: OrderBuilderState;
  selectedUnitLegal: UnitLegalOrders | null;
  highlights: HighlightTargets;
  draftOrders: Partial<Record<PowerName, string[]>>;
  replayOrders: Partial<Record<PowerName, string[]>> | null;
  orderResults: Record<string, string[]> | null;
  modeHint: string | null;
  readOnly: boolean;
  onProvinceClick: (engineLoc: string, svgId: string) => void;
  onActionHold: () => void;
  onActionMove: () => void;
  onActionSupport: () => void;
  onActionConvoy: () => void;
  onActionRetreat: () => void;
  onActionDisband: () => void;
  onCloseMenu: () => void;
  onPickSubChoice: (orderStr: string) => void;
  onCancelSubPicker: () => void;
}

interface ArrowGeom {
  key: string;
  orderType: string;
  x1: number;
  y1: number;
  x2: number;
  y2: number;
  auxX?: number;
  auxY?: number;
  color: string;
  strokeWidth: number;
  dashed: boolean;
  dotted: boolean;
  tone: "ok" | "warn" | "danger" | "neutral";
  failed: boolean;
  viaConvoy: boolean;
}

export function DiplomacyMap({
  snapshot,
  myPowers,
  builder,
  selectedUnitLegal,
  highlights,
  draftOrders,
  replayOrders,
  orderResults,
  modeHint,
  readOnly,
  onProvinceClick,
  onActionHold,
  onActionMove,
  onActionSupport,
  onActionConvoy,
  onActionRetreat,
  onActionDisband,
  onCloseMenu,
  onPickSubChoice,
  onCancelSubPicker,
}: DiplomacyMapProps) {
  const viewportRef = useRef<HTMLDivElement | null>(null);
  const svgContainerRef = useRef<HTMLDivElement | null>(null);
  const dragRef = useRef<{
    pointerId: number;
    startX: number;
    startY: number;
    originX: number;
    originY: number;
    moved: boolean;
  } | null>(null);
  const userTransformedRef = useRef(false);

  const [transform, setTransform] = useState({ x: 0, y: 0, scale: 1 });
  const [centers, setCenters] = useState<Record<string, Point>>({});
  const [viewportSize, setViewportSize] = useState({ width: 900, height: 640 });
  const [showCodes, setShowCodes] = useState(false);

  // Inject raw SVG once (avoid re-parsing 2MB SVG on every React render).
  useEffect(() => {
    const container = svgContainerRef.current;
    if (!container) return;
    container.innerHTML = mapSvgRaw;
    const svgEl = container.querySelector("svg");
    if (!svgEl) return;

    svgEl.classList.add("diplomacy-base-svg");
    svgEl.setAttribute("preserveAspectRatio", "xMidYMid meet");
    svgEl.style.width = `${SVG_WIDTH}px`;
    svgEl.style.height = `${SVG_HEIGHT}px`;
    svgEl.style.display = "block";

    // Force provinces layer visible & centers measurable via visibility:hidden
    const provincesGroup = getSvgElementByIdSafe(svgEl, "provinces") as
      | SVGGElement
      | null;
    if (provincesGroup) {
      provincesGroup.style.display = "inline";
    }
    const scGroup = getSvgElementByIdSafe(svgEl, "supply-centers") as
      | SVGGElement
      | null;
    if (scGroup) {
      scGroup.style.display = "inline";
      scGroup.style.visibility = "hidden";
      scGroup.style.pointerEvents = "none";
    }
    const pcGroup = getSvgElementByIdSafe(svgEl, "province-centers") as
      | SVGGElement
      | null;
    if (pcGroup) {
      pcGroup.style.display = "inline";
      pcGroup.style.visibility = "hidden";
      pcGroup.style.pointerEvents = "none";
    }

    // Read all 81 center positions via safe getElementById lookups.
    const pts = readCenterPoints(svgEl);
    setCenters(pts);

    // Tag base sea vs land classes on mapped province elements.
    for (const [engineLoc, svgId] of Object.entries(mapMapping.engine_to_svg)) {
      const el = getSvgElementByIdSafe(svgEl, svgId);
      if (!el) continue;
      if (mapMapping.special_coasts.includes(engineLoc)) {
        el.classList.add("map-special-coast");
        el.setAttribute("pointer-events", "none");
        continue;
      }
      el.classList.add("map-province");
      if (SEA_PROVINCES.has(baseLoc(engineLoc))) {
        el.classList.add("map-province--sea");
      } else {
        el.classList.add("map-province--land");
      }
    }
  }, []);

  // Measure viewport size and fit SVG cleanly.
  const fitToViewport = useCallback(() => {
    const vp = viewportRef.current;
    if (!vp) return;
    const rect = vp.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return;
    userTransformedRef.current = false;
    setViewportSize({ width: rect.width, height: rect.height });
    const scale = Math.min(rect.width / SVG_WIDTH, rect.height / SVG_HEIGHT);
    const x = (rect.width - SVG_WIDTH * scale) / 2;
    const y = (rect.height - SVG_HEIGHT * scale) / 2;
    setTransform({ x, y, scale });
  }, []);

  useEffect(() => {
    fitToViewport();
    const rafId = window.requestAnimationFrame(fitToViewport);
    const vp = viewportRef.current;
    if (!vp || typeof ResizeObserver === "undefined") {
      return () => window.cancelAnimationFrame(rafId);
    }
    const ro = new ResizeObserver(() => {
      const rect = vp.getBoundingClientRect();
      if (rect.width <= 0 || rect.height <= 0) return;
      setViewportSize((prev) => {
        if (Math.abs(prev.width - rect.width) > 1 || Math.abs(prev.height - rect.height) > 1) {
          fitToViewport();
        }
        return { width: rect.width, height: rect.height };
      });
    });
    ro.observe(vp);
    return () => {
      window.cancelAnimationFrame(rafId);
      ro.disconnect();
    };
  }, [fitToViewport]);

  // Track owned supply centers strictly from `snapshot.centers` (Fall capture only)
  // and subtle influence strictly for non-SC land provinces.
  const centerOwner = useMemo(() => {
    const owner: Record<string, PowerName> = {};
    for (const [powerKey, locs] of Object.entries(snapshot.centers)) {
      const power = powerKey as PowerName;
      for (const loc of locs ?? []) {
        owner[baseLoc(loc)] = power;
      }
    }
    return owner;
  }, [snapshot.centers]);

  const nonScInfluence = useMemo(() => {
    const owner: Record<string, PowerName> = {};
    for (const [powerKey, locs] of Object.entries(snapshot.influence)) {
      const power = powerKey as PowerName;
      for (const loc of locs ?? []) {
        const base = baseLoc(loc);
        if (!SUPPLY_CENTERS.has(base)) {
          owner[base] = power;
        }
      }
    }
    return owner;
  }, [snapshot.influence]);

  // Update province fills & highlights on the mounted SVG without re-mounting.
  useEffect(() => {
    const container = svgContainerRef.current;
    const svgEl = container?.querySelector("svg");
    if (!svgEl) return;

    for (const [engineLoc, svgId] of Object.entries(mapMapping.engine_to_svg)) {
      if (mapMapping.special_coasts.includes(engineLoc)) continue;
      const el = getSvgElementByIdSafe(svgEl, svgId) as SVGElement | null;
      if (!el) continue;

      const base = baseLoc(engineLoc);
      const isSea = SEA_PROVINCES.has(base);
      const isSc = SUPPLY_CENTERS.has(base);
      const scOwner = isSc ? centerOwner[base] : undefined;
      const infOwner = !isSc ? nonScInfluence[base] : undefined;

      const isSelected =
        builder.selectedUnitLoc !== null &&
        baseLoc(builder.selectedUnitLoc) === base;
      const isMove = highlights.moveTargets.has(base);
      const isSupport = highlights.supportTargets.has(base);
      const isConvoy = highlights.convoyTargets.has(base);
      const isBuild = highlights.buildTargets.has(base);
      const isDisband = highlights.disbandTargets.has(base);

      if (isSea) {
        el.style.fill = "var(--map-sea)";
        el.style.fillOpacity = "1";
      } else if (scOwner) {
        el.style.fill = POWER_COLORS[scOwner];
        el.style.fillOpacity = isMove || isBuild ? "0.54" : "0.36";
      } else if (infOwner) {
        el.style.fill = POWER_COLORS[infOwner];
        el.style.fillOpacity = isMove || isBuild ? "0.34" : "0.16";
      } else {
        el.style.fill = "var(--map-land-neutral)";
        el.style.fillOpacity = "1";
      }

      el.classList.toggle("is-selected", isSelected);
      el.classList.toggle("is-hl-move", isMove);
      el.classList.toggle("is-hl-support", isSupport);
      el.classList.toggle("is-hl-convoy", isConvoy);
      el.classList.toggle("is-hl-build", isBuild);
      el.classList.toggle("is-hl-disband", isDisband);
    }
  }, [builder.selectedUnitLoc, centerOwner, highlights, nonScInfluence]);

  const handleSvgClick = useCallback(
    (clientX: number, clientY: number) => {
      const container = svgContainerRef.current;
      const svgEl = container?.querySelector("svg");
      if (!svgEl) return;

      const target = document.elementFromPoint(clientX, clientY);
      if (!target) return;

      const provinceEl = target.closest("[id]");
      const id = provinceEl?.getAttribute("id");
      if (!id) {
        onCloseMenu();
        return;
      }

      const engineLoc = svgIdToEngineLoc(id);
      if (engineLoc) {
        onProvinceClick(engineLoc, id);
      } else {
        // Fallback: try nearest center point within reasonable SVG distance
        const rect = svgEl.getBoundingClientRect();
        const svgX = (clientX - rect.left) / (rect.width / SVG_WIDTH);
        const svgY = (clientY - rect.top) / (rect.height / SVG_HEIGHT);
        let bestLoc: string | null = null;
        let bestDist = 34;
        for (const [loc, pt] of Object.entries(centers)) {
          if (mapMapping.special_coasts.includes(loc)) continue;
          const d = Math.hypot(pt.x - svgX, pt.y - svgY);
          if (d < bestDist) {
            bestDist = d;
            bestLoc = loc;
          }
        }
        if (bestLoc) {
          const bestSvg = engineLocToSvgId(bestLoc);
          if (bestSvg) {
            onProvinceClick(bestLoc, bestSvg);
            return;
          }
        }
        onCloseMenu();
      }
    },
    [centers, onCloseMenu, onProvinceClick]
  );

  const handlePointerDown = (e: ReactPointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    dragRef.current = {
      pointerId: e.pointerId,
      startX: e.clientX,
      startY: e.clientY,
      originX: transform.x,
      originY: transform.y,
      moved: false,
    };
  };

  const handlePointerMove = (e: ReactPointerEvent<HTMLDivElement>) => {
    const drag = dragRef.current;
    if (!drag || drag.pointerId !== e.pointerId) return;
    const dx = e.clientX - drag.startX;
    const dy = e.clientY - drag.startY;
    if (!drag.moved && Math.hypot(dx, dy) >= DRAG_THRESHOLD_PX) {
      drag.moved = true;
    }
    if (drag.moved) {
      userTransformedRef.current = true;
      setTransform((prev) => ({
        ...prev,
        x: drag.originX + dx,
        y: drag.originY + dy,
      }));
    }
  };

  const handlePointerUp = (e: ReactPointerEvent<HTMLDivElement>) => {
    const drag = dragRef.current;
    if (!drag || drag.pointerId !== e.pointerId) return;
    dragRef.current = null;
    if (!drag.moved) {
      handleSvgClick(e.clientX, e.clientY);
    }
  };

  useEffect(() => {
    const vp = viewportRef.current;
    if (!vp) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const rect = vp.getBoundingClientRect();
      const mouseX = e.clientX - rect.left;
      const mouseY = e.clientY - rect.top;
      const factor = e.deltaY < 0 ? 1.15 : 1 / 1.15;
      userTransformedRef.current = true;

      setTransform((prev) => {
        const nextScale = Math.min(
          MAX_SCALE,
          Math.max(MIN_SCALE * 0.6, prev.scale * factor)
        );
        const ratio = nextScale / prev.scale;
        return {
          scale: nextScale,
          x: mouseX - (mouseX - prev.x) * ratio,
          y: mouseY - (mouseY - prev.y) * ratio,
        };
      });
    };
    vp.addEventListener("wheel", onWheel, { passive: false });
    return () => {
      vp.removeEventListener("wheel", onWheel);
    };
  }, []);

  const zoomBy = (factor: number) => {
    const cx = viewportSize.width / 2;
    const cy = viewportSize.height / 2;
    userTransformedRef.current = true;
    setTransform((prev) => {
      const nextScale = Math.min(
        MAX_SCALE,
        Math.max(MIN_SCALE * 0.6, prev.scale * factor)
      );
      const ratio = nextScale / prev.scale;
      return {
        scale: nextScale,
        x: cx - (cx - prev.x) * ratio,
        y: cy - (cy - prev.y) * ratio,
      };
    });
  };

  const getPoint = useCallback(
    (loc: string | null): Point | null => {
      if (!loc) return null;
      const norm = loc.toUpperCase();
      if (centers[norm]) return centers[norm];
      const base = baseLoc(norm);
      if (centers[base]) return centers[base];
      return null;
    },
    [centers]
  );

  // Convert SVG coords to viewport coords for floating ActionMenu / SubPicker
  const svgToViewport = useCallback(
    (pt: Point): Point => ({
      x: transform.x + pt.x * transform.scale,
      y: transform.y + pt.y * transform.scale,
    }),
    [transform]
  );

  const clampMenuPos = useCallback(
    (pt: Point, menuW = 240, menuH = 44): Point => ({
      x: Math.max(8, Math.min(viewportSize.width - menuW - 8, pt.x + 18)),
      y: Math.max(8, Math.min(viewportSize.height - menuH - 8, pt.y - 22)),
    }),
    [viewportSize]
  );

  // Identify dislodged units accurately by power + unit_type + base province
  // so occupying attackers in the same province are NOT flagged as dislodged.
  const dislodgedKeys = useMemo(() => {
    const set = new Set<string>();
    for (const [powerKey, retreatsByUnit] of Object.entries(snapshot.retreats)) {
      const power = powerKey as PowerName;
      for (const unitStr of Object.keys(retreatsByUnit ?? {})) {
        const parts = unitStr.trim().toUpperCase().split(/\s+/);
        if (parts.length >= 2) {
          set.add(`${power}:${parts[0]}:${baseLoc(parts[1])}`);
        }
      }
    }
    return set;
  }, [snapshot.retreats]);

  // Flatten all units and render dislodged units on top in SVG z-order.
  const allUnits = useMemo<UnitRef[]>(() => {
    const normal: UnitRef[] = [];
    const dislodged: UnitRef[] = [];
    for (const [powerKey, units] of Object.entries(snapshot.units)) {
      const power = powerKey as PowerName;
      for (const u of units ?? []) {
        const key = `${power}:${u.unit_type}:${baseLoc(u.loc)}`;
        if (dislodgedKeys.has(key)) {
          dislodged.push({ ...u, power });
        } else {
          normal.push({ ...u, power });
        }
      }
    }
    return [...normal, ...dislodged];
  }, [dislodgedKeys, snapshot.units]);

  // Build order arrow overlay geometry (live drafts OR replay orders)
  const orderSource = replayOrders ?? draftOrders;
  const arrows = useMemo<ArrowGeom[]>(() => {
    const result: ArrowGeom[] = [];
    for (const [powerKey, orders] of Object.entries(orderSource)) {
      const power = powerKey as PowerName;
      const baseColor = POWER_COLORS[power];
      for (const orderStr of orders ?? []) {
        const parsed = parseOrderForVisual(orderStr);
        const fromPt = getPoint(parsed.fromLoc);
        if (!fromPt) continue;

        const rawRes =
          replayOrders !== null && orderResults
            ? findOrderResult(orderStr, orderResults)
            : undefined;
        const tone = rawRes
          ? resultTone(interpretResultTokens(rawRes))
          : "neutral";
        // Always keep arrow shafts in the owning power color so status tones
        // never masquerade as Turkey yellow, Italy green, or Austria red.
        const strokeColor = baseColor;
        const failed =
          replayOrders !== null && (tone === "warn" || tone === "danger");

        const isDislodgedOrder =
          parsed.orderType === "RETREAT" ||
          (parsed.orderType === "DISBAND" &&
            snapshot.phase_type === "R" &&
            parsed.unitType !== null &&
            parsed.fromLoc !== null &&
            dislodgedKeys.has(
              `${power}:${parsed.unitType}:${baseLoc(parsed.fromLoc)}`
            ));
        const ox = isDislodgedOrder ? 14 : 0;
        const oy = isDislodgedOrder ? -14 : 0;

        if (parsed.orderType === "MOVE" || parsed.orderType === "RETREAT") {
          const toPt = getPoint(parsed.toLoc);
          if (!toPt) continue;
          result.push({
            key: `${power}:${orderStr}`,
            orderType: parsed.orderType,
            x1: fromPt.x + ox,
            y1: fromPt.y + oy,
            x2: toPt.x,
            y2: toPt.y,
            color: strokeColor,
            strokeWidth: 4,
            dashed: parsed.orderType === "RETREAT",
            dotted: parsed.viaConvoy,
            tone,
            failed,
            viaConvoy: parsed.viaConvoy,
          });
        } else if (parsed.orderType === "SUPPORT_HOLD") {
          const toPt = getPoint(parsed.auxFromLoc);
          if (!toPt) continue;
          result.push({
            key: `${power}:${orderStr}`,
            orderType: "SUPPORT_HOLD",
            x1: fromPt.x,
            y1: fromPt.y,
            x2: toPt.x,
            y2: toPt.y,
            color: strokeColor,
            strokeWidth: 3.5,
            dashed: true,
            dotted: false,
            tone,
            failed,
            viaConvoy: false,
          });
        } else if (parsed.orderType === "SUPPORT_MOVE") {
          const auxPt = getPoint(parsed.auxFromLoc);
          const toPt = getPoint(parsed.toLoc);
          if (!toPt) continue;
          result.push({
            key: `${power}:${orderStr}`,
            orderType: "SUPPORT_MOVE",
            x1: fromPt.x,
            y1: fromPt.y,
            x2: toPt.x,
            y2: toPt.y,
            auxX: auxPt?.x,
            auxY: auxPt?.y,
            color: strokeColor,
            strokeWidth: 3.5,
            dashed: true,
            dotted: false,
            tone,
            failed,
            viaConvoy: false,
          });
        } else if (parsed.orderType === "CONVOY") {
          const auxPt = getPoint(parsed.auxFromLoc);
          const toPt = getPoint(parsed.toLoc);
          if (!auxPt || !toPt) continue;
          result.push({
            key: `${power}:${orderStr}`,
            orderType: "CONVOY",
            x1: fromPt.x,
            y1: fromPt.y,
            x2: toPt.x,
            y2: toPt.y,
            auxX: auxPt.x,
            auxY: auxPt.y,
            color: strokeColor,
            strokeWidth: 3.5,
            dashed: false,
            dotted: true,
            tone,
            failed,
            viaConvoy: true,
          });
        } else if (
          parsed.orderType === "HOLD" ||
          parsed.orderType === "BUILD" ||
          parsed.orderType === "DISBAND"
        ) {
          result.push({
            key: `${power}:${orderStr}`,
            orderType: parsed.orderType,
            x1: fromPt.x + ox,
            y1: fromPt.y + oy,
            x2: fromPt.x + ox,
            y2: fromPt.y + oy,
            color: strokeColor,
            strokeWidth: 3,
            dashed: false,
            dotted: false,
            tone,
            failed,
            viaConvoy: false,
          });
        }
      }
    }
    return result;
  }, [dislodgedKeys, getPoint, orderResults, orderSource, replayOrders, snapshot.phase_type]);

  const showActionMenu =
    !readOnly &&
    builder.mode === "MENU" &&
    selectedUnitLegal !== null &&
    builder.selectedUnitLoc !== null &&
    builder.subPicker === null;

  const actionMenuPt = useMemo(() => {
    if (!showActionMenu || !builder.selectedUnitLoc) return null;
    const svgPt = getPoint(builder.selectedUnitLoc);
    if (!svgPt) return null;
    return clampMenuPos(svgToViewport(svgPt), 270, 40);
  }, [
    builder.selectedUnitLoc,
    clampMenuPos,
    getPoint,
    showActionMenu,
    svgToViewport,
  ]);

  const subPickerPt = useMemo(() => {
    if (!builder.subPicker) return null;
    const svgPt = getPoint(builder.subPicker.anchorLoc);
    if (!svgPt) return null;
    return clampMenuPos(svgToViewport(svgPt), 220, 140);
  }, [builder.subPicker, clampMenuPos, getPoint, svgToViewport]);

  const scPoints = useMemo(() => {
    const out: Array<{ loc: string; pt: Point; owner: PowerName | null }> = [];
    for (const loc of SUPPLY_CENTERS) {
      const centerId = engineLocToCenterId(loc);
      const pt = centerId ? centers[loc] : null;
      if (!pt) continue;
      out.push({ loc, pt, owner: centerOwner[loc] ?? null });
    }
    return out;
  }, [centerOwner, centers]);

  const occupiedBases = useMemo(() => {
    const set = new Set<string>();
    for (const u of allUnits) {
      set.add(baseLoc(u.loc));
    }
    return set;
  }, [allUnits]);

  const codePoints = useMemo(() => {
    if (!showCodes) return [];
    const out: Array<{ loc: string; x: number; y: number }> = [];
    for (const loc of Object.keys(mapMapping.engine_to_svg)) {
      if (mapMapping.special_coasts.includes(loc)) continue;
      const pt = centers[loc];
      if (!pt) continue;
      const dy = occupiedBases.has(loc)
        ? 25
        : SUPPLY_CENTERS.has(loc)
          ? 17
          : 0;
      out.push({ loc, x: pt.x, y: pt.y + dy });
    }
    return out;
  }, [centers, occupiedBases, showCodes]);

  const targetPoints = useMemo(() => {
    const out: Array<{
      loc: string;
      svgId: string;
      pt: Point;
      kind: "move" | "support" | "convoy" | "build" | "disband";
    }> = [];
    const pushSet = (
      set: Set<string>,
      kind: "move" | "support" | "convoy" | "build" | "disband"
    ) => {
      for (const loc of set) {
        const pt = getPoint(loc);
        const svgId = engineLocToSvgId(loc);
        if (!pt || !svgId) continue;
        out.push({ loc, svgId, pt, kind });
      }
    };
    pushSet(highlights.moveTargets, "move");
    pushSet(highlights.supportTargets, "support");
    pushSet(highlights.convoyTargets, "convoy");
    pushSet(highlights.buildTargets, "build");
    pushSet(highlights.disbandTargets, "disband");
    return out;
  }, [getPoint, highlights]);

  return (
    <div
      ref={viewportRef}
      className="map-viewport"
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerUp}
    >
      <div
        className="map-stage"
        style={{
          width: `${SVG_WIDTH}px`,
          height: `${SVG_HEIGHT}px`,
          transform: `translate(${transform.x}px, ${transform.y}px) scale(${transform.scale})`,
        }}
      >
        <div
          ref={svgContainerRef}
          className={`map-base-layer ${showCodes ? "is-codes-visible" : ""}`}
        />

        <svg
          className="map-overlay-svg"
          viewBox={`0 0 ${SVG_WIDTH} ${SVG_HEIGHT}`}
          width={SVG_WIDTH}
          height={SVG_HEIGHT}
        >
          <defs>
            <marker
              id="dip-arrow-move"
              viewBox="0 0 12 12"
              refX="10"
              refY="6"
              markerWidth="7"
              markerHeight="7"
              orient="auto-start-reverse"
            >
              <path d="M 0 1 L 11 6 L 0 11 z" fill="context-stroke" />
            </marker>
            <marker
              id="dip-arrow-support"
              viewBox="0 0 10 10"
              refX="8"
              refY="5"
              markerWidth="6"
              markerHeight="6"
              orient="auto"
            >
              <path
                d="M 1 1 L 9 5 L 1 9"
                fill="none"
                stroke="context-stroke"
                strokeWidth="2"
              />
            </marker>
          </defs>

          {/* Supply center markers */}
          <g className="overlay-centers">
            {scPoints.map(({ loc, pt, owner }) => (
              <g
                key={loc}
                transform={`translate(${pt.x}, ${pt.y})`}
                className="sc-marker"
              >
                <circle
                  r={7.5}
                  fill={owner ? POWER_COLORS[owner] : "var(--bg-canvas)"}
                  stroke={owner ? "var(--text-primary)" : "var(--text-secondary)"}
                  strokeWidth={owner ? 2 : 1.5}
                />
                <circle
                  r={2.4}
                  fill={owner ? "var(--text-primary)" : "var(--text-secondary)"}
                />
              </g>
            ))}
          </g>

          {/* Order arrows */}
          <g className="overlay-orders">
            {arrows.map((a) => {
              if (a.orderType === "HOLD") {
                return (
                  <g key={a.key}>
                    <circle
                      cx={a.x1}
                      cy={a.y1}
                      r={22}
                      fill="none"
                      stroke={a.color}
                      strokeWidth={3}
                      opacity={a.failed ? 0.55 : 0.95}
                    />
                    {a.failed && (
                      <g
                        transform={`translate(${a.x1 + 15}, ${a.y1 - 15})`}
                        pointerEvents="none"
                      >
                        <path
                          d="M -5 -5 L 5 5 M 5 -5 L -5 5"
                          stroke="var(--bg-canvas)"
                          strokeWidth={4.5}
                          strokeLinecap="square"
                        />
                        <path
                          d="M -5 -5 L 5 5 M 5 -5 L -5 5"
                          stroke={
                            a.tone === "danger"
                              ? "var(--status-danger)"
                              : "var(--status-warn)"
                          }
                          strokeWidth={2.2}
                          strokeLinecap="square"
                        />
                      </g>
                    )}
                  </g>
                );
              }
              if (a.orderType === "BUILD") {
                return (
                  <g
                    key={a.key}
                    transform={`translate(${a.x1}, ${a.y1})`}
                    stroke={a.color}
                    strokeWidth={3}
                  >
                    <circle r={18} fill="none" />
                    <path d="M -8 0 H 8 M 0 -8 V 8" />
                  </g>
                );
              }
              if (a.orderType === "DISBAND") {
                return null;
              }

              const dx = a.x2 - a.x1;
              const dy = a.y2 - a.y1;
              const dist = Math.hypot(dx, dy);
              if (dist < 1) return null;
              const shorten = a.orderType === "SUPPORT_HOLD" ? 20 : 22;
              const ex = a.x2 - (dx / dist) * shorten;
              const ey = a.y2 - (dy / dist) * shorten;
              const sx = a.x1 + (dx / dist) * 14;
              const sy = a.y1 + (dy / dist) * 14;
              const mx = (sx + ex) / 2;
              const my = (sy + ey) / 2;

              return (
                <g key={a.key}>
                  {(a.orderType === "SUPPORT_MOVE" || a.orderType === "CONVOY") &&
                    a.auxX !== undefined &&
                    a.auxY !== undefined && (
                      <line
                        x1={a.auxX}
                        y1={a.auxY}
                        x2={(a.x1 + a.x2) / 2}
                        y2={(a.y1 + a.y2) / 2}
                        stroke={a.color}
                        strokeWidth={2}
                        strokeDasharray="3 4"
                        opacity={a.failed ? 0.45 : 0.75}
                      />
                    )}
                  <line
                    x1={sx}
                    y1={sy}
                    x2={ex}
                    y2={ey}
                    stroke="var(--bg-canvas)"
                    strokeWidth={a.strokeWidth + 2.5}
                    strokeLinecap="round"
                    opacity={a.failed ? 0.45 : 0.7}
                  />
                  <line
                    x1={sx}
                    y1={sy}
                    x2={ex}
                    y2={ey}
                    stroke={a.color}
                    strokeWidth={a.strokeWidth}
                    opacity={a.failed ? 0.55 : 1}
                    strokeDasharray={
                      a.dotted ? "2 6" : a.dashed ? "8 5" : undefined
                    }
                    strokeLinecap={a.dotted ? "round" : "butt"}
                    markerEnd={
                      a.orderType === "MOVE" || a.orderType === "RETREAT"
                        ? "url(#dip-arrow-move)"
                        : "url(#dip-arrow-support)"
                    }
                  />
                  {a.failed && (
                    <g
                      transform={`translate(${mx}, ${my})`}
                      pointerEvents="none"
                    >
                      <path
                        d="M -6 -6 L 6 6 M 6 -6 L -6 6"
                        stroke="var(--bg-canvas)"
                        strokeWidth={4.5}
                        strokeLinecap="square"
                      />
                      <path
                        d="M -6 -6 L 6 6 M 6 -6 L -6 6"
                        stroke={
                          a.tone === "danger"
                            ? "var(--status-danger)"
                            : "var(--status-warn)"
                        }
                        strokeWidth={2.2}
                        strokeLinecap="square"
                      />
                    </g>
                  )}
                </g>
              );
            })}
          </g>

          {/* Optional 3-letter official engine code badges (under units) */}
          {showCodes && (
            <g className="overlay-codes" pointerEvents="none">
              {codePoints.map((c) => (
                <g key={c.loc} transform={`translate(${c.x}, ${c.y})`}>
                  <rect
                    x={-15}
                    y={-7.5}
                    width={30}
                    height={15}
                    rx={2}
                    className="code-badge-rect"
                  />
                  <text
                    textAnchor="middle"
                    dominantBaseline="central"
                    className="code-badge-text mono"
                  >
                    {c.loc}
                  </text>
                </g>
              ))}
            </g>
          )}

          {/* Highlight rings for legal targets */}
          <g className="overlay-highlights">
            {targetPoints.map((t) => {
              const stroke =
                t.kind === "move"
                  ? "var(--accent-primary)"
                  : t.kind === "support"
                    ? "var(--status-ok)"
                    : t.kind === "convoy"
                      ? "var(--status-warn)"
                      : t.kind === "build"
                        ? "var(--status-ok)"
                        : "var(--status-danger)";
              return (
                <g
                  key={`${t.kind}-${t.loc}`}
                  transform={`translate(${t.pt.x}, ${t.pt.y})`}
                  className="target-ring"
                  onPointerDown={(e) => {
                    e.stopPropagation();
                  }}
                  onClick={(e) => {
                    e.stopPropagation();
                    onProvinceClick(t.loc, t.svgId);
                  }}
                >
                  <circle
                    r={22}
                    fill="var(--bg-canvas)"
                    fillOpacity={0.25}
                    stroke={stroke}
                    strokeWidth={2.5}
                    strokeDasharray={t.kind === "move" ? undefined : "5 3"}
                  />
                  <circle r={4} fill={stroke} />
                </g>
              );
            })}
          </g>

          {/* Unit markers */}
          <g className="overlay-units">
            {allUnits.map((unit) => {
              const pt = getPoint(unit.loc);
              if (!pt) return null;
              const isMine = myPowers.includes(unit.power);
              const base = baseLoc(unit.loc);
              const isSelected =
                builder.selectedUnitLoc !== null &&
                baseLoc(builder.selectedUnitLoc) === base;
              const isDislodged = dislodgedKeys.has(
                `${unit.power}:${unit.unit_type}:${base}`
              );
              const canClick =
                !readOnly &&
                (highlights.selectableUnits.has(base) ||
                  highlights.supportTargets.has(base) ||
                  highlights.convoyTargets.has(base) ||
                  highlights.disbandTargets.has(base));

              const offset = isDislodged ? 14 : 0;

              return (
                <g
                  key={`${unit.power}-${unit.unit_type}-${unit.loc}`}
                  transform={`translate(${pt.x + offset}, ${pt.y - offset})`}
                  className={`unit-marker ${canClick ? "is-clickable" : ""} ${isSelected ? "is-selected" : ""}`}
                  data-unit-loc={unit.loc}
                  onPointerDown={(e) => {
                    e.stopPropagation();
                  }}
                  onClick={(e) => {
                    e.stopPropagation();
                    if (!readOnly) {
                      onProvinceClick(unit.loc, unit.svg_id);
                    }
                  }}
                >
                  {isSelected && (
                    <circle
                      r={19}
                      fill="none"
                      stroke="var(--accent-primary)"
                      strokeWidth={2}
                    />
                  )}
                  {isDislodged && (
                    <circle
                      r={18}
                      fill="none"
                      stroke="var(--status-danger)"
                      strokeWidth={2}
                      strokeDasharray="4 2"
                    />
                  )}
                  {unit.unit_type === "A" ? (
                    <circle
                      r={14}
                      fill={POWER_COLORS[unit.power]}
                      stroke={isMine ? "var(--accent-primary)" : "var(--map-border)"}
                      strokeWidth={isMine ? 2.2 : 1.8}
                    />
                  ) : (
                    <polygon
                      points="0,-16 15,0 0,16 -15,0"
                      fill={POWER_COLORS[unit.power]}
                      stroke={isMine ? "var(--accent-primary)" : "var(--map-border)"}
                      strokeWidth={isMine ? 2.2 : 1.8}
                    />
                  )}
                  <text
                    textAnchor="middle"
                    dominantBaseline="central"
                    fill="var(--text-primary)"
                    fontSize="13"
                    fontWeight="700"
                    fontFamily="ui-monospace, SFMono-Regular, Menlo, monospace"
                    pointerEvents="none"
                  >
                    {unit.unit_type}
                  </text>
                </g>
              );
            })}
          </g>

          {/* Disband markers rendered above units so X is never occluded */}
          <g className="overlay-disbands" pointerEvents="none">
            {arrows
              .filter((a) => a.orderType === "DISBAND")
              .map((a) => (
                <g
                  key={a.key}
                  transform={`translate(${a.x1}, ${a.y1})`}
                  strokeLinecap="square"
                >
                  <path
                    d="M -12 -12 L 12 12 M 12 -12 L -12 12"
                    stroke="var(--bg-canvas)"
                    strokeWidth={6}
                    opacity={0.85}
                  />
                  <path
                    d="M -12 -12 L 12 12 M 12 -12 L -12 12"
                    stroke="var(--status-danger)"
                    strokeWidth={3.5}
                  />
                </g>
              ))}
          </g>
        </svg>
      </div>

      {/* Mode hint banner */}
      {modeHint && !readOnly && (
        <div
          className="map-mode-banner mono"
          onPointerDown={(e) => e.stopPropagation()}
        >
          <span>{modeHint}</span>
          <button
            type="button"
            className="btn-icon"
            onClick={onCloseMenu}
            title="Modus abbrechen"
            aria-label="Modus abbrechen"
          >
            <IconClose />
          </button>
        </div>
      )}

      {/* Floating ActionMenu */}
      {actionMenuPt && selectedUnitLegal && (
        <ActionMenu
          unit={selectedUnitLegal}
          phaseType={snapshot.phase_type as PhaseType}
          x={actionMenuPt.x}
          y={actionMenuPt.y}
          onHold={onActionHold}
          onMove={onActionMove}
          onSupport={onActionSupport}
          onConvoy={onActionConvoy}
          onRetreat={onActionRetreat}
          onDisband={onActionDisband}
          onClose={onCloseMenu}
        />
      )}

      {/* Inline coast / VIA-convoy / build-type sub-picker */}
      {builder.subPicker && subPickerPt && (
        <SubPickerMenu
          picker={builder.subPicker}
          x={subPickerPt.x}
          y={subPickerPt.y}
          onPick={onPickSubChoice}
          onCancel={onCancelSubPicker}
        />
      )}

      {/* Zoom controls */}
      <div
        className="map-zoom-controls"
        onPointerDown={(e) => e.stopPropagation()}
      >
        <button
          type="button"
          className={`btn-icon map-code-toggle mono ${showCodes ? "is-active" : ""}`}
          onClick={() => setShowCodes((prev) => !prev)}
          title="Provinz-Kürzel ein-/ausblenden"
          aria-label="Provinz-Kürzel ein-/ausblenden"
          aria-pressed={showCodes}
        >
          ABC
        </button>
        <button
          type="button"
          className="btn-icon"
          onClick={() => zoomBy(1.25)}
          title="Vergrößern"
          aria-label="Vergrößern"
        >
          <IconPlus />
        </button>
        <button
          type="button"
          className="btn-icon"
          onClick={() => zoomBy(1 / 1.25)}
          title="Verkleinern"
          aria-label="Verkleinern"
        >
          <IconMinus />
        </button>
        <button
          type="button"
          className="btn-icon"
          onClick={fitToViewport}
          title="Ansicht zurücksetzen"
          aria-label="Ansicht zurücksetzen"
        >
          <IconReset />
        </button>
      </div>
    </div>
  );
}

interface SubPickerMenuProps {
  picker: SubPickerState;
  x: number;
  y: number;
  onPick: (orderStr: string) => void;
  onCancel: () => void;
}

function SubPickerMenu({ picker, x, y, onPick, onCancel }: SubPickerMenuProps) {
  return (
    <div
      className="sub-picker"
      style={{ left: `${x}px`, top: `${y}px` }}
      role="menu"
      aria-label={picker.title}
      onPointerDown={(e) => e.stopPropagation()}
    >
      <div className="sub-picker-header">
        <span className="mono">{picker.title}</span>
        <button
          type="button"
          className="btn-icon"
          onClick={onCancel}
          aria-label="Abbrechen"
        >
          <IconClose />
        </button>
      </div>
      <div className="sub-picker-list">
        {picker.choices.map((choice) => (
          <button
            key={choice.order_str}
            type="button"
            className="sub-picker-item"
            onClick={() => onPick(choice.order_str)}
          >
            <span className="mono sub-picker-label">{choice.label}</span>
            {choice.sublabel && (
              <span className="mono sub-picker-sub">{choice.sublabel}</span>
            )}
          </button>
        ))}
      </div>
    </div>
  );
}
