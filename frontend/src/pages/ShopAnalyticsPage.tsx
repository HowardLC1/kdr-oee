import { useSearchParams } from "react-router-dom";
import { CompareShifts } from "../components/analytics/CompareShifts";
import { PlanByProduct } from "../components/analytics/PlanByProduct";
import { RecurringLosses } from "../components/analytics/RecurringLosses";
import { RepairHistoryView } from "../components/analytics/RepairHistory";

const TABS = [
  { id: "losses", label: "Повторяющиеся потери", idea: "04" },
  { id: "plan", label: "План по изделиям", idea: "06–07" },
  { id: "repairs", label: "История ремонтов", idea: "05" },
  { id: "compare", label: "Сравнение смен", idea: "08" },
] as const;

export function ShopAnalyticsPage() {
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") ?? "losses";
  return (
    <div className="page">
      <header className="page__head">
        <div>
          <h1>Аналитика цеха · смены S01–S10</h1>
          <p className="muted">Что повторяется из смены в смену и какое изделие не добрало план.</p>
        </div>
      </header>
      <nav className="tabs" role="tablist">
        {TABS.map((t) => (
          <button key={t.id} type="button" role="tab" aria-selected={tab === t.id}
                  className={tab === t.id ? "is-active" : ""} onClick={() => setParams({ tab: t.id })}
                  data-tour={`tab-${t.id}`}>
            {t.label} <span className="muted small">идея {t.idea}</span>
          </button>
        ))}
      </nav>
      {tab === "losses" && <RecurringLosses />}
      {tab === "plan" && <PlanByProduct />}
      {tab === "repairs" && <RepairHistoryView />}
      {tab === "compare" && <CompareShifts />}
    </div>
  );
}
