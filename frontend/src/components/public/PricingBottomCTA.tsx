"use client";

import React, { useSyncExternalStore } from "react";
import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { isAuthenticated } from "@/utils/auth";

export function PricingBottomCTA() {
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

  return (
    <section className="py-16 sm:py-24">
      <div className="max-w-4xl mx-auto px-6 text-center space-y-6">
        <h2 className="text-2xl sm:text-4xl font-black tracking-tight text-foreground">
          {isAuthed ? "Ready to unlock full automation?" : "Start managing your business books today."}
        </h2>
        <p className="text-sm text-muted-foreground max-w-xl mx-auto">
          {isAuthed
            ? "Return to your financial cockpit or manage your active subscription and billing settings."
            : "Join thousands of Indian businesses modernizing their double-entry accounting, inventory, and GST compliance with SriLekh."}
        </p>
        <div className="flex items-center justify-center gap-3 flex-wrap">
          {isAuthed ? (
            <>
              <Link
                href="/dashboard"
                className="px-6 py-3 bg-[#162C5B] hover:bg-[#0F1E3D] dark:bg-[#E28123] dark:hover:bg-[#c86815] text-white dark:text-slate-950 rounded-xl text-sm font-bold shadow-md transition-all inline-flex items-center gap-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                <span>Go to Dashboard</span>
                <ArrowRight className="w-4 h-4" />
              </Link>
              <Link
                href="/settings/billing"
                className="px-6 py-3 bg-card hover:bg-muted border border-border rounded-xl text-sm font-semibold text-foreground transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              >
                Billing &amp; Subscription
              </Link>
            </>
          ) : (
            <Link
              href="/register"
              className="px-6 py-3 bg-[#162C5B] hover:bg-[#0F1E3D] dark:bg-[#E28123] dark:hover:bg-[#c86815] text-white dark:text-slate-950 rounded-xl text-sm font-bold shadow-md transition-all inline-flex items-center gap-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              <span>Create Account</span>
              <ArrowRight className="w-4 h-4" />
            </Link>
          )}
          <Link
            href="/contact"
            className="px-6 py-3 bg-card hover:bg-muted border border-border rounded-xl text-sm font-semibold text-foreground transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            Contact Sales &amp; Support
          </Link>
        </div>
        <div className="flex items-center justify-center gap-4 text-xs text-muted-foreground pt-4">
          <Link href="/terms" className="hover:text-foreground underline-offset-4 hover:underline">
            Terms &amp; Conditions
          </Link>
          <span aria-hidden="true">·</span>
          <Link href="/privacy-policy" className="hover:text-foreground underline-offset-4 hover:underline">
            Privacy Policy
          </Link>
          <span aria-hidden="true">·</span>
          <Link href="/refund-policy" className="hover:text-foreground underline-offset-4 hover:underline">
            Refund Policy (7-Day Guarantee)
          </Link>
        </div>
      </div>
    </section>
  );
}
