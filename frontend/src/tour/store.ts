import { create } from "zustand";
import { TOUR_STEPS } from "./steps";

interface TourState {
  active: boolean;
  index: number;
  startedAt: number | null;
  start: () => void;
  stop: () => void;
  next: () => void;
  prev: () => void;
  go: (index: number) => void;
}

const clamp = (i: number) => Math.max(0, Math.min(TOUR_STEPS.length - 1, i));

export const useTour = create<TourState>((set) => ({
  active: false,
  index: 0,
  startedAt: null,
  start: () => set({ active: true, index: 0, startedAt: Date.now() }),
  stop: () => set({ active: false, startedAt: null }),
  next: () => set((s) => (s.index >= TOUR_STEPS.length - 1 ? { active: false, startedAt: null } : { index: s.index + 1 })),
  prev: () => set((s) => ({ index: clamp(s.index - 1) })),
  go: (index) => set({ index: clamp(index) }),
}));
