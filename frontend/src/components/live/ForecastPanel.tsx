import { useMemo, useState } from "react";
import type { EChartsOption } from "echarts";
import type { Forecast, ForecastPoint } from "../../api/types";
import { hhmm, int, num1 } from "../../format";
import { INK, LOSS_COLOR, SUBTOTAL_COLOR } from "../../theme";
import { EChart } from "../charts/EChart";

export const DEFAULT_RESTART_OFFSET = 5; // minutes after "now" preselected on the slider

/**
 * Идея 01: сколько времени осталось на реакцию. Кривая приходит из /api/live/sessions/{id}/forecast
 * (эмулятор) или /api/shifts/{m}/{s}/forecast (реальные данные), считается в backend/app/domain/forecast.py:
 * выпущено = сумма cycles.produced к моменту t; темп = выпущено / минуты RUN; предел по нормативу =
 * 60 × гнёзда / ideal_cycle_s в минуту; итог к концу смены = выпущено + темп × (конец смены − пуск − перерывы).
 * «−40 шт.» под ползунком — разница двух точек кривой, которые выбрал пользователь.
 */
export function ForecastPanel({ forecast, restartAt, onRestartChange }: {
  forecast: Forecast;
  restartAt: string | null;
  onRestartChange: (iso: string) => void;
}) {
  const { curve, target_good_pcs: target } = forecast;
  const idx = useMemo(() => {
    const i = restartAt ? curve.findIndex((p) => p.restart_at === restartAt) : -1;
    return i >= 0 ? i : Math.min(DEFAULT_RESTART_OFFSET, curve.length - 1);
  }, [curve, restartAt]);
  const point: ForecastPoint | undefined = curve[idx];

  // Remember the previous *user* choice so moving 14:10 → 14:20 shows "−40". Tracked in the slider
  // handler, not in an effect: during playback the default point slides with time and must not create a delta.
  const [previous, setPrevious] = useState<string | null>(null);
  const choose = (next: string) => {
    if (point && next !== point.restart_at) setPrevious(point.restart_at);
    onRestartChange(next);
  };
  const prevPoint = previous ? curve.find((p) => p.restart_at === previous) ?? null : null;

  if (!point) return null;
  const delta = prevPoint ? point.ideal_total_pcs - prevPoint.ideal_total_pcs : null;

  const option: EChartsOption = {
    animation: false,
    grid: { left: 52, right: 16, top: 40, bottom: 32 },
    legend: { top: 0, right: 0, textStyle: { color: INK.secondary }, itemWidth: 18 },
    tooltip: {
      trigger: "axis",
      formatter: (params) => {
        const p = curve[(Array.isArray(params) ? params[0] : params).dataIndex as number];
        return `Пуск в ${hhmm(p.restart_at)}<br/>Предел по нормативу: <b>${int(p.ideal_total_pcs)} шт.</b><br/>` +
          `При прежнем темпе: <b>${int(p.pace_total_pcs)} шт.</b><br/>План годных: ${int(target)} шт.`;
      },
    },
    xAxis: {
      type: "category",
      data: curve.map((p) => hhmm(p.restart_at)),
      name: "время пуска",
      nameLocation: "middle",
      nameGap: 24,
      nameTextStyle: { color: INK.secondary },
      axisLabel: { color: INK.secondary },
      axisLine: { lineStyle: { color: INK.axis } },
    },
    yAxis: {
      type: "value",
      scale: true,
      name: "шт.",
      nameTextStyle: { color: INK.secondary },
      axisLabel: { color: INK.secondary },
      splitLine: { lineStyle: { color: INK.grid } },
    },
    series: [
      {
        name: "Предел по нормативу",
        type: "line",
        data: curve.map((p) => Math.round(p.ideal_total_pcs)),
        lineStyle: { width: 2, color: SUBTOTAL_COLOR },
        itemStyle: { color: SUBTOTAL_COLOR },
        showSymbol: false,
        markLine: {
          silent: true,
          symbol: "none",
          data: [
            { yAxis: target, lineStyle: { color: INK.secondary, type: "dotted", width: 1 },
              label: { formatter: `план ${int(target)}`, color: INK.secondary, position: "insideEndTop" } },
            { xAxis: idx, lineStyle: { color: INK.primary, width: 1 }, label: { show: false } },
          ],
        },
      },
      {
        name: "При прежнем темпе",
        type: "line",
        data: curve.map((p) => (p.pace_total_pcs === null ? null : Math.round(p.pace_total_pcs))),
        lineStyle: { width: 2, color: LOSS_COLOR, type: "dashed" },
        itemStyle: { color: LOSS_COLOR },
        showSymbol: false,
      },
    ],
  };

  const reaches = point.ideal_total_pcs >= target - 0.5;
  return (
    <section className="panel" data-tour="forecast">
      <h3>Сколько времени осталось на реакцию <span className="muted small">— ожидаемый выпуск к концу смены, шт.</span></h3>
      <p className="muted small">
        Сейчас {hhmm(forecast.at)}: выпущено {int(forecast.produced_pcs)} шт. за {num1(forecast.run_min)} мин работы —
        темп {num1(forecast.pace_per_min)} шт./мин при нормативе {num1(forecast.ideal_per_min)} шт./мин.
        {forecast.is_stopped && forecast.stopped_since && ` Станок стоит с ${hhmm(forecast.stopped_since)}.`}
      </p>
      <EChart option={option} height={240} />
      <label className="field">
        Предполагаемое время пуска: <b>{hhmm(point.restart_at)}</b>
        <input type="range" min={0} max={curve.length - 1} step={1} value={idx}
               onChange={(e) => choose(curve[Number(e.target.value)].restart_at)}
               aria-label="Время пуска" data-tour="restart-slider" />
      </label>
      <div className="forecast-figures">
        <div>
          <div className="muted small">Предел по нормативу¹</div>
          <div className="big">{int(point.ideal_total_pcs)} шт.</div>
          {delta !== null && prevPoint && Math.round(delta) !== 0 && (
            <div className={delta < 0 ? "neg" : "pos"}>
              {delta > 0 ? "+" : "−"}{int(Math.abs(delta))} шт. к пуску в {hhmm(prevPoint.restart_at)}
            </div>
          )}
        </div>
        <div>
          <div className="muted small">При прежнем темпе²</div>
          <div className="big">{int(point.pace_total_pcs)} шт.</div>
        </div>
        <div>
          <div className="muted small">План годных</div>
          <div className="big">{int(target)} шт.</div>
          <div className={reaches ? "pos" : "neg"}>
            {reaches ? "достижим только в лучшем сценарии" : `не хватит минимум ${int(target - point.ideal_total_pcs)} шт.`}
          </div>
        </div>
      </div>
      <div className={`callout ${forecast.deadline_ideal ? "" : "callout--warn"}`}>
        {forecast.deadline_ideal ? (
          <>
            Чтобы план {int(target)} оставался достижим, пуск <b>не позже {hhmm(forecast.deadline_ideal)}</b>
            {" "}— осталось <b>{num1(forecast.minutes_left_ideal)} мин</b>.
            {forecast.pace_per_min === null
              ? " Темп появится после первых циклов."
              : forecast.deadline_pace
                ? ` При прежнем темпе — не позже ${hhmm(forecast.deadline_pace)}.`
                : " При прежнем темпе план уже не выполнить."}
          </>
        ) : (
          <>План {int(target)} недостижим даже при немедленном пуске и нормативной скорости.</>
        )}
      </div>
      <p className="muted small">
        ¹ Верхняя граница годных при нулевом браке и нормативном цикле. ² Общий выпуск до учёта брака. Обе оценки
        предполагают немедленный пуск в выбранный момент и работу без остановок до конца смены.
      </p>
    </section>
  );
}
