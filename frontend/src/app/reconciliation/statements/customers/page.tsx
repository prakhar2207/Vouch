"use client";
import StatementReconDashboardView from "@/components/reconciliation/StatementReconDashboardView";

export default function CustomerStatementsPage() {
  return (
    <StatementReconDashboardView
      fixedType="CUSTOMER"
      title="Customer Statement Reconciliation"
      subtitle="Reconcile customer account statements against SriLekh sales invoices, receipts, TDS deductions, and credit notes."
    />
  );
}
