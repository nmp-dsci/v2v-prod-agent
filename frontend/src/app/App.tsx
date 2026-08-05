import { Navigate, Route, Routes } from "react-router-dom";
import { Sidebar } from "@/app/Sidebar";
import { ActionMatrixPage } from "@/pages/ActionMatrixPage";
import { ArchitecturePage } from "@/pages/ArchitecturePage";
import { AuditPage } from "@/pages/AuditPage";
import { BankPage } from "@/pages/BankPage";
import { CallPage } from "@/pages/CallPage";
import { KbPage } from "@/pages/KbPage";
import { MonitoringPage } from "@/pages/MonitoringPage";
import { OverviewPage } from "@/pages/OverviewPage";
import { RedTeamPage } from "@/pages/RedTeamPage";
import { RunsPage } from "@/pages/RunsPage";
import { SimulatorPage } from "@/pages/SimulatorPage";
import { TranscriptsPage } from "@/pages/TranscriptsPage";
import { XRayPage } from "@/pages/XRayPage";

export default function App() {
  return (
    // Sidebar collapses to a full-width strip below `md` (tablet portrait and
    // narrower) so the content pane keeps a usable width for tables.
    <div className="min-h-screen md:grid md:h-screen md:grid-cols-[212px_minmax(0,1fr)]">
      <Sidebar />
      <main className="min-w-0 overflow-y-auto p-4 md:p-6">
        <Routes>
          <Route path="/" element={<OverviewPage />} />
          <Route path="/call" element={<CallPage />} />
          <Route path="/xray" element={<XRayPage />} />
          <Route path="/runs" element={<RunsPage />} />
          <Route path="/redteam" element={<RedTeamPage />} />
          <Route path="/architecture" element={<ArchitecturePage />} />
          <Route path="/bank" element={<BankPage />} />
          <Route path="/transcripts" element={<TranscriptsPage />} />
          <Route path="/kb" element={<KbPage />} />
          <Route path="/tools" element={<ActionMatrixPage />} />
          <Route path="/simulator" element={<SimulatorPage />} />
          <Route path="/audit" element={<AuditPage />} />
          <Route path="/monitoring" element={<MonitoringPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
    </div>
  );
}
