import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { apiGet } from "../api/client";
import { num1, pct } from "../format";

interface PilotMetrics {
  machines: {
    machine_id: string;
    shifts: number;
    avg_oee: number | null;
    avg_stop_min: number;
    avg_minutes_by_reason: Record<string, number>;
  }[];
  ai: {
    stops_total: number;
    proposals_needing_clarification: number;
    conflict_share: number;
    decisions_total: number;
    decisions_accepted: number;
    acceptance_rate: number | null;
  };
  material: { requests_total: number; delivered: number; avg_wait_min: number | null; avg_delay_vs_expected_min: number | null };
}

interface FlowNode {
  id: string;
  title: string;
  subtitle: string;
  kind: "machine" | "gateway" | "system" | "erp" | "role";
  data: string[];
  prototype?: string;
  pilot?: string;
}

const CHAIN: FlowNode[] = [
  {
    id: "tpa", kind: "machine", title: "ТПА TPA-01", subtitle: "Haida HDX · контроллер YJT2000",
    data: ["Состояние: работа / остановка / авария", "Завершение цикла, длительность, число гнёзд", "Сообщения контроллера (давление, бункер, защита)"],
    prototype: "Данные из CSV-выгрузки S01–S10 и эмулятор, который проигрывает S01.",
    pilot: "Проверить с Аридой интерфейс конкретного контроллера: какие сигналы доступны и можно ли восстановить счётчик циклов после потери связи.",
  },
  {
    id: "gw", kind: "gateway", title: "Шлюз EUROMAP 77", subtitle: "OPC UA",
    data: ["Стандартный обмен ТПА ↔ производственная система", "События отдаются в момент перехода состояния", "Буфер на случай потери связи"],
    prototype: "Приём готов: шлюз отправляет записи в POST /api/ingest (JSON, токен, дозапись). Эмулятор проигрывает архив по SSE для показа.",
    pilot: "Подключить TPA-01 через OPC UA и пересылать события в /api/ingest; если недоступно — периодическая выгрузка CSV с контроллера.",
  },
  {
    id: "oee", kind: "system", title: "OEE-система", subtitle: "этот прототип",
    data: ["Единый обработчик событий: импорт CSV = живой поток", "OEE, A / P / Q, каскад потерь, серии медленных циклов", "ИИ-разбор остановок + решение мастера, журнал аудита", "Прогноз выпуска, заявки на сырьё, аналитика повторов"],
    prototype: "FastAPI + SQLite + React; ИИ — Google Gemini с обучением на решениях мастера, без сети — локальная модель.",
    pilot: "Сервер в сети завода, учётные записи по ролям, резервное копирование БД.",
  },
  {
    id: "erp", kind: "erp", title: "1С:ERP", subtitle: "уже внедрена в Raduga KDR",
    data: ["→ Сменное задание: изделие, план годных, норматив цикла", "← Подтверждённый отчёт смены: годные, брак, простои по причинам", "Остатки склада, заказ и срок отгрузки для дефицита по изделию"],
    prototype: "План берётся из shifts.csv, отчёт — на экране «Разбор смены».",
    pilot: "Старт с согласованных CSV в обе стороны, затем обмен через стандартные механизмы 1С.",
  },
];

const ROLES: FlowNode[] = [
  { id: "master", kind: "role", title: "Мастер", subtitle: "планшет у станка", data: ["Подтверждает или исправляет причину остановки", "Отвечает на уточняющий вопрос ИИ", "Создаёт заявку на сырьё"] },
  { id: "otk", kind: "role", title: "ОТК", subtitle: "контроль качества", data: ["Вводит выпуск и брак за смену", "Отмечает первую годную деталь после переналадки"] },
  { id: "store", kind: "role", title: "Кладовщик", subtitle: "склад гранулы", data: ["Видит заявку и указывает время подачи", "Отмечает доставку"] },
  { id: "planner", kind: "role", title: "Плановик", subtitle: "", data: ["Выгружает сменное задание из 1С", "Видит прогноз выпуска и дефицит по изделию"] },
  { id: "mech", kind: "role", title: "Механик", subtitle: "", data: ["Получает историю похожих ремонтов", "Связывает повторные эпизоды с одной ремонтной заявкой"] },
];

const PHASES = [
  { weeks: "Нед. 0–2", title: "Подготовка", items: ["Согласовать поля CSV и выгрузку задания из 1С", "Проверить интерфейс YJT2000 и EUROMAP 77", "Перенести прошлые записи журнала мастера"], exit: "Импорт смены TPA-01 без ошибок схемы" },
  { weeks: "Нед. 3–6", title: "Теневой режим", items: ["Ежедневная выгрузка CSV, отчёт строится параллельно бумажному", "Мастер подтверждает причины, ОТК вводит выпуск и брак", "Замер базовых метрик"], exit: "Сводка совпадает с бумажной; ≥ 80 % предложений ИИ приняты" },
  { weeks: "Нед. 7–10", title: "Онлайн", items: ["Поток событий через OPC UA вместо CSV", "Заявки складу и прогноз выпуска во время смены", "Еженедельный разбор повторяющихся потерь"], exit: "Отчёт доступен ≤ 15 мин после конца смены" },
  { weeks: "Нед. 11–12", title: "Оценка и тиражирование", items: ["Сравнение метрик с базой на сопоставимых сменах", "Решение о подключении TPA-02 и других ТПА"], exit: "Отчёт об эффекте для руководства" },
];

const MATRIX: [string, string, string, string][] = [
  ["Мастер", "Причина остановки, ответ на вопрос ИИ, заявка на сырьё", "Разбор смены, Живая смена", "Подтвердить / исправить причину"],
  ["ОТК", "Выпуск, брак, первая годная деталь", "Разбор смены (качество)", "Принять выпуск"],
  ["Кладовщик", "Время подачи, факт доставки", "Заявки на сырьё", "Когда подать гранулу"],
  ["Плановик", "Сменное задание (из 1С)", "План по изделиям, прогноз", "Когда поставить остаток"],
  ["Механик", "Узел и результат ремонта", "История похожих ремонтов", "Связать эпизоды в одну заявку"],
  ["Начальник цеха", "Мера улучшения (PDCA)", "Аналитика цеха", "Что устранять в первую очередь"],
];

const ARROWS = ["сигналы", "события", "задание ⇄ отчёт"];

/**
 * Пилот: схема внедрения (тексты ниже — план, а не данные) и базовые метрики из GET /api/pilot/metrics
 * (backend/app/services/pilot_service.py): средний OEE по сменам станка (compute_oee), минуты по причинам,
 * доля принятых предложений ИИ = решения мастера, где category = ai_category / все окончательные решения
 * (master_decisions), среднее ожидание сырья = delivered_at − requested_at (material_requests).
 */
export function PilotPage() {
  const [selected, setSelected] = useState<FlowNode>(CHAIN[2]);
  const metrics = useQuery({ queryKey: ["pilot", "metrics"], queryFn: () => apiGet<PilotMetrics>("/api/pilot/metrics") });
  const m = metrics.data;
  const tpa01 = m?.machines.find((x) => x.machine_id === "TPA-01");

  return (
    <div className="page">
      <header className="page__head">
        <div>
          <h1>Пилот в Raduga KDR · TPA-01, «Корпус»</h1>
          <p className="muted">Как прототип становится рабочим инструментом участка литья и как измерить пользу.</p>
        </div>
      </header>

      <section className="panel" data-tour="pilot-diagram">
        <h3>Схема внедрения <span className="muted small">— нажмите на блок, чтобы увидеть данные и шаги пилота</span></h3>
        <div className="flow">
          {CHAIN.map((n, i) => (
            <div key={n.id} className="flow__step">
              <button type="button" className={`flow__node flow__node--${n.kind} ${selected.id === n.id ? "is-selected" : ""}`}
                      onClick={() => setSelected(n)} aria-pressed={selected.id === n.id}>
                <b>{n.title}</b>
                <span>{n.subtitle}</span>
              </button>
              {i < CHAIN.length - 1 && (
                <span className="flow__arrow" aria-hidden>
                  {i === 2 ? "⇄" : "→"}
                  <small>{ARROWS[i]}</small>
                </span>
              )}
            </div>
          ))}
        </div>
        <div className="flow__roles">
          <span className="muted small">С OEE-системой работают:</span>
          {ROLES.map((r) => (
            <button key={r.id} type="button" className={`flow__node flow__node--role ${selected.id === r.id ? "is-selected" : ""}`}
                    onClick={() => setSelected(r)} aria-pressed={selected.id === r.id}>
              <b>{r.title}</b>{r.subtitle && <span>{r.subtitle}</span>}
            </button>
          ))}
        </div>
        <div className="flow__detail callout">
          <b>{selected.title}</b>{selected.subtitle && <span className="muted"> · {selected.subtitle}</span>}
          <ul>{selected.data.map((d) => <li key={d}>{d}</li>)}</ul>
          {selected.prototype && <div><b>В прототипе:</b> {selected.prototype}</div>}
          {selected.pilot && <div><b>На пилоте:</b> {selected.pilot}</div>}
        </div>
      </section>

      <section className="panel">
        <h3>План пилота на TPA-01 <span className="muted small">— 12 недель</span></h3>
        <ol className="phases">
          {PHASES.map((p) => (
            <li key={p.title}>
              <div className="muted small">{p.weeks}</div>
              <b>{p.title}</b>
              <ul>{p.items.map((x) => <li key={x}>{x}</li>)}</ul>
              <div className="phases__exit">Критерий выхода: {p.exit}</div>
            </li>
          ))}
        </ol>
      </section>

      <div className="grid-2">
        <section className="panel">
          <h3>Роли</h3>
          <table className="table table--compact">
            <thead>
              <tr><th>Роль</th><th>Вводит</th><th>Видит</th><th>Решает</th></tr>
            </thead>
            <tbody>
              {MATRIX.map(([role, enters, sees, decides]) => (
                <tr key={role}><td><b>{role}</b></td><td>{enters}</td><td>{sees}</td><td>{decides}</td></tr>
              ))}
            </tbody>
          </table>
        </section>

        <section className="panel" data-tour="pilot-metrics">
          <h3>Метрики эффекта <span className="muted small">— база посчитана по S01–S10</span></h3>
          {metrics.isError && <p className="error">{(metrics.error as Error).message}</p>}
          <table className="table table--compact">
            <thead>
              <tr><th>Метрика</th><th className="num">База</th><th className="num">Цель пилота</th></tr>
            </thead>
            <tbody>
              <tr><td>OEE TPA-01, среднее за смену</td><td className="num">{pct(tpa01?.avg_oee)}</td>
                <td className="num">≥ 83,3 %<div className="muted small">нужно для плана 1 500</div></td></tr>
              <tr><td>Ожидание сырья, мин на смену</td>
                <td className="num">{num1(tpa01?.avg_minutes_by_reason["ожидание сырья"])}</td><td className="num">−50 %</td></tr>
              <tr><td>Простой TPA-01, мин на смену</td><td className="num">{num1(tpa01?.avg_stop_min)}</td><td className="num">−20 %</td></tr>
              <tr><td>От конца смены до подтверждённой сводки</td><td className="num">замер в нед. 3</td><td className="num">≤ 15 мин</td></tr>
              <tr><td>От заявки до доставки гранулы</td>
                <td className="num">{m?.material.avg_wait_min != null ? `${num1(m.material.avg_wait_min)} мин` : "замер в нед. 3"}</td>
                <td className="num">≤ 10 мин</td></tr>
              <tr><td>Предложения ИИ, принятые мастером</td>
                <td className="num">
                  {m?.ai.acceptance_rate != null
                    ? `${pct(m.ai.acceptance_rate)} (${m.ai.decisions_accepted}/${m.ai.decisions_total})`
                    : "нет решений"}
                </td>
                <td className="num">≥ 80 %</td></tr>
              <tr><td>Спорные случаи (ИИ спрашивает мастера)</td>
                <td className="num">{m ? `${pct(m.ai.conflict_share)} (${m.ai.proposals_needing_clarification}/${m.ai.stops_total})` : "—"}</td>
                <td className="num">отслеживать</td></tr>
            </tbody>
          </table>
          <p className="muted small">Эффект для завода оценивается по его производственным данным на сопоставимых сменах.</p>
        </section>
      </div>

      <section className="panel">
        <h3>Вопросы ментору перед пилотом</h3>
        <ol>
          <li>Когда склад впервые узнаёт об остатке гранулы?</li>
          <li>В какой момент ОТК подтверждает число годных?</li>
          <li>Можно ли восстановить счётчик циклов из контроллера после потери связи?</li>
        </ol>
      </section>
    </div>
  );
}
