import { useCan } from "../../auth/access";
import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiGet, apiSend } from "../../api/client";
import type { RepairHistory } from "../../api/types";
import { dateRu, hhmm, num1 } from "../../format";
import { StatusChip } from "../shift/StopJournal";

/**
 * Идея 05: история похожих ремонтов (GET /api/analytics/repairs). Берутся остановки, где сообщение контроллера
 * (messages) говорит о неисправности, и группируются по похожести «сообщение | заметка» (порог 0,75).
 * Минуты — сумма STOP, «повтор через N дней» — разница дат эпизодов. Связи с заявкой хранятся в audit_log.
 */
export function RepairHistoryView() {
  const query = useQuery({
    queryKey: ["analytics", "repairs"],
    queryFn: () => apiGet<RepairHistory[]>("/api/analytics/repairs"),
  });
  if (query.isLoading) return <p>Ищем повторяющиеся ремонты…</p>;
  if (query.isError || !query.data) return <p className="error">{(query.error as Error)?.message}</p>;
  if (!query.data.length) return <p className="muted">Повторяющихся ремонтов не найдено.</p>;
  return (
    <div className="stack">
      <p className="muted">
        Эпизоды объединяются, если совпадает сигнал неисправности от контроллера <b>и</b> заметка мастера о ремонте.
        Разбор только текущего события оставляет предыдущие ремонты в старых журналах — здесь они рядом.
      </p>
      {query.data.map((h) => <RepairCard key={h.cluster_id} h={h} />)}
    </div>
  );
}

export function RepairEpisodes({ h, highlight }: { h: RepairHistory; highlight?: string }) {
  const canReview = useCan("review:read");
  return (
    <ol className="repair-timeline">
      {h.episodes.map((e, i) => (
        <li key={e.stop_record_id} className={highlight === e.stop_record_id ? "is-current" : ""}>
          <div className="repair-timeline__day">
            {dateRu(e.day)}
            {i > 0 && <span className="muted small"> · через {h.repeat_days[i - 1]} дн.</span>}
            {highlight === e.stop_record_id && <span className="muted small"> · эта остановка</span>}
          </div>
          <div>
            {canReview ? <Link to={`/shift/${e.machine_id}/${e.shift_id}?stop=${e.stop_record_id}`}>
              {e.shift_id} {hhmm(e.start)}–{hhmm(e.end)}
            </Link> : <b>{e.shift_id} · {hhmm(e.start)}–{hhmm(e.end)}</b>}{" "}
            · <b>{num1(e.minutes)} мин</b> <StatusChip status={e.status} />
          </div>
          <div className="small muted">Станок: «{e.message}» · Мастер: «{e.note}»</div>
        </li>
      ))}
    </ol>
  );
}

export function RepairLinks({ h }: { h: RepairHistory }) {
  return (
    <>
      {h.links.map((l) => (
        <div key={l.id} className="callout">
          {l.same_unit ? "✓ Тот же узел" : "✕ Разные узлы"}{l.unit && `: ${l.unit}`}
          {l.ticket && <> · ремонтная заявка <b>{l.ticket}</b></>} · {l.actor}
        </div>
      ))}
    </>
  );
}

function RepairCard({ h }: { h: RepairHistory }) {
  const qc = useQueryClient();
  const [sameUnit, setSameUnit] = useState<boolean | null>(null);
  const [unit, setUnit] = useState("");
  const [ticket, setTicket] = useState("");
  const link = useMutation({
    mutationFn: () => apiSend<RepairHistory>("POST", `/api/analytics/repairs/${h.cluster_id}/link`, {
      same_unit: sameUnit, unit: unit || null, ticket: ticket || null,
    }),
    onSuccess: () => {
      setSameUnit(null);
      void qc.invalidateQueries({ queryKey: ["analytics", "repairs"] });
      void qc.invalidateQueries({ queryKey: ["repairs-for-stop"] });
    },
  });
  const isLeak = h.signal.toLowerCase().includes("давлен");

  return (
    <section className="panel" data-tour={isLeak ? "repair-leak" : undefined}>
      <header className="cluster__head">
        <div>
          <h3>{h.machine_id}: «{h.signal}» + «{h.note}»</h3>
          <div className="muted small">
            {h.episodes.length} эпизода · {h.episodes.map((e) => e.shift_id).join(", ")}
            {h.unconfirmed > 0 && ` · ${h.unconfirmed} ждут уточнения мастера — причина не подтверждена`}
          </div>
        </div>
        <div className="cluster__fig">
          <div className="big">{num1(h.minutes)} мин</div>
          <div className="muted small">суммарный простой</div>
        </div>
      </header>
      <RepairEpisodes h={h} />
      <RepairLinks h={h} />

      <form className="cluster__confirm" onSubmit={(e) => { e.preventDefault(); link.mutate(); }}>
        <span>Механик: неисправность на том же узле?</span>
        <div className="segmented" role="group" aria-label="Тот же узел">
          <button type="button" className={sameUnit === true ? "is-active" : ""} aria-pressed={sameUnit === true}
                  onClick={() => setSameUnit(true)}>Да</button>
          <button type="button" className={sameUnit === false ? "is-active" : ""} aria-pressed={sameUnit === false}
                  onClick={() => setSameUnit(false)}>Нет</button>
        </div>
        <input className="input" placeholder="Узел (например, уплотнение цилиндра)" value={unit}
               onChange={(e) => setUnit(e.target.value)} maxLength={120} aria-label="Узел" />
        <input className="input input--sm" placeholder="№ заявки" value={ticket}
               onChange={(e) => setTicket(e.target.value)} maxLength={60} aria-label="Номер ремонтной заявки" />
        <button type="submit" className="btn btn--primary" disabled={sameUnit === null || link.isPending}>
          {sameUnit ? "Связать с одной заявкой" : "Сохранить ответ"}
        </button>
      </form>
      {link.error && <p className="error">{(link.error as Error).message}</p>}
    </section>
  );
}
