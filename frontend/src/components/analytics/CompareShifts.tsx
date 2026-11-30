import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { apiGet } from "../../api/client";
import { useShifts } from "../../api/hooks";
import type { ShiftComparison, ShiftSide } from "../../api/types";
import { dateRu, int, num1, pct } from "../../format";
import { LOSS_COLOR, SUBTOTAL_COLOR } from "../../theme";

const signed = (v: number) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${int(Math.abs(v))}`;

/**
 * Идея 08: почему одна смена дала больше годных, чем другая (GET /api/analytics/compare, analytics/compare.py).
 * Вклад каждого фактора = потери смены A − потери смены B из их водопадов (остановки, скорость, брак, в штуках).
 * Остаток — разница теоретических максимумов (разное плановое время). Здесь только ширина полос.
 */
export function CompareShifts() {
  const shifts = useShifts();
  const [a, setA] = useState("TPA-01/S01");
  const [b, setB] = useState("TPA-01/S05");
  const query = useQuery({
    queryKey: ["analytics", "compare", a, b],
    queryFn: () => apiGet<ShiftComparison>(`/api/analytics/compare?a=${encodeURIComponent(a)}&b=${encodeURIComponent(b)}`),
    enabled: a !== b,
  });
  const options = (shifts.data ?? []).map((s) => ({
    value: `${s.key.machine_id}/${s.key.shift_id}`,
    label: `${s.key.shift_id} · ${s.key.machine_id} · ${s.product} · ${dateRu(s.start)}`,
  }));
  const c = query.data;
  const maxAbs = c ? Math.max(1, ...c.result.factors.map((f) => Math.abs(f.contribution))) : 1;

  return (
    <div className="stack">
      <div className="toolbar">
        <label className="field-inline">Смена A
          <select className="select" value={a} onChange={(e) => setA(e.target.value)}>
            {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
        </label>
        <span aria-hidden>→</span>
        <label className="field-inline">Смена B
          <select className="select" value={b} onChange={(e) => setB(e.target.value)}>
            {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
          </select>
        </label>
      </div>
      {a === b && <p className="muted">Выберите две разные смены.</p>}
      {query.isError && <p className="error">{(query.error as Error).message}</p>}
      {c && (
        <>
          <section className="panel" data-tour="compare-result">
            <h3>
              Годные: {int(c.result.good_a)} → {int(c.result.good_b)}{" "}
              <span className={c.result.delta_good !== null && c.result.delta_good < 0 ? "neg" : "pos"}>
                ({c.result.delta_good !== null ? `${signed(c.result.delta_good)} шт.` : "—"})
              </span>
            </h3>
            {!c.result.comparable && <div className="callout callout--warn">{c.result.reason}</div>}
            <table className="table">
              <thead>
                <tr><th>Потери в эквиваленте изделий</th><th className="num">{c.a.key.shift_id}</th>
                  <th className="num">{c.b.key.shift_id}</th><th className="num">Вклад в изменение</th><th style={{ width: "34%" }} /></tr>
              </thead>
              <tbody>
                {c.result.factors.map((f) => (
                  <tr key={f.factor}>
                    <td>{f.label}</td>
                    <td className="num">{int(f.loss_a)}</td>
                    <td className="num">{int(f.loss_b)}</td>
                    <td className={`num ${f.contribution < 0 ? "neg" : "pos"}`}>{signed(f.contribution)}</td>
                    <td>
                      <div className="diverge" role="img" aria-label={`${f.label}: ${signed(f.contribution)} шт.`}>
                        <span className="diverge__axis" />
                        <span className="diverge__bar" style={{
                          width: `${(Math.abs(f.contribution) / maxAbs) * 50}%`,
                          left: f.contribution < 0 ? `${50 - (Math.abs(f.contribution) / maxAbs) * 50}%` : "50%",
                          background: f.contribution < 0 ? LOSS_COLOR : SUBTOTAL_COLOR,
                        }} />
                      </div>
                    </td>
                  </tr>
                ))}
                <tr className="row--strong">
                  <td>Изменение годного выпуска</td><td /><td />
                  <td className="num">{c.result.delta_good !== null ? signed(c.result.delta_good) : "—"}</td><td />
                </tr>
              </tbody>
            </table>
            <p className="muted small">
              Вклад = потери в смене A − потери в смене B. Плюс — смена B потеряла меньше по этой причине.
              {Math.abs(c.result.residual) > 0.5 && ` Остаток ${num1(c.result.residual)} шт. — из-за разного теоретического максимума.`}
            </p>
            <Summary c={c} />
          </section>
          <div className="grid-2">
            <SideCard side={c.a} label="A" />
            <SideCard side={c.b} label="B" />
          </div>
        </>
      )}
    </div>
  );
}

function Summary({ c }: { c: ShiftComparison }) {
  const better = c.result.factors.filter((f) => f.contribution > 0.5).map((f) => f.label.replace("Из-за ", "").toLowerCase());
  const worse = c.result.factors.filter((f) => f.contribution < -0.5).map((f) => f.label.replace("Из-за ", "").toLowerCase());
  if (!better.length && !worse.length) return null;
  return (
    <div className="callout">
      {better.length > 0 && <>В {c.b.key.shift_id} меньше потерь: {better.join(", ")}. </>}
      {worse.length > 0 && <>Больше потерь: {worse.join(", ")} — эти события стоит обсудить с технологом.</>}
    </div>
  );
}

function SideCard({ side, label }: { side: ShiftSide; label: string }) {
  return (
    <section className="panel">
      <h3>{label}: {side.key.shift_id} · {side.key.machine_id} · {dateRu(side.day)}</h3>
      <div className="muted small">
        OEE {pct(side.ratios.oee)} · A {pct(side.ratios.availability)} · P {pct(side.ratios.performance)} · Q {pct(side.ratios.quality)}
        {" "}· простой {num1(side.stop_min)} мин · медленных циклов {int(side.slow_cycles)} ({side.slow_series} серии)
      </div>
      <table className="table table--compact">
        <thead><tr><th>Остановка</th><th className="num">Мин</th><th>Причина</th><th>Записи</th></tr></thead>
        <tbody>
          {side.stops.map((s) => (
            <tr key={s.stop_record_id}>
              <td className="nowrap">
                <Link to={`/shift/${s.machine_id}/${s.shift_id}?stop=${s.stop_record_id}`}>{s.start.slice(11, 16)}</Link>
              </td>
              <td className="num">{num1(s.minutes)}</td>
              <td>{s.status === "needs_clarification" ? `? ${s.category ?? ""}` : s.category ?? "—"}</td>
              <td className="small">{s.message} · {s.note}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
