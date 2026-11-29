import type { EventView } from "../../api/types";
import { hhmmss } from "../../format";

const ICON: Record<string, string> = {
  StateStarted: "◆",
  StateEnded: "◇",
  CycleCompleted: "·",
  MessageReceived: "▼",
  NoteAdded: "✎",
  QualityReported: "✓",
  ShiftOpened: "▶",
  ShiftClosed: "■",
  BreakScheduled: "☕",
};

export function EventFeed({ events }: { events: EventView[] }) {
  return (
    <section className="panel" data-tour="event-feed">
      <h3>События от ТПА <span className="muted small">— новые сверху</span></h3>
      <ol className="feed" aria-live="polite">
        {events.map((e) => (
          <li key={e.seq} className={`feed__item feed__item--${e.type}`}>
            <span className="feed__ts">{hhmmss(e.ts)}</span>
            <span className="feed__icon" aria-hidden>{ICON[e.type] ?? "•"}</span>
            <span>{e.text}</span>
          </li>
        ))}
      </ol>
    </section>
  );
}
