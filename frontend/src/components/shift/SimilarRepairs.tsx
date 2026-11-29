import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { apiGet } from "../../api/client";
import type { RepairHistory } from "../../api/types";
import { num1 } from "../../format";
import { RepairEpisodes, RepairLinks } from "../analytics/RepairHistory";

/** Idea 05 inside the stop card: earlier stops with the same fault signal and a similar repair note. */
export function SimilarRepairs({ machineId, shiftId, recordId }: { machineId: string; shiftId: string; recordId: string }) {
  const query = useQuery({
    queryKey: ["repairs-for-stop", machineId, shiftId, recordId],
    queryFn: () => apiGet<RepairHistory | null>(`/api/analytics/repairs/for-stop/${machineId}/${shiftId}/${recordId}`),
  });
  const h = query.data;
  if (!h || h.episodes.length < 2) return null;
  const others = h.episodes.filter((e) => e.stop_record_id !== recordId);
  return (
    <div className="similar" data-tour="similar-repairs">
      <h4>Похожие ремонты на {machineId}</h4>
      <p className="small">
        Сигнал повторялся {h.episodes.length} раза ({others.map((e) => e.shift_id).join(", ")} и эта смена) —
        всего {num1(h.minutes)} мин простоя. Проверьте, тот ли это узел.
      </p>
      <RepairEpisodes h={h} highlight={recordId} />
      <RepairLinks h={h} />
      <Link to="/analytics?tab=repairs" className="small">Открыть историю ремонтов →</Link>
    </div>
  );
}
