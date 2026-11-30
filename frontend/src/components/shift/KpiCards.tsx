import type { ShiftSummary } from "../../api/types";
import { int, pct } from "../../format";

function Card({ label, value, unit, hint, tone }: {
  label: string; value: string; unit?: string; hint?: string; tone?: "bad" | "good";
}) {
  return (
    <div className={`kpi ${tone ? `kpi--${tone}` : ""}`}>
      <div className="kpi__label">{label}</div>
      <div className="kpi__value">
        {value}
        {unit && <span className="kpi__unit"> {unit}</span>}
      </div>
      {hint && <div className="kpi__hint">{hint}</div>}
    </div>
  );
}

/**
 * Итоговые карточки смены. Откуда цифры: GET /api/shifts/{m}/{s} → backend/app/domain/oee.py::compute_oee.
 * - «План годных» = shifts.target_good (сменное задание).
 * - «Факт годных» = quality.produced − quality.rejected (сводка ОТК); пока её нет — «ждём итог ОТК».
 * - «Недовыпуск» = target_good − годные. «Брак» = quality.rejected; доля брака считается здесь: брак / выпуск.
 * - OEE = A × P × Q: A = RUN / (плановое время − NO_SIGNAL) по таблице states,
 *   P = выпуск × (ideal_cycle_s / active_cavities) / RUN, Q = годные / выпуск (quality).
 */
export function KpiCards({ summary }: { summary: ShiftSummary }) {
  const { oee } = summary;
  const { plan, output, ratios } = oee;
  const under = plan.underrun_pcs;
  const rejectShare = output.rejected_pcs !== null ? output.rejected_pcs / output.produced_pcs : null;
  return (
    <div className="kpi-row" data-tour="kpi">
      <Card label="План годных" value={int(plan.target_good_pcs)} unit="шт." hint="сменное задание" />
      <Card
        label="Факт годных"
        value={int(output.good_pcs)}
        unit="шт."
        hint={plan.completion !== null ? `${pct(plan.completion)} задания · по данным ОТК` : "ждём итог ОТК"}
      />
      <Card
        label={under !== null && under < 0 ? "Перевыполнение" : "Недовыпуск"}
        value={under === null ? "—" : int(Math.abs(under))}
        unit="шт."
        tone={under !== null && under > 0 ? "bad" : "good"}
        hint="план − факт годных"
      />
      <Card
        label="Брак"
        value={int(output.rejected_pcs)}
        unit="шт."
        hint={rejectShare !== null ? `${pct(rejectShare)} от выпуска ${int(output.produced_pcs)} шт.` : undefined}
      />
      <div className="kpi kpi--oee">
        <div className="kpi__label">OEE</div>
        <div className="kpi__value">{pct(ratios.oee)}</div>
        <div className="kpi__apq">
          <span title="Доступность">A {pct(ratios.availability)}</span>
          <span title="Производительность">P {pct(ratios.performance)}</span>
          <span title="Качество">Q {pct(ratios.quality)}</span>
        </div>
      </div>
    </div>
  );
}
