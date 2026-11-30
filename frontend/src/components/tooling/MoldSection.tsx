import { useState } from "react";
import type { Workbench } from "../../api/operations";
import { useCan } from "../../auth/access";
import { hhmmss, int, num1 } from "../../format";
import { Moment, number, plantTimestamp, read, SaveForm } from "./forms";

export function MoldSection({ view, base }: { view: Workbench; base: string }) {
  const canEdit = useCan("tooling:mold");
  const [code, setCode] = useState("");
  const [scanError, setScanError] = useState("");
  const available = view.molds.filter(m => m.product.toLowerCase() === view.product.toLowerCase());
  const latest = view.setups.at(-1);
  async function scan(file: File | undefined) {
    if (!file) return;
    const url = URL.createObjectURL(file);
    setScanError("");
    try {
      const { BrowserQRCodeReader } = await import("@zxing/browser");
      const decoded = (await new BrowserQRCodeReader().decodeFromImageUrl(url)).getText().trim();
      const registered = decoded.replace(/^KDR:MOLD:/i, "");
      if (!available.some(mold => mold.code === registered)) throw new Error("Код не найден");
      setCode(registered);
    } catch {
      setScanError("Не удалось прочитать код формы для выбранного изделия.");
    } finally {
      URL.revokeObjectURL(url);
    }
  }
  return <>
    <section className="panel">
      <div className="overview__panel-title"><h2>Паспорта форм</h2><span className="muted small">{view.product} · {view.ideal_cycle_s} с/цикл</span></div>
      <p className="muted">По сменному заданию {view.declared_cavities} гнёзд. {latest && `Последняя подтверждённая конфигурация: ${latest.active_cavities} гнёзд, ${num1(60 * latest.active_cavities / view.ideal_cycle_s)} шт./мин по нормативу.`}</p>
      {available.length > 0 && <ul className="tag-list">{available.map(m => <li key={m.code}>{m.code} · {m.total_cavities} гнёзд</li>)}</ul>}
      {canEdit && <>
        <details className="tool-details"><summary>Зарегистрировать форму</summary>
          <SaveForm path="/api/tooling/molds" label="Создать паспорт" payload={f => ({ code: read(f, "code"), product: view.product, total_cavities: number(f, "total") })}>
            <label className="field-inline">Код формы<input className="input" name="code" required maxLength={64} pattern="[A-Za-z0-9][A-Za-z0-9_\\-]*" placeholder="MOLD-02" /></label>
            <label className="field-inline">Всего гнёзд<input className="input input--sm" type="number" name="total" min={1} max={256} required defaultValue={view.declared_cavities} /></label>
          </SaveForm>
        </details>
        <details className="tool-details"><summary>Подтвердить установку или изменить число рабочих гнёзд</summary>
          <SaveForm path={base + "/setups"} label="Подтвердить конфигурацию" disabled={!available.length} payload={f => ({ mold_code: read(f, "mold"), active_cavities: number(f, "active"), effective_at: plantTimestamp(f, "at"), source: read(f, "source") })}>
            <label className="field-inline">Код формы<input className="input" name="mold" list="registered-molds" required maxLength={64} value={code} onChange={e => setCode(e.target.value)} /></label>
            <datalist id="registered-molds">{available.map(m => <option value={m.code} key={m.code} />)}</datalist>
            <label className="field-inline">Считать QR с фото<input className="input" type="file" accept="image/*" capture="environment" onChange={e => void scan(e.target.files?.[0])} /></label>
            <label className="field-inline">Рабочих гнёзд<input className="input input--sm" type="number" name="active" min={1} max={256} required defaultValue={view.declared_cavities} /></label>
            <Moment label="Время установки" name="at" start={view.shift_start} />
            <label className="field-inline">Источник проверки<input className="input" name="source" required maxLength={120} placeholder="Осмотр формы" /></label>
          </SaveForm>
          {scanError && <p className="error" role="alert">{scanError}</p>}
        </details>
      </>}
      {view.setups.length > 0 && <div className="table-scroll"><table className="table">
        <thead><tr><th>Установка</th><th>Форма</th><th>Рабочие гнёзда</th><th>Источник</th></tr></thead>
        <tbody>{view.setups.map(m => <tr key={m.id}><td>{hhmmss(m.effective_at)}</td><td>{m.mold_code}</td><td>{m.active_cavities}</td><td>{m.source}</td></tr>)}</tbody>
      </table></div>}
    </section>
    <section className="panel">
      <h2>Сверка по независимому счётчику</h2>
      {canEdit && view.setups.length > 0 && <SaveForm path={base + "/counts"} label="Сверить выпуск" payload={f => ({
        setup_id: number(f, "setup"), cycles: number(f, "cycles"), actual: number(f, "actual"), measured_at: plantTimestamp(f, "at"), source: read(f, "source"),
      })}>
        <label className="field-inline">Конфигурация<select name="setup" className="select select--sm">{view.setups.map(s => <option key={s.id} value={s.id}>{s.mold_code} · {hhmmss(s.effective_at)}</option>)}</select></label>
        <label className="field-inline">Циклов<input className="input input--sm" name="cycles" type="number" min={1} max={100000} required /></label>
        <label className="field-inline">Факт, шт.<input className="input input--sm" name="actual" type="number" min={0} required /></label>
        <Moment label="Время сверки" name="at" start={latest?.effective_at ?? view.shift_start} />
        <label className="field-inline">Источник<input className="input" name="source" required maxLength={120} placeholder="Независимый счётчик" /></label>
      </SaveForm>}
      {!view.counts.length && <p className="muted">{view.setups.length ? "Сверок по смене пока нет." : "Сначала зарегистрируйте установку формы."}</p>}
      {view.counts.length > 0 && <div className="table-scroll"><table className="table">
        <thead><tr><th>Время</th><th>Циклы</th><th>Ожидание</th><th>Подсчёт</th><th>Расхождение</th><th>Источник</th></tr></thead>
        <tbody>{view.counts.map(c => <tr key={c.id}><td>{hhmmss(c.measured_at)}</td><td>{int(c.cycles)}</td><td>{int(c.expected)}</td><td>{int(c.actual)}</td><td className={c.actual !== c.expected ? "neg" : "pos"}>{c.actual > c.expected && "+"}{int(c.actual - c.expected)} шт.</td><td>{c.source}</td></tr>)}</tbody>
      </table></div>}
    </section>
  </>;
}
