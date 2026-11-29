import type { MachineState } from "./api/types";

// Machine states: validated with the dataviz validator (CVD ΔE RUN↔STOP 9.5).
// BREAK is intentionally neutral gray; NO_SIGNAL additionally carries a hatch texture.
export const STATE_COLOR: Record<MachineState, string> = {
  RUN: "#1f8a70",
  STOP: "#d0592a",
  BREAK: "#8f9a98",
  NO_SIGNAL: "#d4a12a",
};

export const STATE_LABEL: Record<MachineState, string> = {
  RUN: "Работа",
  STOP: "Остановка",
  BREAK: "Перерыв",
  NO_SIGNAL: "Нет связи",
};

// Reason categories: categorical slots 1–4 in fixed order (all checks pass).
export const CATEGORY_COLOR: Record<string, string> = {
  поломка: "#257de0",
  переналадка: "#f47230",
  "ожидание сырья": "#00b894",
  иное: "#f2a600",
  "требует уточнения": "#b5b5b5",
  "не разобрано": "#d9d9d9",
};

export const INK = { primary: "#191919", secondary: "#666666", grid: "#e7e7e7", axis: "#c2c2c2" };
export const LOSS_COLOR = "#d0592a";
export const TOTAL_COLOR = "#0f3f3e";
export const SUBTOTAL_COLOR = "#1f8a70";
