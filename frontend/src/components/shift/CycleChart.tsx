import { useState } from "react";
import type { EChartsOption } from "echarts";
import type { CyclesView } from "../../api/types";
import { hhmmss, int, num1 } from "../../format";
import { INK, LOSS_COLOR, SUBTOTAL_COLOR } from "../../theme";
import { EChart } from "../charts/EChart";

/**
 * Идея 03: длительность каждого цикла (GET /api/shifts/{m}/{s}/cycles → таблица cycles).
 * Медленный цикл: duration_s > shifts.ideal_cycle_s. Серии медленных циклов и потерянные изделия считает
 * сервер (analyze_cycles в backend/app/domain); график только показывает их и даёт приблизить серию.
 */
export function CycleChart({ view }: { view: CyclesView }) {
  const { points, stats, ideal_cycle_s } = view;
  const [selected, setSelected] = useState<number | null>(null);
  const series = selected === null ? undefined : stats.series[selected];
  const zoom = series ? {
    startValue: String(series.first_cycle_no), endValue: String(series.last_cycle_no),
  } : { start: 0, end: 100 };
  const option: EChartsOption = {
    animation: false,
    grid: { left: 48, right: 16, top: 28, bottom: 76 },
    tooltip: {
      trigger: "axis",
      formatter: (params) => {
        const p = Array.isArray(params) ? params[0] : params;
        const pt = points[p.dataIndex as number];
        if (!pt) return "";
        const slow = pt.duration_s > ideal_cycle_s;
        return `Цикл №${pt.cycle_no} · окончание ${hhmmss(pt.end)}<br/>` +
          `Длительность <b>${num1(pt.duration_s)} с</b>${slow ? ` (+${num1(pt.duration_s - ideal_cycle_s)} с)` : ""}` +
          `<br/>Выпуск ${pt.produced} шт.`;
      },
    },
    xAxis: {
      type: "category",
      data: points.map((p) => p.cycle_no),
      name: "№ цикла",
      nameLocation: "middle",
      nameGap: 24,
      nameTextStyle: { color: INK.secondary },
      axisLabel: { color: INK.secondary },
      axisLine: { lineStyle: { color: INK.axis } },
    },
    yAxis: {
      type: "value",
      name: "с",
      min: Math.floor(ideal_cycle_s * 0.8),
      nameTextStyle: { color: INK.secondary },
      axisLabel: { color: INK.secondary },
      splitLine: { lineStyle: { color: INK.grid } },
    },
    dataZoom: [{ type: "inside", ...zoom }, { type: "slider", height: 16, bottom: 4, ...zoom }],
    series: [
      {
        type: "line",
        step: "middle",
        showSymbol: false,
        data: points.map((p) => p.duration_s),
        lineStyle: { width: 2, color: SUBTOTAL_COLOR },
        itemStyle: { color: SUBTOTAL_COLOR },
        markLine: {
          silent: true,
          symbol: "none",
          lineStyle: { color: INK.secondary, type: "dashed", width: 1 },
          label: { formatter: `норматив ${ideal_cycle_s} с`, color: INK.secondary, position: "insideEndTop" },
          data: [{ yAxis: ideal_cycle_s }],
        },
        markArea: {
          itemStyle: { color: "rgba(208, 89, 42, 0.12)", borderColor: LOSS_COLOR, borderWidth: 0 },
          label: { color: INK.primary, fontSize: 11, position: "insideTop" },
          data: stats.series.map((s) => [
            {
              name: `${hhmmss(s.start).slice(0, 5)}–${hhmmss(s.end).slice(0, 5)} · −${int(s.lost_items)} шт.`,
              xAxis: String(s.first_cycle_no),
            },
            { xAxis: String(s.last_cycle_no) },
          ]),
        },
      },
    ],
  };
  return <>
    {stats.series.length > 0 && <div className="actions" aria-label="Серии медленных циклов">
      <button type="button" className={selected === null ? "btn btn--primary" : "btn"} onClick={() => setSelected(null)}>Все циклы</button>
      {stats.series.map((s, i) => <button key={s.first_cycle_no} type="button" className={i === selected ? "btn btn--primary" : "btn"}
        aria-pressed={i === selected} onClick={() => setSelected(i)}>{hhmmss(s.start).slice(0, 5)}–{hhmmss(s.end).slice(0, 5)}</button>)}
    </div>}
    {series && <p className="callout">Циклы №{series.first_cycle_no}–{series.last_cycle_no} · сверх норматива {num1(series.extra_s / 60)} мин · потеря {int(series.lost_items)} шт.</p>}
    <EChart option={option} height={260} />
  </>;
}
