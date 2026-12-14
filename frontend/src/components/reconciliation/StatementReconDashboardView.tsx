"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import DashboardLayout from "@/components/DashboardLayout";
import { useCompany } from "@/context/CompanyContext";
import {
  DashboardResponse,
  fetchStatementReconDashboard,
  ReconciliationType,
} from "@/lib/api/statement-reconciliation";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Clock,
  FileSpreadsheet,
  Filter,
  GitCompare,
  History,
  Plus,
  RefreshCw,
  Users,
} from "lucide-react";

interface Props {
  fixedType?: ReconciliationType;
  title?: string;
  subtitle?: string;
}

export default function StatementReconDashboardView({
  fixedType,
  title = "Counterparty Statement Reconciliation Centre",
  subtitle = "Compare supplier & customer statements transaction-by-transaction against SriLekh books.",
}: Props) {
  const { activeCompany } = useCompany();
  const activeCompanyId = activeCompany?.id;
  const [data, setData] = useState<DashboardResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [typeFilter, setTypeFilter] = useState<string>(fixedType || "");
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [fromDate, setFromDate] = useState<string>("");
  const [toDate, setToDate] = useState<string>("");
  const [unresolvedOnly, setUnresolvedOnly] = useState<boolean>(false);

  const load = useCallback(async () => {
    if (!activeCompanyId) return;
    setLoading(true);
    setError(null);
    try {
      const res = await fetchStatementReconDashboard(activeCompanyId, {
        type: fixedType || typeFilter,
        status: statusFilter,
        from_date: fromDate,
        to_date: toDate,
        unresolved_only: unresolvedOnly,
      });
      setData(res);
    } catch (err: any) {
      setError(err?.response?.data?.error || err?.message || "Failed to load statement reconciliations.");
    } finally {
      setLoading(false);
    }
  }, [activeCompanyId, fixedType, typeFilter, statusFilter, fromDate, toDate, unresolvedOnly]);

  useEffect(() => {
    load();
  }, [load]);

  const kpis = data?.kpis;
  const runs = data?.runs || [];

  return (
    <DashboardLayout>
      <div className="p-4 sm:p-6 max-w-7xl mx-auto space-y-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-border/60 pb-4">
          <div>
            <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-indigo-600 dark:text-indigo-400">
              <GitCompare className="w-4 h-4" />
              <span>SriLekh Reconciliation Centre</span>
            </div>
            <h1 className="text-2xl font-black text-foreground mt-1">{title}</h1>
            <p className="text-sm text-muted-foreground mt-0.5">{subtitle}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Link
              href="/reconciliation/statements"
              className={`px-3 py-2 rounded-xl text-xs font-semibold border transition ${
                !fixedType ? "bg-primary text-primary-foreground border-primary" : "bg-card border-border hover:bg-muted"
              }`}
            >
              All Runs
            </Link>
            <Link
              href="/reconciliation/statements/suppliers"
              className={`px-3 py-2 rounded-xl text-xs font-semibold border transition ${
                fixedType === "SUPPLIER" ? "bg-primary text-primary-foreground border-primary" : "bg-card border-border hover:bg-muted"
              }`}
            >
              Suppliers
            </Link>
            <Link
              href="/reconciliation/statements/customers"
              className={`px-3 py-2 rounded-xl text-xs font-semibold border transition ${
                fixedType === "CUSTOMER" ? "bg-primary text-primary-foreground border-primary" : "bg-card border-border hover:bg-muted"
              }`}
            >
              Customers
            </Link>
            <Link
              href="/reconciliation/statements/history"
              className="px-3 py-2 rounded-xl text-xs font-semibold border border-border bg-card hover:bg-muted flex items-center gap-1.5"
            >
              <History className="w-3.5 h-3.5" />
              <span>History</span>
            </Link>
            <Link
              href={`/reconciliation/statements/new${fixedType ? `?type=${fixedType}` : ""}`}
              className="px-4 py-2 rounded-xl text-xs font-bold bg-indigo-600 hover:bg-indigo-700 text-white shadow-sm flex items-center gap-1.5"
            >
              <Plus className="w-4 h-4" />
              <span>New Reconciliation</span>
            </Link>
          </div>
        </div>

        {/* Genuine KPI Grid */}
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3">
          <div className="bg-card border border-border/60 rounded-2xl p-4">
            <div className="text-[11px] font-bold uppercase text-muted-foreground">Total Runs</div>
            <div className="text-2xl font-black mt-1 font-mono">{kpis?.total_runs ?? 0}</div>
            <div className="text-xs text-muted-foreground mt-1">
              {kpis?.completed_runs ?? 0} completed · {kpis?.in_progress_runs ?? 0} in progress
            </div>
          </div>
          <div className="bg-card border border-border/60 rounded-2xl p-4">
            <div className="text-[11px] font-bold uppercase text-emerald-600 dark:text-emerald-400">Matched Groups</div>
            <div className="text-2xl font-black mt-1 font-mono text-emerald-600 dark:text-emerald-400">
              {kpis?.matched_transactions ?? 0}
            </div>
            <div className="text-xs text-muted-foreground mt-1">Verified &amp; suggested pairs</div>
          </div>
          <div className="bg-card border border-border/60 rounded-2xl p-4">
            <div className="text-[11px] font-bold uppercase text-amber-600 dark:text-amber-400">Unmatched Lines</div>
            <div className="text-2xl font-black mt-1 font-mono text-amber-600 dark:text-amber-400">
              {(kpis?.unmatched_external ?? 0) + (kpis?.unmatched_internal ?? 0)}
            </div>
            <div className="text-xs text-muted-foreground mt-1">
              Ext: {kpis?.unmatched_external ?? 0} · Int: {kpis?.unmatched_internal ?? 0}
            </div>
          </div>
          <div className="bg-card border border-border/60 rounded-2xl p-4">
            <div className="text-[11px] font-bold uppercase text-orange-600 dark:text-orange-400">Amount Mismatches</div>
            <div className="text-2xl font-black mt-1 font-mono text-orange-600 dark:text-orange-400">
              {kpis?.amount_mismatches ?? 0}
            </div>
            <div className="text-xs text-muted-foreground mt-1">
              {kpis?.unresolved_differences ?? 0} open discrepancies
            </div>
          </div>
          <div className="bg-card border border-rose-500/30 rounded-2xl p-4 col-span-2 sm:col-span-1">
            <div className="text-[11px] font-bold uppercase text-rose-600 dark:text-rose-400">Total Unresolved</div>
            <div className="text-2xl font-black mt-1 font-mono text-rose-600 dark:text-rose-400">
              ₹{Number(kpis?.total_unresolved_amount || 0).toLocaleString("en-IN", { minimumFractionDigits: 2 })}
            </div>
            <div className="text-xs text-muted-foreground mt-1">Across filtered runs</div>
          </div>
        </div>

        {/* Filters */}
        <div className="bg-card border border-border/60 rounded-2xl p-4 flex flex-wrap items-center gap-3">
          <div className="flex items-center gap-1.5 text-xs font-bold text-muted-foreground">
            <Filter className="w-3.5 h-3.5" />
            <span>Filters:</span>
          </div>
          {!fixedType && (
            <select
              value={typeFilter}
              onChange={(e) => setTypeFilter(e.target.value)}
              className="px-3 py-1.5 rounded-lg border border-border bg-background text-xs"
            >
              <option value="">All Types</option>
              <option value="SUPPLIER">Supplier Statements</option>
              <option value="CUSTOMER">Customer Statements</option>
            </select>
          )}
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="px-3 py-1.5 rounded-lg border border-border bg-background text-xs"
          >
            <option value="">All Statuses</option>
            <option value="DRAFT">Draft</option>
            <option value="AWAITING_REVIEW">Awaiting Review</option>
            <option value="MATCHES_GENERATED">Matches Generated</option>
            <option value="UNDER_REVIEW">Under Review</option>
            <option value="FINALIZED">Finalized</option>
          </select>
          <input
            type="date"
            value={fromDate}
            onChange={(e) => setFromDate(e.target.value)}
            className="px-2.5 py-1.5 rounded-lg border border-border bg-background text-xs"
            aria-label="From Date"
          />
          <input
            type="date"
            value={toDate}
            onChange={(e) => setToDate(e.target.value)}
            className="px-2.5 py-1.5 rounded-lg border border-border bg-background text-xs"
            aria-label="To Date"
          />
          <label className="flex items-center gap-1.5 text-xs cursor-pointer">
            <input
              type="checkbox"
              checked={unresolvedOnly}
              onChange={(e) => setUnresolvedOnly(e.target.checked)}
              className="rounded"
            />
            <span>Unresolved Only</span>
          </label>
          <button
            type="button"
            onClick={load}
            className="ml-auto px-3 py-1.5 rounded-lg border border-border bg-muted hover:bg-muted/80 text-xs font-semibold flex items-center gap-1.5"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            <span>Refresh</span>
          </button>
        </div>

        {/* Runs Table */}
        <div className="bg-card border border-border/60 rounded-2xl overflow-hidden">
          {loading ? (
            <div className="p-12 text-center text-sm text-muted-foreground">Loading reconciliation runs...</div>
          ) : error ? (
            <div className="p-8 text-center text-sm text-rose-500 flex items-center justify-center gap-2">
              <AlertTriangle className="w-4 h-4" />
              <span>{error}</span>
            </div>
          ) : runs.length === 0 ? (
            <div className="p-12 text-center space-y-3">
              <FileSpreadsheet className="w-10 h-10 mx-auto text-muted-foreground/60" />
              <div className="text-base font-bold">No Counterparty Reconciliations Yet</div>
              <p className="text-xs text-muted-foreground max-w-md mx-auto">
                Upload a supplier or customer statement (PDF, XLSX, or CSV) to match transactions line-by-line against SriLekh books.
              </p>
              <Link
                href={`/reconciliation/statements/new${fixedType ? `?type=${fixedType}` : ""}`}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl text-xs font-bold bg-indigo-600 text-white hover:bg-indigo-700"
              >
                <Plus className="w-4 h-4" />
                <span>Start First Reconciliation</span>
              </Link>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead className="bg-muted/50 border-b border-border text-muted-foreground uppercase">
                  <tr>
                    <th className="text-left px-4 py-3">Party</th>
                    <th className="text-left px-4 py-3">Type</th>
                    <th className="text-left px-4 py-3">Period</th>
                    <th className="text-right px-4 py-3">External Closing</th>
                    <th className="text-right px-4 py-3">Internal Closing</th>
                    <th className="text-right px-4 py-3">Unresolved</th>
                    <th className="text-left px-4 py-3">Status</th>
                    <th className="text-right px-4 py-3">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/50">
                  {runs.map((r) => (
                    <tr key={r.id} className="hover:bg-muted/30 transition-colors">
                      <td className="px-4 py-3 font-semibold">
                        <div className="flex items-center gap-2">
                          <Users className="w-3.5 h-3.5 text-muted-foreground" />
                          <span>{r.party_name}</span>
                          <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-muted">v{r.version}</span>
                        </div>
                        {r.party_gstin && <div className="text-[11px] text-muted-foreground font-mono mt-0.5">{r.party_gstin}</div>}
                      </td>
                      <td className="px-4 py-3">
                        <span
                          className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                            r.reconciliation_type === "SUPPLIER"
                              ? "bg-amber-500/15 text-amber-600 dark:text-amber-400"
                              : "bg-blue-500/15 text-blue-600 dark:text-blue-400"
                          }`}
                        >
                          {r.reconciliation_type}
                        </span>
                      </td>
                      <td className="px-4 py-3 font-mono">
                        {r.period_start} → {r.period_end}
                      </td>
                      <td className="px-4 py-3 text-right font-mono">
                        ₹{Number(r.external_closing_balance).toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                      </td>
                      <td className="px-4 py-3 text-right font-mono">
                        ₹{Number(r.internal_closing_balance).toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                      </td>
                      <td className="px-4 py-3 text-right font-mono font-bold text-rose-600 dark:text-rose-400">
                        ₹{Number(r.unresolved_difference).toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                      </td>
                      <td className="px-4 py-3">
                        <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold bg-muted">
                          {r.status === "FINALIZED" ? (
                            <CheckCircle2 className="w-3 h-3 text-emerald-500" />
                          ) : (
                            <Clock className="w-3 h-3 text-amber-500" />
                          )}
                          {r.status}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-right">
                        <Link
                          href={`/reconciliation/statements/${r.id}`}
                          className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-primary/10 text-primary hover:bg-primary/20 font-semibold"
                        >
                          <span>Review</span>
                          <ArrowRight className="w-3.5 h-3.5" />
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </DashboardLayout>
  );
}
