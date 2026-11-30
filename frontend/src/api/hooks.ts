import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiGet, apiPost, apiSend } from "./client";
import type {
  CyclesView,
  DecisionRequest,
  Health,
  ShiftListItem,
  ShiftReview,
  ShiftSummary,
  StopReview,
  Timeline,
} from "./types";

export const queryKeys = {
  health: ["health"] as const,
  shifts: ["shifts"] as const,
  summary: (m: string, s: string) => ["shift", m, s, "summary"] as const,
  timeline: (m: string, s: string) => ["shift", m, s, "timeline"] as const,
  cycles: (m: string, s: string) => ["shift", m, s, "cycles"] as const,
  review: (m: string, s: string) => ["shift", m, s, "review"] as const,
};

const base = (m: string, s: string) => `/api/shifts/${encodeURIComponent(m)}/${encodeURIComponent(s)}`;

export function useHealth() {
  return useQuery({
    queryKey: queryKeys.health,
    queryFn: () => apiGet<Health>("/api/health"),
    refetchInterval: 30_000,
  });
}

export function useShifts() {
  return useQuery({ queryKey: queryKeys.shifts, queryFn: () => apiGet<ShiftListItem[]>("/api/shifts") });
}

export function useShiftSummary(m: string, s: string) {
  return useQuery({ queryKey: queryKeys.summary(m, s), queryFn: () => apiGet<ShiftSummary>(base(m, s)) });
}

export function useTimeline(m: string, s: string) {
  return useQuery({ queryKey: queryKeys.timeline(m, s), queryFn: () => apiGet<Timeline>(`${base(m, s)}/timeline`) });
}

export function useCycles(m: string, s: string, enabled = true) {
  return useQuery({ enabled, queryKey: queryKeys.cycles(m, s), queryFn: () => apiGet<CyclesView>(`${base(m, s)}/cycles`) });
}

export function useReview(m: string, s: string, enabled = true) {
  return useQuery({ enabled, queryKey: queryKeys.review(m, s), queryFn: () => apiGet<ShiftReview>(`${base(m, s)}/review`) });
}

export function useDecision(m: string, s: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ recordId, body }: { recordId: string; body: DecisionRequest }) =>
      apiSend<ShiftReview>("PUT", `${base(m, s)}/stops/${encodeURIComponent(recordId)}/decision`, body),
    onSuccess: (review) => qc.setQueryData(queryKeys.review(m, s), review),
  });
}

export function useResetDecision(m: string, s: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (recordId: string) =>
      apiSend<ShiftReview>("DELETE", `${base(m, s)}/stops/${encodeURIComponent(recordId)}/decision`),
    onSuccess: (review) => qc.setQueryData(queryKeys.review(m, s), review),
  });
}

export function useAnalyze(m: string, s: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (recordId: string) =>
      apiPost<StopReview>(`${base(m, s)}/stops/${encodeURIComponent(recordId)}/analyze?force=true`),
    onSuccess: () => qc.invalidateQueries({ queryKey: queryKeys.review(m, s) }),
  });
}
