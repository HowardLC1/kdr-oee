import { Link } from "react-router-dom";
import type { ImportReport, ShiftFigures } from "../../api/types";
import { int, num1, pct } from "../../format";

const TABLE_RU: Record<string, string> = {
  shifts: "задания", planned_breaks: "перерывы", states: "состояния", messages: "сообщения",
  notes: "заметки", cycles: "циклы", quality: "ОТК",
};

function Delta({ before, after, fmt }: { before: number | null | undefined; after: number | null; fmt: (v: number | null) => string }) {
  if (before === undefined) return <>{fmt(after)}</>;
  if (before === after) return <>{fmt(after)}</>;
  return <span><span className="muted">{fmt(before ?? null)} → </span><b>{fmt(after)}</b></span>;
}

export function ImportReportView({ report }: { report: ImportReport }) {
  const errors = report.issues.filter((i) => i.level === "error");
  const warnings = report.issues.filter((i) => i.level === "warning");
  const ok = report.status === "ok";
  const title = !ok ? "✕ Загрузка отклонена — данные в системе не изменены"
    : report.dry_run ? "✓ Проверка пройдена — можно загружать" : `✓ Загружено (пакет №${report.batch_id})`;

  return (
    <section className={`panel report ${ok ? "report--ok" : "report--bad"}`} data-tour="import-report" aria-live="polite">
      <h3>{title}</h3>
      <div className="report__stats">
        <span>Смен: <b>{report.shifts.length}</b></span>
        {Object.entries(report.rows).filter(([, n]) => n).map(([t, n]) => (
          <span key={t}>{TABLE_RU[t] ?? t}: <b>{int(n)}</b></span>
        ))}
        {ok && <span>Решения мастера сохранены: <b>{report.decisions_kept}</b></span>}
      </div>

      {report.orphan_decisions.length > 0 && (
        <div className="callout callout--warn">
          {report.orphan_decisions.length} решений мастера ссылаются на остановки, которых больше нет в данных:{" "}
          {report.orphan_decisions.join(", ")}. Решения не удалены — проверьте идентификаторы record_id в states.csv.
        </div>
      )}

      {errors.length > 0 && <IssueTable title={`Ошибки (${errors.length})`} issues={errors} />}
      {warnings.length > 0 && <IssueTable title={`Предупреждения (${warnings.length})`} issues={warnings} />}

      {report.changes.length > 0 && (
        <>
          <h4>{report.dry_run ? "Что изменится" : "Что изменилось"}</h4>
          <table className="table table--compact">
            <thead>
              <tr><th>Смена</th><th>Изделие</th><th /><th className="num">Годные, шт.</th>
                <th className="num">OEE</th><th className="num">Простой, мин</th><th className="num">Остановок</th></tr>
            </thead>
            <tbody>
              {report.changes.map((c) => {
                const [m, s] = c.shift.split("/");
                const b: ShiftFigures | undefined = c.before ?? undefined;
                return (
                  <tr key={c.shift}>
                    <td>{report.dry_run ? c.shift : <Link to={`/shift/${m}/${s}`}>{c.shift}</Link>}</td>
                    <td>{c.product}</td>
                    <td>
                      <span className={`chip ${c.existed ? "chip--ai_proposal" : "chip--confirmed"}`}>
                        {c.existed ? "обновление" : "новая смена"}
                      </span>
                      {c.after.preliminary && <span className="badge badge--warn">предварительно</span>}
                    </td>
                    <td className="num"><Delta before={b?.good} after={c.after.good} fmt={int} /></td>
                    <td className="num"><Delta before={b?.oee} after={c.after.oee} fmt={(v) => pct(v)} /></td>
                    <td className="num"><Delta before={b?.stop_min} after={c.after.stop_min} fmt={num1} /></td>
                    <td className="num"><Delta before={b?.stops} after={c.after.stops} fmt={int} /></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </>
      )}
    </section>
  );
}

function IssueTable({ title, issues }: { title: string; issues: ImportReport["issues"] }) {
  return (
    <>
      <h4>{title}</h4>
      <table className="table table--compact">
        <thead><tr><th>Файл</th><th className="num">Строка</th><th>Сообщение</th></tr></thead>
        <tbody>
          {issues.slice(0, 50).map((i, idx) => (
            <tr key={idx} className={i.level === "error" ? "row--short" : ""}>
              <td className="nowrap">{i.file}</td>
              <td className="num">{i.line ?? "—"}</td>
              <td>{i.column && <code>{i.column}</code>} {i.message}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {issues.length > 50 && <p className="muted small">…и ещё {issues.length - 50}</p>}
    </>
  );
}
