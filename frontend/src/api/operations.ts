import type { MatchedStop, ShiftListItem } from "./types";

export type Assignee = "operator" | "mechanic" | "technologist" | "quality";
export const ASSIGNEES: Record<Assignee, string> = {
  operator: "Оператор ТПА", mechanic: "Механик", technologist: "Технолог", quality: "Специалист ОТК",
};
export type DispatchTask = {
  machine_id: string; shift_id: string; record_id: string; assignee_role: Assignee;
  status: "assigned" | "accepted" | "done"; note: string; updated_at: string;
};
export type StopWindow = { start: string; end: string; minutes: number; stops: MatchedStop[] };
export type Dispatch = {
  dates: string[]; day: string | null; tasks: DispatchTask[];
  result: { machine_minutes: number; any_machine_minutes: number; simultaneous_minutes: number; windows: StopWindow[] };
};
export type Overview = { dispatch: Dispatch; shifts: ShiftListItem[]; pending_material_requests: number };

export type Mold = { code: string; product: string; total_cavities: number };
export type MoldSetup = { id: number; mold_code: string; active_cavities: number; effective_at: string; source: string };
export type MoldCount = { id: number; setup_id: number; cycles: number; expected: number; actual: number; measured_at: string; source: string };
export type Changeover = {
  record_id: string; last_good_at: string; first_cycle_at: string; first_accepted_at: string | null;
  setup_minutes: number; wait_quality_minutes: number | null; total_minutes: number | null;
};
export type Defect = {
  id: number; observed_at: string; material_lot: string; mold_code: string | null;
  cavity: number | null; cycle_no: number | null; rejected: number; note: string;
};
export type Workbench = {
  product: string; shift_start: string; ideal_cycle_s: number; declared_cavities: number;
  molds: Mold[]; setups: MoldSetup[]; counts: MoldCount[];
  stops: { record_id: string; start: string; end: string }[];
  changeovers: Changeover[];
  defects: Defect[];
  quality: { produced: number; rejected: number; scope: "whole_shift" | "observed_cycles_only" }[];
};
