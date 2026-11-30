import { useEffect } from "react";
import { useCan } from "../auth/access";
import { Navigate, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useCycles, useReview, useShiftSummary, useShifts, useTimeline } from "../api/hooks";
import { CoverageBanner } from "../components/shift/CoverageBanner";
import { CycleChart } from "../components/shift/CycleChart";
import { KpiCards } from "../components/shift/KpiCards";
import { OeeTable } from "../components/shift/OeeTable";
import { ReasonSummary } from "../components/shift/ReasonSummary";
import { ShiftTimeline } from "../components/shift/ShiftTimeline";
import { StopCard } from "../components/shift/StopCard";
import { StopJournal } from "../components/shift/StopJournal";
import { WaterfallChart } from "../components/shift/WaterfallChart";
import { dateRu, hhmm, int, num1 } from "../format";

function ShiftPicker({ machineId, shiftId }: { machineId: string; shiftId: string }) {
  const { data } = useShifts();
  const navigate = useNavigate();
  return (
    <select
      className="select"
      aria-label="Смена"
      value={`${machineId}/${shiftId}`}
      onChange={(e) => navigate(`/shift/${e.target.value}`)}
      data-tour="shift-picker"
    >
      {(data ?? [{ key: { machine_id: machineId, shift_id: shiftId }, product: "", start: "", preliminary: false }]).map(
        (s) => (
          <option key={`${s.key.machine_id}/${s.key.shift_id}`} value={`${s.key.machine_id}/${s.key.shift_id}`}>
            {s.key.shift_id} · {s.key.machine_id}
            {s.product && ` · ${s.product}`}
            {s.start && ` · ${dateRu(s.start)}`}
            {s.preliminary ? " · предварительно" : ""}
          </option>
        ),
      )}
    </select>
  );
}

export function ShiftIndex() {
  const query = useShifts();
  if (query.isPending) return <p>Загрузка списка смен…</p>;
  if (query.error) return <p className="error">{query.error.message}</p>;
  const first = query.data[0];
  if (!first) return <p>Нет загруженных смен.</p>;
  return <Navigate to={`/shift/${first.key.machine_id}/${first.key.shift_id}`} replace />;
}

export function ShiftReviewPage() {
  const { machineId = "TPA-01", shiftId = "S01" } = useParams();
  const [params, setParams] = useSearchParams();
  const selected = params.get("stop");
  const cycleNo = Number(params.get("cycle")) || null;
  const canReview = useCan("review:read");
  const canReadCycles = useCan("cycles:read");
  const select = (rid: string | null) => setParams(rid ? { stop: rid } : {}, { replace: true });

  const summary = useShiftSummary(machineId, shiftId);
  const timeline = useTimeline(machineId, shiftId);
  const cycles = useCycles(machineId, shiftId, canReadCycles);
  const review = useReview(machineId, shiftId, canReview);
  const currentCycle = cycles.data?.points.find(c => c.cycle_no === cycleNo);
  useEffect(() => {
    if (currentCycle) document.getElementById("cycles")?.scrollIntoView();
  }, [currentCycle]);

  if (summary.isLoading) return <p>Загрузка смены…</p>;
  if (summary.isError || !summary.data) {
    return <p className="error">Не удалось загрузить смену: {(summary.error as Error)?.message}</p>;
  }
  const s = summary.data;
  const selectedReview = review.data?.stops.find((r) => r.stop.record_id === selected) ?? null;

  return (
    <div className="page">
      <header className="page__head">
        <div>
          <h1>Разбор смены {shiftId} · {machineId}</h1>
          <p className="muted">
            {s.shift.product} · {dateRu(s.shift.start)} {hhmm(s.shift.start)}–{hhmm(s.shift.end)} ·{" "}
            {s.shift.active_cavities} гнезда × {num1(s.shift.ideal_cycle_s)} с · норматив{" "}
            {num1(s.oee.norms.ideal_rate_per_min)} шт./мин
          </p>
        </div>
        <ShiftPicker machineId={machineId} shiftId={shiftId} />
      </header>

      <CoverageBanner summary={s} timeline={timeline.data} />
      <KpiCards summary={s} />

      <div className="grid-2">
        <section className="panel">
          <h3>Расчёт OEE</h3>
          <OeeTable summary={s} />
        </section>
        <section className="panel" data-tour="waterfall">
          <h3>Где потерялись изделия</h3>
          <WaterfallChart steps={s.oee.waterfall} />
        </section>
      </div>

      <section className="panel">
        <h3>Ход смены {canReview && <span className="muted small">— нажмите на остановку, чтобы открыть разбор</span>}</h3>
        {timeline.data && <ShiftTimeline timeline={timeline.data} selected={selected} onSelectStop={canReview ? select : undefined} />}
      </section>

      <div className={canReview ? "layout-review" : "stack"}>
        <div className="layout-review__main">
          {canReview && <section className="panel">
            <h3>Журнал остановок ({s.stops_count})</h3>
            {review.isLoading && <p>Анализ остановок…</p>}
            {review.isError && <p className="error">{(review.error as Error).message}</p>}
            {review.data && <StopJournal review={review.data} selected={selected} onSelect={select} />}
          </section>}
          {canReadCycles && <section className="panel" id="cycles" data-tour="cycles">
            <h3>
              Длительность циклов{" "}
              <span className="muted small">
                — {int(s.cycles.slow)} из {int(s.cycles.total)} медленных, +{num1(s.cycles.extra_s / 60)} мин,
                −{int(s.cycles.lost_items)} шт.; серий: {s.cycles.series.length}
              </span>
            </h3>
            {currentCycle && <p className="callout">Цикл №{currentCycle.cycle_no} · завершён в {currentCycle.end.slice(11, 19)} · {num1(currentCycle.duration_s)} с · {currentCycle.produced} шт.</p>}
            {cycles.data && <CycleChart key={machineId + shiftId} view={cycles.data} />}
          </section>}
        </div>
        {canReview && <div className="layout-review__aside">
          {selectedReview && (
            <StopCard machineId={machineId} shiftId={shiftId} review={selectedReview} onClose={() => select(null)} />
          )}
          {review.data && <ReasonSummary review={review.data} />}
          {!selectedReview && <p className="muted small">Выберите остановку в журнале или на шкале времени.</p>}
        </div>}
      </div>
    </div>
  );
}
