"use client";

import React, { useCallback, useEffect, useState } from "react";
import { RefreshCw, ShieldCheck, Wallet, AlertCircle } from "lucide-react";
import { gstApi } from "@/lib/api/gst";

interface PortalITCBalanceResponse {
  success: boolean;
  is_portal_connected?: boolean;
  gstin?: string;
  from_date?: string;
  to_date?: string;
  closing_balance?: {
    igst: number;
    cgst: number;
    sgst: number;
    cess: number;
    total: number;
  };
  error?: string;
}

interface PortalCreditLedgerCardProps {
  companyId: string;
  gstin?: string;
  registrationId?: string;
}

export default function PortalCreditLedgerCard({
  companyId,
  gstin,
  registrationId,
}: PortalCreditLedgerCardProps) {
  const [data, setData] = useState<PortalITCBalanceResponse | null>(null);
  const [loading, setLoading] = useState(false);

  const loadBalance = useCallback(
    async (forceRefresh = false) => {
      if (!companyId) return;
      setLoading(true);
      try {
        const res = await gstApi.getPortalITCBalance(companyId, {
          gstin: gstin || undefined,
          registrationId: registrationId || undefined,
          refresh: forceRefresh,
        });
        setData(res);
      } catch (err: any) {
        setData(null);
      } finally {
        setLoading(false);
      }
    },
    [companyId, gstin, registrationId]
  );

  useEffect(() => {
    loadBalance(false);
  }, [loadBalance]);

  if (!data || !data.is_portal_connected) {
    return null;
  }

  const bal = data.closing_balance;
  const fmt = (val: number | undefined) =>
    Number(val || 0).toLocaleString("en-IN", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    });

  return (
    <div className="rounded-2xl bg-card border border-emerald-500/30 p-4 sm:p-5 shadow-xs relative overflow-hidden">
      <div className="absolute top-0 left-0 right-0 h-1 bg-gradient-to-r from-emerald-500 via-teal-500 to-cyan-500" />
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <div className="p-2 rounded-xl bg-emerald-500/10 text-emerald-500 shrink-0">
            <Wallet className="w-4 h-4" />
          </div>
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <span className="text-xs font-bold uppercase tracking-wider text-foreground">
                Electronic Credit Ledger &bull; Claimable ITC Balance
              </span>
              <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border border-emerald-500/20">
                <ShieldCheck className="w-3 h-3" />
                <span>GST Portal Connected</span>
              </span>
            </div>
            <p className="text-[11px] text-muted-foreground mt-0.5">
              Previous &amp; carried-forward claimable ITC on GST Portal
              {data.gstin ? ` (${data.gstin})` : ""}
              {data.to_date ? ` • As of ${data.to_date}` : ""}
            </p>
          </div>
        </div>

        <button
          type="button"
          onClick={() => loadBalance(true)}
          disabled={loading}
          className="self-start sm:self-auto inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-muted/60 hover:bg-muted text-foreground border border-border/60 transition-colors cursor-pointer disabled:opacity-50"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
          <span>{loading ? "Syncing..." : "Refresh Balance"}</span>
        </button>
      </div>

      {data.success && bal ? (
        <div className="mt-4 grid grid-cols-2 sm:grid-cols-5 gap-3">
          <div className="col-span-2 sm:col-span-1 p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/20">
            <div className="text-[10px] font-semibold uppercase tracking-wider text-emerald-600 dark:text-emerald-400">
              Total Claimable ITC
            </div>
            <div className="text-lg font-extrabold text-foreground mt-0.5 font-mono">
              ₹{fmt(bal.total)}
            </div>
          </div>

          <div className="p-3 rounded-xl bg-muted/40 border border-border/50">
            <div className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
              IGST Credit
            </div>
            <div className="text-sm font-bold text-foreground mt-0.5 font-mono">
              ₹{fmt(bal.igst)}
            </div>
          </div>

          <div className="p-3 rounded-xl bg-muted/40 border border-border/50">
            <div className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
              CGST Credit
            </div>
            <div className="text-sm font-bold text-foreground mt-0.5 font-mono">
              ₹{fmt(bal.cgst)}
            </div>
          </div>

          <div className="p-3 rounded-xl bg-muted/40 border border-border/50">
            <div className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
              SGST Credit
            </div>
            <div className="text-sm font-bold text-foreground mt-0.5 font-mono">
              ₹{fmt(bal.sgst)}
            </div>
          </div>

          <div className="p-3 rounded-xl bg-muted/40 border border-border/50">
            <div className="text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
              Cess Credit
            </div>
            <div className="text-sm font-bold text-foreground mt-0.5 font-mono">
              ₹{fmt(bal.cess)}
            </div>
          </div>
        </div>
      ) : (
        <div className="mt-3 p-3 rounded-xl bg-amber-500/10 border border-amber-500/20 text-xs text-amber-700 dark:text-amber-300 flex items-center gap-2">
          <AlertCircle className="w-4 h-4 shrink-0" />
          <span>{data.error || "Unable to retrieve Electronic Credit Ledger balance from GST Portal right now."}</span>
        </div>
      )}
    </div>
  );
}
