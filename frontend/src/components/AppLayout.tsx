import { NavLink, Outlet } from "react-router-dom";
import { useHealth } from "../api/hooks";
import { NAV_ITEMS } from "../nav";
import { useTour } from "../tour/store";
import { TourOverlay } from "../tour/TourOverlay";

function HealthBadge() {
  const { data, isError, isLoading } = useHealth();
  if (isLoading) return <span className="badge">Проверка API…</span>;
  if (isError || !data) return <span className="badge badge--bad">API недоступен</span>;
  return (
    <span className="badge badge--ok" title={data.llm_model ?? "LLM не настроен — работают правила"}>
      ИИ: {data.ai_provider === "llm" ? `LLM · ${data.llm_model}` : "правила"}
    </span>
  );
}

export function AppLayout() {
  const startTour = useTour((s) => s.start);
  return (
    <div className="app">
      <header className="app__header">
        <div className="app__brand">
          <strong>ТПА · Разбор смены</strong>
          <span className="app__sub">Raduga KDR / Арида</span>
        </div>
        <nav className="app__nav">
          {NAV_ITEMS.map((item) => (
            <NavLink key={item.path} to={item.path} className={({ isActive }) => (isActive ? "active" : "")}>
              {item.label}
            </NavLink>
          ))}
        </nav>
        <div className="app__right">
          <HealthBadge />
          <button type="button" className="btn btn--accent" onClick={startTour}
                  title="Пошаговый показ сценария защиты: S01 → ИИ → эмулятор → аналитика → пилот">
            ▶ Тур для жюри (3 мин)
          </button>
        </div>
      </header>
      <main className="app__main">
        <Outlet />
      </main>
      <TourOverlay />
    </div>
  );
}
