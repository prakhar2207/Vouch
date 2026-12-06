"use client";

import React, { useCallback, useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, Key, RefreshCw, ShieldCheck, ShieldAlert } from "lucide-react";
import { gstApi } from "@/lib/api/gst";
import { useToast } from "@/context/ToastContext";

interface FilingLifecyclePanelProps {
  companyId: string;
  returnType: "GSTR1" | "GSTR3B";
  period: string;
  registrationId?: string | null;
  gstin?: string | null;
  isReadOnly?: boolean;
  onStatusChange?: () => void;
}

export default function FilingLifecyclePanel({
  companyId,
  returnType,
  period,
  registrationId,
  gstin,
  isReadOnly = false,
  onStatusChange,
}: FilingLifecyclePanelProps) {
  const { toast } = useToast();
  const [capabilities, setCapabilities] = useState<any>(null);
  const [operations, setOperations] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [signatoryPan, setSignatoryPan] = useState("");
  const [evcOtp, setEvcOtp] = useState("");
  const [authorizedConfirm, setAuthorizedConfirm] = useState(false);

  const loadState = useCallback(async () => {
    if (!companyId || !period) return;
    setLoading(true);
    try {
      const [caps, ops] = await Promise.all([
        gstApi.getFilingCapabilities(companyId, registrationId),
        gstApi.getFilingOperations(companyId, returnType, period, registrationId),
      ]);
      setCapabilities(caps);
      setOperations(ops?.operations || []);
    } catch {
      // Non-fatal: capability panel degrades gracefully
    } finally {
      setLoading(false);
    }
  }, [companyId, returnType, period, registrationId]);

  useEffect(() => {
    loadState();
  }, [loadState]);

  const activeOp = operations[0] || null;
  const evcEnabled = Boolean(capabilities?.evc_filing_enabled);

  const handleInitiateEVC = async () => {
    if (!authorizedConfirm) {
      toast.error("Authorization required", "Please confirm return review before initiating filing.");
      return;
    }
    setSubmitting(true);
    try {
      const res = await gstApi.initiateReturnFiling(companyId, {
        return_type: returnType,
        period,
        registration_id: registrationId,
        filing_method: "EVC",
        signatory_pan: signatoryPan.trim().toUpperCase(),
      });
      if (res.success) {
        toast.success("EVC Challenge Initiated", "Enter the 6-digit EVC OTP sent to the signatory's registered contact.");
        await loadState();
        onStatusChange?.();
      }
    } catch (err: any) {
      toast.error("Filing Initiation Blocked", err.response?.data?.error || err.message);
    } finally {
      setSubmitting(false);
    }
  };

  const handleVerifyEVC = async () => {
    if (!activeOp) return;
    setSubmitting(true);
    try {
      const res = await gstApi.verifyFilingEVC(companyId, {
        operation_id: activeOp.id,
        otp: evcOtp.trim(),
        signatory_pan: signatoryPan.trim().toUpperCase(),
      });
      setEvcOtp("");
      if (res.success && res.operation?.lifecycle_state === "FILED") {
        toast.success(`${returnType} Filed`, `ARN: ${res.operation.arn}`);
        await loadState();
        onStatusChange?.();
      }
    } catch (err: any) {
      setEvcOtp("");
      toast.error("EVC Verification Failed", err.response?.data?.error || err.message);
      await loadState();
    } finally {
      setSubmitting(false);
    }
  };

  const handleReconcile = async (opId: string) => {
    setSubmitting(true);
    try {
      const res = await gstApi.reconcileFilingOperation(companyId, opId);
      toast.success("Status Refreshed", res.message || `Current state: ${res.operation?.lifecycle_state}`);
      await loadState();
      onStatusChange?.();
    } catch (err: any) {
      toast.error("Reconciliation Failed", err.response?.data?.error || err.message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="p-5 rounded-2xl bg-card border border-border space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-border pb-3">
        <div>
          <div className="flex items-center gap-2">
            <ShieldCheck className="w-4 h-4 text-primary" />
            <h4 className="text-sm font-bold text-foreground">
              {returnType} Filing Authorization &amp; EVC/DSC Status ({period})
            </h4>
            {activeOp && (
              <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-muted text-foreground border border-border">
                {activeOp.lifecycle_state}
              </span>
            )}
          </div>
          <p className="text-[11px] text-muted-foreground mt-0.5">
            GSTIN: {gstin || "Primary"} &bull; Provider: {capabilities?.provider || "SANDBOX_CO_IN"} &bull; DSC (USB emSigner): Not supported via cloud API
          </p>
        </div>
        <button
          type="button"
          onClick={loadState}
          disabled={loading}
          className="px-3 py-1.5 rounded-lg bg-secondary hover:bg-secondary/80 text-secondary-foreground text-xs font-semibold border border-border flex items-center gap-1.5 cursor-pointer self-start"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
          <span>Refresh</span>
        </button>
      </div>

      {!evcEnabled && (
        <div className="p-3.5 rounded-xl bg-amber-500/10 border border-amber-500/25 flex items-start gap-2.5 text-xs">
          <ShieldAlert className="w-4 h-4 text-amber-600 dark:text-amber-400 shrink-0 mt-0.5" />
          <div className="space-y-1">
            <div className="font-bold text-amber-800 dark:text-amber-300">
              In-App EVC / RETFILE Disabled (Provider Entitlement Required)
            </div>
            <p className="text-amber-700 dark:text-amber-300/90">
              {capabilities?.onboarding_message ||
                "Live EVC filing requires confirmed GSP/Sandbox.co.in EVC & RETFILE account entitlement. Export Official JSON or use Direct Portal Upload, then complete final EVC/DSC sign-off on services.gst.gov.in."}
            </p>
          </div>
        </div>
      )}

      {!isReadOnly && evcEnabled && activeOp?.lifecycle_state !== "FILED" && activeOp?.lifecycle_state !== "AWAITING_EVC_OR_DSC" && (
        <div className="p-4 rounded-xl bg-muted/40 border border-border space-y-3">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-[11px] font-semibold text-muted-foreground mb-1">
                Authorized Signatory PAN
              </label>
              <input
                type="text"
                maxLength={10}
                value={signatoryPan}
                onChange={(e) => setSignatoryPan(e.target.value.toUpperCase())}
                placeholder="ABCDE1234F"
                className="w-full px-3 py-2 rounded-lg bg-background border border-border text-xs font-mono"
              />
            </div>
            <div className="flex items-end">
              <label className="flex items-center gap-2 text-xs text-foreground cursor-pointer">
                <input
                  type="checkbox"
                  checked={authorizedConfirm}
                  onChange={(e) => setAuthorizedConfirm(e.target.checked)}
                />
                <span>I confirm the {returnType} summary &amp; liability are verified for filing.</span>
              </label>
            </div>
          </div>
          <button
            type="button"
            onClick={handleInitiateEVC}
            disabled={submitting || !authorizedConfirm || signatoryPan.trim().length !== 10}
            className="px-4 py-2 rounded-xl bg-primary text-primary-foreground text-xs font-bold flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
          >
            <Key className="w-3.5 h-3.5" />
            <span>Initiate EVC Filing Challenge</span>
          </button>
        </div>
      )}

      {!isReadOnly && activeOp?.lifecycle_state === "AWAITING_EVC_OR_DSC" && (
        <div className="p-4 rounded-xl bg-blue-500/10 border border-blue-500/30 space-y-3">
          <div className="text-xs font-bold text-blue-700 dark:text-blue-300">
            Enter 6-Digit EVC OTP (Attempts: {activeOp.attempt_count}/{activeOp.max_attempts})
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="password"
              inputMode="numeric"
              maxLength={6}
              value={evcOtp}
              onChange={(e) => setEvcOtp(e.target.value.replace(/\D/g, ""))}
              placeholder="6-digit EVC OTP"
              className="px-3 py-2 rounded-lg bg-background border border-border text-xs font-mono w-44"
            />
            <button
              type="button"
              onClick={handleVerifyEVC}
              disabled={submitting || evcOtp.length !== 6}
              className="px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold cursor-pointer disabled:opacity-50"
            >
              Verify EVC &amp; File Return
            </button>
          </div>
        </div>
      )}

      {activeOp?.lifecycle_state === "FILED" && activeOp?.arn && (
        <div className="p-3.5 rounded-xl bg-emerald-500/10 border border-emerald-500/30 flex items-center gap-2.5 text-xs text-emerald-700 dark:text-emerald-300">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span>
            Authoritatively Filed &bull; ARN: <strong className="font-mono">{activeOp.arn}</strong>
          </span>
        </div>
      )}

      {operations.length > 0 && (
        <div className="space-y-2">
          <div className="text-[11px] font-bold text-muted-foreground uppercase tracking-wider">
            Filing Operation History
          </div>
          <div className="divide-y divide-border rounded-xl border border-border overflow-hidden">
            {operations.slice(0, 5).map((op) => (
              <div key={op.id} className="p-3 bg-card flex flex-wrap items-center justify-between gap-2 text-xs">
                <div>
                  <span className="font-bold">{op.lifecycle_state}</span>
                  <span className="text-muted-foreground"> &bull; {op.filing_method}</span>
                  {op.arn && <span className="ml-2 font-mono text-emerald-600">ARN: {op.arn}</span>}
                  {op.error_message && (
                    <div className="text-[11px] text-rose-500 mt-0.5 flex items-center gap-1">
                      <AlertTriangle className="w-3 h-3" />
                      <span>{op.error_message}</span>
                    </div>
                  )}
                </div>
                <button
                  type="button"
                  onClick={() => handleReconcile(op.id)}
                  disabled={submitting}
                  className="px-2.5 py-1 rounded-lg bg-secondary hover:bg-secondary/80 text-[11px] font-semibold border border-border cursor-pointer"
                >
                  Reconcile Status
                </button>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
