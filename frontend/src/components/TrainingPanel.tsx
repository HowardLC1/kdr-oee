import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiGet, apiPost } from "../api/client";

type Variant = { name: string; correct: number; total: number; errors: number; accuracy: number };
type EvalReport = { examples: number; model: string; k: number; variants: Variant[]; created_at: string };
type TrainingStats = {
  examples: number; corrected: number; by_category: Record<string, number>;
  provider: string; model: string; k: number; last_eval: EvalReport | null;
};

const pct = (x: number) => `${Math.round(x * 100)} %`;

/**
 * Обучение ИИ (GET /api/ai/training, POST /api/ai/training/evaluate → backend/app/ai/training.py).
 * Примеры — таблица ai_training_examples (подтверждённые и исправленные решения мастера с записями остановки).
 * Точность = верные ответы / все примеры; каждая остановка проверяется без своего собственного ответа (leave-one-out).
 */
export function TrainingPanel() {
  const qc = useQueryClient();
  const stats = useQuery({ queryKey: ["ai-training"], queryFn: () => apiGet<TrainingStats>("/api/ai/training") });
  const evaluate = useMutation({
    mutationFn: () => apiPost<EvalReport>("/api/ai/training/evaluate"),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["ai-training"] }),
  });
  const data = stats.data;
  const report = evaluate.data ?? data?.last_eval ?? null;

  return <section className="panel">
    <h2>Обучение ИИ на решениях мастера</h2>
    {stats.isPending && <p>Загрузка…</p>}
    {stats.error && <p className="error" role="alert">{stats.error.message}</p>}
    {data && <>
      <p className="muted">
        Модель: <b>{data.provider === "llm" ? data.model : "локальная"}</b>. Каждое подтверждение или исправление мастера
        сохраняется как обучающий пример; в запрос к модели попадают {data.k} самых похожих решений.
      </p>
      <p>
        Обучающих примеров: <b>{data.examples}</b>, из них исправлений модели: <b>{data.corrected}</b>
        {Object.keys(data.by_category).length > 0 && <span className="muted"> · {Object.entries(data.by_category).map(([c, n]) => `${c}: ${n}`).join(", ")}</span>}
      </p>
      <p>
        <button type="button" className="btn btn--secondary" disabled={evaluate.isPending || !data.examples}
                onClick={() => evaluate.mutate()}>
          {evaluate.isPending ? "Считаем точность…" : "Проверить точность"}
        </button>{" "}
        <a className="btn btn--secondary" href="/api/ai/training/export" download>Выгрузить JSONL для дообучения</a>
      </p>
      {!data.examples && <p className="muted small">Подтвердите или исправьте несколько остановок в разборе смены — они станут примерами.</p>}
      {evaluate.error && <p className="error" role="alert">{evaluate.error.message}</p>}
      {report && <div className="table-scroll"><table className="table">
        <thead><tr><th>Вариант</th><th>Верно</th><th>Точность</th></tr></thead>
        <tbody>{report.variants.map(v => <tr key={v.name}>
          <td>{v.name}</td><td>{v.correct} / {v.total}{v.errors ? ` (сбоев API: ${v.errors})` : ""}</td><td><b>{pct(v.accuracy)}</b></td>
        </tr>)}</tbody>
      </table>
      <p className="muted small">Проверка «по одному»: каждую остановку модель разбирает без её собственного ответа, только по остальным решениям мастера.</p>
      </div>}
    </>}
  </section>;
}
