import type { EChartsOption } from "echarts";
import type { WaterfallStep } from "../../api/types";
import { int } from "../../format";
import { INK, LOSS_COLOR, SUBTOTAL_COLOR, TOTAL_COLOR } from "../../theme";
import { EChart } from "../charts/EChart";

/**
 * Водопад потерь в штуках (GET /api/shifts/{m}/{s} → oee.waterfall, считается в backend/app/domain/oee.py):
 * теоретический максимум = плановое время / норматив на изделие → минус «нет связи» (NO_SIGNAL / норматив)
 * → минус остановки (STOP / норматив) → минус скорость (RUN / норматив − фактический выпуск)
 * → минус брак ОТК → годные. Здесь только раскладка столбиков: потери рисуются на невидимой базе.
 */
export function WaterfallChart({ steps }: { steps: WaterfallStep[] }) {
  let running = 0;
  const base: number[] = [];
  const value: { value: number; itemStyle: { color: string } }[] = [];
  for (const s of steps) {
    if (s.kind === "loss") {
      const loss = Math.abs(s.value_pcs);
      running -= loss;
      base.push(running);
      value.push({ value: loss, itemStyle: { color: LOSS_COLOR } });
    } else {
      running = s.value_pcs;
      base.push(0);
      value.push({ value: s.value_pcs, itemStyle: { color: s.kind === "total" ? TOTAL_COLOR : SUBTOTAL_COLOR } });
    }
  }

  const option: EChartsOption = {
    animation: false,
    grid: { left: 48, right: 12, top: 24, bottom: 52 },
    tooltip: {
      trigger: "axis",
      axisPointer: { type: "shadow" },
      formatter: (params) => {
        const p = (Array.isArray(params) ? params : [params]).find((x) => x.seriesIndex === 1);
        if (!p) return "";
        const step = steps[p.dataIndex as number];
        const sign = step.kind === "loss" ? "−" : "";
        return `${step.label}<br/><b>${sign}${int(Math.abs(step.value_pcs))} шт.</b>`;
      },
    },
    xAxis: {
      type: "category",
      data: steps.map((s) => s.label.replace(/ \(.*\)$/, "").split(" ").join("\n")),
      axisLabel: { color: INK.secondary, interval: 0, fontSize: 11, lineHeight: 13 },
      axisLine: { lineStyle: { color: INK.axis } },
      axisTick: { show: false },
    },
    yAxis: {
      type: "value",
      name: "шт.",
      nameTextStyle: { color: INK.secondary },
      axisLabel: { color: INK.secondary },
      splitLine: { lineStyle: { color: INK.grid } },
    },
    series: [
      { type: "bar", stack: "w", data: base, itemStyle: { color: "transparent" }, silent: true, barWidth: "56%" },
      {
        type: "bar",
        stack: "w",
        data: value,
        barWidth: "56%",
        itemStyle: { borderRadius: [4, 4, 0, 0] },
        label: {
          show: true,
          position: "top",
          color: INK.primary,
          fontSize: 11,
          formatter: (p) => {
            const step = steps[p.dataIndex];
            return step.kind === "loss" ? `−${int(Math.abs(step.value_pcs))}` : int(step.value_pcs);
          },
        },
      },
    ],
  };
  return <EChart option={option} height={260} />;
}
