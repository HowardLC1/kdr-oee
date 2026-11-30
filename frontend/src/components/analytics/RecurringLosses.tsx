import { useCan } from "../../auth/access";
import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiGet, apiSend } from "../../api/client";
import type { Improvement, LossCluster, MachineLosses } from "../../api/types";
import { STOP_CATEGORIES, type StopCategory } from "../../api/types";
import { dateRu, hhmm, num1, pct } from "../../format";
import { CATEGORY_COLOR } from "../../theme";
import { StatusChip } from "../shift/StopJournal";

const KEY = ["analytics", "recurring"];

/**
 * Идея 04: повторяющиеся причины (GET /api/analytics/recurring-losses, backend/app/services/analytics_service.py).
 * Заметки мастера (notes) к остановкам одного станка группируются по похожести текста; минуты = сумма длительностей
 * этих STOP (states); доля = минуты группы / все минуты STOP станка за все смены. Категория — решение мастера
 * или предложение ИИ из кэша (без новых запросов к LLM).
 */
export function RecurringLosses() {
  const [machine, setMachine] = useState("TPA-02");
  const query = useQuery({
    queryKey: KEY,
    queryFn: () => apiGet<{ machines: MachineLosses[] }>("/api/analytics/recurring-losses"),
  });
  const improvements = useQuery({
    queryKey: ["analytics", "improvements"],
    queryFn: () => apiGet<Improvement[]>("/api/analytics/improvements"),
  });
  if (query.isLoading) return <p>Группируем заметки мастера по всем сменам…</p>;
  if (query.isError || !query.data) return <p className="error">{(query.error as Error)?.message}</p>;
  const m = query.data.machines.find((x) => x.machine_id === machine) ?? query.data.machines[0];

  if (!m) return <p className="muted">Нет данных о сменах.</p>;
  return (
    <div className="stack">
      <div className="toolbar">
        <div className="segmented" role="group" aria-label="Станок">
          {query.data.machines.map((x) => (
            <button key={x.machine_id} type="button" className={x.machine_id === m.machine_id ? "is-active" : ""}
                    aria-pressed={x.machine_id === m.machine_id} onClick={() => setMachine(x.machine_id)}>
              {x.machine_id} · {x.products.join(", ")}
            </button>
          ))}
        </div>
        <span className="muted">
          Зарегистрировано простоя <b>{num1(m.stop_minutes)} мин</b> за {m.shifts.length} смен ({m.shifts.join(", ")}).
          Повторяющихся причин: {m.recurring.length}.
        </span>
      </div>
      {m.recurring.map((c, i) => (
        <ClusterCard key={c.cluster_id} cluster={c} stopMinutes={m.stop_minutes} defaultOpen={i === 0}
                     improvements={(improvements.data ?? []).filter((x) => x.cluster_id === c.cluster_id)} />
      ))}
      {m.single.length > 0 && (
        <p className="muted small">
          Единичные записи ({m.single.length}): {m.single.map((c) => `«${c.label}» ${num1(c.minutes)} мин`).join("; ")}.
        </p>
      )}
    </div>
  );
}

function shortLabel(label: string) {
  const l = label.toLowerCase();
  if (l.includes("тар")) return "пересчёт тары";
  if (l.includes("гранул")) return "поздняя подача гранулы";
  if (l.includes("течь")) return "течь в контуре";
  if (l.includes("форм")) return "смена формы";
  return label.slice(0, 60).toLowerCase();
}

function dominantCategory(c: LossCluster): StopCategory {
  const top = Object.entries(c.categories).sort((a, b) => b[1] - a[1])[0]?.[0];
  return STOP_CATEGORIES.includes(top as StopCategory) ? (top as StopCategory) : "иное";
}

function ClusterCard({ cluster: c, stopMinutes, defaultOpen, improvements }: {
  cluster: LossCluster;
  stopMinutes: number;
  defaultOpen: boolean;
  improvements: Improvement[];
}) {
  const qc = useQueryClient();
  const canImprove = useCan("losses:improve");
  const [open, setOpen] = useState(defaultOpen);
  const [category, setCategory] = useState<StopCategory>(dominantCategory(c));
  const [comment, setComment] = useState(shortLabel(c.label));
  const [showPdca, setShowPdca] = useState(false);
  const [action, setAction] = useState("");
  const [after, setAfter] = useState(5);
  const conflicting = c.episodes.some((e) => e.status === "needs_clarification");

  const confirm = useMutation({
    mutationFn: () => apiSend<LossCluster>("POST", `/api/analytics/recurring-losses/${c.cluster_id}/confirm`, {
      category,
      comment,
    }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: KEY });
      void qc.invalidateQueries({ queryKey: ["shift"] });
    },
  });
  const pdca = useMutation({
    mutationFn: () => apiSend<Improvement>("POST", "/api/analytics/improvements", {
      machine_id: c.machine_id, cluster_id: c.cluster_id, label: c.label, action,
      review_after_shifts: after, baseline_minutes: c.minutes, baseline_episodes: c.episodes.length,
    }),
    onSuccess: () => {
      setShowPdca(false);
      setAction("");
      void qc.invalidateQueries({ queryKey: ["analytics", "improvements"] });
    },
  });

  return (
    <section className="panel cluster" data-tour={c.label.toLowerCase().includes("тар") ? "cluster-recount" : undefined}>
      <header className="cluster__head">
        <div>
          <h3>«{c.label}»</h3>
          <div className="muted small">
            {c.episodes.length} эпизода в сменах {c.shifts.join(", ")}
            {c.includes_partial_shift && " · в S10 учтена только наблюдаемая часть смены"}
          </div>
        </div>
        <div className="cluster__fig">
          <div className="big">{num1(c.minutes)} мин</div>
          <div className="muted small">{pct(c.share_of_stop)} простоя {c.machine_id}</div>
        </div>
      </header>
      <div className="share" role="img"
           aria-label={`${num1(c.minutes)} из ${num1(stopMinutes)} минут простоя, ${pct(c.share_of_stop)}`}>
        <span style={{ width: `${c.share_of_stop * 100}%` }} />
      </div>
      <div className="muted small">
        {num1(c.minutes)} из {num1(stopMinutes)} зарегистрированных минут остановок ·{" "}
        {Object.entries(c.categories).map(([k, v]) => (
          <span key={k} className="nowrap">
            <i className="legend__swatch" style={{ background: CATEGORY_COLOR[k] }} /> {k} {num1(v)} мин{" "}
          </span>
        ))}
        · подтверждено мастером {c.confirmed} из {c.episodes.length}
      </div>

      <button type="button" className="btn btn--ghost" onClick={() => setOpen(!open)} aria-expanded={open}>
        {open ? "▾ Скрыть эпизоды" : "▸ Показать эпизоды"}
      </button>
      {open && (
        <table className="table table--compact">
          <thead>
            <tr>
              <th>Смена</th><th>Остановка</th><th className="num">Мин</th>
              <th>Сообщение станка</th><th>Причина</th><th>Статус</th>
            </tr>
          </thead>
          <tbody>
            {c.episodes.map((e) => (
              <tr key={e.stop_record_id}>
                <td className="nowrap">{e.shift_id} · {dateRu(e.day)}</td>
                <td className="nowrap">
                  <Link to={`/shift/${e.machine_id}/${e.shift_id}?stop=${e.stop_record_id}`}>
                    {hhmm(e.start)}–{hhmm(e.end)}
                  </Link>
                </td>
                <td className="num">{num1(e.minutes)}</td>
                <td>{e.message ?? <span className="muted">нет</span>}</td>
                <td>{e.status === "needs_clarification" ? `? ${e.category ?? ""}` : e.category ?? "—"}</td>
                <td><StatusChip status={e.status} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {conflicting ? (
        <div className="callout callout--warn">
          Сообщения станка и заметки мастера здесь расходятся — подтверждать списком нельзя. Откройте каждую остановку
          в журнале смены и ответьте на уточняющий вопрос модели.
        </div>
      ) : (
      <form className="cluster__confirm" onSubmit={(e) => { e.preventDefault(); confirm.mutate(); }}>
        <span>Мастер подтверждает для всех {c.episodes.length}:</span>
        <select className="select select--sm" value={category}
                onChange={(e) => setCategory(e.target.value as StopCategory)} aria-label="Категория">
          {STOP_CATEGORIES.map((x) => <option key={x} value={x}>{x}</option>)}
        </select>
        <input className="input" value={comment} onChange={(e) => setComment(e.target.value)} maxLength={300}
               aria-label="Уточнение причины" required />
        <button type="submit" className="btn btn--primary" disabled={confirm.isPending || !comment.trim()}>
          {confirm.isPending ? "Сохраняем…" : "Подтвердить"}
        </button>
        {canImprove && <button type="button" className="btn" onClick={() => setShowPdca(!showPdca)} data-tour="pdca">
          Проверить улучшение
        </button>}
      </form>
      )}
      {confirm.error && <p className="error">{(confirm.error as Error).message}</p>}

      {showPdca && (
        <form className="callout pdca" onSubmit={(e) => { e.preventDefault(); pdca.mutate(); }}>
          <b>PDCA: мера и проверка эффекта</b>
          <label className="field">Мера (Plan → Do)
            <textarea rows={2} value={action} onChange={(e) => setAction(e.target.value)} required minLength={3}
                      placeholder="Например: готовить тару до запуска смены вместе с ОТК" />
          </label>
          <label className="field">Сравнить через, смен (Check)
            <input className="input" type="number" min={1} max={60} value={after}
                   onChange={(e) => setAfter(Number(e.target.value))} />
          </label>
          <div className="small muted">
            Базовая линия: {c.episodes.length} эпизода, {num1(c.minutes)} мин ({pct(c.share_of_stop)} простоя).
            На сопоставимых сменах сравним частоту, минуты потерь и качество.
          </div>
          <div className="actions">
            <button type="submit" className="btn btn--primary" disabled={pdca.isPending}>Запустить проверку</button>
          </div>
          {pdca.error && <p className="error">{(pdca.error as Error).message}</p>}
        </form>
      )}
      {improvements.length > 0 && (
        <ul className="improvements">
          {improvements.map((i) => (
            <li key={i.id}>
              ✓ Мера: «{i.action}» · проверить через {i.review_after_shifts} смен · база {num1(i.baseline_minutes)} мин
              / {i.baseline_episodes} эпизода · {i.owner}
              {i.comparison && <p>
                Сопоставимых смен после меры {i.comparison.observed_after} из {i.comparison.target_shifts}.
                {i.comparison.before && i.comparison.after && <>
                  {" "}Простой за смену {num1(i.comparison.before.minutes_per_shift)} → {num1(i.comparison.after.minutes_per_shift)} мин,
                  эпизоды {num1(i.comparison.before.episodes_per_shift)} → {num1(i.comparison.after.episodes_per_shift)},
                  качество {pct(i.comparison.before.quality)} → {pct(i.comparison.after.quality)}.
                </>}
              </p>}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
