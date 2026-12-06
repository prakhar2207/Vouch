"use client";

import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  ExternalLink,
  Eye,
  Info,
  RefreshCw,
  RotateCcw,
  Save,
  ShieldCheck,
  X,
} from "lucide-react";
import { gstApi } from "@/lib/api/gst";
import { useToast } from "@/context/ToastContext";

interface GSTR3BEditorProps {
  companyId: string;
  period: string; // MMYYYY
  registrationId?: string;
  isReadOnly?: boolean;
  onStatusChange?: () => void;
}

const fmtINR = (val: number | undefined) =>
  Number(val || 0).toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });

export default function GSTR3BEditor({
  companyId,
  period,
  registrationId,
  isReadOnly = false,
  onStatusChange,
}: GSTR3BEditorProps) {
  const { toast } = useToast();
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [markingFiled, setMarkingFiled] = useState(false);
  const [showPreview, setShowPreview] = useState(false);
  const [isDirty, setIsDirty] = useState(false);

  const [baseline, setBaseline] = useState<any>(null);
  const [effective, setEffective] = useState<any>(null);
  const [overrides, setOverrides] = useState<Record<string, any>>({});
  const [workspace, setWorkspace] = useState<any>(null);
  const [validation, setValidation] = useState<{
    errors: Array<{ code: string; message: string }>;
    warnings: Array<{ code: string; message: string }>;
    is_valid: boolean;
  }>({ errors: [], warnings: [], is_valid: true });

  const loadGSTR3B = async () => {
    if (!companyId || !period) return;
    setLoading(true);
    try {
      const res = await gstApi.getGSTR3BWorkspace(period, registrationId, companyId);
      setEffective(res.data || null);
      setBaseline(res.calculated_baseline || res.data || null);
      setOverrides(res.manual_overrides || {});
      setWorkspace(res.workspace || null);
      setValidation(res.validation || { errors: [], warnings: [], is_valid: true });
      setIsDirty(false);
    } catch (err: any) {
      toast.error("Failed to load GSTR-3B", err.response?.data?.error || err.message);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadGSTR3B();
  }, [companyId, period, registrationId]);

  useEffect(() => {
    if (!isDirty) return;
    const handleBeforeUnload = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = "";
    };
    window.addEventListener("beforeunload", handleBeforeUnload);
    return () => window.removeEventListener("beforeunload", handleBeforeUnload);
  }, [isDirty]);

  const isFiled = effective?.filing_status === "FILED";
  const canEdit = !isReadOnly && !isFiled;

  const updateOverrideValue = (path: string[], rawValue: string) => {
    const parsed = rawValue === "" ? 0 : Number(rawValue);
    if (Number.isNaN(parsed) || parsed < 0) return;
    setIsDirty(true);

    setOverrides((prev) => {
      const next = structuredClone(prev || {});
      let cur: any = next;
      for (let i = 0; i < path.length - 1; i++) {
        const key = path[i];
        if (!cur[key] || typeof cur[key] !== "object") cur[key] = {};
        cur = cur[key];
      }
      cur[path[path.length - 1]] = parsed;
      return next;
    });

    setEffective((prev: any) => {
      if (!prev) return prev;
      const next = structuredClone(prev);
      let cur: any = next;
      for (let i = 0; i < path.length - 1; i++) {
        const key = path[i];
        if (!cur[key] || typeof cur[key] !== "object") cur[key] = {};
        cur = cur[key];
      }
      cur[path[path.length - 1]] = parsed;
      return next;
    });
  };

  const getBaseVal = (path: string[]): number => {
    let cur: any = baseline;
    for (const k of path) {
      if (!cur || typeof cur !== "object") return 0;
      cur = cur[k];
    }
    return Number(cur || 0);
  };

  const getEffVal = (path: string[]): number => {
    let cur: any = effective;
    for (const k of path) {
      if (!cur || typeof cur !== "object") return 0;
      cur = cur[k];
    }
    return Number(cur || 0);
  };

  const isEdited = (path: string[]): boolean => {
    return Math.abs(getEffVal(path) - getBaseVal(path)) > 0.005;
  };

  const handleSaveDraft = async () => {
    setSaving(true);
    try {
      const res = await gstApi.saveGSTR3BDraft(companyId, {
        period,
        registration_id: registrationId,
        overrides,
        expected_updated_at: workspace?.updated_at || undefined,
      });
      setEffective(res.data);
      setBaseline(res.calculated_baseline);
      setOverrides(res.manual_overrides || {});
      setWorkspace(res.workspace || null);
      setValidation(res.validation || { errors: [], warnings: [], is_valid: true });
      setIsDirty(false);
      toast.success("GSTR-3B Draft Saved", "All totals, Rule 88A set-off, and JSON export updated.");
      onStatusChange?.();
    } catch (err: any) {
      toast.error("Failed to save GSTR-3B draft", err.response?.data?.error || err.message);
    } finally {
      setSaving(false);
    }
  };

  const handleResetToBooks = async () => {
    if (typeof window !== "undefined" && !window.confirm("Reset all manual overrides and restore calculated figures from posted vouchers?")) {
      return;
    }
    setSaving(true);
    try {
      const res = await gstApi.saveGSTR3BDraft(companyId, {
        period,
        registration_id: registrationId,
        reset: true,
        expected_updated_at: workspace?.updated_at || undefined,
      });
      setEffective(res.data);
      setBaseline(res.calculated_baseline);
      setOverrides({});
      setWorkspace(res.workspace || null);
      setValidation(res.validation || { errors: [], warnings: [], is_valid: true });
      setIsDirty(false);
      toast.success("Reset to Calculated Books", "Manual overrides cleared; values restored from posted vouchers.");
      onStatusChange?.();
    } catch (err: any) {
      toast.error("Reset failed", err.response?.data?.error || err.message);
    } finally {
      setSaving(false);
    }
  };

  const handleExportJSON = () => {
    if (isDirty) {
      toast.error("Unsaved changes", "Save your draft before exporting official JSON.");
      return;
    }
    if (!validation.is_valid) {
      toast.error("Validation errors present", "Resolve blocking validation errors before exporting official JSON.");
      return;
    }
    const payload = effective?.official_gstr3b_json || effective;
    if (!payload) return;
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `GSTR3B_${effective?.gstin || "GST"}_${period}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const handleToggleMarkFiled = async () => {
    const unmark = isFiled;
    if (typeof window !== "undefined") {
      const msg = unmark
        ? `Reopen GSTR-3B for ${period} for preparation?`
        : `Mark GSTR-3B for ${period} as Filed? Ensure you have completed filing on services.gst.gov.in.`;
      if (!window.confirm(msg)) return;
    }
    setMarkingFiled(true);
    try {
      await gstApi.markReturnFiled(companyId, {
        period,
        return_type: "GSTR3B",
        unmark,
        total_taxable_value: effective?.table_3_1?.outward_taxable_supplies?.taxable_value || 0,
      });
      toast.success(
        unmark ? "GSTR-3B unmarked" : "GSTR-3B marked as Filed",
        unmark ? `Period ${period} reopened for preparation.` : `Recorded GSTR-3B filing for ${period}.`
      );
      await loadGSTR3B();
      onStatusChange?.();
    } catch (err: any) {
      toast.error("Failed to update GSTR-3B filing status", err.response?.data?.error || err.message);
    } finally {
      setMarkingFiled(false);
    }
  };

  const NumCell = ({ path }: { path: string[] }) => {
    const val = getEffVal(path);
    const baseVal = getBaseVal(path);
    const edited = isEdited(path);
    return (
      <div className="space-y-0.5">
        <input
          type="number"
          min="0"
          step="0.01"
          disabled={!canEdit}
          value={val}
          onChange={(e) => updateOverrideValue(path, e.target.value)}
          className={`w-full text-right font-mono text-xs px-2 py-1.5 rounded-lg border outline-none transition-all ${
            edited
              ? "bg-amber-500/10 border-amber-500/40 text-foreground font-semibold"
              : "bg-background border-border text-foreground"
          } ${!canEdit ? "opacity-70 cursor-not-allowed bg-muted/40" : "focus:ring-1 focus:ring-primary"}`}
        />
        {edited && (
          <div className="text-[10px] text-amber-600 dark:text-amber-400 text-right font-mono">
            Books: ₹{fmtINR(baseVal)}
          </div>
        )}
      </div>
    );
  };

  if (loading && !effective) {
    return (
      <div className="p-12 text-center text-xs text-muted-foreground bg-card border border-border rounded-2xl">
        Calculating GSTR-3B tables from posted vouchers &amp; ITC allocations...
      </div>
    );
  }

  if (!effective) {
    return (
      <div className="p-12 text-center text-xs text-muted-foreground bg-card border border-border rounded-2xl">
        No GSTR-3B data available for this period.
      </div>
    );
  }

  const hasManualOverrides = Object.keys(overrides || {}).length > 0;
  const taxPayable = effective.tax_payable || {};
  const setoff = effective.rule88a_setoff || {};
  const netItc = effective.table_4_itc?.net_itc_available || {};

  return (
    <div className="space-y-5">
      {/* Top Action Bar & Status */}
      <div className="p-4 rounded-2xl bg-card border border-border flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div className="space-y-1">
          <div className="flex items-center gap-2 flex-wrap">
            <h3 className="text-base font-bold text-foreground">GSTR-3B Preparation &amp; Draft Editor</h3>
            <span
              className={`px-2.5 py-0.5 rounded-full text-[11px] font-bold border ${
                isFiled
                  ? "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 border-emerald-500/30"
                  : workspace?.status === "READY_FOR_REVIEW"
                  ? "bg-blue-500/15 text-blue-600 dark:text-blue-400 border-blue-500/30"
                  : "bg-amber-500/15 text-amber-600 dark:text-amber-400 border-amber-500/30"
              }`}
            >
              {isFiled ? "Filed" : workspace?.status === "READY_FOR_REVIEW" ? "Ready for review" : "Draft / Editable"}
            </span>
            {hasManualOverrides && (
              <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-amber-500/10 text-amber-600 dark:text-amber-400 border border-amber-500/20">
                Includes Manual Overrides
              </span>
            )}
            {isDirty && (
              <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-rose-500/10 text-rose-600 dark:text-rose-400 border border-rose-500/20">
                Unsaved edits
              </span>
            )}
          </div>
          <p className="text-xs text-muted-foreground">
            Prefilled from posted accounting vouchers &amp; eligible ITC allocations. Edit permitted fields below and save draft to recalculate Rule 88A set-off.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setShowPreview(true)}
            className="px-3 py-2 rounded-xl bg-secondary hover:bg-secondary/80 text-secondary-foreground text-xs font-semibold border border-border flex items-center gap-1.5 cursor-pointer"
          >
            <Eye className="w-3.5 h-3.5" />
            <span>Preview</span>
          </button>

          <button
            type="button"
            onClick={handleExportJSON}
            className="px-3 py-2 rounded-xl bg-secondary hover:bg-secondary/80 text-secondary-foreground text-xs font-semibold border border-border flex items-center gap-1.5 cursor-pointer"
          >
            <Download className="w-3.5 h-3.5" />
            <span>Export JSON</span>
          </button>

          {canEdit && hasManualOverrides && (
            <button
              type="button"
              onClick={handleResetToBooks}
              disabled={saving}
              className="px-3 py-2 rounded-xl bg-muted hover:bg-muted/80 text-foreground text-xs font-semibold border border-border flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
            >
              <RotateCcw className="w-3.5 h-3.5" />
              <span>Reset to Books</span>
            </button>
          )}

          {canEdit && (
            <button
              type="button"
              onClick={handleSaveDraft}
              disabled={saving}
              className="px-4 py-2 rounded-xl bg-primary hover:bg-primary/90 text-primary-foreground text-xs font-bold shadow-xs flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
            >
              <Save className={`w-3.5 h-3.5 ${saving ? "animate-spin" : ""}`} />
              <span>{saving ? "Saving..." : "Save Draft & Recalculate"}</span>
            </button>
          )}

          {!isReadOnly && (
            <button
              type="button"
              onClick={handleToggleMarkFiled}
              disabled={markingFiled}
              className={`px-3.5 py-2 rounded-xl text-xs font-bold border flex items-center gap-1.5 cursor-pointer ${
                isFiled
                  ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/30"
                  : "bg-card hover:bg-muted text-foreground border-border"
              }`}
            >
              <CheckCircle2 className="w-3.5 h-3.5" />
              <span>{isFiled ? "Filed (Reopen)" : "Mark as Filed"}</span>
            </button>
          )}
        </div>
      </div>

      {/* Disclosure: Manual Portal Filing Required for GSTR-3B */}
      <div className="p-3.5 rounded-xl bg-blue-500/10 border border-blue-500/20 text-xs text-blue-800 dark:text-blue-300 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
        <div className="flex items-start gap-2">
          <Info className="w-4 h-4 shrink-0 mt-0.5" />
          <span>
            <strong>Portal Filing Note:</strong> Direct GSTR-3B API submission &amp; challan offset is not supported by the GST gateway. Review &amp; save your draft here, export the GSTR-3B JSON or figures, and submit on{" "}
            <strong>services.gst.gov.in</strong> with EVC/DSC, then click <strong>Mark as Filed</strong>.
          </span>
        </div>
        <a
          href="https://services.gst.gov.in"
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex items-center gap-1 font-bold underline shrink-0"
        >
          <span>Open GST Portal</span>
          <ExternalLink className="w-3 h-3" />
        </a>
      </div>

      {/* Validation Alerts */}
      {(validation.errors?.length > 0 || validation.warnings?.length > 0) && (
        <div className="space-y-2">
          {validation.errors?.map((err, idx) => (
            <div key={idx} className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-600 dark:text-rose-400 flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 shrink-0" />
              <span>{err.message}</span>
            </div>
          ))}
          {validation.warnings?.map((warn, idx) => (
            <div key={idx} className="p-3 rounded-xl bg-amber-500/10 border border-amber-500/30 text-xs text-amber-700 dark:text-amber-300 flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 shrink-0" />
              <span>{warn.message}</span>
            </div>
          ))}
        </div>
      )}

      {/* Table 3.1: Outward & RCM Supplies */}
      <div className="bg-card border border-border rounded-2xl overflow-hidden shadow-xs">
        <div className="px-5 py-3.5 border-b border-border bg-muted/30 flex items-center justify-between">
          <div>
            <h4 className="text-sm font-bold text-foreground">Table 3.1 — Outward Supplies &amp; Inward Reverse Charge</h4>
            <p className="text-[11px] text-muted-foreground">Taxable value and IGST / CGST / SGST / Cess liabilities</p>
          </div>
          <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-muted text-muted-foreground">
            Source: Sales &amp; RCM Vouchers
          </span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left border-collapse">
            <thead>
              <tr className="border-b border-border bg-muted/20 text-[11px] text-muted-foreground">
                <th className="p-3 min-w-[230px]">Nature of Supplies</th>
                <th className="p-3 text-right min-w-[120px]">Taxable Value (₹)</th>
                <th className="p-3 text-right min-w-[110px]">IGST (₹)</th>
                <th className="p-3 text-right min-w-[110px]">CGST (₹)</th>
                <th className="p-3 text-right min-w-[110px]">SGST (₹)</th>
                <th className="p-3 text-right min-w-[100px]">Cess (₹)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/50">
              <tr>
                <td className="p-3 font-medium">3.1(a) Outward taxable supplies (other than zero/nil/exempt)</td>
                <td className="p-2.5"><NumCell path={["table_3_1", "outward_taxable_supplies", "taxable_value"]} /></td>
                <td className="p-2.5"><NumCell path={["table_3_1", "outward_taxable_supplies", "igst"]} /></td>
                <td className="p-2.5"><NumCell path={["table_3_1", "outward_taxable_supplies", "cgst"]} /></td>
                <td className="p-2.5"><NumCell path={["table_3_1", "outward_taxable_supplies", "sgst"]} /></td>
                <td className="p-2.5"><NumCell path={["table_3_1", "outward_taxable_supplies", "cess"]} /></td>
              </tr>
              <tr>
                <td className="p-3 font-medium">3.1(b) Outward taxable supplies (zero rated / exports)</td>
                <td className="p-2.5"><NumCell path={["table_3_1", "zero_rated_supplies", "taxable_value"]} /></td>
                <td className="p-2.5"><NumCell path={["table_3_1", "zero_rated_supplies", "igst"]} /></td>
                <td className="p-3 text-right text-muted-foreground">—</td>
                <td className="p-3 text-right text-muted-foreground">—</td>
                <td className="p-2.5"><NumCell path={["table_3_1", "zero_rated_supplies", "cess"]} /></td>
              </tr>
              <tr>
                <td className="p-3 font-medium">3.1(c) Other outward supplies (Nil rated, exempted)</td>
                <td className="p-2.5"><NumCell path={["table_3_1", "nil_exempt_supplies", "taxable_value"]} /></td>
                <td className="p-3 text-right text-muted-foreground">—</td>
                <td className="p-3 text-right text-muted-foreground">—</td>
                <td className="p-3 text-right text-muted-foreground">—</td>
                <td className="p-3 text-right text-muted-foreground">—</td>
              </tr>
              <tr>
                <td className="p-3 font-medium">3.1(d) Inward supplies (liable to reverse charge — 100% Cash)</td>
                <td className="p-2.5"><NumCell path={["table_3_1", "inward_rcm_supplies", "taxable_value"]} /></td>
                <td className="p-2.5"><NumCell path={["table_3_1", "inward_rcm_supplies", "igst"]} /></td>
                <td className="p-2.5"><NumCell path={["table_3_1", "inward_rcm_supplies", "cgst"]} /></td>
                <td className="p-2.5"><NumCell path={["table_3_1", "inward_rcm_supplies", "sgst"]} /></td>
                <td className="p-2.5"><NumCell path={["table_3_1", "inward_rcm_supplies", "cess"]} /></td>
              </tr>
              <tr>
                <td className="p-3 font-medium">3.1(e) Non-GST outward supplies</td>
                <td className="p-2.5"><NumCell path={["table_3_1", "non_gst_supplies", "taxable_value"]} /></td>
                <td className="p-3 text-right text-muted-foreground">—</td>
                <td className="p-3 text-right text-muted-foreground">—</td>
                <td className="p-3 text-right text-muted-foreground">—</td>
                <td className="p-3 text-right text-muted-foreground">—</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      {/* Table 3.1.1 & Table 3.2 */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="bg-card border border-border rounded-2xl overflow-hidden shadow-xs">
          <div className="px-5 py-3 border-b border-border bg-muted/30">
            <h4 className="text-sm font-bold text-foreground">Table 3.1.1 — E-Commerce Operator (ECO) Supplies</h4>
            <p className="text-[11px] text-muted-foreground">Supplies u/s 9(5) where ECO or supplier is liable</p>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-muted/20 text-[11px] text-muted-foreground">
                  <th className="p-2.5">Section</th>
                  <th className="p-2.5 text-right">Taxable (₹)</th>
                  <th className="p-2.5 text-right">IGST (₹)</th>
                  <th className="p-2.5 text-right">CGST (₹)</th>
                  <th className="p-2.5 text-right">SGST (₹)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/50">
                <tr>
                  <td className="p-2.5 font-medium">3.1.1(i) ECO liable u/s 9(5)</td>
                  <td className="p-2"><NumCell path={["table_3_1_1", "eco_supplies_9_5", "taxable_value"]} /></td>
                  <td className="p-2"><NumCell path={["table_3_1_1", "eco_supplies_9_5", "igst"]} /></td>
                  <td className="p-2"><NumCell path={["table_3_1_1", "eco_supplies_9_5", "cgst"]} /></td>
                  <td className="p-2"><NumCell path={["table_3_1_1", "eco_supplies_9_5", "sgst"]} /></td>
                </tr>
                <tr>
                  <td className="p-2.5 font-medium">3.1.1(ii) Registered supplies via ECO</td>
                  <td className="p-2"><NumCell path={["table_3_1_1", "supplies_through_eco", "taxable_value"]} /></td>
                  <td className="p-2.5 text-right text-muted-foreground">—</td>
                  <td className="p-2.5 text-right text-muted-foreground">—</td>
                  <td className="p-2.5 text-right text-muted-foreground">—</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <div className="bg-card border border-border rounded-2xl overflow-hidden shadow-xs">
          <div className="px-5 py-3 border-b border-border bg-muted/30">
            <h4 className="text-sm font-bold text-foreground">Table 3.2 — Inter-State Unregistered / Composition / UIN</h4>
            <p className="text-[11px] text-muted-foreground">Subset of Table 3.1(a) inter-state supplies</p>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-muted/20 text-[11px] text-muted-foreground">
                  <th className="p-2.5">Recipient Category</th>
                  <th className="p-2.5 text-right">Taxable Value (₹)</th>
                  <th className="p-2.5 text-right">IGST (₹)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/50">
                <tr>
                  <td className="p-2.5 font-medium">Supplies to Unregistered Persons</td>
                  <td className="p-2"><NumCell path={["table_3_2", "supplies_to_unregistered", "taxable_value"]} /></td>
                  <td className="p-2"><NumCell path={["table_3_2", "supplies_to_unregistered", "igst"]} /></td>
                </tr>
                <tr>
                  <td className="p-2.5 font-medium">Supplies to Composition Taxpayers</td>
                  <td className="p-2"><NumCell path={["table_3_2", "supplies_to_composition", "taxable_value"]} /></td>
                  <td className="p-2"><NumCell path={["table_3_2", "supplies_to_composition", "igst"]} /></td>
                </tr>
                <tr>
                  <td className="p-2.5 font-medium">Supplies to UIN Holders</td>
                  <td className="p-2"><NumCell path={["table_3_2", "supplies_to_uin", "taxable_value"]} /></td>
                  <td className="p-2"><NumCell path={["table_3_2", "supplies_to_uin", "igst"]} /></td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {/* Table 4: Eligible ITC & Reversals */}
      <div className="bg-card border border-border rounded-2xl overflow-hidden shadow-xs">
        <div className="px-5 py-3.5 border-b border-border bg-muted/30 flex items-center justify-between">
          <div>
            <h4 className="text-sm font-bold text-foreground">Table 4 — Eligible Input Tax Credit (ITC) &amp; Reversals</h4>
            <p className="text-[11px] text-muted-foreground">Prefilled from eligible purchase allocations &amp; Rule 37/37A/42/17(5) reversals</p>
          </div>
          <span className="text-[11px] font-bold text-emerald-600 dark:text-emerald-400 font-mono">
            Net ITC: ₹{fmtINR(netItc.total)}
          </span>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-left border-collapse">
            <thead>
              <tr className="border-b border-border bg-muted/20 text-[11px] text-muted-foreground">
                <th className="p-3 min-w-[260px]">Details</th>
                <th className="p-3 text-right min-w-[115px]">IGST (₹)</th>
                <th className="p-3 text-right min-w-[115px]">CGST (₹)</th>
                <th className="p-3 text-right min-w-[115px]">SGST (₹)</th>
                <th className="p-3 text-right min-w-[100px]">Cess (₹)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/50">
              <tr>
                <td className="p-3 font-medium">4(A)(1) Import of goods</td>
                <td className="p-2.5"><NumCell path={["table_4_itc", "itc_available", "import_goods", "igst"]} /></td>
                <td className="p-3 text-right text-muted-foreground">—</td>
                <td className="p-3 text-right text-muted-foreground">—</td>
                <td className="p-2.5"><NumCell path={["table_4_itc", "itc_available", "import_goods", "cess"]} /></td>
              </tr>
              <tr>
                <td className="p-3 font-medium">4(A)(2) Import of services</td>
                <td className="p-2.5"><NumCell path={["table_4_itc", "itc_available", "import_services", "igst"]} /></td>
                <td className="p-3 text-right text-muted-foreground">—</td>
                <td className="p-3 text-right text-muted-foreground">—</td>
                <td className="p-2.5"><NumCell path={["table_4_itc", "itc_available", "import_services", "cess"]} /></td>
              </tr>
              <tr>
                <td className="p-3 font-medium">4(A)(3) Inward supplies liable to reverse charge</td>
                <td className="p-2.5"><NumCell path={["table_4_itc", "itc_available", "inward_rcm", "igst"]} /></td>
                <td className="p-2.5"><NumCell path={["table_4_itc", "itc_available", "inward_rcm", "cgst"]} /></td>
                <td className="p-2.5"><NumCell path={["table_4_itc", "itc_available", "inward_rcm", "sgst"]} /></td>
                <td className="p-2.5"><NumCell path={["table_4_itc", "itc_available", "inward_rcm", "cess"]} /></td>
              </tr>
              <tr>
                <td className="p-3 font-medium">4(A)(4) Inward supplies from ISD</td>
                <td className="p-2.5"><NumCell path={["table_4_itc", "itc_available", "inward_isd", "igst"]} /></td>
                <td className="p-2.5"><NumCell path={["table_4_itc", "itc_available", "inward_isd", "cgst"]} /></td>
                <td className="p-2.5"><NumCell path={["table_4_itc", "itc_available", "inward_isd", "sgst"]} /></td>
                <td className="p-2.5"><NumCell path={["table_4_itc", "itc_available", "inward_isd", "cess"]} /></td>
              </tr>
              <tr>
                <td className="p-3 font-medium">4(A)(5) All other ITC (Purchases + Reclaims)</td>
                <td className="p-2.5"><NumCell path={["table_4_itc", "itc_available", "all_other_itc", "igst"]} /></td>
                <td className="p-2.5"><NumCell path={["table_4_itc", "itc_available", "all_other_itc", "cgst"]} /></td>
                <td className="p-2.5"><NumCell path={["table_4_itc", "itc_available", "all_other_itc", "sgst"]} /></td>
                <td className="p-2.5"><NumCell path={["table_4_itc", "itc_available", "all_other_itc", "cess"]} /></td>
              </tr>
              <tr className="bg-rose-500/5">
                <td className="p-3 font-medium text-rose-600 dark:text-rose-400">4(B)(1) Reversal: Rules 38, 42, 43 &amp; Sec 17(5)</td>
                <td className="p-2.5"><NumCell path={["table_4_itc", "itc_reversed", "as_per_rules_38_42_43_sec_17_5", "igst"]} /></td>
                <td className="p-2.5"><NumCell path={["table_4_itc", "itc_reversed", "as_per_rules_38_42_43_sec_17_5", "cgst"]} /></td>
                <td className="p-2.5"><NumCell path={["table_4_itc", "itc_reversed", "as_per_rules_38_42_43_sec_17_5", "sgst"]} /></td>
                <td className="p-2.5"><NumCell path={["table_4_itc", "itc_reversed", "as_per_rules_38_42_43_sec_17_5", "cess"]} /></td>
              </tr>
              <tr className="bg-rose-500/5">
                <td className="p-3 font-medium text-rose-600 dark:text-rose-400">4(B)(2) Others (Rule 37 / 37A Reversals)</td>
                <td className="p-2.5"><NumCell path={["table_4_itc", "itc_reversed", "others", "igst"]} /></td>
                <td className="p-2.5"><NumCell path={["table_4_itc", "itc_reversed", "others", "cgst"]} /></td>
                <td className="p-2.5"><NumCell path={["table_4_itc", "itc_reversed", "others", "sgst"]} /></td>
                <td className="p-2.5"><NumCell path={["table_4_itc", "itc_reversed", "others", "cess"]} /></td>
              </tr>
              <tr className="bg-emerald-500/10 font-bold">
                <td className="p-3 text-emerald-700 dark:text-emerald-300">4(C) Net ITC Available (4A − 4B)</td>
                <td className="p-3 text-right font-mono">₹{fmtINR(netItc.igst)}</td>
                <td className="p-3 text-right font-mono">₹{fmtINR(netItc.cgst)}</td>
                <td className="p-3 text-right font-mono">₹{fmtINR(netItc.sgst)}</td>
                <td className="p-3 text-right font-mono">₹{fmtINR(netItc.cess)}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      {/* Table 5 & Table 5.1 */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="bg-card border border-border rounded-2xl overflow-hidden shadow-xs">
          <div className="px-5 py-3 border-b border-border bg-muted/30">
            <h4 className="text-sm font-bold text-foreground">Table 5 — Exempt, Nil-Rated &amp; Non-GST Inward Supplies</h4>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-muted/20 text-[11px] text-muted-foreground">
                  <th className="p-2.5">Nature of Supplies</th>
                  <th className="p-2.5 text-right">Inter-State (₹)</th>
                  <th className="p-2.5 text-right">Intra-State (₹)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/50">
                <tr>
                  <td className="p-2.5 font-medium">Composition, Exempt &amp; Nil-Rated</td>
                  <td className="p-2"><NumCell path={["table_5", "inward_nil_exempt", "interstate"]} /></td>
                  <td className="p-2"><NumCell path={["table_5", "inward_nil_exempt", "intrastate"]} /></td>
                </tr>
                <tr>
                  <td className="p-2.5 font-medium">Non-GST Inward Supplies</td>
                  <td className="p-2"><NumCell path={["table_5", "non_gst_inward", "interstate"]} /></td>
                  <td className="p-2"><NumCell path={["table_5", "non_gst_inward", "intrastate"]} /></td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>

        <div className="bg-card border border-border rounded-2xl overflow-hidden shadow-xs">
          <div className="px-5 py-3 border-b border-border bg-muted/30">
            <h4 className="text-sm font-bold text-foreground">Table 5.1 — Interest &amp; Late Fee (Cash Payable)</h4>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left border-collapse">
              <thead>
                <tr className="border-b border-border bg-muted/20 text-[11px] text-muted-foreground">
                  <th className="p-2.5">Type</th>
                  <th className="p-2.5 text-right">IGST (₹)</th>
                  <th className="p-2.5 text-right">CGST (₹)</th>
                  <th className="p-2.5 text-right">SGST (₹)</th>
                  <th className="p-2.5 text-right">Cess (₹)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/50">
                <tr>
                  <td className="p-2.5 font-medium">Interest</td>
                  <td className="p-2"><NumCell path={["table_5_1", "interest", "igst"]} /></td>
                  <td className="p-2"><NumCell path={["table_5_1", "interest", "cgst"]} /></td>
                  <td className="p-2"><NumCell path={["table_5_1", "interest", "sgst"]} /></td>
                  <td className="p-2"><NumCell path={["table_5_1", "interest", "cess"]} /></td>
                </tr>
                <tr>
                  <td className="p-2.5 font-medium">Late Fee</td>
                  <td className="p-2.5 text-right text-muted-foreground">—</td>
                  <td className="p-2"><NumCell path={["table_5_1", "late_fee", "cgst"]} /></td>
                  <td className="p-2"><NumCell path={["table_5_1", "late_fee", "sgst"]} /></td>
                  <td className="p-2.5 text-right text-muted-foreground">—</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {/* Table 6: Payment & Rule 88A Set-off Summary */}
      <div className="bg-card border border-border rounded-2xl p-5 shadow-xs space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-border pb-3">
          <div className="flex items-center gap-2">
            <ShieldCheck className="w-5 h-5 text-primary" />
            <div>
              <h4 className="text-sm font-bold text-foreground">Table 6 — Tax Payment &amp; Rule 88A ITC Set-Off</h4>
              <p className="text-[11px] text-muted-foreground">
                Save draft after editing to recalculate Rule 88A cross-utilization &amp; net cash payable
              </p>
            </div>
          </div>
          <div className="text-right">
            <div className="text-[11px] text-muted-foreground">Total Net Cash Payable</div>
            <div className="text-lg font-extrabold font-mono text-foreground">
              ₹{fmtINR(taxPayable.total)}
            </div>
          </div>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
          <div className="p-3 rounded-xl bg-muted/40 border border-border/50">
            <div className="text-[10px] font-semibold uppercase text-muted-foreground">IGST Cash Due</div>
            <div className="font-bold font-mono text-sm mt-0.5">₹{fmtINR(taxPayable.igst)}</div>
          </div>
          <div className="p-3 rounded-xl bg-muted/40 border border-border/50">
            <div className="text-[10px] font-semibold uppercase text-muted-foreground">CGST Cash Due</div>
            <div className="font-bold font-mono text-sm mt-0.5">₹{fmtINR(taxPayable.cgst)}</div>
          </div>
          <div className="p-3 rounded-xl bg-muted/40 border border-border/50">
            <div className="text-[10px] font-semibold uppercase text-muted-foreground">SGST Cash Due</div>
            <div className="font-bold font-mono text-sm mt-0.5">₹{fmtINR(taxPayable.sgst)}</div>
          </div>
          <div className="p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/20">
            <div className="text-[10px] font-semibold uppercase text-emerald-600 dark:text-emerald-400">
              ITC Balance Carried Forward
            </div>
            <div className="font-bold font-mono text-sm mt-0.5 text-emerald-700 dark:text-emerald-300">
              ₹{fmtINR(setoff?.closing_itc_balance?.total)}
            </div>
          </div>
        </div>
      </div>

      {/* Preview Modal */}
      {showPreview && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4">
          <div className="bg-card border border-border rounded-2xl max-w-2xl w-full max-h-[85vh] overflow-y-auto p-6 space-y-4 shadow-2xl">
            <div className="flex items-center justify-between border-b border-border pb-3">
              <div>
                <h3 className="text-base font-bold">GSTR-3B Complete Preview ({period})</h3>
                <p className="text-xs text-muted-foreground">GSTIN: {effective.gstin || "N/A"}</p>
              </div>
              <button onClick={() => setShowPreview(false)} className="p-1 rounded-lg hover:bg-muted cursor-pointer">
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="space-y-3 text-xs font-mono">
              <div className="p-3 rounded-xl bg-muted/40 border border-border space-y-1">
                <div className="font-sans font-bold text-foreground">Table 3.1 Summary</div>
                <div>3.1(a) Outward Taxable: ₹{fmtINR(effective.table_3_1?.outward_taxable_supplies?.taxable_value)} (Tax: ₹{fmtINR((effective.table_3_1?.outward_taxable_supplies?.igst || 0) + (effective.table_3_1?.outward_taxable_supplies?.cgst || 0) + (effective.table_3_1?.outward_taxable_supplies?.sgst || 0))})</div>
                <div>3.1(d) Inward RCM Taxable: ₹{fmtINR(effective.table_3_1?.inward_rcm_supplies?.taxable_value)}</div>
              </div>
              <div className="p-3 rounded-xl bg-muted/40 border border-border space-y-1">
                <div className="font-sans font-bold text-foreground">Table 4 Net ITC Available</div>
                <div>IGST: ₹{fmtINR(netItc.igst)} | CGST: ₹{fmtINR(netItc.cgst)} | SGST: ₹{fmtINR(netItc.sgst)} | Cess: ₹{fmtINR(netItc.cess)}</div>
              </div>
              <div className="p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/20 space-y-1">
                <div className="font-sans font-bold text-foreground">Table 6 Net Cash Payable</div>
                <div>Total Cash Due: ₹{fmtINR(taxPayable.total)} (IGST ₹{fmtINR(taxPayable.igst)}, CGST ₹{fmtINR(taxPayable.cgst)}, SGST ₹{fmtINR(taxPayable.sgst)})</div>
                <div>Closing ITC Carry-Forward: ₹{fmtINR(setoff?.closing_itc_balance?.total)}</div>
              </div>
            </div>
            <div className="flex justify-end gap-2 pt-2 border-t border-border">
              <button
                type="button"
                onClick={handleExportJSON}
                className="px-4 py-2 rounded-xl bg-primary text-primary-foreground text-xs font-bold cursor-pointer flex items-center gap-1.5"
              >
                <Download className="w-3.5 h-3.5" />
                <span>Download Official JSON</span>
              </button>
              <button
                type="button"
                onClick={() => setShowPreview(false)}
                className="px-4 py-2 rounded-xl bg-secondary text-secondary-foreground text-xs font-semibold cursor-pointer border border-border"
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
