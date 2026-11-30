import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { apiGet, apiSend } from "../api/client";
import { ASSIGNEES, type Assignee, type Dispatch, type DispatchTask } from "../api/operations";
import type { MatchedStop } from "../api/types";
import { useCan } from "../auth/access";
import { hhmm, num1 } from "../format";
import { DayPicker } from "./OverviewPage";

const taskStatus = { assigned: "Назначена", accepted: "В работе", done: "Выполнена" } as const;
function taskPath(machine: string, shift: string, record: string) {
  return "/api/dispatch/" + [machine, shift, record].map(encodeURIComponent).join("/") + "/task";
}

function Assignment({ stop, task }: { stop: MatchedStop; task?: DispatchTask }) {
  const canAssign = useCan("dispatch:assign");
  const canReview = useCan("review:read");
  const qc = useQueryClient();
  const [role, setRole] = useState<Assignee>("mechanic");
  const [note, setNote] = useState("");
  const mutation = useMutation({
    mutationFn: () => apiSend("POST", taskPath(stop.key.machine_id, stop.key.shift_id, stop.record_id), { assignee_role: role, note }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["dispatch"] }),
  });
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    mutation.mutate();
  }
  return <article className="dispatch-stop">
    <h3>{stop.key.machine_id} <span className="muted">· {stop.key.shift_id}</span></h3>
    <p className="muted small">{hhmm(stop.start)}–{hhmm(stop.end)} · {num1(stop.duration_s / 60)} мин</p>
    {stop.messages.map(m => <p key={m.record_id}>{m.text}</p>)}
    {stop.notes.map(n => <p className="muted" key={n.record_id}>{n.comment}</p>)}
    {canReview && <Link to={`/shift/${stop.key.machine_id}/${stop.key.shift_id}?stop=${stop.record_id}`}>Разбор остановки →</Link>}
    {task ? <p className="muted small">{ASSIGNEES[task.assignee_role]} · {taskStatus[task.status]}</p> : canAssign && (
      <form className="actions" onSubmit={submit}>
        <label className="field-inline">Исполнитель<select className="select select--sm" value={role} onChange={e => setRole(e.target.value as Assignee)}>
          {Object.entries(ASSIGNEES).map(([key, label]) => <option value={key} key={key}>{label}</option>)}
        </select></label>
        <label className="field-inline">Задача<input className="input" value={note} onChange={e => setNote(e.target.value)} maxLength={500} /></label>
        <button type="submit" className="btn btn--primary" disabled={mutation.isPending}>Назначить</button>
      </form>
    )}
    {mutation.error && <p className="error" role="alert">{mutation.error.message}</p>}
  </article>;
}

/**
 * Диспетчерская (GET /api/dispatch → backend/app/domain/concurrent_stops.py). Берутся все интервалы STOP
 * из таблицы states за выбранный день по всем станкам:
 * - «Суммарный простой» = сумма длительностей STOP (станко-минуты);
 * - «Стоял хотя бы один станок» = длина объединения интервалов;
 * - «Одновременный простой» = минуты, когда стояли два станка и более.
 * Задачи службам — таблица dispatch_tasks.
 */
export function DispatchPage() {
  const [params, setParams] = useSearchParams();
  const day = params.get("day") ?? "";
  const qc = useQueryClient();
  const canProgress = useCan("dispatch:update");
  const canAssign = useCan("dispatch:assign");
  const query = useQuery({ queryKey: ["dispatch", day], queryFn: () => apiGet<Dispatch>(`/api/dispatch${day ? "?day=" + encodeURIComponent(day) : ""}`), refetchInterval: 10_000 });
  const progress = useMutation({
    mutationFn: (task: DispatchTask) => apiSend("PATCH", taskPath(task.machine_id, task.shift_id, task.record_id),
      { status: task.status === "assigned" ? "accepted" : "done" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["dispatch"] }),
  });
  if (query.isPending) return <p>Загрузка диспетчерской…</p>;
  if (query.error) return <p className="error" role="alert">{query.error.message}</p>;
  const { result, tasks } = query.data;
  return <div className="page">
    <header className="page__head"><div><h1>Диспетчерская</h1><p className="muted">Пересечения остановок и задачи по оборудованию</p></div>
      <DayPicker dates={query.data.dates} day={query.data.day} onChange={day => setParams({ day })} />
    </header>
    <dl className="metrics-strip panel">
      <div><dt>Суммарный простой</dt><dd>{num1(result.machine_minutes)} <small>станко-мин</small></dd></div>
      <div><dt>Стоял хотя бы один станок</dt><dd>{num1(result.any_machine_minutes)} <small>мин</small></dd></div>
      <div><dt>Одновременный простой</dt><dd>{num1(result.simultaneous_minutes)} <small>мин</small></dd></div>
    </dl>
    <section className="panel"><h2>{canAssign ? "Задачи по остановкам" : "Мои задачи по роли"}</h2>
      {!tasks.length && <p className="muted">На выбранную дату задач нет.</p>}
      {tasks.map(t => <div className="task-row" key={taskPath(t.machine_id, t.shift_id, t.record_id)}>
        <span><b>{t.machine_id} · {t.shift_id} · {t.record_id}</b><small>{t.note || ASSIGNEES[t.assignee_role]}</small></span>
        <span>{ASSIGNEES[t.assignee_role]} · {taskStatus[t.status]}</span>
        {canProgress && t.status !== "done" && <button className="btn btn--primary" disabled={progress.isPending} onClick={() => progress.mutate(t)}>{t.status === "assigned" ? "Принять задачу" : "Отметить выполненной"}</button>}
      </div>)}
      {progress.error && <p className="error" role="alert">{progress.error.message}</p>}
    </section>
    <section className="stack" aria-label="Пересечения остановок">
      {!result.windows.length && <p className="muted">Одновременных остановок в эту дату нет.</p>}
      {result.windows.map(w => <details className="panel dispatch-window" key={w.start}>
        <summary>{hhmm(w.start)}–{hhmm(w.end)} <span className="muted">· {num1(w.minutes)} мин</span></summary>
        <div className="grid-2">{w.stops.map(stop => <Assignment key={stop.key.machine_id + stop.record_id} stop={stop}
          task={tasks.find(t => t.machine_id === stop.key.machine_id && t.shift_id === stop.key.shift_id && t.record_id === stop.record_id)} />)}</div>
      </details>)}
    </section>
  </div>;
}
