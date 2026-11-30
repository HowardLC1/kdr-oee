import type { ShiftSummary } from "../../api/types";
import { int, num1, pct, pct2 } from "../../format";

/**
 * Расчёт OEE «в развёрнутом виде» — каждую строку можно проверить вручную. Все числа приходят готовыми
 * из GET /api/shifts/{m}/{s} (backend/app/domain/oee.py), интерфейс только подставляет их в формулу:
 * - время работы / остановок / без связи — сумма интервалов RUN / STOP / NO_SIGNAL из таблицы states;
 * - плановое время — shifts.planned_seconds (перерыв уже вычтен);
 * - норматив на изделие — shifts.ideal_cycle_s / shifts.active_cavities;
 * - выпуск и брак — таблица quality (сводка ОТК), до неё — сумма cycles.produced.
 */
export function OeeTable({ summary }: { summary: ShiftSummary }) {
  const { times, norms, output, ratios, coverage } = summary.oee;
  const noSignal = times.no_signal_min > 0;
  const base = noSignal
    ? `${num1(times.observed_planned_min)} мин (${num1(times.planned_min)} плановых − ${num1(times.no_signal_min)} без связи)`
    : `${num1(times.planned_min)} плановых мин`;
  const rows = [
    {
      name: "Доступность",
      calc: `${num1(times.run_min)} мин работы / ${base}`,
      value: pct2(ratios.availability),
    },
    {
      name: "Производительность",
      calc:
        `${norms.active_cavities} гн. за ${num1(norms.ideal_cycle_s)} с → ${num1(norms.ideal_s_per_item)} с/шт. ` +
        `${int(output.produced_pcs)} шт. × ${num1(norms.ideal_s_per_item)} с = ${int(norms.ideal_time_s)} с / ` +
        `${int(norms.run_s)} с работы`,
      value: pct(ratios.performance),
    },
    {
      name: "Качество",
      calc:
        output.good_pcs !== null
          ? `${int(output.good_pcs)} годных / ${int(output.produced_pcs)} выпущенных (брак ${int(output.rejected_pcs)} шт.)`
          : "ждём сводку ОТК",
      value: pct(ratios.quality),
    },
    {
      name: "OEE",
      calc: `A × P × Q = ${pct2(ratios.availability)} × ${pct(ratios.performance)} × ${pct(ratios.quality)}`,
      value: pct(ratios.oee),
      strong: true,
    },
  ];
  return (
    <div data-tour="oee-calc">
      <table className="table table--calc">
        <thead>
          <tr>
            <th>Показатель</th>
            <th>Расчёт по исходным данным</th>
            <th className="num">Итог</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.name} className={r.strong ? "row--strong" : ""}>
              <td>{r.name}</td>
              <td>{r.calc}</td>
              <td className="num">{r.value}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="muted small">
        Смена {num1(times.shift_min)} мин, перерыв {num1(times.break_min)} мин → плановое время{" "}
        {num1(times.planned_min)} мин; остановки {num1(times.stop_min)} мин
        {noSignal && `; без связи ${num1(times.no_signal_min)} мин (покрытие ${pct(coverage.ratio)})`}. Выпуск по
        циклам: {int(output.cycles_produced_pcs)} шт. за {int(output.cycles_count)} циклов
        {output.quality_scope && ` · область учёта ОТК: ${output.quality_scope}`}.
      </p>
    </div>
  );
}
