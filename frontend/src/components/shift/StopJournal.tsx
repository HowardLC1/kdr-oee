import type { ReviewStatus, ShiftReview } from "../../api/types";
import { hhmm, num1 } from "../../format";
import { CATEGORY_COLOR } from "../../theme";

export const STATUS_LABEL: Record<ReviewStatus, string> = {
  unreviewed: "Не разобрано",
  ai_proposal: "Предложение ИИ",
  needs_clarification: "Требует уточнения",
  confirmed: "Подтверждено мастером",
  corrected: "Исправлено мастером",
};

export function StatusChip({ status }: { status: ReviewStatus }) {
  const icon = { unreviewed: "○", ai_proposal: "◇", needs_clarification: "?", confirmed: "✓", corrected: "✎" }[status];
  return <span className={`chip chip--${status}`}>{icon} {STATUS_LABEL[status]}</span>;
}

export function StopJournal({ review, selected, onSelect }: {
  review: ShiftReview;
  selected: string | null;
  onSelect: (recordId: string) => void;
}) {
  return (
    <table className="table table--journal" data-tour="journal">
      <thead>
        <tr>
          <th>Интервал STOP</th>
          <th className="num">Мин</th>
          <th>Сообщение станка</th>
          <th>Заметка мастера</th>
          <th>Причина</th>
          <th>Статус</th>
        </tr>
      </thead>
      <tbody>
        {review.stops.map((r) => (
          <tr
            key={r.stop.record_id}
            className={`clickable ${selected === r.stop.record_id ? "row--active" : ""}`}
            onClick={() => onSelect(r.stop.record_id)}
            tabIndex={0}
            onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && onSelect(r.stop.record_id)}
          >
            <td className="nowrap">{hhmm(r.stop.start)}–{hhmm(r.stop.end)}</td>
            <td className="num">{num1(r.stop.duration_s / 60)}</td>
            <td>{r.stop.messages.map((m) => m.text).join("; ") || <span className="muted">нет</span>}</td>
            <td>{r.stop.notes.map((n) => n.comment).join("; ") || <span className="muted">нет</span>}</td>
            <td>
              {r.status === "needs_clarification" ? (
                <span className="muted" title="Предварительная категория до ответа мастера">
                  ? {r.effective_category ?? "—"}
                </span>
              ) : r.effective_category ? (
                <span className="nowrap">
                  <i className="legend__swatch" style={{ background: CATEGORY_COLOR[r.effective_category] }} />{" "}
                  {r.effective_category}
                </span>
              ) : "—"}
            </td>
            <td><StatusChip status={r.status} /></td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
