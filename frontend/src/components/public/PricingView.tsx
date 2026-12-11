"use client";

import React, { useState, useEffect, useSyncExternalStore } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  Check,
  X,
  Sparkles,
  Zap,
  ShieldCheck,
  Building,
  ArrowRight,
  Loader2,
  CheckCircle2,
  AlertCircle,
} from "lucide-react";
import api from "@/utils/api";
import { isAuthenticated } from "@/utils/auth";
import { useCompany } from "@/context/CompanyContext";
import { openRazorpayCheckout, RazorpayErrorPayload } from "@/lib/billing/razorpay-checkout";

function extractCheckoutErrorMessage(err: unknown, fallback: string): string {
  if (err && typeof err === "object") {
    const axiosLike = err as { response?: { data?: { error?: string; detail?: string } }; message?: string; description?: string; reason?: string };
    return (
      axiosLike.response?.data?.error ||
      axiosLike.response?.data?.detail ||
      axiosLike.description ||
      axiosLike.reason ||
      axiosLike.message ||
      fallback
    );
  }
  return fallback;
}

interface Plan {
  id: string;
  plan_code?: string;
  name: string;
  tagline: string;
  description: string;
  target_persona: string;
  billing_interval: string;
  trial_days?: number;
  base_amount_paise: number;
  base_amount_rupees: string;
  tax_amount_rupees: string;
  total_amount_rupees: string;
  total_amount_paise: number;
  tier_order: number;
  features: Record<string, boolean>;
  limits: {
    ocr_fast_daily: number;
    ocr_deep_daily: number;
  };
}

interface ActiveSubMeta {
  planId: string;
  mode: string;
  status: string;
  paymentMethod: string;
}

const STATIC_FALLBACK_PLANS: Plan[] = [
  {
    id: "starter",
    name: "Starter",
    tagline: "Micro-Retail / Dukaan",
    description: "Essential double-entry accounting, GST invoicing, B2B network, and daily OCR automation for micro-retailers.",
    target_persona: "Micro-Retail / Dukaan",
    billing_interval: "annual",
    base_amount_paise: 59900,
    base_amount_rupees: "599.00",
    tax_amount_rupees: "107.82",
    total_amount_rupees: "706.82",
    total_amount_paise: 70682,
    tier_order: 1,
    features: {
      b2b_edi_network: true,
      sales_invoicing: true,
      double_entry_accounting: true,
      gst_compliance: true,
      inventory_management: true,
      banking_reconciliation: true,
      offline_pwa: true,
      audit_trail: true,
      bi_sales_timeline: false,
      bi_monthly_trajectory: false,
      bi_brand_mix: false,
      bi_sales_forecast: false,
      bi_rfm_segmentation: false,
      bi_inventory_turnover: false,
      bi_pareto_matrix: false,
      bi_churn_radar: false,
      bi_cash_cycle: false,
    },
    limits: {
      ocr_fast_daily: 5,
      ocr_deep_daily: 1,
    },
  },
  {
    id: "growth",
    name: "Growth",
    tagline: "Small Retail & Traders",
    description: "Comprehensive accounting plus Business Analytics, 7-day sales trends, brand contribution mix, and higher OCR capacity.",
    target_persona: "Small Retail & Traders",
    billing_interval: "annual",
    base_amount_paise: 149900,
    base_amount_rupees: "1499.00",
    tax_amount_rupees: "269.82",
    total_amount_rupees: "1768.82",
    total_amount_paise: 176882,
    tier_order: 2,
    features: {
      b2b_edi_network: true,
      sales_invoicing: true,
      double_entry_accounting: true,
      gst_compliance: true,
      inventory_management: true,
      banking_reconciliation: true,
      offline_pwa: true,
      audit_trail: true,
      bi_sales_timeline: true,
      bi_monthly_trajectory: true,
      bi_brand_mix: true,
      bi_sales_forecast: false,
      bi_rfm_segmentation: false,
      bi_inventory_turnover: false,
      bi_pareto_matrix: false,
      bi_churn_radar: false,
      bi_cash_cycle: false,
    },
    limits: {
      ocr_fast_daily: 15,
      ocr_deep_daily: 3,
    },
  },
  {
    id: "pro_ai",
    name: "Pro AI",
    tagline: "Wholesalers & Stockists",
    description: "Predictive 30-day sales forecasting, RFM customer segmentation, inventory turnover analytics, and expanded OCR automation.",
    target_persona: "Wholesalers & Stockists",
    billing_interval: "annual",
    base_amount_paise: 259900,
    base_amount_rupees: "2599.00",
    tax_amount_rupees: "467.82",
    total_amount_rupees: "3066.82",
    total_amount_paise: 306682,
    tier_order: 3,
    features: {
      b2b_edi_network: true,
      sales_invoicing: true,
      double_entry_accounting: true,
      gst_compliance: true,
      inventory_management: true,
      banking_reconciliation: true,
      offline_pwa: true,
      audit_trail: true,
      bi_sales_timeline: true,
      bi_monthly_trajectory: true,
      bi_brand_mix: true,
      bi_sales_forecast: true,
      bi_rfm_segmentation: true,
      bi_inventory_turnover: true,
      bi_pareto_matrix: false,
      bi_churn_radar: false,
      bi_cash_cycle: false,
    },
    limits: {
      ocr_fast_daily: 35,
      ocr_deep_daily: 6,
    },
  },
  {
    id: "enterprise",
    name: "Enterprise",
    tagline: "Large Distributors",
    description: "Full platform access with 80/20 Pareto Matrix, Churn Radar, Cash Conversion Cycle analytics, and high-volume OCR scanning.",
    target_persona: "Large Distributors",
    billing_interval: "annual",
    base_amount_paise: 399900,
    base_amount_rupees: "3999.00",
    tax_amount_rupees: "719.82",
    total_amount_rupees: "4718.82",
    total_amount_paise: 471882,
    tier_order: 4,
    features: {
      b2b_edi_network: true,
      sales_invoicing: true,
      double_entry_accounting: true,
      gst_compliance: true,
      inventory_management: true,
      banking_reconciliation: true,
      offline_pwa: true,
      audit_trail: true,
      bi_sales_timeline: true,
      bi_monthly_trajectory: true,
      bi_brand_mix: true,
      bi_sales_forecast: true,
      bi_rfm_segmentation: true,
      bi_inventory_turnover: true,
      bi_pareto_matrix: true,
      bi_churn_radar: true,
      bi_cash_cycle: true,
    },
    limits: {
      ocr_fast_daily: 100,
      ocr_deep_daily: 20,
    },
  },
];

export function PricingView({ embeddedInPricingPage = false }: { embeddedInPricingPage?: boolean }) {
  const router = useRouter();
  const { activeCompany, availableCompanies, refreshCompanies } = useCompany();
  const [plans, setPlans] = useState<Plan[]>(STATIC_FALLBACK_PLANS);
  const [billingInterval, setBillingInterval] = useState<"annual" | "monthly" | "quarterly">("annual");
  const [processingPlanId, setProcessingPlanId] = useState<string | null>(null);
  const [processingMode, setProcessingMode] = useState<"trial" | "direct" | null>(null);
  const [checkoutError, setCheckoutError] = useState<string | null>(null);
  const [checkoutNotice, setCheckoutNotice] = useState<string | null>(null);
  const [currentSubPlanId, setCurrentSubPlanId] = useState<string | null>(null);
  const [activeSubMeta, setActiveSubMeta] = useState<ActiveSubMeta | null>(null);
  const [trialEligible, setTrialEligible] = useState<boolean>(true);
  const [isTrialMode, setIsTrialMode] = useState<boolean>(false);
  const [trialConfirmPlan, setTrialConfirmPlan] = useState<Plan | null>(null);

  useEffect(() => {
    if (typeof window !== "undefined") {
      const params = new URLSearchParams(window.location.search);
      if (params.get("trial") === "1") {
        setIsTrialMode(true);
      }
    }
  }, []);

  const isAuthed = useSyncExternalStore(
    (onStoreChange) => {
      if (typeof window === "undefined") return () => {};
      window.addEventListener("vouch:auth-session-updated", onStoreChange);
      window.addEventListener("vouch:auth-session-cleared", onStoreChange);
      return () => {
        window.removeEventListener("vouch:auth-session-updated", onStoreChange);
        window.removeEventListener("vouch:auth-session-cleared", onStoreChange);
      };
    },
    () => isAuthenticated(),
    () => false
  );

  const targetCompany = activeCompany || availableCompanies[0] || null;

  useEffect(() => {
    if (isAuthed && !targetCompany) {
      void refreshCompanies();
    }
  }, [isAuthed, targetCompany, refreshCompanies]);

  useEffect(() => {
    let active = true;
    async function fetchPlansAndSub() {
      try {
        const res = await api.get("/api/v1/billing/plans/");
        if (active && res.data?.success && Array.isArray(res.data.plans) && res.data.plans.length > 0) {
          setPlans(res.data.plans);
        }
      } catch (err) {
        console.warn("Could not fetch live plans, using verified matrix fallback.", err);
      }

      if (isAuthed && targetCompany?.id) {
        try {
          const subRes = await api.get(`/api/v1/billing/subscription/?company_id=${targetCompany.id}`);
          if (!active) return;
          if (typeof subRes.data?.trial_eligible === "boolean") {
            setTrialEligible(subRes.data.trial_eligible);
          }
          if (subRes.data?.subscription?.plan?.id && subRes.data?.subscription?.is_currently_active) {
            const sub = subRes.data.subscription;
            setCurrentSubPlanId(sub.plan.id);
            setActiveSubMeta({
              planId: sub.plan.id,
              mode: sub.subscription_mode || "legacy_order",
              status: sub.status,
              paymentMethod: sub.payment_method_type || "",
            });
          } else {
            setCurrentSubPlanId(null);
            setActiveSubMeta(null);
          }
        } catch {
          if (active) {
            setCurrentSubPlanId(null);
            setActiveSubMeta(null);
          }
        }
      }
    }

    fetchPlansAndSub();
    return () => {
      active = false;
    };
  }, [isAuthed, targetCompany?.id]);

  const handleSelectPlan = async (plan: Plan, opts?: { startTrial?: boolean }) => {
    setCheckoutError(null);
    setCheckoutNotice(null);
    const startTrial = Boolean(opts?.startTrial);

    // If not authenticated, redirect to register/login with intent
    if (!isAuthed) {
      router.push(`/register?plan=${plan.id}${startTrial ? "&trial=1" : ""}`);
      return;
    }

    if (!targetCompany?.id) {
      setCheckoutError("Please select or create an active company workspace to assign the subscription.");
      return;
    }

    setProcessingPlanId(plan.id);
    setProcessingMode(startTrial ? "trial" : "direct");

    try {
      // If company already has an active recurring Card/eMandate subscription, switch plan via Razorpay Update API
      if (
        activeSubMeta &&
        activeSubMeta.mode === "recurring" &&
        activeSubMeta.status === "active" &&
        activeSubMeta.planId !== plan.id &&
        !["upi", "upi_autopay"].includes((activeSubMeta.paymentMethod || "").toLowerCase())
      ) {
        const changeRes = await api.post("/api/v1/billing/subscriptions/change-plan/", {
          company_id: targetCompany.id,
          new_plan_id: plan.id,
          schedule_mode: "cycle_end",
        });
        if (changeRes.data?.success) {
          router.push("/settings/billing?plan_changed=true");
          return;
        }
      }

      // 1. Create real Razorpay Subscription on backend (POST /v1/subscriptions)
      const subRes = await api.post("/api/v1/billing/subscriptions/create/", {
        plan_id: plan.id,
        company_id: targetCompany.id,
        start_trial: startTrial,
      });

      const checkout = subRes.data?.checkout;
      const subscriptionId = checkout?.subscription_id || subRes.data?.subscription_id;
      const razorpayKeyId = checkout?.key_id || subRes.data?.key_id || process.env.NEXT_PUBLIC_RAZORPAY_KEY_ID || "";

      if (!subRes.data?.success || !subscriptionId) {
        throw new Error(subRes.data?.error || "Failed to initialize recurring Razorpay subscription.");
      }

      if (typeof window !== "undefined") {
        window.localStorage.setItem(
          "srilekh_pending_rzp_checkout",
          JSON.stringify({ companyId: targetCompany.id, subscriptionId, planId: plan.id, ts: Date.now() })
        );
      }

      // 2. Open Razorpay Standard Checkout with subscription_id for mandate authorization
      await openRazorpayCheckout({
        key: razorpayKeyId,
        subscriptionId,
        name: "SriLekh Accounting",
        description: startTrial
          ? `${plan.name} — ${plan.trial_days ?? 7}-Day Free Trial (Confirm Payment Method; Debited After Trial Ends)`
          : `${plan.name} (${plan.billing_interval.replace("_", " ")}) Subscription (+ 18% GST)`,
        prefill: {
          name: targetCompany.name,
          email: targetCompany.email || "",
          contact: targetCompany.phone || "",
        },
        notes: {
          company_id: targetCompany.id,
          plan_id: plan.id,
        },
        onSuccess: async (paymentData) => {
          try {
            // 3. Cryptographically verify subscription checkout callback on backend
            const verifyRes = await api.post("/api/v1/billing/subscriptions/verify/", {
              company_id: targetCompany.id,
              razorpay_subscription_id: paymentData.razorpay_subscription_id || subscriptionId,
              razorpay_payment_id: paymentData.razorpay_payment_id,
              razorpay_signature: paymentData.razorpay_signature,
            });

            if (typeof window !== "undefined") {
              window.localStorage.removeItem("srilekh_pending_rzp_checkout");
            }

            if (verifyRes.data?.success) {
              router.push("/settings/billing?activated=true");
            } else {
              setCheckoutError(verifyRes.data?.error || "Subscription verification failed on the server. Please contact support.");
            }
          } catch (err: unknown) {
            setCheckoutError(
              extractCheckoutErrorMessage(err, "Failed to verify subscription authorization with server.")
            );
          } finally {
            setProcessingPlanId(null);
            setProcessingMode(null);
          }
        },
        onError: (err: RazorpayErrorPayload | Error) => {
          setCheckoutError(
            extractCheckoutErrorMessage(err, "Payment authorization failed. Please try again.")
          );
          setProcessingPlanId(null);
          setProcessingMode(null);
        },
        onDismiss: () => {
          if (typeof window !== "undefined") {
            window.localStorage.removeItem("srilekh_pending_rzp_checkout");
          }
          setCheckoutNotice("Subscription checkout was cancelled. No charges were made — click a plan to try again.");
          setProcessingPlanId(null);
          setProcessingMode(null);
        },
      });
    } catch (err: unknown) {
      setCheckoutError(
        extractCheckoutErrorMessage(err, "Checkout failed. Please try again.")
      );
      setProcessingPlanId(null);
      setProcessingMode(null);
    }
  };

  return (
    <div className={embeddedInPricingPage ? "max-w-7xl mx-auto px-6 space-y-12" : "max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-12"}>
      {/* Header */}
      <div className="text-center max-w-3xl mx-auto space-y-4">
        {!embeddedInPricingPage && (
          <>
            <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-blue-50 dark:bg-blue-950/60 border border-blue-200 dark:border-blue-900 text-blue-700 dark:text-blue-300 text-xs font-semibold">
              <Sparkles className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400" />
              <span>Transparent Pricing for Indian Businesses</span>
            </div>
            <h1 className="text-3xl sm:text-5xl font-black tracking-tight text-slate-900 dark:text-white">
              Accounting ERP Built for Indian MSMEs
            </h1>
            <p className="text-base sm:text-lg text-slate-600 dark:text-slate-400">
              Core double-entry accounting and GST compliance are unlocked across all plans.
              Choose the tier that matches your daily OCR scan volume and business analytics needs.
            </p>
          </>
        )}

        {isAuthed && targetCompany ? (
          <div className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-lg bg-emerald-50 dark:bg-emerald-950/50 border border-emerald-200 dark:border-emerald-800 text-xs text-emerald-800 dark:text-emerald-300">
            <Building className="w-3.5 h-3.5" />
            <span>
              Active Workspace: <strong>{targetCompany.name}</strong>
            </span>
          </div>
        ) : !isAuthed ? (
          <div className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-lg bg-muted/70 border border-border text-xs text-muted-foreground">
            <span>
              Already have a SriLekh account?{" "}
              <Link href="/login?next=/pricing" className="font-bold text-primary hover:underline">
                Sign in to subscribe with Razorpay
              </Link>
            </span>
          </div>
        ) : null}

        {/* Dedicated Free Trial Banner when opened via Free Trial CTA */}
        {isTrialMode && trialEligible && (
          <div className="rounded-2xl border border-emerald-500/30 bg-emerald-500/5 p-4 text-left flex flex-col sm:flex-row sm:items-center justify-between gap-3 max-w-3xl mx-auto">
            <div className="space-y-1">
              <div className="flex items-center gap-2">
                <span className="px-2 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wider bg-emerald-500/20 text-emerald-700 dark:text-emerald-300">
                  ₹0 Plan Fee Today
                </span>
                <span className="text-xs font-bold text-foreground">
                  7-Day Free Trial (UPI AutoPay or Card Autopay)
                </span>
              </div>
              <p className="text-xs text-muted-foreground">
                This step is only to confirm your payment method (UPI AutoPay or Card Autopay). Your 7-day free trial starts immediately, and money will be debited only after the free trial ends. Cancel anytime before Day 7.
              </p>
            </div>
            <button
              type="button"
              onClick={() => setIsTrialMode(false)}
              className="text-xs font-semibold text-primary hover:underline shrink-0 cursor-pointer"
            >
              View Direct Paid Plans →
            </button>
          </div>
        )}

        {/* Billing Interval Selector */}
        <div className="flex flex-col items-center gap-2 pt-2">
          <div className="inline-flex items-center p-1 rounded-xl bg-muted border border-border">
            {(["monthly", "quarterly", "annual"] as const).map((intervalKey) => (
              <button
                key={intervalKey}
                type="button"
                onClick={() => setBillingInterval(intervalKey)}
                className={`px-4 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                  billingInterval === intervalKey
                    ? "bg-[#162C5B] dark:bg-[#E28123] text-white shadow-xs"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                {intervalKey === "annual" ? "Annual (Best Value)" : intervalKey === "quarterly" ? "Quarterly" : "Monthly"}
              </button>
            ))}
          </div>
          <p className="text-[11px] text-muted-foreground">
            Recurring billing via Razorpay Mandate (Card, UPI AutoPay, or eMandate). Cancel anytime.
          </p>
        </div>

        {checkoutNotice && !checkoutError && (
          <div role="status" className="p-3 bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-800 rounded-xl text-xs text-amber-800 dark:text-amber-300 flex items-center justify-center gap-2">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{checkoutNotice}</span>
          </div>
        )}

        {checkoutError && (
          <div role="alert" className="p-3 bg-red-50 dark:bg-red-950/50 border border-red-200 dark:border-red-900 rounded-xl text-xs text-red-700 dark:text-red-300 flex items-center justify-center gap-2">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{checkoutError}</span>
          </div>
        )}
      </div>

      {/* Pricing Cards */}
      <div className={embeddedInPricingPage ? "grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6 items-stretch" : "grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6 mt-12"}>
        {(plans.some((p) => p.billing_interval === billingInterval)
          ? plans.filter((p) => p.billing_interval === billingInterval)
          : plans
        ).map((plan) => {
          const isCurrent = currentSubPlanId === plan.id;
          const isPopular = (plan.plan_code || plan.id) === "pro_ai";
          const isProcessing = processingPlanId === plan.id;
          const periodSuffix =
            plan.billing_interval === "monthly"
              ? "/ month"
              : plan.billing_interval === "quarterly"
              ? "/ quarter"
              : "/ year";

          return (
            <div
              key={plan.id}
              className={`relative rounded-2xl p-6 flex flex-col justify-between transition-all duration-200 ${
                isPopular
                  ? "border-2 border-[#162C5B] dark:border-[#E28123] shadow-xl bg-card"
                  : "border border-border bg-card hover:border-border/80 shadow-sm"
              }`}
            >
              {isPopular && (
                <div className="absolute -top-3.5 left-1/2 -translate-x-1/2 px-3 py-0.5 rounded-full bg-[#162C5B] dark:bg-[#E28123] text-white text-[11px] font-bold tracking-wide uppercase shadow-sm">
                  Most Popular
                </div>
              )}

              <div>
                <div className="flex items-center justify-between gap-2">
                  <h3 className="text-xl font-bold text-foreground">{plan.name}</h3>
                  <span className="text-[11px] font-medium px-2 py-0.5 rounded bg-muted text-muted-foreground">
                    {plan.target_persona}
                  </span>
                </div>
                <p className="text-xs text-muted-foreground mt-2 leading-relaxed min-h-[36px]">
                  {plan.description}
                </p>

                {/* Price Display */}
                <div className="mt-6 border-t border-border pt-4">
                  {isTrialMode && trialEligible && (plan.trial_days ?? 7) > 0 && !isCurrent ? (
                    <>
                      <div className="flex items-baseline gap-2">
                        <span className="text-3xl font-extrabold text-emerald-600 dark:text-emerald-400">
                          ₹0
                        </span>
                        <span className="text-xs font-semibold text-emerald-600 dark:text-emerald-400">
                          for {plan.trial_days ?? 7} days
                        </span>
                      </div>
                      <p className="text-[11px] text-muted-foreground mt-0.5">
                        Then ₹{Math.round(parseFloat(plan.base_amount_rupees)).toLocaleString("en-IN")} {periodSuffix} + 18% GST (<strong>₹{plan.total_amount_rupees}</strong>) via Autopay
                      </p>
                    </>
                  ) : (
                    <>
                      <div className="flex items-baseline gap-1">
                        <span className="text-3xl font-extrabold text-foreground">
                          ₹{Math.round(parseFloat(plan.base_amount_rupees)).toLocaleString("en-IN")}
                        </span>
                        <span className="text-xs text-muted-foreground">{periodSuffix}</span>
                      </div>
                      <p className="text-[11px] text-muted-foreground mt-0.5">
                        + 18% GST (₹{plan.tax_amount_rupees}) = <strong>₹{plan.total_amount_rupees}</strong> total
                      </p>
                    </>
                  )}
                </div>

                {/* Key Quota Highlights */}
                <div className="mt-6 space-y-2.5 text-xs">
                  <div className="p-2.5 rounded-xl bg-slate-50 dark:bg-zinc-900 border border-border flex items-center justify-between">
                    <span className="text-muted-foreground font-medium">Printed &amp; Bank OCR</span>
                    <strong className="text-foreground">{plan.limits.ocr_fast_daily} scans/day</strong>
                  </div>
                  <div className="p-2.5 rounded-xl bg-slate-50 dark:bg-zinc-900 border border-border flex items-center justify-between">
                    <span className="text-muted-foreground font-medium">Handwritten OCR</span>
                    <strong className="text-foreground">{plan.limits.ocr_deep_daily} scans/day</strong>
                  </div>
                </div>

                {/* Features List */}
                <ul className="mt-6 space-y-2 text-xs text-muted-foreground border-t border-border pt-4">
                  <li className="flex items-center gap-2 text-foreground font-medium">
                    <Check className="w-4 h-4 text-emerald-600 shrink-0" />
                    <span>Complete Double-Entry Accounting</span>
                  </li>
                  <li className="flex items-center gap-2 text-foreground font-medium">
                    <Check className="w-4 h-4 text-emerald-600 shrink-0" />
                    <span>GST Invoicing &amp; Return JSON</span>
                  </li>
                  <li className="flex items-center gap-2 text-foreground font-medium">
                    <Check className="w-4 h-4 text-emerald-600 shrink-0" />
                    <span>Real-Time Inventory Tracking</span>
                  </li>
                  <li className="flex items-center gap-2 text-foreground font-medium">
                    <Check className="w-4 h-4 text-emerald-600 shrink-0" />
                    <span>Bank Statement Reconciliation</span>
                  </li>
                  <li className="flex items-center gap-2 text-foreground font-medium">
                    <Check className="w-4 h-4 text-emerald-600 shrink-0" />
                    <span>100% Offline-First PWA Billing</span>
                  </li>

                  {/* Tier-Specific BI Highlights */}
                  <li className={`flex items-center gap-2 ${plan.features.bi_sales_timeline ? "text-foreground font-medium" : "text-muted-foreground/60"}`}>
                    {plan.features.bi_sales_timeline ? (
                      <Check className="w-4 h-4 text-emerald-600 shrink-0" />
                    ) : (
                      <X className="w-4 h-4 text-muted-foreground/40 shrink-0" />
                    )}
                    <span>Sales Timeline &amp; 7-Day Trends</span>
                  </li>

                  <li className={`flex items-center gap-2 ${plan.features.bi_sales_forecast ? "text-foreground font-medium" : "text-muted-foreground/60"}`}>
                    {plan.features.bi_sales_forecast ? (
                      <Check className="w-4 h-4 text-emerald-600 shrink-0" />
                    ) : (
                      <X className="w-4 h-4 text-muted-foreground/40 shrink-0" />
                    )}
                    <span>30-Day Predictive Sales Forecast</span>
                  </li>

                  <li className={`flex items-center gap-2 ${plan.features.bi_rfm_segmentation ? "text-foreground font-medium" : "text-muted-foreground/60"}`}>
                    {plan.features.bi_rfm_segmentation ? (
                      <Check className="w-4 h-4 text-emerald-600 shrink-0" />
                    ) : (
                      <X className="w-4 h-4 text-muted-foreground/40 shrink-0" />
                    )}
                    <span>RFM Customer Matrix &amp; Turnover</span>
                  </li>

                  <li className={`flex items-center gap-2 ${plan.features.bi_cash_cycle ? "text-foreground font-medium" : "text-muted-foreground/60"}`}>
                    {plan.features.bi_cash_cycle ? (
                      <Check className="w-4 h-4 text-emerald-600 shrink-0" />
                    ) : (
                      <X className="w-4 h-4 text-muted-foreground/40 shrink-0" />
                    )}
                    <span>Cash Conversion Cycle &amp; Churn Radar</span>
                  </li>
                </ul>
              </div>

              {/* Action Button */}
              <div className="mt-8 pt-4 border-t border-border">
                {isCurrent ? (
                  <button
                    disabled
                    className="w-full py-2.5 px-4 bg-muted text-muted-foreground rounded-xl text-xs font-bold cursor-not-allowed flex items-center justify-center gap-1.5"
                  >
                    <CheckCircle2 className="w-4 h-4 text-emerald-600" />
                    <span>Current Active Plan</span>
                  </button>
                ) : (plan.trial_days ?? 7) > 0 && trialEligible ? (
                  <div className="space-y-2">
                    <button
                      onClick={() => setTrialConfirmPlan(plan)}
                      disabled={isProcessing}
                      className={`w-full py-3 px-4 rounded-xl text-xs font-bold transition-all shadow-md flex items-center justify-center gap-2 cursor-pointer ${
                        isPopular || isTrialMode
                          ? "bg-emerald-600 hover:bg-emerald-700 text-white"
                          : "bg-slate-900 hover:bg-slate-800 dark:bg-zinc-800 dark:hover:bg-zinc-700 text-white"
                      }`}
                    >
                      {isProcessing && processingMode === "trial" ? (
                        <>
                          <Loader2 className="w-4 h-4 animate-spin" />
                          <span>Initializing Trial Autopay...</span>
                        </>
                      ) : (
                        <>
                          <span>Start {plan.trial_days ?? 7}-Day Free Trial (Autopay)</span>
                          <ArrowRight className="w-3.5 h-3.5" />
                        </>
                      )}
                    </button>
                    {!isTrialMode && (
                      <button
                        onClick={() => handleSelectPlan(plan, { startTrial: false })}
                        disabled={isProcessing}
                        className="w-full py-2 px-3 rounded-xl text-[11px] font-semibold border border-border hover:bg-muted text-foreground transition-colors flex items-center justify-center gap-1.5 cursor-pointer"
                      >
                        {isProcessing && processingMode === "direct" ? (
                          <>
                            <Loader2 className="w-3.5 h-3.5 animate-spin" />
                            <span>Initializing Checkout...</span>
                          </>
                        ) : (
                          <span>{isAuthed ? "Or Subscribe & Pay Now" : "Or Subscribe Directly"}</span>
                        )}
                      </button>
                    )}
                    <p className="text-[10px] text-center text-muted-foreground leading-snug">
                      Only confirms your UPI / Card payment method. Money will be debited after the {plan.trial_days ?? 7}-day free trial ends.
                    </p>
                  </div>
                ) : (
                  <button
                    onClick={() => handleSelectPlan(plan, { startTrial: false })}
                    disabled={isProcessing}
                    className={`w-full py-3 px-4 rounded-xl text-xs font-bold transition-all shadow-md flex items-center justify-center gap-2 cursor-pointer ${
                      isPopular
                        ? "bg-[#162C5B] hover:bg-[#0F1E3D] dark:bg-[#E28123] dark:hover:bg-[#c86815] text-white"
                        : "bg-slate-900 hover:bg-slate-800 dark:bg-zinc-800 dark:hover:bg-zinc-700 text-white"
                    }`}
                  >
                    {isProcessing ? (
                      <>
                        <Loader2 className="w-4 h-4 animate-spin" />
                        <span>Initializing Checkout...</span>
                      </>
                    ) : (
                      <>
                        <span>{isAuthed ? "Subscribe with Razorpay" : "Get Started"}</span>
                        <ArrowRight className="w-3.5 h-3.5" />
                      </>
                    )}
                  </button>
                )}
              </div>
            </div>
          );
        })}
      </div>

      {/* Trust & Guarantee Banner */}
      {!embeddedInPricingPage && (
        <div className="mt-16 p-6 sm:p-8 rounded-2xl bg-slate-50 dark:bg-card/40 border border-border grid grid-cols-1 md:grid-cols-3 gap-6 text-center md:text-left">
          <div className="flex flex-col sm:flex-row items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-emerald-500/10 text-emerald-600 flex items-center justify-center shrink-0">
              <ShieldCheck className="w-5 h-5" />
            </div>
            <div>
              <h4 className="text-sm font-bold text-foreground">Secure Razorpay Payments</h4>
              <p className="text-xs text-muted-foreground mt-0.5">
                Encrypted UPI, Cards, NetBanking, and automated GST billing receipts.
              </p>
            </div>
          </div>

          <div className="flex flex-col sm:flex-row items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-blue-500/10 text-blue-600 flex items-center justify-center shrink-0">
              <Zap className="w-5 h-5" />
            </div>
            <div>
              <h4 className="text-sm font-bold text-foreground">Instant Plan Activation</h4>
              <p className="text-xs text-muted-foreground mt-0.5">
                OCR scan quotas and analytics unlock immediately upon payment verification.
              </p>
            </div>
          </div>

          <div className="flex flex-col sm:flex-row items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-amber-500/10 text-amber-600 flex items-center justify-center shrink-0">
              <Building className="w-5 h-5" />
            </div>
            <div>
              <h4 className="text-sm font-bold text-foreground">Double-Entry Accounting Unlocked</h4>
              <p className="text-xs text-muted-foreground mt-0.5">
                Zero paywalls on sales invoicing, ledger books, inventory, and GST reports.
              </p>
            </div>
          </div>
        </div>
      )}

      {/* Dedicated Free Trial Autopay Mandate Confirmation Modal */}
      {trialConfirmPlan && (
        <div className="fixed inset-0 z-50 bg-black/60 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-card border border-border rounded-2xl shadow-2xl max-w-md w-full p-6 space-y-4">
            <div className="flex items-start justify-between gap-3">
              <div className="space-y-1">
                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wider bg-emerald-500/15 text-emerald-600 dark:text-emerald-400">
                  <ShieldCheck className="w-3 h-3" />
                  <span>{trialConfirmPlan.trial_days ?? 7}-Day Free Trial</span>
                </span>
                <h3 className="text-lg font-bold text-foreground">
                  Confirm Your Payment Method for Free Trial
                </h3>
              </div>
              <button
                type="button"
                onClick={() => setTrialConfirmPlan(null)}
                className="p-1.5 rounded-lg text-muted-foreground hover:text-foreground hover:bg-muted cursor-pointer"
                aria-label="Close"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="rounded-xl bg-muted/50 border border-border p-4 space-y-2 text-xs">
              <div className="flex items-center justify-between">
                <span className="text-muted-foreground">Selected Plan</span>
                <span className="font-bold text-foreground">
                  {trialConfirmPlan.name} ({trialConfirmPlan.billing_interval})
                </span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-muted-foreground">Plan Charge Today</span>
                <span className="font-extrabold text-emerald-600 dark:text-emerald-400">₹0</span>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-muted-foreground">Billing After {trialConfirmPlan.trial_days ?? 7} Days</span>
                <span className="font-semibold text-foreground">
                  ₹{trialConfirmPlan.total_amount_rupees} (incl. 18% GST)
                </span>
              </div>
            </div>

            <p className="text-xs text-muted-foreground leading-relaxed">
              This payment step is <strong>only to confirm your payment method</strong> (<strong>UPI AutoPay</strong> or <strong>Card Autopay</strong>). The plan amount of <strong>₹{trialConfirmPlan.total_amount_rupees}</strong> will be debited <strong>only after your {trialConfirmPlan.trial_days ?? 7}-day free trial ends</strong>. Cancel anytime in Billing Settings before Day {trialConfirmPlan.trial_days ?? 7} to avoid being charged.
            </p>

            <div className="flex flex-col sm:flex-row gap-2 pt-1">
              <button
                type="button"
                onClick={() => {
                  const chosen = trialConfirmPlan;
                  setTrialConfirmPlan(null);
                  void handleSelectPlan(chosen, { startTrial: true });
                }}
                className="flex-1 py-2.5 px-4 rounded-xl text-xs font-bold bg-emerald-600 hover:bg-emerald-700 text-white shadow-sm flex items-center justify-center gap-1.5 cursor-pointer"
              >
                <ShieldCheck className="w-4 h-4" />
                <span>Confirm Payment Method &amp; Start Trial</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                onClick={() => setTrialConfirmPlan(null)}
                className="py-2.5 px-4 rounded-xl text-xs font-semibold border border-border hover:bg-muted text-foreground cursor-pointer"
              >
                Cancel
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
