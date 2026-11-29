import type { MachineState, Timeline } from "../../api/types";
import { hhmm, hhmmss, num1, offsetMin } from "../../format";
import { STATE_COLOR, STATE_LABEL } from "../../theme";

const STATES: MachineState[] = ["RUN", "STOP", "BREAK", "NO_SIGNAL"];

/** Interactive shift timeline: state band, controller messages above, master notes below. */
export function ShiftTimeline({ timeline, selected, onSelectStop, now }: {
  timeline: Timeline;
  selected?: string | null;
  onSelectStop?: (recordId: string) => void;
  /** Live mode: open intervals end at `now`, and a "now" marker is drawn. */
  now?: string;
}) {
  const total = offsetMin(timeline.end, timeline.start);
  const pos = (iso: string) => `${(offsetMin(iso, timeline.start) / total) * 100}%`;
  const width = (a: string, b: string) => `${(offsetMin(b, a) / total) * 100}%`;
  const startHour = Number(timeline.start.slice(11, 13));
  const hours = Array.from({ length: Math.floor(total / 60) + 1 }, (_, i) =>
    `${String((startHour + i) % 24).padStart(2, "0")}:00`,
  );

  return (
    <div className="tl" data-tour="timeline">
      <div className="tl__lane tl__lane--marks" aria-label="Сообщения станка">
        {timeline.messages.map((m) => (
          <span key={m.record_id} className="tl__msg" style={{ left: pos(m.time) }}
                title={`${hhmmss(m.time)} · контроллер: ${m.text}`}>▼</span>
        ))}
      </div>
      <div className="tl__band" role="list">
        {timeline.intervals.map((i) => {
          const end = i.end ?? now ?? timeline.end;
          const minutes = offsetMin(end, i.start);
          const isStop = i.state === "STOP";
          const label = `${STATE_LABEL[i.state]} ${hhmm(i.start)}–${hhmm(end)} · ${num1(minutes)} мин`;
          return (
            <button
              key={i.record_id}
              type="button"
              role="listitem"
              className={`tl__seg tl__seg--${i.state.toLowerCase()} ${selected === i.record_id ? "is-selected" : ""}`}
              style={{ left: pos(i.start), width: width(i.start, end), background: STATE_COLOR[i.state] }}
              title={label}
              aria-label={label}
              disabled={!isStop || !onSelectStop}
              onClick={() => isStop && onSelectStop?.(i.record_id)}
            >
              {(isStop || i.state === "NO_SIGNAL") && minutes >= 12 && <span>{num1(minutes)}′</span>}
            </button>
          );
        })}
        {now && <span className="tl__now" style={{ left: pos(now) }} aria-label={`Сейчас ${hhmm(now)}`} />}
      </div>
      <div className="tl__lane tl__lane--notes" aria-label="Заметки мастера">
        {timeline.notes.map((n) => (
          <span key={n.record_id} className="tl__note" style={{ left: pos(n.start), width: width(n.start, n.end) }}
                title={`${hhmm(n.start)}–${hhmm(n.end)} · мастер: ${n.comment}`} />
        ))}
      </div>
      <div className="tl__axis">
        {hours.map((h, idx) => (
          <span key={h} style={{ left: `${(idx * 60 / total) * 100}%` }}>{h}</span>
        ))}
      </div>
      <div className="legend">
        {STATES.map((s) => (
          <span key={s} className="legend__item">
            <i className={`legend__swatch tl__seg--${s.toLowerCase()}`} style={{ background: STATE_COLOR[s] }} />
            {STATE_LABEL[s]}
          </span>
        ))}
        <span className="legend__item"><span className="tl__msg tl__msg--static">▼</span> сообщение станка</span>
        <span className="legend__item"><i className="tl__note tl__note--static" /> заметка мастера</span>
      </div>
    </div>
  );
}
