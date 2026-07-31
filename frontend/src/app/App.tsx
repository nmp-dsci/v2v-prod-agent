import { Navigate, Route, Routes } from "react-router-dom";
import { Sidebar } from "@/app/Sidebar";
import { ActionMatrixPage } from "@/pages/ActionMatrixPage";
import { AuditPage } from "@/pages/AuditPage";
import { BankPage } from "@/pages/BankPage";
import { KbPage } from "@/pages/KbPage";
import { OverviewPage } from "@/pages/OverviewPage";
import { SimulatorPage } from "@/pages/SimulatorPage";
import { TranscriptsPage } from "@/pages/TranscriptsPage";

export default function App() {
  return (
    // Sidebar collapses to a full-width strip below `md` (tablet portrait and
    // narrower) so the content pane keeps a usable width for tables.
    <div className="min-h-screen md:grid md:h-screen md:grid-cols-[212px_minmax(0,1fr)]">
      <Sidebar />
      <main className="min-w-0 overflow-y-auto p-4 md:p-6">
        <Routes>
          <Route path="/" element={<OverviewPage />} />
          <Route path="/bank" element={<BankPage />} />
          <Route path="/transcripts" element={<TranscriptsPage />} />
          <Route path="/kb" element={<KbPage />} />
          <Route path="/tools" element={<ActionMatrixPage />} />
          <Route path="/simulator" element={<SimulatorPage />} />
          <Route path="/audit" element={<AuditPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
    </div>
  );
}
