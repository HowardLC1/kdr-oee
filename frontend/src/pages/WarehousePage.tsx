import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { apiGet, apiSend } from "../api/client";
import type { MaterialRequest } from "../api/types";
import { useCan } from "../auth/access";
import { dateRu, hhmm, num1 } from "../format";

export const MATERIAL_STATUS: Record<MaterialRequest["status"], string> = {
  requested: "Ожидает ответа склада",
  confirmed: "Время подачи подтверждено",
  delivered: "Доставлено",
  cancelled: "Отменено",
};

function RequestRow({ request }: { request: MaterialRequest }) {
  const canUpdate = useCan("materials:update");
  const qc = useQueryClient();
  const [time, setTime] = useState(request.expected_at?.slice(0, 16) ?? request.requested_at.slice(0, 16));
  const save = useMutation({
    mutationFn: (action: "expected" | "delivered" | "cancelled") => apiSend("PATCH", `/api/material-requests/${request.id}`,
      action === "cancelled" ? { status: "cancelled" } : { [action + "_at"]: time + ":00+05:00" }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["material-requests"] });
      void qc.invalidateQueries({ queryKey: ["overview"] });
    },
  });
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    save.mutate("expected");
  }
  return <article className="panel warehouse-card">
    <div className="overview__panel-title"><h2>{request.material} · {request.machine_id}</h2><span className="chip">{MATERIAL_STATUS[request.status]}</span></div>
    <p className="muted small">Заявка №{request.id} · {request.shift_id} · {dateRu(request.requested_at)} {hhmm(request.requested_at)}</p>
    {request.comment && <p>{request.comment}</p>}
    <dl className="overview__stats">
      <div><dt>Ожидается</dt><dd>{hhmm(request.expected_at)}</dd></div>
      <div><dt>Доставлено</dt><dd>{hhmm(request.delivered_at)}</dd></div>
      <div><dt>Ожидание</dt><dd>{num1(request.wait_min)} <small>мин</small></dd></div>
      {request.delay_vs_expected_min !== null && <div><dt>Отклонение</dt><dd>{num1(request.delay_vs_expected_min)} <small>мин</small></dd></div>}
    </dl>
    {canUpdate && ["requested", "confirmed"].includes(request.status) && <form className="actions form-actions" onSubmit={submit}>
      <label className="field-inline">Время подачи · UTC+05:00 <input className="input" type="datetime-local" value={time} onChange={e => setTime(e.target.value)} min={request.requested_at.slice(0, 16)} required /></label>
      <button className="btn btn--primary" disabled={save.isPending}>Подтвердить время</button>
      <button className="btn" type="button" disabled={!time || save.isPending} onClick={() => save.mutate("delivered")}>Отметить доставку</button>
      <button className="btn btn--ghost" type="button" disabled={save.isPending} onClick={() => save.mutate("cancelled")}>Отменить заявку</button>
    </form>}
    {save.error && <p className="error" role="alert">{save.error.message}</p>}
  </article>;
}

/**
 * Калькулятор запаса в бункере — единственный расчёт, который делается в браузере и ничего не хранит:
 * кладовщик вводит замер остатка, расход и время доставки; «сырья на N мин» = остаток / расход.
 * Если N меньше времени доставки — пора заказывать. Датчика уровня в данных кейса нет, поэтому замер ручной.
 */
function StockCheck() {
  const [stock, setStock] = useState("");
  const [rate, setRate] = useState("");
  const [lead, setLead] = useState("");
  const checked = stock !== "" && Number(stock) >= 0 && Number(rate) > 0 && Number(lead) > 0;
  const minutes = Number(stock) / Number(rate);
  return <section className="panel">
    <h2>Запас сырья в бункере</h2>
    <p className="muted">Введите замер остатка и обычное время доставки.</p>
    <div className="actions">
      <label className="field-inline">Остаток, кг<input className="input input--sm" type="number" min="0" step="any" value={stock} onChange={e => setStock(e.target.value)} /></label>
      <label className="field-inline">Расход, кг/мин<input className="input input--sm" type="number" min="0" step="any" value={rate} onChange={e => setRate(e.target.value)} /></label>
      <label className="field-inline">Доставка, мин<input className="input input--sm" type="number" min="0" step="any" value={lead} onChange={e => setLead(e.target.value)} /></label>
    </div>
    {checked && <p className={minutes <= Number(lead) ? "callout callout--warn" : "callout"} role="status">
      Сырья на {num1(minutes)} мин. {minutes <= Number(lead) ? "Запросите пополнение сейчас." : `Пора запросить пополнение через ${num1(minutes - Number(lead))} мин.`}
    </p>}
  </section>;
}

export function WarehousePage() {
  const [history, showHistory] = useState(false);
  const list = useQuery({ queryKey: ["material-requests"], queryFn: () => apiGet<MaterialRequest[]>("/api/material-requests"), refetchInterval: 5_000 });
  const view = list.data?.filter(r => history ? ["delivered", "cancelled"].includes(r.status) : ["requested", "confirmed"].includes(r.status));
  return <div className="page">
    <header className="page__head"><div><h1>Склад сырья</h1><p className="muted">Заявки мастеров и подача материала на участок</p></div></header>
    <StockCheck />
    <div className="segmented" role="group" aria-label="Заявки"><button className={!history ? "is-active" : ""} onClick={() => showHistory(false)}>В работе</button><button className={history ? "is-active" : ""} onClick={() => showHistory(true)}>Завершённые</button></div>
    {list.isPending && <p>Загрузка заявок…</p>}
    {list.error && <p className="error" role="alert">{list.error.message}</p>}
    {view?.length === 0 && <p className="muted">В этой очереди пока нет заявок.</p>}
    {view?.map(r => <RequestRow key={r.id} request={r} />)}
  </div>;
}
