"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowRight,
  Building2,
  CheckCircle2,
  FileCheck,
  ShieldCheck,
} from "lucide-react";
import { gstApi } from "@/lib/api/gst";

interface DashboardGSTCardProps {
  companyId?: string | null;
  fallbackGstin?: string | null;
}

export default function DashboardGSTCard({ companyId, fallbackGstin }: DashboardGSTCardProps) {
  const [overview, setOverview] = useState<any>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!companyId) return;
    let active = true;
    setLoading(true);
    gstApi
      .getOverview(undefined, companyId)
      .then((res) => {
        if (active) setOverview(res);
      })
      .catch(() => {})
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [companyId]);

  if (!companyId) return null;

  const reg = overview?.active_registration;
  const gstin = reg?.gstin || fallbackGstin || "";
  const isConnected = Boolean(overview?.is_portal_connected);
  const currentPeriod = overview?.current_period || "Current Period";
  const returnsList: any[] = overview?.applicable_returns || [];
  const gstr1 = returnsList.find((r) => r.return_type === "GSTR1");
  const gstr3b = returnsList.find((r) => r.return_type === "GSTR3B");
  const itc = overview?.itc_reconciliation;
  const pendingCount = Array.isArray(overview?.pending_actions) ? overview.pending_actions.length : 0;

  return (
    <div className="bg-card border border-border/60 rounded-2xl p-5 shadow-xs space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <div className="p-2.5 rounded-xl bg-primary/10 text-primary shrink-0">
            <ShieldCheck className="w-5 h-5" />
          </div>
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <h3 className="text-sm font-bold text-foreground">GST Compliance &amp; Returns</h3>
              <span
                className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold border ${
                  isConnected
                    ? "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/20"
                    : "bg-amber-500/10 text-amber-600 dark:text-amber-400 border-amber-500/20"
                }`}
              >
                <span className={`w-1.5 h-1.5 rounded-full ${isConnected ? "bg-emerald-500" : "bg-amber-500"}`} />
                <span>{isConnected ? "Portal Connected" : "Portal Disconnected"}</span>
              </span>
            </div>
            <p className="text-xs text-muted-foreground mt-0.5">
              {gstin ? (
                <>
                  GSTIN <span className="font-mono font-semibold text-foreground">{gstin}</span> &bull; Period{" "}
                  <span className="font-mono font-semibold text-foreground">{currentPeriod}</span>
                </>
              ) : (
                "No GSTIN registered yet for this workspace"
              )}
            </p>
          </div>
        </div>

        <Link
          href={gstin ? "/gst" : "/gst?tab=registrations"}
          className="px-4 py-2 rounded-xl bg-primary hover:bg-primary/90 text-primary-foreground text-xs font-bold inline-flex items-center gap-1.5 shrink-0 self-start sm:self-auto"
        >
          <span>{gstin ? "Open GST Workspace" : "Setup GST Registration"}</span>
          <ArrowRight className="w-3.5 h-3.5" />
        </Link>
      </div>

      {!gstin && !loading ? (
        <div className="p-3.5 rounded-xl bg-muted/40 border border-border/60 flex items-center justify-between gap-3 text-xs">
          <div className="flex items-center gap-2 text-muted-foreground">
            <Building2 className="w-4 h-4 text-primary shrink-0" />
            <span>Add your 15-digit GSTIN to unlock GSTR-1, GSTR-3B preparation, and 2B ITC reconciliation.</span>
          </div>
          <Link href="/gst?tab=registrations" className="font-bold text-primary hover:underline shrink-0">
            Add GSTIN →
          </Link>
        </div>
      ) : (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
          <div className="p-3 rounded-xl bg-muted/40 border border-border/50">
            <div className="text-[10px] font-semibold uppercase text-muted-foreground">GSTR-1</div>
            <div className="font-bold text-foreground mt-0.5 flex items-center gap-1">
              <FileCheck className="w-3.5 h-3.5 text-blue-500 shrink-0" />
              <span className="truncate">{gstr1?.status || (loading ? "Loading..." : "Preparation available")}</span>
            </div>
          </div>

          <div className="p-3 rounded-xl bg-muted/40 border border-border/50">
            <div className="text-[10px] font-semibold uppercase text-muted-foreground">GSTR-3B</div>
            <div className="font-bold text-foreground mt-0.5 flex items-center gap-1">
              <FileCheck className="w-3.5 h-3.5 text-indigo-500 shrink-0" />
              <span className="truncate">{gstr3b?.status || (loading ? "Loading..." : "Preparation available")}</span>
            </div>
          </div>

          <div className="p-3 rounded-xl bg-muted/40 border border-border/50">
            <div className="text-[10px] font-semibold uppercase text-muted-foreground">2B ITC Recon</div>
            <div className="font-bold text-foreground mt-0.5 truncate">
              {itc ? `${itc.matched_records || 0} Matched / ${itc.mismatched_records || 0} Pending` : "Not Synced"}
            </div>
          </div>

          <div className="p-3 rounded-xl bg-muted/40 border border-border/50">
            <div className="text-[10px] font-semibold uppercase text-muted-foreground">Pending Actions</div>
            <div className="font-bold text-foreground mt-0.5 flex items-center gap-1">
              {pendingCount > 0 ? (
                <>
                  <AlertTriangle className="w-3.5 h-3.5 text-amber-500 shrink-0" />
                  <span>{pendingCount} Action{pendingCount > 1 ? "s" : ""}</span>
                </>
              ) : (
                <>
                  <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500 shrink-0" />
                  <span>All Clear</span>
                </>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
