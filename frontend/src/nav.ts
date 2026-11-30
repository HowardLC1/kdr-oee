export const NAV_ITEMS = [
  { path: "/overview", label: "Обзор цеха", icon: "grid", access: ["overview"] },
  { path: "/shift", label: "Разбор смены", icon: "shift", access: ["shift:read"] },
  { path: "/live", label: "Живая смена", icon: "live", access: ["live:control"] },
  { path: "/dispatch", label: "Диспетчерская", icon: "dispatch", access: ["dispatch:read"] },
  { path: "/analytics", label: "Аналитика цеха", icon: "chart", access: ["losses:read", "plan:read", "repairs:read", "compare:read"] },
  { path: "/warehouse", label: "Склад сырья", icon: "box", access: ["materials:read"] },
  { path: "/tooling", label: "Формы и ОТК", icon: "tool", access: ["tooling:read"] },
  { path: "/import", label: "Загрузка данных", icon: "upload", access: ["import"] },
  { path: "/audit", label: "Журнал действий", icon: "audit", access: ["audit"] },
  { path: "/pilot", label: "Пилот в Raduga KDR", icon: "pilot", access: ["pilot"] },
] as const;

export const ROLE_HOME: Record<string, string> = {
  director: "/overview", master: "/shift", operator: "/live", planner: "/analytics",
  warehouse: "/warehouse", mechanic: "/analytics", technologist: "/tooling", quality: "/tooling",
};
