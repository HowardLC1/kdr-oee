import type { MachineState } from "./api/types";

// Machine states: validated with the dataviz validator (CVD ΔE RUN↔STOP 9.5).
// BREAK is intentionally neutral gray; NO_SIGNAL additionally carries a hatch texture.
export const STATE_COLOR: Record<MachineState, string> = {
  RUN: "#86aa78",
  STOP: "#d28c63",
  BREAK: "#7e8b76",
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
  поломка: "#93aee0",
  переналадка: "#e5a277",
  "ожидание сырья": "#7fbd95",
  иное: "#d9c78b",
  "требует уточнения": "#a39fc1",
  "не разобрано": "#899783",
};

export const INK = { primary: "#edf1e5", secondary: "#abb7a1", grid: "#344231", axis: "#61765b" };
export const LOSS_COLOR = "#d28c63";
export const TOTAL_COLOR = "#e1c479";
export const SUBTOTAL_COLOR = "#86aa78";
