import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { apiGet } from "../api/client";
import { useShifts } from "../api/hooks";
import type { Workbench } from "../api/operations";
import { MoldSection } from "../components/tooling/MoldSection";
import { QualitySection } from "../components/tooling/QualitySection";
import { dateRu } from "../format";

export function ToolingPage() {
  const [params, setParams] = useSearchParams();
  const shifts = useShifts();
  const keys = shifts.data?.map(s => `${s.key.machine_id}/${s.key.shift_id}`) ?? [];
  const selected = params.get("shift");
  const shift = selected && keys.includes(selected) ? selected : keys[0];
  const base = "/api/tooling/" + (shift?.split("/").map(encodeURIComponent).join("/") ?? "");
  const report = useQuery({ queryKey: ["tooling", shift], queryFn: () => apiGet<Workbench>(base), enabled: !!shift });
  return <div className="page">
    <header className="page__head"><div><h1>Формы и ОТК</h1><p className="muted">Установки форм, сверка гнёзд и приёмка изделий</p></div>
      {shift && <label className="day-picker"><span>Смена</span><select className="select select--sm" value={shift} onChange={e => setParams({ shift: e.target.value })}>
        {shifts.data?.map((s, index) => <option key={keys[index]} value={keys[index]}>{s.key.machine_id} · {s.key.shift_id} · {dateRu(s.start)}</option>)}
      </select></label>}
    </header>
    {(shifts.isPending || (shift && report.isPending)) && <p>Загрузка…</p>}
    {(shifts.error || report.error) && <p className="error" role="alert">{(shifts.error ?? report.error)?.message}</p>}
    {shifts.data && !shift && <p className="muted">Нет загруженных смен.</p>}
    {report.data && shift && <div className="stack" key={shift}>
      <MoldSection view={report.data} base={base} />
      <QualitySection view={report.data} base={base} shift={shift} />
    </div>}
  </div>;
}
