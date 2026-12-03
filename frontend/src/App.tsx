import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { useAuth } from "./auth/AuthContext";
import { Layout } from "./components/Layout";
import { Loading } from "./components/ui";
import { AnalysisLayout } from "./pages/AnalysisLayout";
import { AnalysisOverviewPage } from "./pages/AnalysisOverviewPage";
import { AuditPage } from "./pages/AuditPage";
import { CompaniesPage } from "./pages/CompaniesPage";
import { CompanyPage } from "./pages/CompanyPage";
import { DashboardPage } from "./pages/DashboardPage";
import { ExplanationsPage } from "./pages/ExplanationsPage";
import { LoginPage } from "./pages/LoginPage";
import { NotFoundPage } from "./pages/NotFoundPage";
import { ScenarioLabPage } from "./pages/ScenarioLabPage";
import { StressPage } from "./pages/StressPage";
import { TracePage } from "./pages/TracePage";

function RequireAuth({ children }: { children: React.ReactNode }) {
  const { status } = useAuth();
  const location = useLocation();
  if (status === "loading") return <Loading label="Restoring your session" />;
  if (status === "anonymous") return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  return <>{children}</>;
}

export function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route
        element={
          <RequireAuth>
            <Layout />
          </RequireAuth>
        }
      >
        <Route index element={<DashboardPage />} />
        <Route path="companies" element={<CompaniesPage />} />
        <Route path="companies/:companyId" element={<CompanyPage />} />
        <Route path="analyses/:analysisId" element={<AnalysisLayout />}>
          <Route index element={<AnalysisOverviewPage />} />
          <Route path="explanations" element={<ExplanationsPage />} />
          <Route path="scenarios" element={<ScenarioLabPage />} />
          <Route path="stress" element={<StressPage />} />
          <Route path="trace" element={<TracePage />} />
        </Route>
        <Route path="audit" element={<AuditPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}
