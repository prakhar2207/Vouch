"use client";
import StatementReconDashboardView from "@/components/reconciliation/StatementReconDashboardView";

export default function SupplierStatementsPage() {
  return (
    <StatementReconDashboardView
      fixedType="SUPPLIER"
      title="Supplier Statement Reconciliation"
      subtitle="Reconcile supplier account statements against SriLekh purchase bills, payments, and debit/credit notes."
    />
  );
}
