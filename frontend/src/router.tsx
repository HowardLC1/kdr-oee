import { createBrowserRouter, Navigate } from "react-router-dom";
import { AppLayout } from "./components/AppLayout";

export const router = createBrowserRouter([
  {
    element: <AppLayout />,
    children: [
      { index: true, element: null },
      { path: "overview", lazy: async () => ({ Component: (await import("./pages/OverviewPage")).OverviewPage }) },
      { path: "shift", lazy: async () => ({ Component: (await import("./pages/ShiftReviewPage")).ShiftIndex }) },
      { path: "shift/:machineId/:shiftId", lazy: async () => ({ Component: (await import("./pages/ShiftReviewPage")).ShiftReviewPage }) },
      { path: "live", lazy: async () => ({ Component: (await import("./pages/LiveShiftPage")).LiveShiftPage }) },
      { path: "dispatch", lazy: async () => ({ Component: (await import("./pages/DispatchPage")).DispatchPage }) },
      { path: "analytics", lazy: async () => ({ Component: (await import("./pages/ShopAnalyticsPage")).ShopAnalyticsPage }) },
      { path: "warehouse", lazy: async () => ({ Component: (await import("./pages/WarehousePage")).WarehousePage }) },
      { path: "tooling", lazy: async () => ({ Component: (await import("./pages/ToolingPage")).ToolingPage }) },
      { path: "import", lazy: async () => ({ Component: (await import("./pages/DataImportPage")).DataImportPage }) },
      { path: "audit", lazy: async () => ({ Component: (await import("./pages/AuditPage")).AuditPage }) },
      { path: "pilot", lazy: async () => ({ Component: (await import("./pages/PilotPage")).PilotPage }) },
      { path: "*", element: <Navigate to="/" replace /> },
    ],
  },
]);
