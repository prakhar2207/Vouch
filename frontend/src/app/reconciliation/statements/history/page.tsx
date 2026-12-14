"use client";
import StatementReconDashboardView from "@/components/reconciliation/StatementReconDashboardView";

export default function ReconciliationHistoryPage() {
  return (
    <StatementReconDashboardView
      title="Reconciliation Runs & Audit History"
      subtitle="Inspect historical versioned reconciliations, finalized reports, and unresolved differences across periods."
    />
  );
}
