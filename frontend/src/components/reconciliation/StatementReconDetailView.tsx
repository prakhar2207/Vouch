"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import DashboardLayout from "@/components/DashboardLayout";
import { useCompany } from "@/context/CompanyContext";
import {
  bulkConfirmMatches,
  createManualMatch,
  decideStatementMatch,
  downloadReconExport,
  fetchClarificationReport,
  fetchStatementReconciliationDetail,
  finalizeReconciliation,
  reopenReconciliation,
  resolveDiscrepancy,
  runStatementMatching,
} from "@/lib/api/statement-reconciliation";
import {
  AlertTriangle,
  ArrowLeft,
  Check,
  CheckCircle2,
  Copy,
  Download,
  FileText,
  GitCompare,
  Lock,
  Mail,
  RefreshCw,
  RotateCcw,
  X,
} from "lucide-react";

type ReviewFilter =
  | "ALL"
  | "MATCHED"
  | "EXACT"
  | "SUGGESTED"
  | "UNMATCHED_EXTERNAL"
  | "UNMATCHED_INTERNAL"
  | "AMOUNT_MISMATCH"
  | "DATE_MISMATCH"
  | "DUPLICATES"
  | "PARTIAL"
  | "CREDIT_NOTE"
  | "DEBIT_NOTE"
  | "GST_TDS"
  | "UNRESOLVED";

interface Props {
  reconId: string;
  initialFilter?: ReviewFilter;
}

export default function StatementReconDetailView({ reconId, initialFilter = "ALL" }: Props) {
  const router = useRouter();
  const { activeCompany } = useCompany();
  const activeCompanyId = activeCompany?.id;
  const [detail, setDetail] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<ReviewFilter>(initialFilter);

  const [selectedExtIds, setSelectedExtIds] = useState<string[]>([]);
  const [selectedIntIds, setSelectedIntIds] = useState<string[]>([]);
  const [clarification, setClarification] = useState<any>(null);

  const load = useCallback(async () => {
    if (!activeCompanyId || !reconId) return;
    setLoading(true);
    setError(null);
    try {
      const res = await fetchStatementReconciliationDetail(activeCompanyId, reconId);
      setDetail(res);
    } catch (err: any) {
      setError(err?.response?.data?.error || err?.message || "Failed to load reconciliation detail.");
    } finally {
      setLoading(false);
    }
  }, [activeCompanyId, reconId]);

  useEffect(() => {
    load();
  }, [load]);

  const matchedExtSet = useMemo(() => {
    const s = new Set<string>();
    (detail?.matches || []).forEach((m: any) => {
      if (m.confirmation_status !== "REJECTED") {
        (m.external_lines || []).forEach((l: any) => s.add(l.id));
      }
    });
    return s;
  }, [detail]);

  const matchedIntSet = useMemo(() => {
    const s = new Set<string>();
    (detail?.matches || []).forEach((m: any) => {
      if (m.confirmation_status !== "REJECTED") {
        (m.internal_lines || []).forEach((l: any) => s.add(l.id));
      }
    });
    return s;
  }, [detail]);

  const unmatchedExternal = useMemo(
    () => (detail?.external_lines || []).filter((e: any) => !e.is_excluded && !matchedExtSet.has(e.id)),
    [detail, matchedExtSet]
  );

  const unmatchedInternal = useMemo(
    () => (detail?.internal_lines || []).filter((i: any) => !matchedIntSet.has(i.id)),
    [detail, matchedIntSet]
  );

  const filteredMatches = useMemo(() => {
    const all = detail?.matches || [];
    if (filter === "ALL" || filter === "MATCHED") return all;
    if (filter === "EXACT") return all.filter((m: any) => m.confidence_category === "EXACT");
    if (filter === "SUGGESTED") return all.filter((m: any) => m.confirmation_status === "SUGGESTED");
    if (filter === "PARTIAL") return all.filter((m: any) => m.match_type === "PARTIAL");
    return all;
  }, [detail, filter]);

  const filteredDiscrepancies = useMemo(() => {
    const all = detail?.discrepancies || [];
    if (filter === "ALL") return all;
    if (filter === "UNRESOLVED") return all.filter((d: any) => d.status === "OPEN" || d.status === "DISPUTED");
    if (filter === "AMOUNT_MISMATCH") return all.filter((d: any) => d.discrepancy_type === "AMOUNT_MISMATCH");
    if (filter === "DATE_MISMATCH") return all.filter((d: any) => d.discrepancy_type === "DATE_MISMATCH");
    if (filter === "DUPLICATES") return all.filter((d: any) => d.discrepancy_type.includes("DUPLICATE"));
    if (filter === "CREDIT_NOTE") return all.filter((d: any) => d.discrepancy_type === "CREDIT_NOTE_MISSING");
    if (filter === "DEBIT_NOTE") return all.filter((d: any) => d.discrepancy_type === "DEBIT_NOTE_MISSING");
    if (filter === "GST_TDS") return all.filter((d: any) => d.discrepancy_type === "GST_DIFFERENCE" || d.discrepancy_type === "TDS_DIFFERENCE");
    return all;
  }, [detail, filter]);

  const runAction = async (fn: () => Promise<any>) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
      await load();
    } catch (err: any) {
      setError(err?.response?.data?.error || err?.message || "Action failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleBulkConfirm = async () => {
    if (!activeCompanyId) return;
    setBusy(true);
    try {
      const preview = await bulkConfirmMatches(activeCompanyId, reconId, true);
      if (preview.eligible_count === 0) {
        setError("No eligible Exact/High-confidence unconfirmed matches available for bulk confirmation.");
        setBusy(false);
        return;
      }
      if (
        window.confirm(
          `Confirm ${preview.eligible_count} high-confidence matches totaling ₹${Number(preview.eligible_total).toLocaleString("en-IN")}? (Ambiguous matches are excluded.)`
        )
      ) {
        await bulkConfirmMatches(activeCompanyId, reconId, false);
        await load();
      }
    } catch (err: any) {
      setError(err?.response?.data?.error || err?.message || "Bulk confirm failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleManualMatch = async () => {
    if (!activeCompanyId || !selectedExtIds.length || !selectedIntIds.length) return;
    await runAction(async () => {
      await createManualMatch(activeCompanyId, reconId, selectedExtIds, selectedIntIds);
      setSelectedExtIds([]);
      setSelectedIntIds([]);
    });
  };

  const handleFinalize = async () => {
    if (!activeCompanyId) return;
    const openCount = Number(detail?.summary_metrics?.open_discrepancies_count || 0);
    if (openCount > 0) {
      if (!window.confirm(`${openCount} open discrepancies remain. Finalize as Partially Reconciled?`)) return;
      await runAction(() => finalizeReconciliation(activeCompanyId, reconId, true));
    } else {
      await runAction(() => finalizeReconciliation(activeCompanyId, reconId, false));
    }
  };

  const handleReopen = async () => {
    if (!activeCompanyId) return;
    setBusy(true);
    try {
      const newRun = await reopenReconciliation(activeCompanyId, reconId);
      router.push(`/reconciliation/statements/${newRun.id}`);
    } catch (err: any) {
      setError(err?.response?.data?.error || err?.message || "Reopen failed.");
      setBusy(false);
    }
  };

  const openClarification = async () => {
    if (!activeCompanyId) return;
    try {
      const rep = await fetchClarificationReport(activeCompanyId, reconId);
      setClarification(rep);
    } catch (err: any) {
      setError(err?.response?.data?.error || err?.message || "Failed to load clarification report.");
    }
  };

  if (loading && !detail) {
    return (
      <DashboardLayout>
        <div className="p-12 text-center text-sm text-muted-foreground">Loading reconciliation workspace...</div>
      </DashboardLayout>
    );
  }

  const sm = detail?.summary_metrics || {};
  const isFinalized = detail?.status === "FINALIZED";

  return (
    <DashboardLayout>
      <div className="p-4 sm:p-6 max-w-7xl mx-auto space-y-5">
        {/* Top Bar */}
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4 border-b border-border/60 pb-4">
          <div>
            <Link href="/reconciliation/statements" className="text-xs text-muted-foreground hover:text-foreground inline-flex items-center gap-1 mb-1">
              <ArrowLeft className="w-3.5 h-3.5" />
              <span>Reconciliation Centre</span>
            </Link>
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-xl sm:text-2xl font-black">{detail?.party_name}</h1>
              <span className="text-xs font-mono px-2 py-0.5 rounded bg-muted">v{detail?.version}</span>
              <span className="text-xs font-bold px-2.5 py-0.5 rounded-full bg-indigo-500/15 text-indigo-600 dark:text-indigo-400">
                {detail?.reconciliation_type}
              </span>
              <span className="text-xs font-bold px-2.5 py-0.5 rounded-full bg-muted">{detail?.status}</span>
            </div>
            <div className="text-xs text-muted-foreground mt-1 font-mono">
              Period: {detail?.period_start} → {detail?.period_end} · GSTIN: {detail?.party_gstin || "N/A"}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {!isFinalized && (
              <>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => activeCompanyId && runAction(() => runStatementMatching(activeCompanyId, reconId))}
                  className="px-3 py-2 rounded-xl border border-border bg-card hover:bg-muted text-xs font-semibold inline-flex items-center gap-1.5"
                >
                  <RefreshCw className="w-3.5 h-3.5" />
                  <span>Re-run Matching</span>
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={handleBulkConfirm}
                  className="px-3 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold inline-flex items-center gap-1.5"
                >
                  <CheckCircle2 className="w-3.5 h-3.5" />
                  <span>Bulk Confirm Exact/High</span>
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={handleFinalize}
                  className="px-3 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-bold inline-flex items-center gap-1.5"
                >
                  <Lock className="w-3.5 h-3.5" />
                  <span>Finalize</span>
                </button>
              </>
            )}
            {isFinalized && (
              <button
                type="button"
                disabled={busy}
                onClick={handleReopen}
                className="px-3 py-2 rounded-xl bg-amber-600 hover:bg-amber-700 text-white text-xs font-bold inline-flex items-center gap-1.5"
              >
                <RotateCcw className="w-3.5 h-3.5" />
                <span>Reopen as v{(detail?.version || 1) + 1}</span>
              </button>
            )}
            <button
              type="button"
              onClick={() => activeCompanyId && downloadReconExport(activeCompanyId, reconId, "excel")}
              className="px-3 py-2 rounded-xl border border-border bg-card hover:bg-muted text-xs font-semibold inline-flex items-center gap-1.5"
            >
              <Download className="w-3.5 h-3.5" />
              <span>Excel</span>
            </button>
            <button
              type="button"
              onClick={() => activeCompanyId && downloadReconExport(activeCompanyId, reconId, "pdf")}
              className="px-3 py-2 rounded-xl border border-border bg-card hover:bg-muted text-xs font-semibold inline-flex items-center gap-1.5"
            >
              <FileText className="w-3.5 h-3.5" />
              <span>PDF</span>
            </button>
            <button
              type="button"
              onClick={openClarification}
              className="px-3 py-2 rounded-xl border border-border bg-card hover:bg-muted text-xs font-semibold inline-flex items-center gap-1.5"
            >
              <Mail className="w-3.5 h-3.5" />
              <span>Clarification</span>
            </button>
          </div>
        </div>

        {error && (
          <div className="bg-rose-500/10 border border-rose-500/30 text-rose-600 dark:text-rose-400 rounded-xl p-3 text-xs flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        {(detail?.balance_warnings || []).length > 0 && (
          <div className="bg-amber-500/10 border border-amber-500/30 text-amber-700 dark:text-amber-300 rounded-xl p-3 text-xs space-y-1">
            {detail.balance_warnings.map((w: string, i: number) => (
              <div key={i}>• {w}</div>
            ))}
          </div>
        )}

        {/* Summary Cards */}
        <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-6 gap-3 text-xs">
          <div className="bg-card border border-border/60 rounded-xl p-3">
            <div className="text-muted-foreground uppercase text-[10px] font-bold">Ext Closing</div>
            <div className="text-base font-black font-mono mt-0.5">₹{Number(detail?.external_closing_balance || 0).toLocaleString("en-IN", { minimumFractionDigits: 2 })}</div>
          </div>
          <div className="bg-card border border-border/60 rounded-xl p-3">
            <div className="text-muted-foreground uppercase text-[10px] font-bold">SriLekh Closing</div>
            <div className="text-base font-black font-mono mt-0.5">₹{Number(detail?.internal_closing_balance || 0).toLocaleString("en-IN", { minimumFractionDigits: 2 })}</div>
          </div>
          <div className="bg-card border border-border/60 rounded-xl p-3">
            <div className="text-muted-foreground uppercase text-[10px] font-bold">Closing Diff</div>
            <div className="text-base font-black font-mono mt-0.5">₹{Number(sm.closing_balance_difference || 0).toLocaleString("en-IN", { minimumFractionDigits: 2 })}</div>
          </div>
          <div className="bg-card border border-border/60 rounded-xl p-3">
            <div className="text-emerald-600 uppercase text-[10px] font-bold">Matched Groups</div>
            <div className="text-base font-black font-mono text-emerald-600 mt-0.5">{sm.matched_groups || 0} ({sm.confirmed_groups || 0} confirmed)</div>
          </div>
          <div className="bg-card border border-border/60 rounded-xl p-3">
            <div className="text-amber-600 uppercase text-[10px] font-bold">Unmatched (Ext/Int)</div>
            <div className="text-base font-black font-mono text-amber-600 mt-0.5">{sm.unmatched_external_count || 0} / {sm.unmatched_internal_count || 0}</div>
          </div>
          <div className="bg-card border border-rose-500/30 rounded-xl p-3">
            <div className="text-rose-600 uppercase text-[10px] font-bold">Unresolved Amt</div>
            <div className="text-base font-black font-mono text-rose-600 mt-0.5">₹{Number(detail?.unresolved_difference || 0).toLocaleString("en-IN", { minimumFractionDigits: 2 })}</div>
          </div>
        </div>

        {/* Filter Pills */}
        <div className="flex flex-wrap gap-1.5 text-xs">
          {(
            [
              ["ALL", "All"],
              ["MATCHED", "Matched"],
              ["EXACT", "Exact"],
              ["SUGGESTED", "Suggested"],
              ["UNMATCHED_EXTERNAL", `Unmatched External (${unmatchedExternal.length})`],
              ["UNMATCHED_INTERNAL", `Unmatched Internal (${unmatchedInternal.length})`],
              ["AMOUNT_MISMATCH", "Amount Mismatch"],
              ["DATE_MISMATCH", "Date Mismatch"],
              ["DUPLICATES", "Duplicates"],
              ["PARTIAL", "Partial"],
              ["CREDIT_NOTE", "Credit Notes"],
              ["DEBIT_NOTE", "Debit Notes"],
              ["GST_TDS", "GST / TDS"],
              ["UNRESOLVED", "Unresolved"],
            ] as [ReviewFilter, string][]
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              onClick={() => setFilter(key)}
              className={`px-2.5 py-1 rounded-lg border font-semibold transition ${
                filter === key ? "bg-primary text-primary-foreground border-primary" : "bg-card border-border hover:bg-muted"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        {/* Side-by-Side Unmatched Manual Matcher */}
        {(filter === "ALL" || filter === "UNMATCHED_EXTERNAL" || filter === "UNMATCHED_INTERNAL") &&
          (unmatchedExternal.length > 0 || unmatchedInternal.length > 0) && (
            <div className="bg-card border border-border/60 rounded-2xl p-4 space-y-3">
              <div className="flex items-center justify-between">
                <div className="text-sm font-bold flex items-center gap-2">
                  <GitCompare className="w-4 h-4 text-indigo-500" />
                  <span>Side-by-Side Unmatched Entries (External Statement | SriLekh Internal Books)</span>
                </div>
                {!isFinalized && selectedExtIds.length > 0 && selectedIntIds.length > 0 && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={handleManualMatch}
                    className="px-3 py-1.5 rounded-xl bg-indigo-600 text-white text-xs font-bold"
                  >
                    Match Selected ({selectedExtIds.length} ↔ {selectedIntIds.length})
                  </button>
                )}
              </div>

              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                {filter !== "UNMATCHED_INTERNAL" && (
                  <div className="border border-border/60 rounded-xl overflow-hidden">
                    <div className="bg-muted/50 px-3 py-2 text-xs font-bold uppercase">External Counterparty Statement ({unmatchedExternal.length})</div>
                    <div className="max-h-72 overflow-y-auto divide-y divide-border/50 text-xs">
                      {unmatchedExternal.map((e: any) => (
                        <label key={e.id} className="flex items-center gap-2 px-3 py-2 hover:bg-muted/30 cursor-pointer">
                          <input
                            type="checkbox"
                            checked={selectedExtIds.includes(e.id)}
                            onChange={(ev) =>
                              setSelectedExtIds((prev) => (ev.target.checked ? [...prev, e.id] : prev.filter((x) => x !== e.id)))
                            }
                          />
                          <div className="flex-1 min-w-0">
                            <div className="font-semibold truncate">{e.external_reference || `Row #${e.row_number}`} · {e.transaction_date || "-"}</div>
                            <div className="text-[11px] text-muted-foreground truncate">{e.description}</div>
                          </div>
                          <div className="font-mono font-bold">₹{Number(e.canonical_signed_amount).toLocaleString("en-IN", { minimumFractionDigits: 2 })}</div>
                        </label>
                      ))}
                    </div>
                  </div>
                )}

                {filter !== "UNMATCHED_EXTERNAL" && (
                  <div className="border border-border/60 rounded-xl overflow-hidden">
                    <div className="bg-muted/50 px-3 py-2 text-xs font-bold uppercase">SriLekh Internal Books ({unmatchedInternal.length})</div>
                    <div className="max-h-72 overflow-y-auto divide-y divide-border/50 text-xs">
                      {unmatchedInternal.map((i: any) => (
                        <label key={i.id} className="flex items-center gap-2 px-3 py-2 hover:bg-muted/30 cursor-pointer">
                          <input
                            type="checkbox"
                            checked={selectedIntIds.includes(i.id)}
                            onChange={(ev) =>
                              setSelectedIntIds((prev) => (ev.target.checked ? [...prev, i.id] : prev.filter((x) => x !== i.id)))
                            }
                          />
                          <div className="flex-1 min-w-0">
                            <div className="font-semibold truncate">{i.voucher_number} {i.external_invoice_number ? `(${i.external_invoice_number})` : ""} · {i.transaction_date}</div>
                            <div className="text-[11px] text-muted-foreground truncate">{i.voucher_type} · {i.narration}</div>
                          </div>
                          <div className="font-mono font-bold">₹{Number(i.canonical_signed_amount).toLocaleString("en-IN", { minimumFractionDigits: 2 })}</div>
                        </label>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            </div>
          )}

        {/* Matches List */}
        {filter !== "UNMATCHED_EXTERNAL" && filter !== "UNMATCHED_INTERNAL" && (
          <div className="bg-card border border-border/60 rounded-2xl overflow-hidden">
            <div className="px-4 py-3 bg-muted/40 border-b border-border text-xs font-bold uppercase">
              Matched &amp; Suggested Pairs ({filteredMatches.length})
            </div>
            <div className="divide-y divide-border/50">
              {filteredMatches.map((m: any) => (
                <div key={m.id} className="p-4 text-xs space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="px-2 py-0.5 rounded bg-indigo-500/15 text-indigo-600 dark:text-indigo-400 font-bold text-[10px]">{m.match_type}</span>
                      <span className="px-2 py-0.5 rounded bg-muted font-mono text-[10px]">{m.confidence_category} ({m.match_score})</span>
                      <span className={`px-2 py-0.5 rounded font-bold text-[10px] ${m.confirmation_status === "CONFIRMED" ? "bg-emerald-500/15 text-emerald-600" : "bg-amber-500/15 text-amber-600"}`}>
                        {m.confirmation_status}
                      </span>
                    </div>
                    {!isFinalized && (
                      <div className="flex items-center gap-1.5">
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => activeCompanyId && runAction(() => decideStatementMatch(activeCompanyId, reconId, m.id, "CONFIRM"))}
                          className="px-2.5 py-1 rounded-lg bg-emerald-600 text-white font-semibold inline-flex items-center gap-1"
                        >
                          <Check className="w-3 h-3" /> Confirm
                        </button>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => activeCompanyId && runAction(() => decideStatementMatch(activeCompanyId, reconId, m.id, "REJECT"))}
                          className="px-2.5 py-1 rounded-lg bg-rose-600 text-white font-semibold inline-flex items-center gap-1"
                        >
                          <X className="w-3 h-3" /> Reject
                        </button>
                      </div>
                    )}
                  </div>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-3 bg-muted/20 rounded-xl p-3">
                    <div>
                      <div className="text-[10px] font-bold uppercase text-muted-foreground mb-1">External Statement</div>
                      {(m.external_lines || []).map((l: any) => (
                        <div key={l.id} className="font-mono">{l.date} · {l.reference || `Row#${l.row_number}`} · ₹{l.allocated_amount}</div>
                      ))}
                    </div>
                    <div>
                      <div className="text-[10px] font-bold uppercase text-muted-foreground mb-1">SriLekh Internal Books</div>
                      {(m.internal_lines || []).map((l: any) => (
                        <div key={l.id} className="font-mono">{l.date} · {l.voucher_number} {l.external_invoice_number ? `(${l.external_invoice_number})` : ""} · ₹{l.allocated_amount}</div>
                      ))}
                    </div>
                  </div>
                  <div className="text-muted-foreground">{m.match_explanation}</div>
                </div>
              ))}
              {filteredMatches.length === 0 && <div className="p-6 text-center text-xs text-muted-foreground">No matches in this filter.</div>}
            </div>
          </div>
        )}

        {/* Discrepancies */}
        <div className="bg-card border border-border/60 rounded-2xl overflow-hidden">
          <div className="px-4 py-3 bg-muted/40 border-b border-border text-xs font-bold uppercase">
            Discrepancies ({filteredDiscrepancies.length})
          </div>
          <div className="divide-y divide-border/50">
            {filteredDiscrepancies.map((d: any) => (
              <div key={d.id} className="p-4 text-xs flex flex-col md:flex-row md:items-center justify-between gap-3">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="px-2 py-0.5 rounded bg-rose-500/15 text-rose-600 font-bold text-[10px]">{d.discrepancy_type}</span>
                    <span className="px-2 py-0.5 rounded bg-muted font-bold text-[10px]">{d.status}</span>
                    <span className="font-mono font-bold">Diff: ₹{Number(d.difference_amount).toLocaleString("en-IN", { minimumFractionDigits: 2 })}</span>
                  </div>
                  <div>{d.explanation}</div>
                </div>
                {!isFinalized && d.status === "OPEN" && (
                  <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => activeCompanyId && runAction(() => resolveDiscrepancy(activeCompanyId, reconId, d.id, "MARK_TIMING"))}
                      className="px-2.5 py-1 rounded-lg border border-border hover:bg-muted font-semibold"
                    >
                      Timing Diff
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => activeCompanyId && runAction(() => resolveDiscrepancy(activeCompanyId, reconId, d.id, "MARK_DISPUTED"))}
                      className="px-2.5 py-1 rounded-lg border border-border hover:bg-muted font-semibold"
                    >
                      Dispute
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => activeCompanyId && runAction(() => resolveDiscrepancy(activeCompanyId, reconId, d.id, "CREATE_DRAFT_VOUCHER"))}
                      className="px-2.5 py-1 rounded-lg bg-indigo-600 text-white font-semibold"
                    >
                      Draft Voucher
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => activeCompanyId && runAction(() => resolveDiscrepancy(activeCompanyId, reconId, d.id, "RESOLVE"))}
                      className="px-2.5 py-1 rounded-lg bg-emerald-600 text-white font-semibold"
                    >
                      Resolve
                    </button>
                  </div>
                )}
              </div>
            ))}
            {filteredDiscrepancies.length === 0 && <div className="p-6 text-center text-xs text-muted-foreground">No discrepancies in this filter.</div>}
          </div>
        </div>

        {/* Clarification Modal */}
        {clarification && (
          <div className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4">
            <div className="bg-card border border-border rounded-2xl max-w-2xl w-full p-5 space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="text-base font-bold">Counterparty Clarification Message</h3>
                <button type="button" onClick={() => setClarification(null)} className="p-1 rounded hover:bg-muted">
                  <X className="w-4 h-4" />
                </button>
              </div>
              <div className="text-xs font-semibold">{clarification.subject}</div>
              <textarea readOnly rows={10} value={clarification.message_text} className="w-full p-3 rounded-xl border border-border bg-background text-xs font-mono" />
              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => navigator.clipboard.writeText(clarification.message_text)}
                  className="px-3 py-2 rounded-xl bg-primary text-primary-foreground text-xs font-bold inline-flex items-center gap-1.5"
                >
                  <Copy className="w-3.5 h-3.5" /> Copy Message
                </button>
              </div>
            </div>
          </div>
        )}
      </div>
    </DashboardLayout>
  );
}
