import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiGet, apiSend } from "../../api/client";
import { Link } from "react-router-dom";
import { useCan } from "../../auth/access";
import type { LiveSnapshot, MaterialRequest } from "../../api/types";
import { hhmm, num1 } from "../../format";

const STATUS_RU: Record<MaterialRequest["status"], string> = {
  requested: "Заявка отправлена · ожидает ответа склада",
  confirmed: "Склад подтвердил время подачи",
  delivered: "Гранула доставлена",
  cancelled: "Отменена",
};

/**
 * Идея 02: заявка мастера складу (таблица material_requests через /api/material-requests).
 * Ожидание = delivered_at − requested_at; отклонение = delivered_at − expected_at — считает сервер
 * (backend/app/services/material_service.py), здесь только показ и кнопки.
 */
export function MaterialRequestCard({ snapshot, restartAt, onExpectedChange }: {
  snapshot: LiveSnapshot;
  restartAt: string | null;
  onExpectedChange: (iso: string) => void;
}) {
  const { machine_id, shift_id } = snapshot.key;
  const qc = useQueryClient();
  const canRequest = useCan("materials:create");
  const key = ["material-requests", machine_id, shift_id];
  const list = useQuery({
    queryKey: key,
    refetchInterval: 5_000,
    queryFn: () => apiGet<MaterialRequest[]>(`/api/material-requests?machine_id=${machine_id}&shift_id=${shift_id}`),
  });
  const refresh = () => qc.invalidateQueries({ queryKey: ["material-requests"] });
  const openStop = snapshot.stops.find((s) => s.is_open);

  const create = useMutation({
    mutationFn: () =>
      apiSend<MaterialRequest>("POST", "/api/material-requests", {
        machine_id,
        shift_id,
        state_record_id: openStop?.record_id ?? null,
        requested_at: snapshot.virtual_now,
        expected_at: restartAt,
        comment: openStop?.messages[0]?.text ?? null,
      }),
    onSuccess: refresh,
  });
  const active = list.data?.find(r => r.state_record_id === openStop?.record_id && r.status !== "cancelled")
    ?? list.data?.find(r => ["requested", "confirmed"].includes(r.status));
  return (
    <section className="panel" data-tour="material-request">
      <h3>Заявка на гранулу складу</h3>
      {!active && canRequest && (
        <>
          <p className="muted small">
            Мастер отправляет запрос складу, кладовщик указывает время подачи — прогноз выпуска пересчитывается.
          </p>
          <button type="button" className="btn btn--primary" disabled={create.isPending || list.isPending}
                  onClick={() => create.mutate()}>
            Создать заявку{restartAt ? ` (подача к ${hhmm(restartAt)})` : ""}
          </button>
        </>
      )}
      {!active && !canRequest && <p className="muted">Открытой заявки нет.</p>}
      {list.error && <p className="error">{list.error.message}</p>}
      {active && (
        <div>
          <div className="callout">
            <b>№{active.id} · {active.material}</b> — {STATUS_RU[active.status]}
            <div className="small">
              создана {hhmm(active.requested_at)}
              {active.expected_at && ` · ожидается ${hhmm(active.expected_at)}`}
              {active.delivered_at && ` · доставлена ${hhmm(active.delivered_at)}`}
              {active.wait_min !== null && ` · ожидание ${num1(active.wait_min)} мин`}
            </div>
          </div>
          {active.status !== "delivered" && (
            <div className="actions">
              {active.expected_at && active.expected_at !== restartAt && (
                <button type="button" className="btn btn--ghost" onClick={() => onExpectedChange(active.expected_at!)}>
                  Показать прогноз для {hhmm(active.expected_at)}
                </button>
              )}
            </div>
          )}
        </div>
      )}
      {create.error && <p className="error">{create.error.message}</p>}
      <Link className="small" to="/warehouse">Открыть заявки склада →</Link>
    </section>
  );
}
