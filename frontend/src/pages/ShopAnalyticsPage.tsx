import { useIdentity } from "../auth/access";
import { useSearchParams } from "react-router-dom";
import { CompareShifts } from "../components/analytics/CompareShifts";
import { PlanByProduct } from "../components/analytics/PlanByProduct";
import { RecurringLosses } from "../components/analytics/RecurringLosses";
import { RepairHistoryView } from "../components/analytics/RepairHistory";

const TABS = [
  { id: "losses", label: "Повторяющиеся потери", access: "losses:read" },
  { id: "plan", label: "План по изделиям", access: "plan:read" },
  { id: "repairs", label: "История ремонтов", access: "repairs:read" },
  { id: "compare", label: "Сравнение смен", access: "compare:read" },
] as const;

export function ShopAnalyticsPage() {
  const [params, setParams] = useSearchParams();
  const user = useIdentity();
  const visible = TABS.filter(t => user.permissions.includes(t.access));
  const tab = visible.find(t => t.id === params.get("tab"))?.id ?? visible[0]?.id;
  return (
    <div className="page">
      <header className="page__head">
        <div>
          <h1>Аналитика цеха</h1>
        </div>
      </header>
      <nav className="tabs" role="tablist">
        {visible.map((t) => (
          <button key={t.id} type="button" role="tab" aria-selected={tab === t.id}
                  className={tab === t.id ? "is-active" : ""} onClick={() => setParams({ tab: t.id })}
                  data-tour={`tab-${t.id}`}>
            {t.label}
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
