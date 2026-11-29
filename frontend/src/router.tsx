import { createBrowserRouter, Navigate } from "react-router-dom";
import { AppLayout } from "./components/AppLayout";
import { ShiftReviewPage } from "./pages/ShiftReviewPage";
import { LiveShiftPage } from "./pages/LiveShiftPage";
import { ShopAnalyticsPage } from "./pages/ShopAnalyticsPage";
import { DataImportPage } from "./pages/DataImportPage";
import { PilotPage } from "./pages/PilotPage";

export const router = createBrowserRouter([
  {
    element: <AppLayout />,
    children: [
      { index: true, element: <Navigate to="/shift/TPA-01/S01" replace /> },
      { path: "shift", element: <Navigate to="/shift/TPA-01/S01" replace /> },
      { path: "shift/:machineId/:shiftId", element: <ShiftReviewPage /> },
      { path: "live", element: <LiveShiftPage /> },
      { path: "analytics", element: <ShopAnalyticsPage /> },
      { path: "import", element: <DataImportPage /> },
      { path: "pilot", element: <PilotPage /> },
      { path: "*", element: <Navigate to="/" replace /> },
    ],
  },
]);
