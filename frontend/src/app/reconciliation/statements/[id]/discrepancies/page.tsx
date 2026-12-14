"use client";
import { use } from "react";
import StatementReconDetailView from "@/components/reconciliation/StatementReconDetailView";

export default function StatementReconDiscrepanciesPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  return <StatementReconDetailView reconId={id} initialFilter="UNRESOLVED" />;
}
