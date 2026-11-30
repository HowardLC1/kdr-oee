import type { ShiftReview } from "../../api/types";
import { num1, pct } from "../../format";
import { CATEGORY_COLOR } from "../../theme";

/**
 * Минуты простоя по причинам (GET /api/shifts/{m}/{s}/review → reasons, backend/app/services/review_service.py).
 * Каждая остановка (интервал STOP из states) попадает в корзину: решение мастера (master_decisions) важнее
 * предложения ИИ (ai_analyses); «требует уточнения» и «не разобрано» — отдельные корзины. Сумма корзин всегда
 * равна минутам STOP, поэтому смена категории не меняет OEE. Счётчики предложений и решений ниже — подсчёт
 * статусов остановок прямо здесь.
 */
export function ReasonSummary({ review }: { review: ShiftReview }) {
  const { buckets, total_min, pending_min } = review.reasons;
  const shown = buckets.filter((b) => b.minutes > 0);
  const proposals = review.stops.filter((r) => r.status === "ai_proposal").length;
  const decided = review.stops.filter((r) => r.status === "confirmed" || r.status === "corrected").length;
  return (
    <section className="panel" data-tour="reasons">
      <h3>Простой по причинам</h3>
      <div className="stackbar" role="img" aria-label="Распределение минут простоя по причинам">
        {shown.map((b) => (
          <span key={b.key} style={{ width: `${(b.minutes / total_min) * 100}%`, background: CATEGORY_COLOR[b.key] }}
                title={`${b.key}: ${num1(b.minutes)} мин`} />
        ))}
      </div>
      <table className="table table--compact">
        <tbody>
          {buckets.map((b) => (
            <tr key={b.key} className={b.minutes ? "" : "muted"}>
              <td>
                <i className="legend__swatch" style={{ background: CATEGORY_COLOR[b.key] }} /> {b.key}
              </td>
              <td className="num">{b.stops ? `${b.stops} ост.` : ""}</td>
              <td className="num"><b>{num1(b.minutes)}</b> мин</td>
            </tr>
          ))}
          <tr className="row--strong">
            <td>Итого простой</td>
            <td />
            <td className="num">{num1(total_min)} мин</td>
          </tr>
        </tbody>
      </table>
      <p className="muted small">
        {pending_min > 0 && `${num1(pending_min)} мин требуют уточнения. `}
        Решено мастером: {decided} из {review.stops.length}
        {proposals > 0 && ` · ${proposals} — предложение ИИ, ждёт подтверждения`}.{" "}
        OEE {pct(review.ratios.oee)} — смена категории не меняет время простоя.
      </p>
    </section>
  );
}
