import { Fragment, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { apiGet } from "../../api/client";
import type { DayPlan, ProductTargetCheck } from "../../api/types";
import { dateRu, int, pct } from "../../format";

const signed = (v: number | null) => (v === null ? "—" : `${v > 0 ? "+" : v < 0 ? "−" : ""}${int(Math.abs(v))}`);

/**
 * Идеи 06–07 (GET /api/analytics/plan). План по дню и изделию = Σ shifts.target_good, факт = Σ годных из quality.
 * Достижимость: требуемый OEE = target_good / (planned_seconds / норматив на изделие) — если больше 100 %,
 * план невыполним даже без единой остановки.
 */
export function PlanByProduct() {
  const query = useQuery({
    queryKey: ["analytics", "plan"],
    queryFn: () => apiGet<{ days: DayPlan[]; targets: ProductTargetCheck[] }>("/api/analytics/plan"),
  });
  const [open, setOpen] = useState<Set<string>>(new Set());
  const data = query.data;
  const isOpen = (d: DayPlan) => open.has(d.day) || (!open.size && d.hidden_deficit);
  const toggle = (day: string) =>
    setOpen((prev) => {
      const next = new Set(prev.size ? prev : (data?.days.filter((d) => d.hidden_deficit).map((d) => d.day) ?? []));
      if (next.has(day)) next.delete(day);
      else next.add(day);
      return next;
    });

  if (query.isLoading) return <p>Считаем план и факт по изделиям…</p>;
  if (query.isError || !data) return <p className="error">{(query.error as Error)?.message}</p>;

  return (
    <div className="stack">
      <section className="panel" data-tour="plan-by-day">
        <h3>План и факт годных по дням и изделиям <span className="muted small">— по данным ОТК, шт.</span></h3>
        <table className="table table--plan">
          <thead>
            <tr><th>День / изделие</th><th>Станок · смена</th><th className="num">План</th>
              <th className="num">Принято ОТК</th><th className="num">Отклонение</th><th /></tr>
          </thead>
          <tbody>
            {data.days.map((d) => (
              <Fragment key={d.day}>
                <tr className="row--day clickable" onClick={() => toggle(d.day)} aria-expanded={isOpen(d)}>
                  <td><b>{isOpen(d) ? "▾" : "▸"} {dateRu(d.day)} · всего по участку</b></td>
                  <td className="muted">{d.rows.length} смены</td>
                  <td className="num">{int(d.target_good)}</td>
                  <td className="num">{int(d.good)}</td>
                  <td className={`num ${d.deviation < 0 ? "neg" : "pos"}`}>{signed(d.deviation)}</td>
                  <td>
                    {d.hidden_deficit && (
                      <span className="chip chip--needs_clarification">⚠ скрытый дефицит: {d.short_products.join(", ")}</span>
                    )}
                    {d.preliminary && <span className="badge badge--warn">предварительно</span>}
                  </td>
                </tr>
                {isOpen(d) && d.rows.map((r) => (
                  <tr key={r.key.shift_id} className={r.deviation !== null && r.deviation < 0 ? "row--short" : ""}>
                    <td className="indent">{r.product}</td>
                    <td><Link to={`/shift/${r.key.machine_id}/${r.key.shift_id}`}>{r.key.machine_id} · {r.key.shift_id}</Link></td>
                    <td className="num">{int(r.target_good)}</td>
                    <td className="num">
                      {int(r.good)}
                      {r.good_range && <div className="muted small">возможно до {int(r.good_range[1])}</div>}
                    </td>
                    <td className={`num ${r.deviation !== null && r.deviation < 0 ? "neg" : "pos"}`}>
                      {signed(r.deviation)}
                    </td>
                    <td className="small muted">
                      {r.deviation !== null && r.deviation < 0 && `«${r.product}»: ${int(-r.deviation)} шт. до плана — назначить выпуск остатка`}
                    </td>
                  </tr>
                ))}
              </Fragment>
            ))}
          </tbody>
        </table>
        <p className="muted small">
          Строка участка суммирует разные изделия: перевыполнение по одному не закрывает дефицит по другому. На пилоте к
          строке добавляются остатки склада, номер заказа и срок отгрузки из 1С:ERP.
        </p>
      </section>

      <section className="panel" data-tour="target-check">
        <h3>Достижимо ли сменное задание <span className="muted small">— идея 07</span></h3>
        <table className="table">
          <thead>
            <tr><th>Изделие</th><th className="num">План</th><th className="num">Теор. максимум</th>
              <th className="num">Нужен OEE</th><th className="num">Годных в сменах</th><th className="num">Смен ниже плана</th></tr>
          </thead>
          <tbody>
            {data.targets.map((t) => (
              <tr key={t.product}>
                <td>{t.product}</td>
                <td className="num">{int(t.target_good)}</td>
                <td className="num">{int(t.theoretical_max)}</td>
                <td className="num"><b>{pct(t.oee_required, 2)}</b></td>
                <td className="num">{int(t.good_min)} – {int(t.good_max)}</td>
                <td className="num">{t.missed_target} из {t.shifts}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="muted small">
          Если задание требует OEE выше фактически достигаемого, на планёрке стоит проверить норматив, подачу сырья и
          время переналадки — или согласовать новое задание.
        </p>
      </section>
    </div>
  );
}
