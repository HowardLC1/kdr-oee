import { useQuery } from "@tanstack/react-query";
import { apiGet } from "../api/client";
import { TrainingPanel } from "../components/TrainingPanel";

type Entry = { id: number; ts: string; actor: string; action: string; entity_key: string; before: object | null; after: object | null };
const plantClock = new Intl.DateTimeFormat("ru-RU", { dateStyle: "short", timeStyle: "medium", timeZone: "Asia/Almaty" });

export function AuditPage() {
  const query = useQuery({ queryKey: ["audit"], queryFn: () => apiGet<Entry[]>("/api/audit") });
  return <div className="page">
    <header className="page__head"><div><h1>Журнал действий</h1><p className="muted">Последние 100 изменений с учётной записью исполнителя</p></div></header>
    <TrainingPanel />
    {query.isPending && <p>Загрузка журнала…</p>}
    {query.error && <p className="error" role="alert">{query.error.message}</p>}
    {query.data && <div className="panel table-scroll"><table className="table">
      <thead><tr><th>Время</th><th>Кто</th><th>Действие</th><th>Запись</th><th>Изменения</th></tr></thead>
      <tbody>{query.data.map(event => <tr key={event.id}><td>{plantClock.format(new Date(event.ts))}</td><td>{event.actor}</td><td>{event.action}</td><td>{event.entity_key}</td>
        <td><details><summary>Открыть</summary>{event.before && <pre>{JSON.stringify(event.before, null, 2)}</pre>}{event.after && <pre>{JSON.stringify(event.after, null, 2)}</pre>}</details></td></tr>)}</tbody>
    </table>{!query.data.length && <p className="muted">Изменений пока нет.</p>}</div>}
  </div>;
}
