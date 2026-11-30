import { useCan } from "../../auth/access";
import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiGet, apiSend } from "../../api/client";
import type { CoverageStatus, ShiftSummary, Timeline } from "../../api/types";
import { hhmm, int, num1, pct, plantTime } from "../../format";

const SOURCES = ["архив контроллера", "независимый счётчик", "контрольный подсчёт ОТК"] as const;

/**
 * Идея 10: смена с потерей связи. Откуда цифры: GET /api/shifts/{m}/{s} (oee.coverage) и /coverage.
 * Покрытие = (плановое время − NO_SIGNAL) / плановое время по таблице states. Диапазон годных:
 * от годных по ОТК до «годные + NO_SIGNAL / норматив на изделие» (сколько могли сделать без связи).
 * Запросы сверки и версии отчёта — из audit_log и import_batches.
 */
export function CoverageBanner({ summary, timeline }: { summary: ShiftSummary; timeline?: Timeline }) {
  const { machine_id, shift_id } = summary.shift.key;
  const qc = useQueryClient();
  const canRead = useCan("coverage:read");
  const canCheck = useCan("coverage:write");
  const canImport = useCan("import");
  const [open, setOpen] = useState(false);
  const [source, setSource] = useState<(typeof SOURCES)[number]>("архив контроллера");
  const [comment, setComment] = useState("");
  const key = ["shift", machine_id, shift_id, "coverage"];
  const status = useQuery({
    queryKey: key, enabled: canRead,
    queryFn: () => apiGet<CoverageStatus>(`/api/shifts/${machine_id}/${shift_id}/coverage`),
  });
  const request = useMutation({
    mutationFn: () => apiSend<CoverageStatus>("POST", `/api/shifts/${machine_id}/${shift_id}/coverage-checks`, {
      interval_record_id: status.data?.gaps[0]?.record_id ?? null, source, comment: comment || null,
    }),
    onSuccess: (data) => {
      qc.setQueryData(key, data);
      setComment("");
    },
  });

  const { coverage, plan, norms, times } = summary.oee;
  const versions = status.data?.versions ?? [];
  const checks = status.data?.checks ?? [];

  if (!coverage.preliminary) {
    const prelim = [...versions].reverse().find((v) => v.preliminary);
    const final = versions[versions.length - 1];
    if (!prelim || !final || final.preliminary) return null;
    const resolved = checks.find((c) => c.status === "resolved");
    return (
      <div className="callout banner" data-tour="coverage">
        <div>
          <b>Сверено.</b> Интервал без связи закрыт подтверждёнными данными (пакет №{final.batch_id}
          {resolved && `, источник: ${resolved.source}`}). Годные: было {int(prelim.good)} (предварительно) →{" "}
          <b>{int(final.good)}</b>; OEE {pct(prelim.oee)} → <b>{pct(final.oee)}</b>.
        </div>
      </div>
    );
  }

  const gap = timeline?.intervals.find((i) => i.state === "NO_SIGNAL");
  const [lo, hi] = coverage.good_range_pcs ?? [null, null];
  const target = plan.target_good_pcs;
  const verdict =
    lo !== null && hi !== null
      ? target <= lo ? "план выполнен при любом исходе интервала"
        : target > hi ? "план не выполнен даже в лучшем случае"
          : `план ${int(target)} внутри возможного диапазона — итог требует сверки`
      : "";
  const pending = checks.find((c) => c.status === "requested");

  return (
    <div className="callout callout--warn banner" data-tour="coverage">
      <div>
        <b>Предварительно.</b> Покрытие данными {pct(coverage.ratio)} ({num1(coverage.known_min)} из{" "}
        {num1(times.planned_min)} плановых мин){gap && <> · нет связи {hhmm(gap.start)}–{hhmm(gap.end)}</>}.
        Годные: подтверждено {int(lo)}, возможно до {int(hi)} шт. — {verdict}.
        {pending && <> Запрос на сверку отправлен ({pending.source}).</>}
      </div>
      {canCheck && <button type="button" className="btn btn--primary" onClick={() => setOpen(true)}>Проверить интервал</button>}

      {open && (
        <div className="modal" role="dialog" aria-modal="true" aria-labelledby="gap-title" onClick={() => setOpen(false)}>
          <div className="modal__box" onClick={(e) => e.stopPropagation()}>
            <h3 id="gap-title">Проверить интервал без связи{gap && ` ${hhmm(gap.start)}–${hhmm(gap.end)}`}</h3>
            <table className="table table--compact">
              <tbody>
                <tr><td>Состояние неизвестно</td><td className="num">{num1(coverage.unknown_min)} мин</td></tr>
                <tr><td>Известно: работа / остановки</td>
                  <td className="num">{num1(times.run_min)} / {num1(times.stop_min)} мин</td></tr>
                <tr><td>Подтверждено ОТК ({summary.oee.output.quality_scope})</td><td className="num">{int(lo)} шт.</td></tr>
                <tr>
                  <td>Максимум за пробел ({num1(norms.ideal_rate_per_min)} шт./мин × {num1(coverage.unknown_min)} мин, брак 0)</td>
                  <td className="num">+{int(hi !== null && lo !== null ? hi - lo : null)} шт.</td>
                </tr>
                <tr className="row--strong"><td>Возможный диапазон годных</td><td className="num">{int(lo)} – {int(hi)} шт.</td></tr>
                <tr><td>План</td><td className="num">{int(target)} шт.</td></tr>
              </tbody>
            </table>

            <h4>1. Запросить подтверждение</h4>
            <form className="cluster__confirm" onSubmit={(e) => { e.preventDefault(); request.mutate(); }}>
              <select className="select select--sm" value={source} aria-label="Источник"
                      onChange={(e) => setSource(e.target.value as (typeof SOURCES)[number])}>
                {SOURCES.map((s) => <option key={s} value={s}>{s}</option>)}
              </select>
              <input className="input" placeholder="Комментарий" value={comment} maxLength={500}
                     onChange={(e) => setComment(e.target.value)} aria-label="Комментарий" />
              <button type="submit" className="btn btn--primary" disabled={request.isPending}>Отправить запрос</button>
            </form>
            {checks.length > 0 && (
              <ul className="small">
                {checks.map((c) => (
                  <li key={c.id}>
                    {plantTime(c.created_at)} · {c.source}{c.comment && ` · «${c.comment}»`} —{" "}
                    {c.status === "resolved" ? <b className="pos">сверено (пакет №{c.resolved_by_batch})</b> : "ожидает данных"}
                  </li>
                ))}
              </ul>
            )}

            <h4>2. Загрузить подтверждённые данные</h4>
            <p className="small">
              states.csv без NO_SIGNAL за интервал, cycles.csv с циклами пробела и quality.csv с областью whole_shift.
              Система пересчитает итог и зафиксирует новую версию отчёта.{" "}
              {canImport && <Link to="/import" onClick={() => setOpen(false)}>Перейти к загрузке →</Link>}
            </p>

            {versions.length > 0 && (
              <>
                <h4>Версии отчёта</h4>
                <ul className="small">
                  {versions.map((v) => (
                    <li key={v.batch_id}>
                      пакет №{v.batch_id} · {plantTime(v.imported_at)} · годные {int(v.good)} · OEE {pct(v.oee)}
                      {v.preliminary ? " · предварительно" : " · сверено"}
                    </li>
                  ))}
                </ul>
              </>
            )}
            {request.error && <p className="error">{(request.error as Error).message}</p>}
            <div className="actions">
              <button type="button" className="btn btn--ghost" onClick={() => setOpen(false)}>Закрыть</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
