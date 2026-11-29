import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiGet, apiSend, apiUpload } from "../api/client";
import type { ImportBatch, ImportReport, TableSchema } from "../api/types";
import { DropZone, type PickedFile } from "../components/import/DropZone";
import { ImportReportView } from "../components/import/ImportReportView";
import { int, plantTime } from "../format";

const KNOWN = new Set(["shifts", "planned_breaks", "states", "messages", "notes", "cycles", "quality"]);
const tableOf = (path: string) => (path.split("/").pop() ?? path).toLowerCase().replace(/\.csv$/, "");

export function DataImportPage() {
  const qc = useQueryClient();
  const [files, setFiles] = useState<PickedFile[]>([]);
  const [skipped, setSkipped] = useState(0);
  const [report, setReport] = useState<ImportReport | null>(null);
  const schema = useQuery({ queryKey: ["imports", "schema"], queryFn: () => apiGet<TableSchema[]>("/api/imports/schema") });
  const history = useQuery({ queryKey: ["imports", "history"], queryFn: () => apiGet<ImportBatch[]>("/api/imports") });

  const afterWrite = (r: ImportReport) => {
    setReport(r);
    if (r.status === "ok" && !r.dry_run) {
      for (const key of [["shifts"], ["shift"], ["analytics"], ["pilot"], ["imports", "history"]]) {
        void qc.invalidateQueries({ queryKey: key });
      }
    }
  };

  const upload = useMutation({
    mutationFn: (dryRun: boolean) => {
      const form = new FormData();
      for (const f of files) form.append("files", f.file, f.path);
      return apiUpload<ImportReport>(`/api/imports?dry_run=${dryRun}`, form);
    },
    onSuccess: afterWrite,
  });
  const restore = useMutation({
    mutationFn: () => apiSend<ImportReport>("POST", "/api/imports/default"),
    onSuccess: afterWrite,
  });

  const addFiles = (picked: PickedFile[], skippedNow: number) => {
    setReport(null);
    setSkipped((s) => s + skippedNow);
    setFiles((prev) => {
      const byPath = new Map(prev.map((f) => [f.path, f]));
      for (const f of picked) byPath.set(f.path, f);
      return [...byPath.values()].sort((a, b) => a.path.localeCompare(b.path));
    });
  };
  const busy = upload.isPending || restore.isPending;
  const unknown = files.filter((f) => !KNOWN.has(tableOf(f.path))).length;
  const canSend = !busy && files.length > unknown;

  return (
    <div className="page">
      <header className="page__head">
        <div>
          <h1>Загрузка данных</h1>
          <p className="muted">
            CSV проходят ту же проверку и тот же обработчик событий, что и встроенные данные. Повторная загрузка
            заменяет данные затронутых смен и сохраняет решения мастера.
          </p>
        </div>
      </header>

      <div className="layout-review">
        <div className="layout-review__main">
          <DropZone onFiles={addFiles} />

          {files.length > 0 && (
            <section className="panel">
              <h3>
                Выбрано файлов: {files.length}
                {skipped > 0 && <span className="muted small"> · пропущено не-CSV: {skipped}</span>}
              </h3>
              <table className="table table--compact">
                <thead><tr><th>Файл</th><th>Таблица</th><th className="num">Размер</th><th /></tr></thead>
                <tbody>
                  {files.map((f) => {
                    const t = tableOf(f.path);
                    return (
                      <tr key={f.path}>
                        <td><code>{f.path}</code></td>
                        <td>{KNOWN.has(t) ? t : <span className="neg">неизвестный файл — будет пропущен</span>}</td>
                        <td className="num">{int(Math.ceil(f.file.size / 1024))} КБ</td>
                        <td>
                          <button type="button" className="btn btn--ghost" aria-label={`Убрать ${f.path}`}
                                  onClick={() => setFiles((prev) => prev.filter((x) => x.path !== f.path))}>✕</button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              <div className="actions">
                <button type="button" className="btn" disabled={!canSend} onClick={() => upload.mutate(true)}
                        data-tour="import-check">
                  {upload.isPending && upload.variables === true ? "Проверяем…" : "Проверить без записи"}
                </button>
                <button type="button" className="btn btn--primary" disabled={!canSend} onClick={() => upload.mutate(false)}>
                  {upload.isPending && upload.variables === false ? "Загружаем…" : "Загрузить в систему"}
                </button>
                <button type="button" className="btn btn--ghost" disabled={busy}
                        onClick={() => { setFiles([]); setSkipped(0); setReport(null); }}>
                  Очистить список
                </button>
              </div>
            </section>
          )}

          {(upload.error || restore.error) && (
            <p className="error">Ошибка: {((upload.error ?? restore.error) as Error).message}</p>
          )}
          {report && <ImportReportView report={report} />}

          <section className="panel">
            <h3>История загрузок</h3>
            {history.data?.length ? (
              <table className="table table--compact">
                <thead>
                  <tr><th>№</th><th>Время</th><th>Источник</th><th>Смены</th>
                    <th className="num">Замечаний</th><th className="num">Решений сохранено</th></tr>
                </thead>
                <tbody>
                  {history.data.map((b) => (
                    <tr key={b.id}>
                      <td>{b.id}</td>
                      <td className="nowrap">{plantTime(b.started_at)}</td>
                      <td className="small">{b.source.length > 80 ? `${b.source.slice(0, 80)}…` : b.source}</td>
                      <td className="small">{b.shifts.length > 4 ? `${b.shifts.length} смен` : b.shifts.join(", ")}</td>
                      <td className="num">{b.issues_count}</td>
                      <td className="num">{b.decisions_kept ?? "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <p className="muted">Загрузок ещё не было.</p>
            )}
          </section>
        </div>

        <div className="layout-review__aside">
          <section className="panel">
            <h3>Исходные данные кейса</h3>
            <p className="muted small">
              Вернуть данные из <code>KDR_OEE_Teams</code> (basic/S01 + advanced). Решения мастера и анализы ИИ сохранятся.
            </p>
            <button type="button" className="btn" disabled={busy}
                    onClick={() => window.confirm("Перезагрузить S01–S10 из KDR_OEE_Teams? Решения мастера сохранятся.")
                      && restore.mutate()}>
              {restore.isPending ? "Загружаем…" : "Восстановить S01–S10"}
            </button>
          </section>
          <section className="panel">
            <h3>Ожидаемый формат</h3>
            <p className="muted small">
              UTF-8 (с BOM или без), запятая, время ISO-8601 со смещением (+05:00), интервалы [начало, конец).
            </p>
            {schema.data?.map((t) => (
              <details key={t.file} className="schema">
                <summary><code>{t.file}</code> — {t.description}</summary>
                <div className="small"><b>Колонки:</b> {t.columns.join(", ")}</div>
                <div className="small muted">Ключ записи: {t.key}</div>
              </details>
            ))}
          </section>
        </div>
      </div>
    </div>
  );
}
