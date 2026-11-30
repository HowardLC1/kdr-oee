import { useCan } from "../../auth/access";
import { useEffect, useState } from "react";
import { useAnalyze, useDecision, useResetDecision } from "../../api/hooks";
import { STOP_CATEGORIES, type StopCategory, type StopReview } from "../../api/types";
import { hhmm, hhmmss, num1, pct, plantTime } from "../../format";
import { CATEGORY_COLOR } from "../../theme";
import { SimilarRepairs } from "./SimilarRepairs";
import { StatusChip } from "./StopJournal";

type Mode = "view" | "correct" | "clarify";

/**
 * Карточка остановки: обе исходные записи (messages и notes, сопоставленные с интервалом STOP по времени),
 * вывод модели (кэш ai_analyses: модель, время ответа, сколько решений мастера учтено) и решение мастера
 * (master_decisions). Длительность — всегда из интервала STOP, а не из заметки.
 */
export function StopCard({ machineId, shiftId, review, onClose }: {
  machineId: string;
  shiftId: string;
  review: StopReview;
  onClose: () => void;
}) {
  const { stop, analysis, decision } = review;
  const canReadRepairs = useCan("repairs:read");
  const cls = analysis?.classification;
  const [mode, setMode] = useState<Mode>("view");
  const [category, setCategory] = useState<StopCategory>(review.effective_category ?? "иное");
  const [comment, setComment] = useState("");
  const decide = useDecision(machineId, shiftId);
  const reset = useResetDecision(machineId, shiftId);
  const analyze = useAnalyze(machineId, shiftId);
  const busy = decide.isPending || reset.isPending;
  const error = decide.error ?? reset.error ?? analyze.error;

  useEffect(() => {
    setMode("view");
    setCategory(review.effective_category ?? "иное");
    setComment("");
  }, [stop.record_id, review.effective_category]);

  const submit = (action: "confirm" | "correct" | "clarify") =>
    decide.mutate(
      {
        recordId: stop.record_id,
        body: {
          action,
          category: action === "confirm" ? null : category,
          comment: comment.trim() || null,
        },
      },
      { onSuccess: () => setMode("view") },
    );

  return (
    <aside className="panel stopcard" data-tour="stop-card" aria-label={`Остановка ${hhmm(stop.start)}`}>
      <header className="stopcard__head">
        <div>
          <h3>Остановка {hhmm(stop.start)}–{hhmm(stop.end)}</h3>
          <div className="stopcard__dur">
            <b>{num1(stop.duration_s / 60)} мин</b> <span className="muted">по интервалу STOP · {stop.record_id}</span>
          </div>
        </div>
        <button type="button" className="btn btn--ghost" onClick={onClose} aria-label="Закрыть">✕</button>
      </header>
      <StatusChip status={review.status} />

      <h4>Исходные записи</h4>
      <ul className="evidence">
        {stop.messages.map((m) => (
          <li key={m.record_id} className={cls?.evidence_refs.includes(m.record_id) ? "is-ref" : ""}>
            <span className="evidence__src">Станок · {hhmmss(m.time)}</span>
            <q>{m.text}</q>
            <span className="evidence__id">{m.record_id}</span>
          </li>
        ))}
        {stop.notes.map((n) => (
          <li key={n.record_id} className={cls?.evidence_refs.includes(n.record_id) ? "is-ref" : ""}>
            <span className="evidence__src">Мастер · {hhmm(n.start)}–{hhmm(n.end)}</span>
            <q>{n.comment}</q>
            <span className="evidence__id">{n.record_id}</span>
          </li>
        ))}
        {!stop.messages.length && !stop.notes.length && <li className="muted">Нет ни сообщения, ни заметки.</li>}
      </ul>

      <h4>
        Вывод модели
        {analysis && (
          <span className="badge badge--ok" title={analysis.fallback_reason ?? undefined}>
            {analysis.provider === "llm" ? `LLM · ${analysis.model}` : "локальная модель"} · {analysis.latency_ms} мс
            {analysis.cached ? " · из кэша" : ""}
            {analysis.examples_used ? ` · учтено решений мастера: ${analysis.examples_used}` : ""}
          </span>
        )}
      </h4>
      {cls ? (
        <div className="ai" data-tour="ai-output">
          <div className="ai__cat">
            <i className="legend__swatch" style={{ background: CATEGORY_COLOR[cls.category] }} />
            <b>{cls.category}</b>
            <span className="ai__conf" title="Уверенность модели">
              <span style={{ width: `${cls.confidence * 100}%` }} />
            </span>
            <span className="muted small">{pct(cls.confidence, 0)}</span>
          </div>
          <p>{cls.explanation}</p>
          {(cls.message_reading || cls.note_reading) && (
            <ul className="ai__readings">
              {cls.message_reading && <li><b>Станок:</b> {cls.message_reading}</li>}
              {cls.note_reading && <li><b>Мастер:</b> {cls.note_reading}</li>}
            </ul>
          )}
          {cls.needs_clarification && (
            <div className="callout callout--warn">
              <b>Требует уточнения.</b> {cls.clarification_question}
            </div>
          )}
          {analysis?.guardrails.map((g) => <p key={g} className="muted small">⚑ {g}</p>)}
          {analysis?.fallback_reason && <p className="muted small">ⓘ {analysis.fallback_reason}</p>}
        </div>
      ) : (
        <p className="muted">Анализ ещё не выполнялся.</p>
      )}
      <button type="button" className="btn btn--secondary" disabled={analyze.isPending}
              onClick={() => analyze.mutate(stop.record_id)} data-tour="run-model">
        {analyze.isPending ? "Модель думает…" : "Запустить модель заново"}
      </button>

      {canReadRepairs && <SimilarRepairs machineId={machineId} shiftId={shiftId} recordId={stop.record_id} />}

      <h4>Решение мастера</h4>
      {decision && (
        <div className="callout">
          <b>{decision.category}</b>
          {decision.ai_category && decision.ai_category !== decision.category && (
            <span className="muted"> (модель предлагала: {decision.ai_category})</span>
          )}
          {decision.comment && <div>«{decision.comment}»</div>}
          <div className="muted small">сохранено в {plantTime(decision.decided_at)} · {decision.decided_by}</div>
        </div>
      )}

      {mode === "view" && (
        <div className="actions" data-tour="decision">
          <button type="button" className="btn btn--primary" disabled={busy || !cls} onClick={() => submit("confirm")}>
            Подтвердить{cls ? ` «${cls.category}»` : ""}
          </button>
          <button type="button" className="btn" disabled={busy} onClick={() => setMode("correct")}>Исправить</button>
          <button type="button" className="btn" disabled={busy} onClick={() => setMode("clarify")}>Уточнить</button>
          {decision && (
            <button type="button" className="btn btn--ghost" disabled={busy} onClick={() => reset.mutate(stop.record_id)}>
              Сбросить
            </button>
          )}
        </div>
      )}

      {mode !== "view" && (
        <form className="decision-form" onSubmit={(e) => { e.preventDefault(); submit(mode); }}>
          <fieldset>
            <legend>{mode === "correct" ? "Правильная категория" : "Предварительная категория"}</legend>
            {STOP_CATEGORIES.map((c) => (
              <label key={c} className="radio">
                <input type="radio" name="category" value={c} checked={category === c}
                       onChange={() => setCategory(c)} />
                <i className="legend__swatch" style={{ background: CATEGORY_COLOR[c] }} /> {c}
              </label>
            ))}
          </fieldset>
          <label className="field">
            {mode === "clarify" ? "Что нужно выяснить / ответ на вопрос" : "Комментарий (необязательно)"}
            <textarea value={comment} onChange={(e) => setComment(e.target.value)} rows={2} maxLength={1000}
                      required={mode === "clarify"} placeholder={cls?.clarification_question ?? ""} />
          </label>
          <div className="actions">
            <button type="submit" className="btn btn--primary" disabled={busy}>
              {mode === "correct" ? "Сохранить категорию" : "Отметить «требует уточнения»"}
            </button>
            <button type="button" className="btn btn--ghost" onClick={() => setMode("view")}>Отмена</button>
          </div>
        </form>
      )}
      {error && <p className="error">Ошибка: {(error as Error).message}</p>}
    </aside>
  );
}
