import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { apiGet } from "../api/client";
import type { Overview } from "../api/operations";
import type { ShiftListItem } from "../api/types";
import { Icon } from "../components/Icon";
import { dateRu, hhmm, int, num1, pct } from "../format";

export function DayPicker({ dates, day, onChange }: { dates: string[]; day: string | null; onChange: (day: string) => void }) {
  return <label className="day-picker"><span>Дата смены</span><select className="select select--sm" value={day ?? ""} onChange={e => onChange(e.target.value)}>
    {dates.map(date => <option key={date} value={date}>{dateRu(date)}</option>)}
  </select></label>;
}

function shiftLink(shift: ShiftListItem) {
  return `/shift/${shift.key.machine_id}/${shift.key.shift_id}`;
}

export function OverviewPage() {
  const [params, setParams] = useSearchParams();
  const day = params.get("day") ?? "";
  const [machine, setMachine] = useState("TPA-01");
  const report = useQuery({ queryKey: ["overview", day], queryFn: () => apiGet<Overview>(`/api/overview${day ? `?day=${encodeURIComponent(day)}` : ""}`) });
  if (report.isPending) return <p>Загрузка обзора цеха…</p>;
  if (report.error) return <p className="error" role="alert">{report.error.message}</p>;

  const { shifts, dispatch, pending_material_requests: requests } = report.data;
  const focus = shifts.find(s => s.key.machine_id === machine) ?? shifts[0];
  // Итог дня по цеху (GET /api/overview: смены дня из shifts, годные из quality, простои из states).
  // Здесь считаются только суммы по сменам дня: план = Σ shifts.target_good, факт = Σ годных по ОТК,
  // выполнение = факт / план. «Предварительно» — если хоть у одной смены нет итога ОТК или была потеря связи.
  const plan = shifts.reduce((n, s) => n + s.target_good, 0);
  const good = shifts.reduce((n, s) => n + (s.good ?? 0), 0);
  const ratio = plan > 0 ? good / plan : null;
  const preliminary = shifts.some(s => s.preliminary || s.good === null);
  const { windows, machine_minutes, simultaneous_minutes } = dispatch.result;
  const dial = (Math.min(ratio ?? 0, 1) * 100).toFixed(1);

  return <div className="page overview">
    <header className="page__head overview__head">
      <div><p className="eyebrow">RADUGA KDR <span> / </span> УЧАСТОК ЛИТЬЯ</p><h1>Обзор производства</h1><p className="muted">Выпуск, простои и исполнение сменных заданий</p></div>
      {dispatch.dates.length > 0 && <DayPicker dates={dispatch.dates} day={dispatch.day} onChange={day => setParams({ day })} />}
    </header>
    {!shifts.length ? <section className="panel"><h2>Нет данных о сменах</h2><Link to="/import">Загрузить CSV →</Link></section> : <>
      <div className="overview__top">
        <section className="floorplan" aria-label="Карта участка литья">
          <div className="floorplan__title"><Icon name="grid" /><span>Карта участка</span></div>
          {shifts.filter(s => ["TPA-01", "TPA-02"].includes(s.key.machine_id)).map(s => (
            <button key={s.key.shift_id} className={`hotspot hotspot--${s.key.machine_id.toLowerCase()} ${s === focus ? "is-active" : ""}`}
              aria-pressed={s === focus} onClick={() => setMachine(s.key.machine_id)}>
              <i />{s.key.machine_id}<small>{s.product}</small>
            </button>
          ))}
          <div className="floorplan__caption"><span>ТЕРМОПЛАСТАВТОМАТЫ</span><span>Станков в отчёте · {new Set(shifts.map(shift => shift.key.machine_id)).size}</span></div>
        </section>

        <aside className="panel overview__summary">
          <div className="overview__panel-title"><h2>Сменное задание</h2><Icon name="chart" /></div>
          <div className="dial" style={{ background: `conic-gradient(from 0deg, var(--c-brand) ${dial}%, #2b3829 0)` }}>
            <div><strong>{pct(ratio)}</strong><span>{preliminary ? "предварительно" : "выполнение плана"}</span></div>
          </div>
          <dl className="overview__stats">
            <div><dt>Факт годных</dt><dd>{int(good)} <small>шт.</small></dd></div>
            <div><dt>План годных</dt><dd>{int(plan)} <small>шт.</small></dd></div>
          </dl>
          <div className="machine-detail">
            <div><strong>{focus.key.machine_id} <span>· {focus.key.shift_id}</span></strong><p>{focus.product} · OEE {pct(focus.oee)}</p></div>
            <Link className="btn btn--primary" to={shiftLink(focus)}>Разбор →</Link>
          </div>
        </aside>
      </div>
      <div className="overview__bottom">
        <section className="panel overview__production">
          <div className="overview__panel-title"><h2>Выпуск по станкам</h2><Link to="/analytics?tab=plan">План по изделиям →</Link></div>
          {shifts.map(s => {
            const completion = s.target_good ? (s.good ?? 0) / s.target_good : 0;
            return <Link className="machine-row" key={shiftLink(s)} to={shiftLink(s)} onMouseEnter={() => setMachine(s.key.machine_id)}>
              <span><b>{s.key.machine_id}</b><small>{s.product} · {s.key.shift_id}</small></span>
              <span className="machine-row__track"><i style={{ width: `${Math.min(completion * 100, 100)}%` }} className={completion >= 1 ? "is-complete" : ""} /></span>
              <span className="machine-row__number">{int(s.good)} <small>/ {int(s.target_good)}</small></span><span className="muted">→</span>
            </Link>;
          })}
        </section>
        <section className="panel overview__downtime">
          <div className="overview__panel-title"><h2>Простои и задачи</h2><Link to={`/dispatch?day=${dispatch.day}`}>Диспетчерская →</Link></div>
          <dl className="overview__stats"><div><dt>Всего</dt><dd>{num1(machine_minutes)} <small>станко-мин</small></dd></div><div><dt>Одновременно</dt><dd>{num1(simultaneous_minutes)} <small>мин</small></dd></div></dl>
          {windows.length > 0 && <p className="muted small">Первое пересечение {hhmm(windows[0].start)}–{hhmm(windows[0].end)}</p>}
          <Link className="warehouse-link" to="/warehouse"><Icon name="box" /> Открытые заявки на сырьё <b>{int(requests)}</b></Link>
        </section>
      </div>
    </>}
  </div>;
}
