// Mirrors backend dataclasses (app/domain/*, app/services/*, app/ai/schema.py).

export interface ShiftKey {
  machine_id: string;
  shift_id: string;
}

export type MachineState = "RUN" | "STOP" | "BREAK" | "NO_SIGNAL";
export type StopCategory = "поломка" | "переналадка" | "ожидание сырья" | "иное";
export const STOP_CATEGORIES: StopCategory[] = ["поломка", "переналадка", "ожидание сырья", "иное"];

export interface Health {
  status: string;
  db: boolean;
  llm_configured: boolean;
  llm_model: string | null;
  ai_provider: "llm" | "local" | "rules";
}

export interface ShiftListItem {
  key: ShiftKey;
  product: string;
  start: string;
  end: string;
  target_good: number;
  good: number | null;
  underrun: number | null;
  oee: number | null;
  stop_min: number;
  preliminary: boolean;
}

export interface ShiftRec {
  key: ShiftKey;
  product: string;
  start: string;
  end: string;
  planned_seconds: number;
  ideal_cycle_s: number;
  active_cavities: number;
  target_good: number;
}

export interface OEEResult {
  at: string;
  is_final: boolean;
  times: {
    shift_min: number;
    break_min: number;
    planned_min: number;
    run_min: number;
    stop_min: number;
    no_signal_min: number;
    observed_planned_min: number;
  };
  output: {
    produced_pcs: number;
    rejected_pcs: number | null;
    good_pcs: number | null;
    source: "quality" | "cycles";
    quality_scope: string | null;
    cycles_produced_pcs: number;
    cycles_count: number;
  };
  norms: {
    ideal_cycle_s: number;
    active_cavities: number;
    ideal_s_per_item: number;
    ideal_rate_per_min: number;
    ideal_time_s: number;
    run_s: number;
  };
  ratios: Ratios;
  waterfall: WaterfallStep[];
  plan: {
    target_good_pcs: number;
    good_pcs: number | null;
    underrun_pcs: number | null;
    completion: number | null;
    oee_required: number | null;
  };
  coverage: {
    ratio: number;
    known_min: number;
    unknown_min: number;
    preliminary: boolean;
    good_range_pcs: [number, number] | null;
    reasons: string[];
  };
}

export interface Ratios {
  availability: number | null;
  performance: number | null;
  quality: number | null;
  oee: number | null;
}

export interface WaterfallStep {
  key: string;
  label: string;
  value_pcs: number;
  kind: "total" | "loss" | "subtotal";
}

export interface SlowSeries {
  first_cycle_no: number;
  last_cycle_no: number;
  count: number;
  start: string;
  end: string;
  duration_s: number;
  extra_s: number;
  lost_items: number;
}

export interface CycleStats {
  total: number;
  slow: number;
  extra_s: number;
  lost_items: number;
  series: SlowSeries[];
}

export interface ShiftSummary {
  shift: ShiftRec;
  oee: OEEResult;
  cycles: CycleStats;
  stops_count: number;
}

export interface MessageRec {
  key: ShiftKey;
  record_id: string;
  time: string;
  text: string;
}

export interface NoteRec {
  key: ShiftKey;
  record_id: string;
  start: string;
  end: string;
  comment: string;
}

export interface Timeline {
  key: ShiftKey;
  start: string;
  end: string;
  intervals: { record_id: string; state: MachineState; start: string; end: string | null }[];
  breaks: { start: string; end: string }[];
  messages: MessageRec[];
  notes: NoteRec[];
}

export interface CyclesView {
  key: ShiftKey;
  ideal_cycle_s: number;
  points: { cycle_no: number; end: string; duration_s: number; produced: number }[];
  stats: CycleStats;
}

export interface MatchedStop {
  key: ShiftKey;
  record_id: string;
  start: string;
  end: string | null;
  duration_s: number;
  is_open: boolean;
  messages: MessageRec[];
  notes: NoteRec[];
  status: "matched" | "message_only" | "note_only" | "unexplained";
}

export interface StopClassification {
  category: StopCategory;
  confidence: number;
  explanation: string;
  message_reading: string;
  note_reading: string;
  evidence_refs: string[];
  needs_clarification: boolean;
  clarification_question: string | null;
}

export interface AnalysisResult {
  stop_record_id: string;
  provider: "llm" | "local" | "rules";
  model: string;
  latency_ms: number;
  cached: boolean;
  input_hash: string;
  created_at: string;
  classification: StopClassification;
  guardrails: string[];
  fallback_reason: string | null;
  examples_used: number;
}

export type ReviewStatus = "unreviewed" | "ai_proposal" | "needs_clarification" | "confirmed" | "corrected";

export interface StopReview {
  stop: MatchedStop;
  analysis: AnalysisResult | null;
  decision: {
    category: StopCategory;
    status: string;
    comment: string | null;
    ai_category: string | null;
    decided_by: string;
    decided_at: string;
  } | null;
  status: ReviewStatus;
  effective_category: StopCategory | null;
  bucket: string;
}

export interface ShiftReview {
  key: ShiftKey;
  stops: StopReview[];
  reasons: {
    buckets: { key: string; minutes: number; stops: number }[];
    total_min: number;
    decided_min: number;
    pending_min: number;
  };
  ratios: Ratios;
  ai_provider: "llm" | "local" | "rules";
  ai_model: string;
}

export interface DecisionRequest {
  action: "confirm" | "correct" | "clarify";
  category?: StopCategory | null;
  comment?: string | null;
}

// ---------- live emulator (Ф3) ----------

export interface ForecastPoint {
  restart_at: string;
  remaining_run_min: number;
  pace_total_pcs: number | null;
  ideal_total_pcs: number;
}

export interface Forecast {
  at: string;
  produced_pcs: number;
  run_min: number;
  pace_per_min: number | null;
  ideal_per_min: number;
  active_cavities: number;
  target_good_pcs: number;
  is_stopped: boolean;
  stopped_since: string | null;
  selected: ForecastPoint;
  curve: ForecastPoint[];
  deadline_ideal: string | null;
  deadline_pace: string | null;
  minutes_left_ideal: number | null;
}

export interface EventView {
  seq: number;
  ts: string;
  type: string;
  text: string;
  record_id: string | null;
}

export type LiveStatus = "paused" | "playing" | "finished";

export interface LiveSnapshot {
  session_id: string;
  key: ShiftKey;
  status: LiveStatus;
  speed: number;
  virtual_now: string;
  shift_start: string;
  shift_end: string;
  events_applied: number;
  events_total: number;
  current_state: MachineState | null;
  current_since: string | null;
  oee: OEEResult;
  timeline: Timeline;
  stops: MatchedStop[];
  forecast: Forecast;
  recent_events: EventView[];
}

export interface MaterialRequest {
  id: number;
  machine_id: string;
  shift_id: string;
  state_record_id: string | null;
  material: string;
  status: "requested" | "confirmed" | "delivered" | "cancelled";
  requested_at: string;
  expected_at: string | null;
  delivered_at: string | null;
  comment: string | null;
  wait_min: number | null;
  delay_vs_expected_min: number | null;
}

// ---------- shop analytics (Ф4) ----------

export interface LossEpisode {
  machine_id: string;
  shift_id: string;
  stop_record_id: string;
  day: string;
  start: string;
  end: string | null;
  minutes: number;
  note: string;
  message: string | null;
  category: StopCategory | null;
  status: ReviewStatus;
  shift_preliminary: boolean;
}

export interface LossCluster {
  cluster_id: string;
  machine_id: string;
  label: string;
  episodes: LossEpisode[];
  minutes: number;
  share_of_stop: number;
  shifts: string[];
  categories: Record<string, number>;
  confirmed: number;
  includes_partial_shift: boolean;
}

export interface MachineLosses {
  machine_id: string;
  products: string[];
  shifts: string[];
  stop_minutes: number;
  recurring: LossCluster[];
  single: LossCluster[];
}

interface ImprovementMetrics {
  shifts: number;
  minutes_per_shift: number;
  episodes_per_shift: number;
  quality: number;
}

export interface Improvement {
  id: number;
  created_at: string;
  machine_id: string;
  cluster_id: string;
  label: string;
  action: string;
  owner: string;
  review_after_shifts: number;
  baseline_minutes: number | null;
  baseline_episodes: number | null;
  comparison: {
    target_shifts: number;
    observed_after: number;
    before: ImprovementMetrics | null;
    after: ImprovementMetrics | null;
  } | null;
}

export interface PlanRow {
  key: ShiftKey;
  product: string;
  day: string;
  target_good: number;
  good: number | null;
  deviation: number | null;
  preliminary: boolean;
  good_range: [number, number] | null;
  oee: number | null;
}

export interface DayPlan {
  day: string;
  target_good: number;
  good: number;
  deviation: number;
  rows: PlanRow[];
  short_products: string[];
  hidden_deficit: boolean;
  preliminary: boolean;
}

export interface ProductTargetCheck {
  product: string;
  target_good: number;
  theoretical_max: number;
  oee_required: number;
  shifts: number;
  good_min: number | null;
  good_max: number | null;
  missed_target: number;
}

// ---------- CSV import (Ф6) ----------

export interface ParseIssue {
  file: string;
  line: number | null;
  column: string | null;
  message: string;
  level: "error" | "warning";
}

export interface ShiftFigures {
  good: number | null;
  oee: number | null;
  stop_min: number;
  stops: number;
  preliminary: boolean;
}

export interface ImportReport {
  status: "ok" | "rejected";
  source: string;
  dry_run: boolean;
  batch_id: number | null;
  shifts: string[];
  rows: Record<string, number>;
  tables: string[];
  issues: ParseIssue[];
  changes: { shift: string; product: string; existed: boolean; before: ShiftFigures | null; after: ShiftFigures }[];
  decisions_kept: number;
  orphan_decisions: string[];
}

export interface TableSchema {
  file: string;
  columns: string[];
  key: string;
  description: string;
}

export interface ImportBatch {
  id: number;
  source: string;
  started_at: string;
  status: string;
  shifts: string[];
  rows: Record<string, number>;
  issues_count: number;
  decisions_kept: number | null;
}

// ---------- ideas 05 / 08 / 10 (Ф7) ----------

export interface RepairHistory {
  cluster_id: string;
  machine_id: string;
  signal: string;
  note: string;
  episodes: LossEpisode[];
  minutes: number;
  repeat_days: number[];
  unconfirmed: number;
  links: { id: number; created_at: string; same_unit: boolean; unit: string | null; ticket: string | null;
    comment: string | null; actor: string }[];
}

export interface ShiftSide {
  key: ShiftKey;
  product: string;
  day: string;
  ratios: Ratios;
  stop_min: number;
  stops: LossEpisode[];
  slow_series: number;
  slow_cycles: number;
}

export interface ShiftComparison {
  a: ShiftSide;
  b: ShiftSide;
  result: {
    comparable: boolean;
    reason: string | null;
    good_a: number | null;
    good_b: number | null;
    delta_good: number | null;
    factors: { factor: string; label: string; loss_a: number; loss_b: number; contribution: number }[];
    residual: number;
  };
}

export interface CoverageStatus {
  key: ShiftKey;
  coverage: OEEResult["coverage"];
  gaps: { record_id: string; start: string; end: string | null; minutes: number }[];
  checks: { id: number; created_at: string; interval_record_id: string | null; source: string; comment: string | null;
    actor: string; status: "requested" | "resolved"; resolved_by_batch: number | null }[];
  versions: { batch_id: number; imported_at: string; source: string; good: number | null; oee: number | null;
    preliminary: boolean }[];
}
