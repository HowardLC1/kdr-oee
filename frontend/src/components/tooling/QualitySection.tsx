import { useState } from "react";
import { Link } from "react-router-dom";
import type { Workbench } from "../../api/operations";
import { useCan } from "../../auth/access";
import { hhmm, hhmmss, int, num1 } from "../../format";
import { Moment, number, plantTimestamp, read, SaveForm } from "./forms";

export function QualitySection({ view, base, shift }: { view: Workbench; base: string; shift: string }) {
  const canEdit = useCan("tooling:changeover");
  const canAccept = useCan("quality:write");
  const canReadCycles = useCan("cycles:read");
  const [filter, setFilter] = useState("");
  const stops = view.stops.filter(s => !view.changeovers.some(c => c.record_id === s.record_id));
  const defects = view.defects.filter(d => [d.material_lot, d.mold_code, d.cavity].some(v => String(v ?? "").toLowerCase().includes(filter.toLowerCase().trim())));
  return <>
    <section className="panel">
      <h2>Сводка ОТК за смену</h2>
      {!view.quality.length && <p className="muted">Итог ОТК ещё не внесён.</p>}
      {view.quality.map(q => <p key={q.scope}>{q.scope === "whole_shift" ? "Вся смена" : "Наблюдаемые циклы"} · выпуск {int(q.produced)} · брак {int(q.rejected)} · годных <b>{int(q.produced - q.rejected)} шт.</b></p>)}
      {canAccept && <details className="tool-details"><summary>Записать сводку ОТК</summary>
        <SaveForm path={base + "/quality-summary"} label="Сохранить сводку" payload={f => ({
          produced: number(f, "produced"), rejected: number(f, "rejected"), scope: read(f, "scope"), source: read(f, "source"),
        })}>
          <label className="field-inline">Выпуск, шт.<input className="input input--sm" type="number" name="produced" min={0} required defaultValue={view.quality[0]?.produced} /></label>
          <label className="field-inline">Брак, шт.<input className="input input--sm" type="number" name="rejected" min={0} required defaultValue={view.quality[0]?.rejected} /></label>
          <label className="field-inline">Область<select className="select select--sm" name="scope" defaultValue={view.quality[0]?.scope ?? "whole_shift"}>
            <option value="whole_shift">Вся смена</option><option value="observed_cycles_only">Наблюдаемые циклы</option>
          </select></label>
          <label className="field-inline">Источник<input className="input" name="source" maxLength={120} required placeholder="Ведомость ОТК" /></label>
        </SaveForm>
      </details>}
    </section>
    <section className="panel">
      <h2>Переналадка и первая годная деталь</h2>
      {canEdit && stops.length > 0 && <details className="tool-details"><summary>Записать переналадку</summary>
        <SaveForm path={f => base + "/changeovers/" + encodeURIComponent(read(f, "stop"))} label="Сохранить переналадку"
          payload={f => ({ last_good_at: plantTimestamp(f, "last"), first_cycle_at: plantTimestamp(f, "first") })}>
          <label className="field-inline">Остановка<select className="select select--sm" name="stop">{stops.map(s => <option value={s.record_id} key={s.record_id}>{hhmm(s.start)}–{hhmm(s.end)} · {s.record_id}</option>)}</select></label>
          <Moment name="last" label="Последняя годная предыдущего задания" start={stops[0].start} />
          <Moment name="first" label="Первый цикл нового задания" start={stops[0].end} />
        </SaveForm>
      </details>}
      {!view.changeovers.length && <p className="muted">Отметок о переналадке в этой смене пока нет.</p>}
      {view.changeovers.map(c => <article className="tool-record" key={c.record_id}>
        <h3>{c.record_id} <span className="muted small">· {c.first_accepted_at ? "Принято ОТК" : "Ожидает приёмки"}</span></h3>
        <dl className="overview__stats">
          <div><dt>Последняя годная</dt><dd>{hhmmss(c.last_good_at)}</dd></div>
          <div><dt>Первый цикл</dt><dd>{hhmmss(c.first_cycle_at)}</dd></div>
          <div><dt>Первая принятая</dt><dd>{hhmmss(c.first_accepted_at)}</dd></div>
        </dl>
        <p className="muted">Переналадка {num1(c.setup_minutes)} мин · до приёмки после пуска {num1(c.wait_quality_minutes)} мин · всего {num1(c.total_minutes)} мин</p>
        {canAccept && !c.first_accepted_at && <SaveForm path={base + "/changeovers/" + encodeURIComponent(c.record_id) + "/accept"}
          label="Принять первую годную" payload={f => ({ first_accepted_at: plantTimestamp(f, "accept") })}>
          <Moment label="Время приёмки ОТК" name="accept" start={c.first_cycle_at} />
        </SaveForm>}
      </article>)}
    </section>
    <section className="panel">
      <h2>Журнал дефектов</h2>
      {canAccept && <details className="tool-details"><summary>Записать дефект</summary>
        <SaveForm path={base + "/defects"} label="Сохранить запись" payload={f => ({
          observed_at: plantTimestamp(f, "observed"), material_lot: read(f, "lot"), mold_code: read(f, "mold") || null,
          cavity: number(f, "cavity") || null, cycle_no: number(f, "cycle") || null, rejected: number(f, "rejected"), note: read(f, "note"),
        })}>
          <Moment label="Время обнаружения" name="observed" start={view.shift_start} />
          <label className="field-inline">Партия сырья<input className="input" name="lot" required maxLength={64} /></label>
          <label className="field-inline">Форма<select className="select select--sm" name="mold"><option value="">Не указана</option>{view.molds.filter(m => m.product === view.product).map(m => <option key={m.code}>{m.code}</option>)}</select></label>
          <label className="field-inline">Гнездо<input className="input input--sm" type="number" name="cavity" min={1} /></label>
          <label className="field-inline">№ цикла<input className="input input--sm" type="number" name="cycle" min={1} /></label>
          <label className="field-inline">Брак, шт.<input className="input input--sm" type="number" name="rejected" min={1} required /></label>
          <label className="field-inline">Описание<input className="input" name="note" maxLength={500} /></label>
        </SaveForm>
      </details>}
      {view.defects.length > 0 && <label className="field-inline">Фильтр по партии, форме или гнезду<input className="input" value={filter} onChange={e => setFilter(e.target.value)} /></label>}
      {defects.length === 0 ? <p className="muted">Подходящих записей нет.</p> : <div className="table-scroll"><table className="table">
        <thead><tr><th>Обнаружено</th><th>Партия</th><th>Форма / гнездо</th><th>Брак</th><th>Цикл</th><th>Описание</th></tr></thead>
        <tbody>{defects.map(d => <tr key={d.id}><td>{hhmmss(d.observed_at)}</td><td>{d.material_lot}</td><td>{d.mold_code ?? "—"} / {d.cavity ?? "—"}</td><td>{int(d.rejected)}</td>
          <td>{canReadCycles && d.cycle_no ? <Link to={`/shift/${shift}?cycle=${d.cycle_no}#cycles`}>№{d.cycle_no} ↗</Link> : d.cycle_no ?? "—"}</td><td>{d.note || "—"}</td></tr>)}</tbody>
      </table></div>}
    </section>
  </>;
}
