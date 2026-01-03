import { createBrowserRouter } from "react-router-dom";
import DashboardPage from "./pages/DashboardPage";
import DevicesPage from './pages/DevicesPage';
import PoliciesPage from './pages/PoliciesPage';
import ReportsPage from './pages/ReportsPage';
import RunsPage from './pages/RunsPage';

export const router = createBrowserRouter([
    { path: '/', element: <DashboardPage /> },
    { path: '/devices', element: <DevicesPage /> },
    { path: '/policies', element: <PoliciesPage /> },
    { path: '/reports', element: <ReportsPage /> },
    { path: '/runs', element: <RunsPage /> },
    
]);