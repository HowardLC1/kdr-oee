import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useShifts } from "../api/hooks";
import { EventFeed } from "../components/live/EventFeed";
import { DEFAULT_RESTART_OFFSET, ForecastPanel } from "../components/live/ForecastPanel";
import { MaterialRequestCard } from "../components/live/MaterialRequestCard";
import { ShiftTimeline } from "../components/shift/ShiftTimeline";
import { useLiveSession } from "../live/useLiveSession";
import { hhmm, hhmmss, int, num1, offsetMin, pct } from "../format";
import { STATE_COLOR, STATE_LABEL } from "../theme";

const SPEEDS = [10, 60, 120];

export function LiveShiftPage() {
  const [params, setParams] = useSearchParams();
  const shifts = useShifts();
  const options = shifts.data?.map(item => ({
    value: `${item.key.machine_id}/${item.key.shift_id}`, label: `${item.key.machine_id} · ${item.key.shift_id} · ${item.product}`,
  }));
  const key = options?.find(option => option.value === params.get("shift"))?.value ?? options?.[0]?.value;
  if (shifts.isPending) return <p>Загрузка смен…</p>;
  if (shifts.error) return <p className="error">{shifts.error.message}</p>;
  if (!key || !options) return <p>Нет смен для воспроизведения.</p>;
  return <LiveReplay key={key} shiftKey={key} picker={
    <label className="day-picker"><span>Смена эмулятора</span><select className="select select--sm" value={key} onChange={e => setParams({ shift: e.target.value })}>
      {options.map(o => <option value={o.value} key={o.value}>{o.label}</option>)}
    </select></label>
  } />;
}

function LiveReplay({ shiftKey, picker }: { shiftKey: string; picker: React.ReactNode }) {
  const [machine, shift] = shiftKey.split("/");
  const live = useLiveSession(machine, shift, 60);
  const [restartAt, setRestartAt] = useState<string | null>(null);
  const s = live.snapshot;

  if (!s) {
    return <p>{live.error ? <span className="error">Ошибка: {live.error}</span> : "Запуск эмулятора…"}</p>;
  }
  const progress = offsetMin(s.virtual_now, s.shift_start) / offsetMin(s.shift_end, s.shift_start);
  const state = s.current_state;
  const sinceMin = s.current_since ? offsetMin(s.virtual_now, s.current_since) : 0;
  const { oee, forecast } = s;
  const shownRestart =
    restartAt ?? forecast.curve[Math.min(DEFAULT_RESTART_OFFSET, forecast.curve.length - 1)]?.restart_at ?? null;
  const seek = (t: string, pause = false) => {
    setRestartAt(null);
    void (pause ? live.jumpAndPause(t) : live.seek(t));
  };

  return (
    <div className="page">
      <header className="page__head">
        <div>
          <h1>Живая смена · эмулятор {s.key.machine_id}</h1>
          <p className="muted">
            Воспроизведение {s.key.shift_id} в ускоренном времени. События идут через тот же обработчик, что и импорт CSV.
          </p>
        </div>
        <div className="stack live-meta">{picker}<span className={`badge ${live.conn === "open" ? "badge--ok" : "badge--warn"}`}>
          SSE: {live.conn === "open" ? "поток подключён" : live.conn === "connecting" ? "подключение…" : "переподключение"}
        </span></div>
      </header>

      <section className="panel live-controls" data-tour="live-controls">
        <div className="live-clock">
          <div className="muted small">Время смены</div>
          <div className="live-clock__time">{hhmmss(s.virtual_now)}</div>
          <div className="live-progress"><span style={{ width: `${progress * 100}%` }} /></div>
        </div>
        <div className="actions">
          {s.status === "playing" ? (
            <button type="button" className="btn btn--primary" onClick={() => void live.pause()}>❚❚ Пауза</button>
          ) : (
            <button type="button" className="btn btn--primary" onClick={() => void live.play()}>
              ▶ {s.status === "finished" ? "Сначала" : "Пуск"}
            </button>
          )}
          <div className="segmented" role="group" aria-label="Скорость">
            {SPEEDS.map((v) => (
              <button key={v} type="button" className={s.speed === v ? "is-active" : ""}
                      aria-pressed={s.speed === v} onClick={() => void live.setSpeed(v)}>{v}×</button>
            ))}
          </div>
          {shift === "S01" && <button type="button" className="btn" onClick={() => seek("14:05", true)} data-tour="jump-1405">
            ⇥ Перейти к 14:05 (пауза)
          </button>}
          <button type="button" className="btn btn--ghost" onClick={() => seek(s.shift_start)}>⟲ В начало</button>
        </div>
        <div className="live-state">
          {state && (
            <span className="chip"
                  style={{ background: STATE_COLOR[state], color: state === "NO_SIGNAL" ? "#191919" : "#fff" }}>
              {STATE_LABEL[state]} с {hhmm(s.current_since)} · {num1(sinceMin)} мин
            </span>
          )}
          <span className="muted small">
            событий {int(s.events_applied)} из {int(s.events_total)} ·{" "}
            {s.status === "finished" ? "смена закрыта" : `${s.speed}×`}
          </span>
        </div>
      </section>

      {live.error && <p className="error">{live.error}</p>}

      <div className="kpi-row">
        <div className="kpi">
          <div className="kpi__label">Выпущено</div>
          <div className="kpi__value">{int(oee.output.produced_pcs)}<span className="kpi__unit"> шт.</span></div>
          <div className="kpi__hint">{int(oee.output.cycles_count)} циклов</div>
        </div>
        <div className="kpi">
          <div className="kpi__label">Работа / простой</div>
          <div className="kpi__value">
            {num1(oee.times.run_min)}<span className="kpi__unit"> / {num1(oee.times.stop_min)} мин</span>
          </div>
          <div className="kpi__hint">из {num1(oee.times.planned_min)} плановых мин</div>
        </div>
        <div className="kpi">
          <div className="kpi__label">Темп</div>
          <div className="kpi__value">{num1(forecast.pace_per_min)}<span className="kpi__unit"> шт./мин</span></div>
          <div className="kpi__hint">норматив {num1(forecast.ideal_per_min)} шт./мин · {forecast.active_cavities} гн.</div>
        </div>
        <div className="kpi">
          <div className="kpi__label">План годных</div>
          <div className="kpi__value">{int(forecast.target_good_pcs)}<span className="kpi__unit"> шт.</span></div>
          <div className="kpi__hint">
            {oee.output.good_pcs !== null ? `факт ${int(oee.output.good_pcs)} по ОТК` : "итог ОТК — при закрытии смены"}
          </div>
        </div>
        <div className="kpi kpi--oee">
          <div className="kpi__label">OEE {oee.is_final ? "" : "(пока без Q)"}</div>
          <div className="kpi__value">{oee.ratios.oee !== null ? pct(oee.ratios.oee) : "—"}</div>
          <div className="kpi__apq">
            <span>A {pct(oee.ratios.availability)}</span>
            <span>P {pct(oee.ratios.performance)}</span>
            <span>Q {oee.ratios.quality !== null ? pct(oee.ratios.quality) : "после ОТК"}</span>
          </div>
        </div>
      </div>

      <section className="panel">
        <h3>Ход смены в реальном времени</h3>
        <ShiftTimeline timeline={s.timeline} now={s.virtual_now} />
      </section>

      <div className="layout-review">
        <div className="layout-review__main">
          <ForecastPanel forecast={forecast} restartAt={restartAt} onRestartChange={setRestartAt} />
        </div>
        <div className="layout-review__aside">
          <MaterialRequestCard snapshot={s} restartAt={shownRestart} onExpectedChange={setRestartAt} />
          <EventFeed events={s.recent_events} />
        </div>
      </div>
    </div>
  );
}
