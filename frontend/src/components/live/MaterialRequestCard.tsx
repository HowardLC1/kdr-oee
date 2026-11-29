import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { apiGet, apiSend } from "../../api/client";
import type { LiveSnapshot, MaterialRequest } from "../../api/types";
import { hhmm, num1 } from "../../format";

const STATUS_RU: Record<MaterialRequest["status"], string> = {
  requested: "Заявка отправлена",
  confirmed: "Склад подтвердил время подачи",
  delivered: "Гранула доставлена",
  cancelled: "Отменена",
};

/** Idea 02: master → warehouse request with expected and actual delivery time. */
export function MaterialRequestCard({ snapshot, restartAt, onExpectedChange }: {
  snapshot: LiveSnapshot;
  restartAt: string | null;
  onExpectedChange: (iso: string) => void;
}) {
  const { machine_id, shift_id } = snapshot.key;
  const qc = useQueryClient();
  const key = ["material-requests", machine_id, shift_id];
  const list = useQuery({
    queryKey: key,
    queryFn: () => apiGet<MaterialRequest[]>(`/api/material-requests?machine_id=${machine_id}&shift_id=${shift_id}`),
  });
  const refresh = () => qc.invalidateQueries({ queryKey: key });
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
  const patch = useMutation({
    mutationFn: ({ id, body }: { id: number; body: object }) =>
      apiSend<MaterialRequest>("PATCH", `/api/material-requests/${id}`, body),
    onSuccess: refresh,
  });

  const active = list.data?.find((r) => r.status !== "cancelled");
  return (
    <section className="panel" data-tour="material-request">
      <h3>Заявка на гранулу складу</h3>
      {!active && (
        <>
          <p className="muted small">
            Мастер отправляет запрос складу, кладовщик указывает время подачи — прогноз выпуска пересчитывается.
          </p>
          <button type="button" className="btn btn--primary" disabled={create.isPending}
                  onClick={() => create.mutate()}>
            Создать заявку{restartAt ? ` (подача к ${hhmm(restartAt)})` : ""}
          </button>
        </>
      )}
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
              <button type="button" className="btn" disabled={!restartAt || patch.isPending}
                      onClick={() => restartAt && patch.mutate({ id: active.id, body: { expected_at: restartAt } })}>
                Склад: подача к {hhmm(restartAt)}
              </button>
              <button type="button" className="btn" disabled={patch.isPending}
                      onClick={() => patch.mutate({ id: active.id, body: { delivered_at: snapshot.virtual_now } })}>
                Склад: доставлено ({hhmm(snapshot.virtual_now)})
              </button>
              {active.expected_at && active.expected_at !== restartAt && (
                <button type="button" className="btn btn--ghost" onClick={() => onExpectedChange(active.expected_at!)}>
                  Показать прогноз для {hhmm(active.expected_at)}
                </button>
              )}
            </div>
          )}
        </div>
      )}
      {(create.error || patch.error) && <p className="error">{((create.error ?? patch.error) as Error).message}</p>}
    </section>
  );
}
