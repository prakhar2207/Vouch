"use client";

import React, { useState, useEffect, useCallback } from "react";
import Link from "next/link";
import {
  CreditCard,
  Zap,
  ArrowUpRight,
  Download,
  AlertCircle,
  CheckCircle2,
  Clock,
  Loader2,
  FileText,
  RefreshCw,
  Pause,
  Play,
  AlertTriangle,
  ShieldCheck,
  XCircle,
  Receipt,
} from "lucide-react";
import api, { API_BASE_URL } from "@/utils/api";
import { useCompany } from "@/context/CompanyContext";
import { getAccessToken } from "@/utils/auth";

function getBillingErrorMessage(err: unknown, fallback: string): string {
  if (err && typeof err === "object") {
    const e = err as { response?: { data?: { error?: string; detail?: string } }; message?: string };
    return e.response?.data?.error || e.response?.data?.detail || e.message || fallback;
  }
  return fallback;
}

interface SubscriptionInfo {
  id: string;
  plan: {
    id: string;
    plan_code?: string;
    name: string;
    tagline: string;
    description: string;
    base_amount_rupees: string;
    total_amount_rupees: string;
    billing_interval: string;
    limits: {
      ocr_fast_daily: number;
      ocr_deep_daily: number;
    };
    features: Record<string, boolean>;
  };
  pending_plan?: {
    id: string;
    name: string;
    total_amount_rupees: string;
    billing_interval: string;
  } | null;
  pending_change_effective_at?: string | null;
  subscription_mode?: string;
  razorpay_subscription_id?: string;
  gateway_status?: string;
  status: string;
  billing_interval: string;
  total_count?: number;
  paid_count?: number;
  remaining_count?: number;
  current_period_start: string;
  current_period_end: string;
  next_billing_at: string | null;
  grace_until?: string | null;
  trial_end_at?: string | null;
  cancel_at_cycle_end?: boolean;
  cancelled_at: string | null;
  paused_at?: string | null;
  payment_method_type?: string;
  mandate_status?: string;
  is_currently_active: boolean;
}

interface SubscriptionPeriodItem {
  id: string;
  cycle_number: number;
  plan_name: string;
  period_start: string;
  period_end: string;
  amount_rupees: string;
  status: string;
  invoice_id: string | null;
  invoice_number: string | null;
  paid_at: string | null;
}

interface Invoice {
  id: string;
  invoice_number: string;
  customer_name: string;
  plan_name: string;
  billing_period_start: string;
  billing_period_end: string;
  taxable_amount_rupees: string;
  cgst_amount_rupees: string;
  sgst_amount_rupees: string;
  igst_amount_rupees: string;
  total_amount_rupees: string;
  status: string;
  invoice_date: string;
  pdf_path: string;
  refunded_amount_paise?: number;
  credit_note_number?: string;
  recorded_voucher_id?: string | null;
  recorded_voucher_number?: string | null;
}

interface Transaction {
  id: string;
  transaction_number: string;
  transaction_type?: string;
  razorpay_order_id: string;
  razorpay_subscription_id?: string;
  razorpay_payment_id: string;
  amount_rupees: string;
  status: string;
  signature_verified: boolean;
  created_at: string;
}

export function BillingSettingsView() {
  const { activeCompany } = useCompany();
  const [subInfo, setSubInfo] = useState<SubscriptionInfo | null>(null);
  const [entitlements, setEntitlements] = useState<Record<string, unknown> | null>(null);
  const [periods, setPeriods] = useState<SubscriptionPeriodItem[]>([]);
  const [dailyUsage, setDailyUsage] = useState<{ ocr_fast_scans: number; ocr_deep_scans: number }>({
    ocr_fast_scans: 0,
    ocr_deep_scans: 0,
  });
  const [invoices, setInvoices] = useState<Invoice[]>([]);
  const [recordingInvoiceId, setRecordingInvoiceId] = useState<string | null>(null);
  const [promptDismissed, setPromptDismissed] = useState(false);
  const [isPostPurchaseActivation, setIsPostPurchaseActivation] = useState(false);
  const [transactions, setTransactions] = useState<Transaction[]>([]);
  const [loading, setLoading] = useState(true);
  const [cancelling, setCancelling] = useState(false);
  const [actionLoading, setActionLoading] = useState(false);
  const [showCancelModal, setShowCancelModal] = useState(false);
  const [cancelReason, setCancelReason] = useState("");
  const [cancelAtCycleEnd, setCancelAtCycleEnd] = useState(true);
  const [feedback, setFeedback] = useState<{ type: "success" | "error"; message: string } | null>(null);

  const companyId = activeCompany?.id;

  const fetchData = useCallback(async (showSpinner = true) => {
    if (!companyId) return;
    if (showSpinner) {
      setLoading(true);
    }
    try {
      const [subRes, invRes, txnRes] = await Promise.all([
        api.get(`/api/v1/billing/subscription/?company_id=${companyId}`),
        api.get(`/api/v1/billing/invoices/?company_id=${companyId}`),
        api.get(`/api/v1/billing/payments/?company_id=${companyId}`),
      ]);

      const effectiveSub = subRes.data?.latest_subscription || subRes.data?.subscription || null;
      setSubInfo(effectiveSub);
      setEntitlements(subRes.data?.entitlements || null);
      setPeriods(Array.isArray(subRes.data?.periods) ? subRes.data.periods : []);

      if (subRes.data?.daily_usage) {
        setDailyUsage(subRes.data.daily_usage);
      }

      if (invRes.data?.invoices) {
        setInvoices(invRes.data.invoices);
      }

      if (txnRes.data?.transactions) {
        setTransactions(txnRes.data.transactions);
      }
    } catch (err: unknown) {
      console.warn("Failed to load billing details:", err);
      setFeedback({
        type: "error",
        message: getBillingErrorMessage(err, "Could not load subscription details."),
      });
    } finally {
      setLoading(false);
    }
  }, [companyId]);

  useEffect(() => {
    const timer = setTimeout(() => {
      void fetchData(false);
      if (typeof window !== "undefined") {
        const params = new URLSearchParams(window.location.search);
        if (params.get("activated") === "true") {
          setIsPostPurchaseActivation(true);
          setFeedback({
            type: "success",
            message: "Subscription authorized! Your recurring plan is now active and your GST tax invoice is available below.",
          });
        } else if (params.get("plan_changed") === "true") {
          setFeedback({
            type: "success",
            message: "Your plan change has been scheduled for your next billing cycle.",
          });
        }

        // PWA / browser-refresh recovery if user closed or refreshed mid-checkout
        const pendingRaw = window.localStorage.getItem("srilekh_pending_rzp_checkout");
        if (pendingRaw && activeCompany?.id) {
          window.localStorage.removeItem("srilekh_pending_rzp_checkout");
          void api.post("/api/v1/billing/subscriptions/reconcile/", { company_id: activeCompany.id }).then(() => {
            void fetchData(false);
          }).catch(() => {});
        }
      }
    }, 0);
    return () => clearTimeout(timer);
  }, [fetchData, activeCompany?.id]);

  const handleCancelSubscription = async () => {
    if (!activeCompany?.id) return;
    setCancelling(true);
    try {
      const res = await api.post("/api/v1/billing/subscription/cancel/", {
        company_id: activeCompany.id,
        cancel_at_cycle_end: cancelAtCycleEnd,
        reason: cancelReason || "Customer cancelled from settings dashboard",
      });

      if (res.data?.success) {
        setFeedback({
          type: "success",
          message: res.data.message || "Subscription cancelled.",
        });
        setShowCancelModal(false);
        void fetchData(true);
      }
    } catch (err: unknown) {
      setFeedback({
        type: "error",
        message: getBillingErrorMessage(err, "Failed to cancel subscription."),
      });
    } finally {
      setCancelling(false);
    }
  };

  const handleLifecycleAction = async (endpoint: string, successMsg: string) => {
    if (!activeCompany?.id) return;
    setActionLoading(true);
    try {
      const res = await api.post(endpoint, { company_id: activeCompany.id });
      if (res.data?.success) {
        setFeedback({ type: "success", message: res.data.message || successMsg });
        void fetchData(true);
      }
    } catch (err: unknown) {
      setFeedback({ type: "error", message: getBillingErrorMessage(err, "Subscription action failed.") });
    } finally {
      setActionLoading(false);
    }
  };

  const handleDownloadInvoice = async (invoiceId: string, invoiceNumber: string) => {
    if (!activeCompany?.id) return;
    try {
      const token = getAccessToken();
      const res = await fetch(
        `${API_BASE_URL}/api/v1/billing/invoices/${invoiceId}/download/?company_id=${activeCompany.id}`,
        {
          headers: {
            Authorization: `Bearer ${token}`,
            "X-Company-ID": activeCompany.id,
          },
        }
      );

      if (!res.ok) {
        throw new Error("Failed to download invoice PDF");
      }

      const blob = await res.blob();
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${invoiceNumber}.pdf`;
      document.body.appendChild(a);
      a.click();
      window.URL.revokeObjectURL(url);
      document.body.removeChild(a);
    } catch (err: unknown) {
      alert("Could not download invoice PDF: " + getBillingErrorMessage(err, "Unknown error"));
    }
  };

  const handleRecordPurchase = async (invoiceId: string, invoiceNumber: string) => {
    if (!activeCompany?.id) return;
    setRecordingInvoiceId(invoiceId);
    try {
      const res = await api.post(
        `/api/v1/billing/invoices/${invoiceId}/record-purchase/`,
        { company_id: activeCompany.id }
      );
      if (res.data?.success) {
        setInvoices((prev) =>
          prev.map((inv) =>
            inv.id === invoiceId
              ? {
                  ...inv,
                  recorded_voucher_id: res.data.voucher_id,
                  recorded_voucher_number: res.data.voucher_number,
                }
              : inv
          )
        );
        setPromptDismissed(true);
        setFeedback({
          type: "success",
          message:
            res.data.message ||
            `Subscription bill ${invoiceNumber} added to Purchase Bills (${res.data.voucher_number}).`,
        });
      }
    } catch (err: unknown) {
      setFeedback({
        type: "error",
        message: getBillingErrorMessage(err, "Could not add subscription bill to Purchase Bills."),
      });
    } finally {
      setRecordingInvoiceId(null);
    }
  };

  if (!activeCompany) {
    return (
      <div className="p-8 text-center text-muted-foreground text-sm">
        Please select an active company workspace to view billing details.
      </div>
    );
  }

  if (loading) {
    return (
      <div className="p-12 flex flex-col items-center justify-center gap-3 text-muted-foreground text-xs">
        <Loader2 className="w-6 h-6 animate-spin text-primary" />
        <span>Loading subscription &amp; billing data...</span>
      </div>
    );
  }

  const fastDailyLimit = subInfo?.plan?.limits?.ocr_fast_daily ?? 2;
  const deepDailyLimit = subInfo?.plan?.limits?.ocr_deep_daily ?? 0;
  const fastScansPercent = Math.min(100, Math.round((dailyUsage.ocr_fast_scans / (fastDailyLimit || 1)) * 100));
  const deepScansPercent = Math.min(100, Math.round((dailyUsage.ocr_deep_scans / (deepDailyLimit || 1)) * 100));
  const latestUnrecordedPaidInvoice = invoices.find(
    (inv) => inv.status === "paid" && !inv.recorded_voucher_id
  );

  return (
    <div className="space-y-8 max-w-5xl">
      {/* Opt-in prompt after subscription purchase */}
      {isPostPurchaseActivation && !promptDismissed && latestUnrecordedPaidInvoice && (
        <div className="p-4 rounded-xl border border-indigo-200 dark:border-indigo-800 bg-indigo-50/70 dark:bg-indigo-950/40 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs">
          <div className="flex items-start gap-2.5">
            <Receipt className="w-4 h-4 text-indigo-600 dark:text-indigo-400 shrink-0 mt-0.5" />
            <div>
              <p className="font-bold text-foreground">
                Add this subscription bill to your Purchase Bills?
              </p>
              <p className="text-muted-foreground mt-0.5">
                Record{" "}
                <span className="font-mono font-semibold text-foreground">
                  {latestUnrecordedPaidInvoice.invoice_number}
                </span>{" "}
                (₹{latestUnrecordedPaidInvoice.total_amount_rupees}) as a Software &amp; SaaS
                Subscription expense with Input GST in your company accounts.
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <button
              onClick={() =>
                void handleRecordPurchase(
                  latestUnrecordedPaidInvoice.id,
                  latestUnrecordedPaidInvoice.invoice_number
                )
              }
              disabled={recordingInvoiceId === latestUnrecordedPaidInvoice.id}
              className="px-3 py-1.5 rounded-lg bg-primary text-primary-foreground font-semibold hover:bg-primary/90 inline-flex items-center gap-1.5 disabled:opacity-50"
            >
              {recordingInvoiceId === latestUnrecordedPaidInvoice.id ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <Receipt className="w-3.5 h-3.5" />
              )}
              <span>Add to Purchase Bills</span>
            </button>
            <button
              onClick={() => setPromptDismissed(true)}
              className="px-2.5 py-1.5 rounded-lg text-muted-foreground hover:bg-muted font-medium"
            >
              Dismiss
            </button>
          </div>
        </div>
      )}

      {/* Feedback Alert */}
      {feedback && (
        <div
          className={`p-4 rounded-xl text-xs flex items-center justify-between gap-3 ${
            feedback.type === "success"
              ? "bg-emerald-50 dark:bg-emerald-950/50 border border-emerald-200 dark:border-emerald-800 text-emerald-800 dark:text-emerald-300"
              : "bg-red-50 dark:bg-red-950/50 border border-red-200 dark:border-red-900 text-red-800 dark:text-red-300"
          }`}
        >
          <div className="flex items-center gap-2">
            {feedback.type === "success" ? (
              <CheckCircle2 className="w-4 h-4 shrink-0" />
            ) : (
              <AlertCircle className="w-4 h-4 shrink-0" />
            )}
            <span>{feedback.message}</span>
          </div>
          <button
            onClick={() => setFeedback(null)}
            className="text-muted-foreground hover:text-foreground text-xs font-bold"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Pending / Halted Recovery Banner */}
      {subInfo && (subInfo.status === "pending" || subInfo.status === "halted") && (
        <div className={`p-4 rounded-2xl border flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 text-xs ${
          subInfo.status === "halted"
            ? "bg-rose-500/10 border-rose-500/30 text-rose-800 dark:text-rose-200"
            : "bg-amber-500/10 border-amber-500/30 text-amber-800 dark:text-amber-200"
        }`}>
          <div className="flex items-start gap-2.5">
            <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
            <div className="space-y-1">
              <div className="font-bold">
                {subInfo.status === "halted"
                  ? "Automatic Collection Halted — Action Required"
                  : "Renewal Payment Pending — Grace Period Active"}
              </div>
              <p className="text-[11px] opacity-90">
                {subInfo.status === "halted"
                  ? "Automatic payment retries were exhausted. Please update your payment method or start a new subscription to restore paid features."
                  : `Your scheduled renewal charge failed. Automatic collection will be retried. Access remains active${subInfo.grace_until ? ` during grace period until ${new Date(subInfo.grace_until).toLocaleDateString("en-IN")}` : ""}.`}
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <Link
              href="/pricing"
              className="px-3 py-1.5 rounded-lg bg-foreground text-background font-bold text-xs"
            >
              Update / Re-subscribe
            </Link>
          </div>
        </div>
      )}

      {/* Pending Scheduled Plan Change Banner */}
      {subInfo?.pending_plan && (
        <div className="p-4 rounded-2xl border border-blue-500/30 bg-blue-500/10 text-xs flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
          <div className="space-y-0.5">
            <div className="font-bold text-blue-900 dark:text-blue-200">
              Scheduled Plan Change: {subInfo.pending_plan.name} ({subInfo.pending_plan.billing_interval})
            </div>
            <p className="text-[11px] text-blue-800/80 dark:text-blue-300/80">
              Takes effect on {subInfo.pending_change_effective_at ? new Date(subInfo.pending_change_effective_at).toLocaleDateString("en-IN") : "next cycle"}.
            </p>
          </div>
          <button
            onClick={() => void handleLifecycleAction("/api/v1/billing/subscriptions/cancel-pending-change/", "Scheduled plan change cancelled.")}
            disabled={actionLoading}
            className="px-3 py-1.5 rounded-lg border border-blue-500/40 font-semibold text-blue-800 dark:text-blue-200 hover:bg-blue-500/10 cursor-pointer"
          >
            Cancel Scheduled Change
          </button>
        </div>
      )}

      {/* 1. Subscription Overview Card */}
      <div className="rounded-2xl border border-border bg-card p-6 shadow-xs space-y-6">
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 border-b border-border pb-6">
          <div className="space-y-1">
            <div className="flex items-center gap-2 flex-wrap">
              <h2 className="text-xl font-bold text-foreground">
                {subInfo ? subInfo.plan.name : "Free Starter Access"}
              </h2>
              <span
                className={`text-[11px] font-bold px-2.5 py-0.5 rounded-full ${
                  subInfo?.status === "active" || (subInfo?.status === "authenticated" && Boolean(subInfo?.trial_end_at))
                    ? "bg-emerald-500/10 text-emerald-700 dark:text-emerald-400 border border-emerald-500/20"
                    : subInfo?.status === "cancelled" || subInfo?.status === "pending"
                    ? "bg-amber-500/10 text-amber-700 dark:text-amber-400 border border-amber-500/20"
                    : subInfo?.status === "halted"
                    ? "bg-rose-500/10 text-rose-700 dark:text-rose-400 border border-rose-500/20"
                    : "bg-slate-500/10 text-slate-700 dark:text-slate-400 border border-slate-500/20"
                }`}
              >
                {subInfo?.status === "authenticated" && subInfo?.trial_end_at
                  ? "FREE TRIAL (AUTOPAY ACTIVE)"
                  : subInfo?.status
                  ? subInfo.status.toUpperCase()
                  : "FREE TIER"}
              </span>
              {subInfo?.subscription_mode === "recurring" && (
                <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-blue-500/10 text-blue-700 dark:text-blue-300 border border-blue-500/20 inline-flex items-center gap-1">
                  <ShieldCheck className="w-3 h-3" />
                  <span>Auto-Renew {subInfo.payment_method_type ? `(${subInfo.payment_method_type.toUpperCase()})` : ""}</span>
                </span>
              )}
            </div>
            <p className="text-xs text-muted-foreground">
              {subInfo
                ? `${subInfo.plan.tagline} • ${subInfo.billing_interval.replace("_", " ")} billing${subInfo.razorpay_subscription_id ? ` • ${subInfo.razorpay_subscription_id}` : ""}`
                : "Basic accounting & invoicing enabled for MSMEs"}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {subInfo?.subscription_mode === "recurring" && subInfo.razorpay_subscription_id && (
              <button
                onClick={() => void handleLifecycleAction("/api/v1/billing/subscriptions/reconcile/", "Synced latest subscription status.")}
                disabled={actionLoading}
                className="px-3 py-2 bg-card hover:bg-muted border border-border rounded-xl text-xs font-semibold text-foreground inline-flex items-center gap-1.5 cursor-pointer"
                title="Sync latest status & invoices"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${actionLoading ? "animate-spin" : ""}`} />
                <span>Sync Status</span>
              </button>
            )}

            <Link
              href="/pricing"
              className="px-4 py-2 bg-[#162C5B] hover:bg-[#0F1E3D] dark:bg-[#E28123] dark:hover:bg-[#c86815] text-white rounded-xl text-xs font-bold transition-all shadow-xs inline-flex items-center gap-1.5"
            >
              <span>{subInfo ? "Upgrade / Change Plan" : "Upgrade to Pro"}</span>
              <ArrowUpRight className="w-3.5 h-3.5" />
            </Link>

            {subInfo && subInfo.subscription_mode === "recurring" && subInfo.status === "active" && !["upi", "upi_autopay"].includes((subInfo.payment_method_type || "").toLowerCase()) && (
              <button
                onClick={() => void handleLifecycleAction("/api/v1/billing/subscriptions/pause/", "Subscription paused.")}
                disabled={actionLoading}
                className="px-3 py-2 bg-card hover:bg-muted border border-border rounded-xl text-xs font-semibold text-amber-600 inline-flex items-center gap-1 cursor-pointer"
              >
                <Pause className="w-3.5 h-3.5" />
                <span>Pause</span>
              </button>
            )}

            {subInfo && subInfo.subscription_mode === "recurring" && subInfo.status === "paused" && (
              <button
                onClick={() => void handleLifecycleAction("/api/v1/billing/subscriptions/resume/", "Subscription resumed.")}
                disabled={actionLoading}
                className="px-3 py-2 bg-emerald-600 hover:bg-emerald-700 text-white rounded-xl text-xs font-semibold inline-flex items-center gap-1 cursor-pointer"
              >
                <Play className="w-3.5 h-3.5" />
                <span>Resume</span>
              </button>
            )}

            {subInfo && ["active", "authenticated", "pending", "paused"].includes(subInfo.status) && (
              <button
                onClick={() => setShowCancelModal(true)}
                className="px-3 py-2 bg-card hover:bg-muted border border-border rounded-xl text-xs font-semibold text-rose-600 dark:text-rose-400 transition-colors cursor-pointer"
              >
                Cancel Subscription
              </button>
            )}
          </div>
        </div>

        {/* Subscription Meta Grid */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 text-xs">
          <div className="p-3 bg-muted/30 rounded-xl border border-border/60">
            <span className="text-muted-foreground block text-[11px]">Renewal Amount</span>
            <span className="text-sm font-bold text-foreground mt-0.5 block">
              {subInfo ? `₹${subInfo.plan.total_amount_rupees}` : "₹0.00"}
            </span>
          </div>

          <div className="p-3 bg-muted/30 rounded-xl border border-border/60">
            <span className="text-muted-foreground block text-[11px]">Next Billing Date</span>
            <span className="text-sm font-bold text-foreground mt-0.5 block">
              {subInfo?.next_billing_at
                ? new Date(subInfo.next_billing_at).toLocaleDateString("en-IN")
                : subInfo?.status === "cancelled"
                ? "No future renewals"
                : "N/A"}
            </span>
          </div>

          <div className="p-3 bg-muted/30 rounded-xl border border-border/60">
            <span className="text-muted-foreground block text-[11px]">Paid-Through Date</span>
            <span className="text-sm font-bold text-foreground mt-0.5 block">
              {subInfo?.current_period_end
                ? new Date(subInfo.current_period_end).toLocaleDateString("en-IN")
                : "Lifetime Basic"}
            </span>
          </div>

          <div className="p-3 bg-muted/30 rounded-xl border border-border/60">
            <span className="text-muted-foreground block text-[11px]">Mandate / Cycles</span>
            <span className="text-sm font-bold text-foreground mt-0.5 block capitalize">
              {subInfo?.subscription_mode === "recurring"
                ? `${subInfo.paid_count ?? 0}/${subInfo.total_count ?? 1} paid (${subInfo.mandate_status || subInfo.status})`
                : entitlements?.access_state
                ? String(entitlements.access_state).replace(/_/g, " ")
                : "Gateway Secured"}
            </span>
          </div>
        </div>
      </div>

      {/* 2. Daily Usage & Operational Quotas */}
      <div className="rounded-2xl border border-border bg-card p-6 shadow-xs space-y-4">
        <div className="space-y-1">
          <h3 className="text-base font-bold text-foreground flex items-center gap-2">
            <Zap className="w-4 h-4 text-amber-500" />
            <span>Today&apos;s AI OCR Automation Usage</span>
          </h3>
          <p className="text-xs text-muted-foreground">
            Daily scan limits reset every night at 00:00 IST. Core double-entry accounting is never rate-limited.
          </p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-2">
          {/* Fast Model */}
          <div className="p-4 rounded-xl border border-border bg-muted/20 space-y-2">
            <div className="flex items-center justify-between text-xs">
              <span className="font-semibold text-foreground">Printed Bill &amp; Bank OCR (Fast Model)</span>
              <span className="text-muted-foreground font-mono">
                {dailyUsage.ocr_fast_scans} / {fastDailyLimit} scans
              </span>
            </div>
            <div className="w-full h-2 rounded-full bg-border overflow-hidden">
              <div
                className={`h-full transition-all duration-300 ${
                  fastScansPercent >= 100 ? "bg-red-500" : fastScansPercent >= 80 ? "bg-amber-500" : "bg-emerald-500"
                }`}
                style={{ width: `${fastScansPercent}%` }}
              />
            </div>
          </div>

          {/* Deep Model */}
          <div className="p-4 rounded-xl border border-border bg-muted/20 space-y-2">
            <div className="flex items-center justify-between text-xs">
              <span className="font-semibold text-foreground">Handwritten Bill OCR (Deep Model)</span>
              <span className="text-muted-foreground font-mono">
                {dailyUsage.ocr_deep_scans} / {deepDailyLimit} scans
              </span>
            </div>
            <div className="w-full h-2 rounded-full bg-border overflow-hidden">
              <div
                className={`h-full transition-all duration-300 ${
                  deepScansPercent >= 100 ? "bg-red-500" : deepScansPercent >= 80 ? "bg-amber-500" : "bg-emerald-500"
                }`}
                style={{ width: `${deepScansPercent}%` }}
              />
            </div>
          </div>
        </div>
      </div>

      {/* 3. Billing Invoices & Receipts Table */}
      <div className="rounded-2xl border border-border bg-card shadow-xs overflow-hidden">
        <div className="p-6 border-b border-border flex items-center justify-between">
          <div className="space-y-1">
            <h3 className="text-base font-bold text-foreground flex items-center gap-2">
              <FileText className="w-4 h-4 text-blue-600" />
              <span>Tax Invoices &amp; Receipts</span>
            </h3>
            <p className="text-xs text-muted-foreground">
              Official computer-generated tax invoices for subscription purchases.
            </p>
          </div>
          <button
            onClick={() => void fetchData(true)}
            className="p-2 rounded-lg hover:bg-muted text-muted-foreground hover:text-foreground transition-colors"
            title="Refresh Invoices"
          >
            <RefreshCw className="w-4 h-4" />
          </button>
        </div>

        {invoices.length === 0 ? (
          <div className="p-8 text-center text-muted-foreground text-xs">
            No subscription invoices have been generated for this company yet.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-muted/40 text-muted-foreground border-b border-border">
                <tr>
                  <th className="py-3 px-4 font-semibold">Invoice No</th>
                  <th className="py-3 px-4 font-semibold">Date</th>
                  <th className="py-3 px-4 font-semibold">Plan Description</th>
                  <th className="py-3 px-4 font-semibold text-right">Taxable</th>
                  <th className="py-3 px-4 font-semibold text-right">Total (INR)</th>
                  <th className="py-3 px-4 font-semibold text-center">Status</th>
                  <th className="py-3 px-4 font-semibold text-center">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {invoices.map((inv) => (
                  <tr key={inv.id} className="hover:bg-muted/20">
                    <td className="py-3 px-4 font-mono font-bold text-foreground">
                      {inv.invoice_number}
                    </td>
                    <td className="py-3 px-4 text-muted-foreground">
                      {new Date(inv.invoice_date).toLocaleDateString("en-IN")}
                    </td>
                    <td className="py-3 px-4 text-foreground font-medium">
                      {inv.plan_name}
                    </td>
                    <td className="py-3 px-4 text-right text-muted-foreground font-mono">
                      ₹{inv.taxable_amount_rupees}
                    </td>
                    <td className="py-3 px-4 text-right font-bold text-foreground font-mono">
                      ₹{inv.total_amount_rupees}
                    </td>
                    <td className="py-3 px-4 text-center">
                      <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                        inv.status === "paid"
                          ? "bg-emerald-500/10 text-emerald-700 dark:text-emerald-400"
                          : inv.status === "refunded" || inv.status === "partially_refunded"
                          ? "bg-amber-500/10 text-amber-700 dark:text-amber-400"
                          : "bg-slate-500/10 text-slate-700 dark:text-slate-400"
                      }`}>
                        {inv.status.toUpperCase()}
                      </span>
                      {inv.credit_note_number && (
                        <div className="text-[10px] text-muted-foreground font-mono mt-0.5">
                          CN: {inv.credit_note_number}
                        </div>
                      )}
                    </td>
                    <td className="py-3 px-4 text-center">
                      <div className="inline-flex items-center gap-2 flex-wrap justify-center">
                        <button
                          onClick={() => handleDownloadInvoice(inv.id, inv.invoice_number)}
                          className="p-1.5 rounded-lg hover:bg-muted text-primary inline-flex items-center gap-1 text-xs font-semibold"
                          title="Download PDF"
                        >
                          <Download className="w-3.5 h-3.5" />
                          <span>PDF</span>
                        </button>
                        {inv.recorded_voucher_id ? (
                          <Link
                            href="/purchases"
                            className="px-2 py-1 rounded-lg bg-emerald-500/10 text-emerald-700 dark:text-emerald-400 inline-flex items-center gap-1 text-[11px] font-semibold hover:bg-emerald-500/20"
                            title={`Recorded as ${inv.recorded_voucher_number || "Purchase Bill"}`}
                          >
                            <CheckCircle2 className="w-3 h-3" />
                            <span>In Purchases</span>
                          </Link>
                        ) : (
                          (inv.status === "paid" || inv.status === "partially_refunded") && (
                            <button
                              onClick={() => void handleRecordPurchase(inv.id, inv.invoice_number)}
                              disabled={recordingInvoiceId === inv.id}
                              className="px-2 py-1 rounded-lg border border-border hover:bg-muted text-foreground inline-flex items-center gap-1 text-[11px] font-semibold disabled:opacity-50"
                              title="Record this subscription bill as an expense in Purchase Bills"
                            >
                              {recordingInvoiceId === inv.id ? (
                                <Loader2 className="w-3 h-3 animate-spin" />
                              ) : (
                                <Receipt className="w-3 h-3 text-indigo-600 dark:text-indigo-400" />
                              )}
                              <span>Add to Purchases</span>
                            </button>
                          )
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* 4. Payment Transactions Log */}
      <div className="rounded-2xl border border-border bg-card shadow-xs overflow-hidden">
        <div className="p-6 border-b border-border">
          <h3 className="text-base font-bold text-foreground flex items-center gap-2">
            <CreditCard className="w-4 h-4 text-emerald-600" />
            <span>Payment Transaction Log</span>
          </h3>
          <p className="text-xs text-muted-foreground mt-1">
            Authoritative subscription payment history for this workspace.
          </p>
        </div>

        {transactions.length === 0 ? (
          <div className="p-8 text-center text-muted-foreground text-xs">
            No payment transactions recorded for this workspace.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-muted/40 text-muted-foreground border-b border-border">
                <tr>
                  <th className="py-3 px-4 font-semibold">Transaction ID</th>
                  <th className="py-3 px-4 font-semibold">Payment ID</th>
                  <th className="py-3 px-4 font-semibold">Date</th>
                  <th className="py-3 px-4 font-semibold text-right">Amount</th>
                  <th className="py-3 px-4 font-semibold text-center">Verified</th>
                  <th className="py-3 px-4 font-semibold text-center">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {transactions.map((txn) => (
                  <tr key={txn.id} className="hover:bg-muted/20">
                    <td className="py-3 px-4 font-mono text-foreground font-semibold">
                      {txn.transaction_number}
                    </td>
                    <td className="py-3 px-4 font-mono text-muted-foreground">
                      {txn.razorpay_payment_id || "Pending"}
                    </td>
                    <td className="py-3 px-4 text-muted-foreground">
                      {new Date(txn.created_at).toLocaleDateString("en-IN")}
                    </td>
                    <td className="py-3 px-4 text-right font-bold text-foreground font-mono">
                      ₹{txn.amount_rupees}
                    </td>
                    <td className="py-3 px-4 text-center">
                      {txn.signature_verified ? (
                        <CheckCircle2 className="w-4 h-4 text-emerald-600 inline-block" />
                      ) : (
                        <Clock className="w-4 h-4 text-amber-500 inline-block" />
                      )}
                    </td>
                    <td className="py-3 px-4 text-center">
                      <span
                        className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${
                          txn.status === "captured"
                            ? "bg-emerald-500/10 text-emerald-700 dark:text-emerald-400"
                            : txn.status === "failed"
                            ? "bg-red-500/10 text-red-700 dark:text-red-400"
                            : "bg-slate-500/10 text-slate-700 dark:text-slate-400"
                        }`}
                      >
                        {txn.status.toUpperCase()}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* Cancellation Confirmation Modal */}
      {showCancelModal && (
        <div className="fixed inset-0 z-50 bg-black/50 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-card border border-border rounded-2xl max-w-md w-full p-6 space-y-4 shadow-xl">
            <h4 className="text-base font-bold text-foreground">Cancel Subscription</h4>
            <p className="text-xs text-muted-foreground leading-relaxed">
              Are you sure you want to cancel your subscription? Your access to plan features will
              remain active until{" "}
              <strong>
                {subInfo?.current_period_end
                  ? new Date(subInfo.current_period_end).toLocaleDateString("en-IN")
                  : "the end of your billing cycle"}
              </strong>
              . Your historical financial records will remain completely intact.
            </p>

            <div className="space-y-2 text-xs">
              <label className="flex items-center gap-2 cursor-pointer">
                <input
                  type="radio"
                  checked={cancelAtCycleEnd}
                  onChange={() => setCancelAtCycleEnd(true)}
                />
                <span>Cancel at end of current billing period (Recommended — retain paid access)</span>
              </label>
              <label className="flex items-center gap-2 cursor-pointer text-rose-600 dark:text-rose-400">
                <input
                  type="radio"
                  checked={!cancelAtCycleEnd}
                  onChange={() => setCancelAtCycleEnd(false)}
                />
                <span>Cancel immediately (stops renewals &amp; ends access now)</span>
              </label>
            </div>

            <div className="space-y-1.5">
              <label className="text-xs font-semibold text-foreground">Reason for cancellation (optional):</label>
              <textarea
                value={cancelReason}
                onChange={(e) => setCancelReason(e.target.value)}
                placeholder="Let us know how we can improve SriLekh..."
                className="w-full text-xs p-2.5 rounded-xl border border-border bg-muted/20 outline-none focus:ring-1 focus:ring-primary min-h-[70px]"
              />
            </div>

            <div className="flex items-center justify-end gap-2 pt-2">
              <button
                onClick={() => setShowCancelModal(false)}
                disabled={cancelling}
                className="px-4 py-2 rounded-xl text-xs font-semibold text-muted-foreground hover:bg-muted"
              >
                Keep Subscription
              </button>
              <button
                onClick={handleCancelSubscription}
                disabled={cancelling}
                className="px-4 py-2 bg-rose-600 hover:bg-rose-700 text-white rounded-xl text-xs font-bold flex items-center gap-1.5"
              >
                {cancelling ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : null}
                <span>Confirm Cancellation</span>
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
