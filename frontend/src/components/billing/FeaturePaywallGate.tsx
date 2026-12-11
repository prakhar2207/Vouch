"use client";

import React from "react";
import Link from "next/link";
import { Lock, Sparkles, ArrowRight, ShieldCheck } from "lucide-react";
import { useBillingEntitlements } from "@/hooks/useBillingEntitlements";

interface FeaturePaywallGateProps {
  featureKey: string;
  featureTitle: string;
  description: string;
  children: React.ReactNode;
}

export default function FeaturePaywallGate({
  featureKey,
  featureTitle,
  description,
  children,
}: FeaturePaywallGateProps) {
  const { loading, entitlements, trialEligible } = useBillingEntitlements();

  if (loading || !entitlements) {
    return <>{children}</>;
  }

  const isAllowed = Boolean(entitlements.features?.[featureKey]);
  if (isAllowed) {
    return <>{children}</>;
  }

  return (
    <div className="max-w-2xl mx-auto my-12 px-4">
      <div className="rounded-2xl border border-amber-500/30 bg-card p-8 shadow-lg text-center space-y-5">
        <div className="w-12 h-12 rounded-2xl bg-amber-500/10 border border-amber-500/20 flex items-center justify-center mx-auto">
          <Lock className="w-6 h-6 text-amber-500" />
        </div>
        <div className="space-y-2">
          <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-bold uppercase tracking-wider bg-amber-500/10 text-amber-600 dark:text-amber-400 border border-amber-500/20">
            <Sparkles className="w-3 h-3" />
            <span>Paid Feature — Free Trial Available</span>
          </span>
          <h2 className="text-xl sm:text-2xl font-bold text-foreground">{featureTitle}</h2>
          <p className="text-sm text-muted-foreground max-w-lg mx-auto">{description}</p>
        </div>

        <div className="rounded-xl bg-muted/40 border border-border/60 p-4 text-xs text-muted-foreground space-y-1">
          <p className="font-semibold text-foreground">Manual double-entry accounting is free forever.</p>
          <p>
            GST Portal &amp; ITC Shield, AI OCR scanning, Bank Statement Auto-Reconciliation, and B2B EDI Network require an active subscription or 7-day free trial (UPI AutoPay or Card Autopay).
          </p>
        </div>

        <div className="flex flex-col sm:flex-row items-center justify-center gap-3 pt-2">
          <Link
            href={trialEligible ? "/pricing?trial=1" : "/pricing"}
            className="inline-flex items-center justify-center gap-2 px-5 py-2.5 rounded-xl text-sm font-bold bg-amber-500 hover:bg-amber-600 text-slate-950 shadow-sm transition-all w-full sm:w-auto"
          >
            <ShieldCheck className="w-4 h-4" />
            <span>{trialEligible ? "Start 7-Day Free Trial (Autopay)" : "Upgrade Plan to Unlock"}</span>
            <ArrowRight className="w-4 h-4" />
          </Link>
          <Link
            href="/dashboard"
            className="inline-flex items-center justify-center px-4 py-2.5 rounded-xl text-xs font-semibold border border-border bg-background hover:bg-muted text-foreground transition-colors w-full sm:w-auto"
          >
            Back to Dashboard
          </Link>
        </div>
      </div>
    </div>
  );
}
