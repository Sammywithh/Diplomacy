import { useCallback, useMemo, useState } from "react";
import type {
  BuildOption,
  MoveTarget,
  PowerLegalOrders,
  PowerName,
  RetreatOption,
  SupportMoveOption,
  UnitLegalOrders,
} from "../types/contracts";
import { baseLoc, normalizeLoc, parseOrderForVisual } from "../utils/mapData";

export type BuilderMode =
  | "IDLE"
  | "MENU"
  | "MOVE"
  | "SUPPORT_UNIT"
  | "SUPPORT_DEST"
  | "CONVOY_ARMY"
  | "CONVOY_DEST"
  | "RETREAT";

export interface PickerChoice {
  label: string;
  sublabel?: string;
  order_str: string;
}

export interface SubPickerState {
  kind: "COAST" | "CONVOY_VIA" | "BUILD_TYPE";
  anchorLoc: string;
  anchorSvgId: string;
  power: PowerName;
  title: string;
  choices: PickerChoice[];
}

export interface OrderBuilderState {
  mode: BuilderMode;
  activePower: PowerName | null;
  selectedUnitLoc: string | null;
  selectedUnitSvgId: string | null;
  supportFromLoc: string | null;
  convoyArmyLoc: string | null;
  subPicker: SubPickerState | null;
}

export interface HighlightTargets {
  selectableUnits: Set<string>;
  moveTargets: Set<string>;
  supportTargets: Set<string>;
  convoyTargets: Set<string>;
  buildTargets: Set<string>;
  disbandTargets: Set<string>;
}

const INITIAL_BUILDER: OrderBuilderState = {
  mode: "IDLE",
  activePower: null,
  selectedUnitLoc: null,
  selectedUnitSvgId: null,
  supportFromLoc: null,
  convoyArmyLoc: null,
  subPicker: null,
};

function orderSlotKey(orderStr: string): string {
  const parsed = parseOrderForVisual(orderStr);
  if (parsed.orderType === "WAIVE") return "WAIVE";
  if (parsed.orderType === "BUILD") {
    return `BUILD:${parsed.fromLoc ? baseLoc(parsed.fromLoc) : parsed.raw}`;
  }
  if (parsed.fromLoc) {
    return `UNIT:${baseLoc(parsed.fromLoc)}`;
  }
  return `RAW:${parsed.raw}`;
}

export function isSameOrderList(a: string[], b: string[]): boolean {
  if (a.length !== b.length) return false;
  const sa = [...a].map((s) => s.trim().toUpperCase()).sort();
  const sb = [...b].map((s) => s.trim().toUpperCase()).sort();
  return sa.every((v, idx) => v === sb[idx]);
}

function getUnitLegal(
  powerLegal: PowerLegalOrders | undefined,
  loc: string
): UnitLegalOrders | null {
  if (!powerLegal) return null;
  const norm = normalizeLoc(loc);
  if (powerLegal.units[norm]) return powerLegal.units[norm];
  const base = baseLoc(norm);
  for (const [k, v] of Object.entries(powerLegal.units)) {
    if (baseLoc(k) === base) return v;
  }
  return null;
}

function findUnitOwner(
  legalOrders: Partial<Record<PowerName, PowerLegalOrders>>,
  myPowers: PowerName[],
  loc: string
): { power: PowerName; unit: UnitLegalOrders } | null {
  const base = baseLoc(loc);
  for (const power of myPowers) {
    const pl = legalOrders[power];
    if (!pl) continue;
    for (const [k, unit] of Object.entries(pl.units)) {
      if (baseLoc(k) === base) {
        return { power, unit };
      }
    }
  }
  return null;
}

export interface UseOrderBuilderOptions {
  legalOrders: Partial<Record<PowerName, PowerLegalOrders>>;
  myPowers: PowerName[];
  phaseType: string;
  readOnly: boolean;
}

export function useOrderBuilder({
  legalOrders,
  myPowers,
  phaseType,
  readOnly,
}: UseOrderBuilderOptions) {
  const [builder, setBuilder] = useState<OrderBuilderState>(INITIAL_BUILDER);
  const [draftOrders, setDraftOrders] = useState<
    Partial<Record<PowerName, string[]>>
  >({});
  const [savedOrders, setSavedOrders] = useState<
    Partial<Record<PowerName, string[]>>
  >({});

  const resetBuilder = useCallback(() => {
    setBuilder(INITIAL_BUILDER);
  }, []);

  const syncFromServer = useCallback(
    (serverSubmitted: Partial<Record<PowerName, string[]>>) => {
      const next: Partial<Record<PowerName, string[]>> = {};
      for (const power of myPowers) {
        const list = serverSubmitted[power] ?? [];
        next[power] = [...list];
      }
      setSavedOrders(next);
      setDraftOrders(next);
      setBuilder(INITIAL_BUILDER);
    },
    [myPowers]
  );

  const markSaved = useCallback((power: PowerName, orders: string[]) => {
    setSavedOrders((prev) => ({ ...prev, [power]: [...orders] }));
    setDraftOrders((prev) => ({ ...prev, [power]: [...orders] }));
  }, []);

  const commitOrder = useCallback(
    (power: PowerName, orderStr: string) => {
      const norm = orderStr.trim().replace(/\s+/g, " ").toUpperCase();
      if (!norm) return;
      const pl = legalOrders[power];
      setDraftOrders((prev) => {
        const current = [...(prev[power] ?? [])];
        const slot = orderSlotKey(norm);

        if (slot === "WAIVE") {
          const delta = pl?.adjustment?.delta ?? 0;
          if (delta > 0 && current.length >= delta) {
            return prev;
          }
          return { ...prev, [power]: [...current, "WAIVE"] };
        }

        if (slot.startsWith("BUILD:")) {
          const filtered = current.filter((o) => orderSlotKey(o) !== slot);
          const delta = pl?.adjustment?.delta ?? 0;
          if (delta > 0 && filtered.length >= delta) {
            return prev;
          }
          return { ...prev, [power]: [...filtered, norm] };
        }

        const parsed = parseOrderForVisual(norm);
        if (phaseType === "A" && parsed.orderType === "DISBAND") {
          const existingIdx = current.findIndex((o) => orderSlotKey(o) === slot);
          if (existingIdx >= 0) {
            current.splice(existingIdx, 1);
            return { ...prev, [power]: current };
          }
          const need = Math.abs(pl?.adjustment?.delta ?? 0);
          if (need > 0 && current.length >= need) {
            return prev;
          }
          return { ...prev, [power]: [...current, norm] };
        }

        const filtered = current.filter((o) => orderSlotKey(o) !== slot);
        return { ...prev, [power]: [...filtered, norm] };
      });
      setBuilder(INITIAL_BUILDER);
    },
    [legalOrders, phaseType]
  );

  const removeOrderAt = useCallback((power: PowerName, index: number) => {
    setDraftOrders((prev) => {
      const current = [...(prev[power] ?? [])];
      if (index < 0 || index >= current.length) return prev;
      current.splice(index, 1);
      return { ...prev, [power]: current };
    });
  }, []);

  const clearPowerDraft = useCallback((power: PowerName) => {
    setDraftOrders((prev) => ({ ...prev, [power]: [] }));
    setBuilder(INITIAL_BUILDER);
  }, []);

  const applyPreset = useCallback((power: PowerName, orders: string[]) => {
    const cleaned = orders
      .map((o) => o.trim().replace(/\s+/g, " ").toUpperCase())
      .filter(Boolean);
    setDraftOrders((prev) => ({ ...prev, [power]: cleaned }));
    setBuilder(INITIAL_BUILDER);
  }, []);

  const addWaive = useCallback(
    (power: PowerName) => {
      const waiveStr = legalOrders[power]?.adjustment?.waive ?? "WAIVE";
      commitOrder(power, waiveStr);
    },
    [commitOrder, legalOrders]
  );

  const startHold = useCallback(() => {
    if (!builder.activePower || !builder.selectedUnitLoc) return;
    const unit = getUnitLegal(
      legalOrders[builder.activePower],
      builder.selectedUnitLoc
    );
    if (!unit?.hold) return;
    commitOrder(builder.activePower, unit.hold);
  }, [builder.activePower, builder.selectedUnitLoc, commitOrder, legalOrders]);

  const startMoveMode = useCallback(() => {
    if (!builder.activePower || !builder.selectedUnitLoc) return;
    const unit = getUnitLegal(
      legalOrders[builder.activePower],
      builder.selectedUnitLoc
    );
    if (!unit || unit.moves.length === 0) return;
    setBuilder((prev) => ({ ...prev, mode: "MOVE", subPicker: null }));
  }, [builder.activePower, builder.selectedUnitLoc, legalOrders]);

  const startSupportMode = useCallback(() => {
    if (!builder.activePower || !builder.selectedUnitLoc) return;
    const unit = getUnitLegal(
      legalOrders[builder.activePower],
      builder.selectedUnitLoc
    );
    if (
      !unit ||
      (unit.support_holds.length === 0 && unit.support_moves.length === 0)
    ) {
      return;
    }
    setBuilder((prev) => ({
      ...prev,
      mode: "SUPPORT_UNIT",
      supportFromLoc: null,
      subPicker: null,
    }));
  }, [builder.activePower, builder.selectedUnitLoc, legalOrders]);

  const startConvoyMode = useCallback(() => {
    if (!builder.activePower || !builder.selectedUnitLoc) return;
    const unit = getUnitLegal(
      legalOrders[builder.activePower],
      builder.selectedUnitLoc
    );
    if (!unit || unit.convoys.length === 0) return;
    setBuilder((prev) => ({
      ...prev,
      mode: "CONVOY_ARMY",
      convoyArmyLoc: null,
      subPicker: null,
    }));
  }, [builder.activePower, builder.selectedUnitLoc, legalOrders]);

  const startRetreatMode = useCallback(() => {
    if (!builder.activePower || !builder.selectedUnitLoc) return;
    const unit = getUnitLegal(
      legalOrders[builder.activePower],
      builder.selectedUnitLoc
    );
    if (!unit || unit.retreats.length === 0) return;
    setBuilder((prev) => ({ ...prev, mode: "RETREAT", subPicker: null }));
  }, [builder.activePower, builder.selectedUnitLoc, legalOrders]);

  const startDisband = useCallback(() => {
    if (!builder.activePower || !builder.selectedUnitLoc) return;
    const unit = getUnitLegal(
      legalOrders[builder.activePower],
      builder.selectedUnitLoc
    );
    if (!unit?.disband) return;
    commitOrder(builder.activePower, unit.disband);
  }, [builder.activePower, builder.selectedUnitLoc, commitOrder, legalOrders]);

  const selectUnitForEdit = useCallback(
    (power: PowerName, loc: string) => {
      if (readOnly) return;
      const unit = getUnitLegal(legalOrders[power], loc);
      if (!unit) return;
      setBuilder({
        mode: "MENU",
        activePower: power,
        selectedUnitLoc: unit.loc,
        selectedUnitSvgId: unit.svg_id,
        supportFromLoc: null,
        convoyArmyLoc: null,
        subPicker: null,
      });
    },
    [legalOrders, readOnly]
  );

  const pickSubChoice = useCallback(
    (orderStr: string) => {
      if (!builder.subPicker) return;
      commitOrder(builder.subPicker.power, orderStr);
    },
    [builder.subPicker, commitOrder]
  );

  const cancelSubPicker = useCallback(() => {
    setBuilder((prev) => ({ ...prev, subPicker: null }));
  }, []);

  const handleProvinceClick = useCallback(
    (engineLoc: string, svgId: string) => {
      if (readOnly) return;
      const clickedBase = baseLoc(engineLoc);

      // Adjustment phase: single-click build or disband
      if (phaseType === "A") {
        for (const power of myPowers) {
          const adj = legalOrders[power]?.adjustment;
          if (!adj) continue;
          if (adj.delta > 0) {
            const matchingBuilds: BuildOption[] = adj.builds.filter(
              (b) => baseLoc(b.loc) === clickedBase
            );
            if (matchingBuilds.length === 1) {
              commitOrder(power, matchingBuilds[0].order_str);
              return;
            }
            if (matchingBuilds.length > 1) {
              setBuilder({
                mode: "IDLE",
                activePower: power,
                selectedUnitLoc: null,
                selectedUnitSvgId: null,
                supportFromLoc: null,
                convoyArmyLoc: null,
                subPicker: {
                  kind: "BUILD_TYPE",
                  anchorLoc: clickedBase,
                  anchorSvgId: svgId,
                  power,
                  title: `Aufbau in ${clickedBase}`,
                  choices: matchingBuilds.map((b) => ({
                    label: b.coast
                      ? `${b.unit_type} ${b.coast}`
                      : b.unit_type === "A"
                        ? "Armee (A)"
                        : "Flotte (F)",
                    sublabel: b.order_str,
                    order_str: b.order_str,
                  })),
                },
              });
              return;
            }
          } else if (adj.delta < 0) {
            const disband = adj.disbands.find(
              (d) => baseLoc(d.loc) === clickedBase
            );
            if (disband) {
              commitOrder(power, disband.order_str);
              return;
            }
          }
        }
        resetBuilder();
        return;
      }

      // Movement / Retreat: active target selection modes
      const activeUnit =
        builder.activePower && builder.selectedUnitLoc
          ? getUnitLegal(legalOrders[builder.activePower], builder.selectedUnitLoc)
          : null;

      if (builder.mode === "MOVE" && builder.activePower && activeUnit) {
        const matches: MoveTarget[] = activeUnit.moves.filter(
          (m) => baseLoc(m.dest) === clickedBase
        );
        if (matches.length === 1) {
          commitOrder(builder.activePower, matches[0].order_str);
          return;
        }
        if (matches.length > 1) {
          const uniqueCoasts = new Set(matches.map((m) => m.coast ?? ""));
          const hasConvoyChoice =
            matches.some((m) => m.via_convoy) &&
            matches.some((m) => !m.via_convoy);

          if (uniqueCoasts.size > 1 && !hasConvoyChoice) {
            setBuilder((prev) => ({
              ...prev,
              subPicker: {
                kind: "COAST",
                anchorLoc: clickedBase,
                anchorSvgId: svgId,
                power: builder.activePower!,
                title: `Kueste waehlen (${clickedBase})`,
                choices: matches.map((m) => ({
                  label: m.coast ?? m.dest,
                  sublabel: m.via_convoy ? "via Konvoi" : m.order_str,
                  order_str: m.order_str,
                })),
              },
            }));
            return;
          }

          if (hasConvoyChoice) {
            setBuilder((prev) => ({
              ...prev,
              subPicker: {
                kind: "CONVOY_VIA",
                anchorLoc: clickedBase,
                anchorSvgId: svgId,
                power: builder.activePower!,
                title: `Zugart (${clickedBase})`,
                choices: matches.map((m) => ({
                  label: m.via_convoy
                    ? `Konvoi VIA${m.coast ? ` (${m.coast})` : ""}`
                    : `Landweg${m.coast ? ` (${m.coast})` : ""}`,
                  sublabel: m.order_str,
                  order_str: m.order_str,
                })),
              },
            }));
            return;
          }

          setBuilder((prev) => ({
            ...prev,
            subPicker: {
              kind: "COAST",
              anchorLoc: clickedBase,
              anchorSvgId: svgId,
              power: builder.activePower!,
              title: `Ziel waehlen (${clickedBase})`,
              choices: matches.map((m) => ({
                label: m.coast ?? m.dest,
                sublabel: m.order_str,
                order_str: m.order_str,
              })),
            },
          }));
          return;
        }
      }

      if (builder.mode === "SUPPORT_UNIT" && builder.activePower && activeUnit) {
        const holdOpt = activeUnit.support_holds.find(
          (s) => baseLoc(s.supported_loc) === clickedBase
        );
        const moveOpts = activeUnit.support_moves.filter(
          (s) => baseLoc(s.supported_from) === clickedBase
        );

        if (moveOpts.length === 0 && holdOpt) {
          commitOrder(builder.activePower, holdOpt.order_str);
          return;
        }
        if (moveOpts.length > 0) {
          setBuilder((prev) => ({
            ...prev,
            mode: "SUPPORT_DEST",
            supportFromLoc: clickedBase,
            subPicker: null,
          }));
          return;
        }
      }

      if (
        builder.mode === "SUPPORT_DEST" &&
        builder.activePower &&
        activeUnit &&
        builder.supportFromLoc
      ) {
        // Clicking the supported unit again = support hold
        if (clickedBase === builder.supportFromLoc) {
          const holdOpt = activeUnit.support_holds.find(
            (s) => baseLoc(s.supported_loc) === clickedBase
          );
          if (holdOpt) {
            commitOrder(builder.activePower, holdOpt.order_str);
            return;
          }
        }
        const moveOpts: SupportMoveOption[] = activeUnit.support_moves.filter(
          (s) =>
            baseLoc(s.supported_from) === builder.supportFromLoc &&
            baseLoc(s.dest) === clickedBase
        );
        if (moveOpts.length === 1) {
          commitOrder(builder.activePower, moveOpts[0].order_str);
          return;
        }
        if (moveOpts.length > 1) {
          setBuilder((prev) => ({
            ...prev,
            subPicker: {
              kind: "COAST",
              anchorLoc: clickedBase,
              anchorSvgId: svgId,
              power: builder.activePower!,
              title: `Unterstuetzung Kueste (${clickedBase})`,
              choices: moveOpts.map((m) => ({
                label: m.coast ?? m.dest,
                sublabel: m.order_str,
                order_str: m.order_str,
              })),
            },
          }));
          return;
        }
      }

      if (builder.mode === "CONVOY_ARMY" && builder.activePower && activeUnit) {
        const opts = activeUnit.convoys.filter(
          (c) => baseLoc(c.convoyed_from) === clickedBase
        );
        if (opts.length > 0) {
          setBuilder((prev) => ({
            ...prev,
            mode: "CONVOY_DEST",
            convoyArmyLoc: clickedBase,
            subPicker: null,
          }));
          return;
        }
      }

      if (
        builder.mode === "CONVOY_DEST" &&
        builder.activePower &&
        activeUnit &&
        builder.convoyArmyLoc
      ) {
        const opts = activeUnit.convoys.filter(
          (c) =>
            baseLoc(c.convoyed_from) === builder.convoyArmyLoc &&
            baseLoc(c.dest) === clickedBase
        );
        if (opts.length === 1) {
          commitOrder(builder.activePower, opts[0].order_str);
          return;
        }
        if (opts.length > 1) {
          setBuilder((prev) => ({
            ...prev,
            subPicker: {
              kind: "COAST",
              anchorLoc: clickedBase,
              anchorSvgId: svgId,
              power: builder.activePower!,
              title: `Konvoi Ziel (${clickedBase})`,
              choices: opts.map((c) => ({
                label: c.dest,
                sublabel: c.order_str,
                order_str: c.order_str,
              })),
            },
          }));
          return;
        }
      }

      if (builder.mode === "RETREAT" && builder.activePower && activeUnit) {
        const retreats: RetreatOption[] = activeUnit.retreats.filter(
          (r) => baseLoc(r.dest) === clickedBase
        );
        if (retreats.length === 1) {
          commitOrder(builder.activePower, retreats[0].order_str);
          return;
        }
        if (retreats.length > 1) {
          setBuilder((prev) => ({
            ...prev,
            subPicker: {
              kind: "COAST",
              anchorLoc: clickedBase,
              anchorSvgId: svgId,
              power: builder.activePower!,
              title: `Rueckzug Kueste (${clickedBase})`,
              choices: retreats.map((r) => ({
                label: r.coast ?? r.dest,
                sublabel: r.order_str,
                order_str: r.order_str,
              })),
            },
          }));
          return;
        }
      }

      // Clicking own unit opens/switches ActionMenu
      const owner = findUnitOwner(legalOrders, myPowers, clickedBase);
      if (owner) {
        const { power, unit } = owner;
        if (
          builder.mode === "MENU" &&
          builder.activePower === power &&
          builder.selectedUnitLoc === unit.loc
        ) {
          resetBuilder();
          return;
        }
        setBuilder({
          mode: "MENU",
          activePower: power,
          selectedUnitLoc: unit.loc,
          selectedUnitSvgId: unit.svg_id,
          supportFromLoc: null,
          convoyArmyLoc: null,
          subPicker: null,
        });
        return;
      }

      resetBuilder();
    },
    [
      builder,
      commitOrder,
      legalOrders,
      myPowers,
      phaseType,
      readOnly,
      resetBuilder,
    ]
  );

  const selectedUnitLegal = useMemo(() => {
    if (!builder.activePower || !builder.selectedUnitLoc) return null;
    return getUnitLegal(legalOrders[builder.activePower], builder.selectedUnitLoc);
  }, [builder.activePower, builder.selectedUnitLoc, legalOrders]);

  const highlights: HighlightTargets = useMemo(() => {
    const selectableUnits = new Set<string>();
    const moveTargets = new Set<string>();
    const supportTargets = new Set<string>();
    const convoyTargets = new Set<string>();
    const buildTargets = new Set<string>();
    const disbandTargets = new Set<string>();

    if (readOnly) {
      return {
        selectableUnits,
        moveTargets,
        supportTargets,
        convoyTargets,
        buildTargets,
        disbandTargets,
      };
    }

    if (phaseType === "A") {
      for (const power of myPowers) {
        const adj = legalOrders[power]?.adjustment;
        if (!adj) continue;
        if (adj.delta > 0) {
          for (const b of adj.builds) {
            buildTargets.add(baseLoc(b.loc));
          }
        } else if (adj.delta < 0) {
          for (const d of adj.disbands) {
            disbandTargets.add(baseLoc(d.loc));
          }
        }
      }
      return {
        selectableUnits,
        moveTargets,
        supportTargets,
        convoyTargets,
        buildTargets,
        disbandTargets,
      };
    }

    for (const power of myPowers) {
      const pl = legalOrders[power];
      if (!pl) continue;
      for (const unit of Object.values(pl.units)) {
        selectableUnits.add(baseLoc(unit.loc));
      }
    }

    if (selectedUnitLegal) {
      if (builder.mode === "MOVE") {
        for (const m of selectedUnitLegal.moves) {
          moveTargets.add(baseLoc(m.dest));
        }
      } else if (builder.mode === "RETREAT") {
        for (const r of selectedUnitLegal.retreats) {
          moveTargets.add(baseLoc(r.dest));
        }
      } else if (builder.mode === "SUPPORT_UNIT") {
        for (const sh of selectedUnitLegal.support_holds) {
          supportTargets.add(baseLoc(sh.supported_loc));
        }
        for (const sm of selectedUnitLegal.support_moves) {
          supportTargets.add(baseLoc(sm.supported_from));
        }
      } else if (builder.mode === "SUPPORT_DEST" && builder.supportFromLoc) {
        const hasHold = selectedUnitLegal.support_holds.some(
          (sh) => baseLoc(sh.supported_loc) === builder.supportFromLoc
        );
        if (hasHold) {
          supportTargets.add(builder.supportFromLoc);
        }
        for (const sm of selectedUnitLegal.support_moves) {
          if (baseLoc(sm.supported_from) === builder.supportFromLoc) {
            moveTargets.add(baseLoc(sm.dest));
          }
        }
      } else if (builder.mode === "CONVOY_ARMY") {
        for (const c of selectedUnitLegal.convoys) {
          convoyTargets.add(baseLoc(c.convoyed_from));
        }
      } else if (builder.mode === "CONVOY_DEST" && builder.convoyArmyLoc) {
        for (const c of selectedUnitLegal.convoys) {
          if (baseLoc(c.convoyed_from) === builder.convoyArmyLoc) {
            convoyTargets.add(baseLoc(c.dest));
          }
        }
      }
    }

    return {
      selectableUnits,
      moveTargets,
      supportTargets,
      convoyTargets,
      buildTargets,
      disbandTargets,
    };
  }, [
    builder.convoyArmyLoc,
    builder.mode,
    builder.supportFromLoc,
    legalOrders,
    myPowers,
    phaseType,
    readOnly,
    selectedUnitLegal,
  ]);

  const uncommandedByPower = useMemo(() => {
    const out: Partial<Record<PowerName, UnitLegalOrders[]>> = {};
    if (phaseType === "A") return out;
    for (const power of myPowers) {
      const pl = legalOrders[power];
      if (!pl) continue;
      const draft = draftOrders[power] ?? [];
      const commandedBases = new Set(
        draft
          .map((o) => parseOrderForVisual(o).fromLoc)
          .filter((l): l is string => l !== null)
          .map(baseLoc)
      );
      out[power] = Object.values(pl.units).filter(
        (u) => !commandedBases.has(baseLoc(u.loc))
      );
    }
    return out;
  }, [draftOrders, legalOrders, myPowers, phaseType]);

  const dirtyPowers = useMemo(() => {
    const dirty = new Set<PowerName>();
    for (const power of myPowers) {
      const draft = draftOrders[power] ?? [];
      const saved = savedOrders[power] ?? [];
      if (!isSameOrderList(draft, saved)) {
        dirty.add(power);
      }
    }
    return dirty;
  }, [draftOrders, myPowers, savedOrders]);

  const modeHint = useMemo(() => {
    switch (builder.mode) {
      case "MOVE":
        return `BEWEGEN: Ziel fuer ${builder.selectedUnitLoc} waehlen`;
      case "SUPPORT_UNIT":
        return `UNTERSTUETZEN (${builder.selectedUnitLoc}): 1. Klick auf Einheit`;
      case "SUPPORT_DEST":
        return `UNTERSTUETZEN (${builder.selectedUnitLoc} -> ${builder.supportFromLoc}): 2. Klick auf Ziel oder gleiche Einheit (Halten)`;
      case "CONVOY_ARMY":
        return `KONVOI (${builder.selectedUnitLoc}): Armee waehlen`;
      case "CONVOY_DEST":
        return `KONVOI (${builder.selectedUnitLoc} -> ${builder.convoyArmyLoc}): Zielkueste waehlen`;
      case "RETREAT":
        return `RUECKZUG: Ziel fuer ${builder.selectedUnitLoc} waehlen`;
      default:
        return null;
    }
  }, [builder.convoyArmyLoc, builder.mode, builder.selectedUnitLoc, builder.supportFromLoc]);

  return {
    builder,
    selectedUnitLegal,
    draftOrders,
    savedOrders,
    dirtyPowers,
    highlights,
    uncommandedByPower,
    modeHint,
    resetBuilder,
    syncFromServer,
    markSaved,
    commitOrder,
    removeOrderAt,
    clearPowerDraft,
    applyPreset,
    addWaive,
    startHold,
    startMoveMode,
    startSupportMode,
    startConvoyMode,
    startRetreatMode,
    startDisband,
    selectUnitForEdit,
    handleProvinceClick,
    pickSubChoice,
    cancelSubPicker,
  };
}
