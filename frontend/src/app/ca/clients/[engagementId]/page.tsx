"use client";

import React, { useEffect, useState } from 'react';
import { useParams } from 'next/navigation';
import { Lock, ShieldCheck } from 'lucide-react';
import { CALayout } from '@/components/ca/CALayout';
import { caApi } from '@/lib/api/ca';

type TabKey = 'overview' | 'trial_balance' | 'statements' | 'vouchers' | 'inventory' | 'banking' | 'gst' | 'documents';

export default function CAClientWorkspacePage() {
  const params = useParams<{ engagementId: string }>();
  const engagementId = params?.engagementId || '';

  const [tab, setTab] = useState<TabKey>('overview');
  const [overview, setOverview] = useState<any>(null);
  const [tabData, setTabData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  // Mandatory context clearing on client switch so stale Client A data never appears in Client B
  useEffect(() => {
    setOverview(null);
    setTabData(null);
    setTab('overview');
    setError('');
    setLoading(true);
    if (!engagementId) return;

    let active = true;
    caApi
      .getClientOverview(engagementId)
      .then((res) => active && setOverview(res))
      .catch((err: any) => active && setError(err?.response?.data?.detail || 'Engagement access denied or expired.'))
      .finally(() => active && setLoading(false));

    return () => {
      active = false;
    };
  }, [engagementId]);

  const loadTab = async (nextTab: TabKey) => {
    setTab(nextTab);
    setTabData(null);
    setError('');
    if (nextTab === 'overview') return;
    try {
      if (nextTab === 'trial_balance') setTabData(await caApi.getClientTrialBalance(engagementId));
      if (nextTab === 'statements') setTabData(await caApi.getClientFinancialStatements(engagementId));
      if (nextTab === 'vouchers') setTabData(await caApi.getClientVouchers(engagementId));
      if (nextTab === 'inventory') setTabData(await caApi.getClientInventory(engagementId));
      if (nextTab === 'banking') setTabData(await caApi.getClientBanking(engagementId));
      if (nextTab === 'gst') setTabData(await caApi.getClientGST(engagementId));
      if (nextTab === 'documents') setTabData(await caApi.getClientDocuments(engagementId));
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'This module is outside your approved engagement scope.');
    }
  };

  const scope = overview?.engagement?.scope;
  const tabs: { key: TabKey; label: string; allowed: boolean }[] = [
    { key: 'overview', label: 'Overview', allowed: true },
    { key: 'trial_balance', label: 'Trial Balance', allowed: Boolean(scope?.can_view_accounting) },
    { key: 'statements', label: 'P&L & Balance Sheet', allowed: Boolean(scope?.can_view_accounting) },
    { key: 'vouchers', label: 'Vouchers', allowed: Boolean(scope?.can_view_accounting) },
    { key: 'inventory', label: 'Inventory', allowed: Boolean(scope?.can_view_inventory) },
    { key: 'banking', label: 'Banking', allowed: Boolean(scope?.can_view_banking) },
    { key: 'gst', label: 'GST', allowed: Boolean(scope?.can_view_gst) },
    { key: 'documents', label: 'Documents', allowed: Boolean(scope?.can_view_documents) },
  ];

  return (
    <CALayout activeEngagementId={engagementId}>
      {loading ? (
        <div className="py-16 text-center text-sm text-muted-foreground">Verifying engagement authorization...</div>
      ) : !overview ? (
        <div className="p-6 rounded-2xl border border-rose-500/30 bg-rose-500/10 text-sm text-rose-600">
          {error || 'Unable to access client engagement.'}
        </div>
      ) : (
        <div className="space-y-6">
          {/* Client Identity & Read-Only Actor Banner */}
          <div className="p-5 rounded-2xl border border-border/60 bg-card flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-xl font-bold">{overview.company_summary.name}</h1>
                <span className="px-2 py-0.5 text-[10px] font-mono rounded-full bg-emerald-500/10 text-emerald-700">
                  {overview.engagement.status}
                </span>
              </div>
              <div className="text-xs text-muted-foreground font-mono mt-1">
                {overview.engagement.engagement_code} • GSTIN: {overview.company_summary.gstin || 'Unregistered'} • PAN: {overview.company_summary.pan_masked || '—'}
              </div>
            </div>
            <div className="flex items-center gap-2 px-3 py-1.5 rounded-xl bg-muted/50 border border-border text-xs">
              <ShieldCheck className="w-4 h-4 text-primary" />
              <span>Acting as Delegated CA ({overview.actor_context.ca_name}) • Read-Only Books</span>
            </div>
          </div>

          {/* Module Tabs */}
          <div className="flex flex-wrap gap-2 border-b border-border/60 pb-3">
            {tabs.map((t) => (
              <button
                key={t.key}
                type="button"
                disabled={!t.allowed}
                onClick={() => loadTab(t.key)}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors ${
                  tab === t.key
                    ? 'bg-primary text-primary-foreground'
                    : t.allowed
                    ? 'bg-muted/50 text-foreground hover:bg-muted'
                    : 'bg-muted/20 text-muted-foreground/50 cursor-not-allowed'
                }`}
              >
                {!t.allowed && <Lock className="w-3 h-3" />}
                {t.label}
              </button>
            ))}
          </div>

          {error && <div className="p-3 rounded-xl border border-rose-500/30 bg-rose-500/10 text-xs text-rose-600">{error}</div>}

          {tab === 'overview' && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div className="p-5 rounded-2xl border border-border/60 bg-card space-y-2 text-xs">
                <div className="font-semibold text-sm">Approved Access Scope</div>
                <ul className="list-disc pl-4 space-y-1 text-muted-foreground">
                  {(scope?.human_summary || []).map((item: string) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
              </div>
              <div className="p-5 rounded-2xl border border-border/60 bg-card space-y-2 text-xs">
                <div className="font-semibold text-sm">Authorized Financial Years</div>
                <div className="flex flex-wrap gap-2">
                  {(overview.financial_years || []).map((fy: any) => (
                    <span key={fy.id} className="px-2.5 py-1 rounded-lg bg-muted font-mono">
                      {fy.label} {fy.is_closed ? '(Closed)' : '(Open)'}
                    </span>
                  ))}
                </div>
              </div>
            </div>
          )}

          {tab === 'trial_balance' && tabData && (
            <div className="p-5 rounded-2xl border border-border/60 bg-card overflow-x-auto text-xs">
              <div className="font-semibold text-sm mb-3">Authoritative Trial Balance</div>
              <pre className="text-[11px] font-mono overflow-x-auto">{JSON.stringify(tabData, null, 2)}</pre>
            </div>
          )}

          {tab === 'statements' && tabData && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
              <div className="p-5 rounded-2xl border border-border/60 bg-card space-y-2">
                <div className="font-semibold text-sm">Profit & Loss</div>
                <div>Total Income: ₹{tabData.profit_and_loss?.total_income}</div>
                <div>Total Expense: ₹{tabData.profit_and_loss?.total_expense}</div>
                <div className="font-bold text-sm">Net Profit: ₹{tabData.profit_and_loss?.net_profit}</div>
              </div>
              <div className="p-5 rounded-2xl border border-border/60 bg-card space-y-2">
                <div className="font-semibold text-sm">Balance Sheet Summary</div>
                <div>Assets Ledgers: {tabData.balance_sheet?.assets?.length ?? 0}</div>
                <div>Liabilities Ledgers: {tabData.balance_sheet?.liabilities?.length ?? 0}</div>
                <div>Equity Ledgers: {tabData.balance_sheet?.equity?.length ?? 0}</div>
              </div>
            </div>
          )}

          {tab === 'vouchers' && tabData && (
            <div className="rounded-2xl border border-border/60 bg-card overflow-x-auto text-xs">
              <table className="w-full text-left">
                <thead className="border-b border-border/60 bg-muted/30 text-[11px] uppercase">
                  <tr>
                    <th className="px-4 py-2.5">Date</th>
                    <th className="px-4 py-2.5">Voucher #</th>
                    <th className="px-4 py-2.5">Type</th>
                    <th className="px-4 py-2.5">Party</th>
                    <th className="px-4 py-2.5 text-right">Amount</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/50">
                  {(tabData.results || []).map((v: any) => (
                    <tr key={v.id}>
                      <td className="px-4 py-2 font-mono">{v.voucher_date}</td>
                      <td className="px-4 py-2 font-mono font-semibold">{v.voucher_number}</td>
                      <td className="px-4 py-2">{v.voucher_type}</td>
                      <td className="px-4 py-2">{v.party_name || '—'}</td>
                      <td className="px-4 py-2 text-right font-mono">₹{v.total_amount}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {tab === 'inventory' && tabData && (
            <div className="p-5 rounded-2xl border border-border/60 bg-card text-xs">
              <div className="font-semibold text-sm mb-2">Inventory Items ({tabData.count})</div>
              <div className="divide-y divide-border/50">
                {(tabData.results || []).map((p: any) => (
                  <div key={p.id} className="py-2 flex justify-between">
                    <span>{p.name} ({p.hsn_code || 'No HSN'})</span>
                    <span className="font-mono">{p.current_stock} {p.unit}</span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {tab === 'banking' && tabData && (
            <div className="p-5 rounded-2xl border border-border/60 bg-card text-xs space-y-2">
              <div className="font-semibold text-sm">Authorized Bank Ledgers</div>
              {(tabData.bank_accounts || []).map((b: any) => (
                <div key={b.id} className="flex justify-between py-2 border-b border-border/40">
                  <span>{b.name} ({b.bank_ifsc || 'IFSC —'})</span>
                  <span className="font-mono font-semibold">₹{b.current_balance}</span>
                </div>
              ))}
            </div>
          )}

          {tab === 'gst' && tabData && (
            <div className="p-5 rounded-2xl border border-border/60 bg-card text-xs space-y-2">
              <div className="font-semibold text-sm">GST Access ({tabData.company_gstin || 'No GSTIN'})</div>
              <div>Preparation Permitted: {tabData.can_prepare_gst_returns ? 'Yes' : 'No'}</div>
              <div>Submission Initiation Permitted: {tabData.can_submit_gst_returns ? 'Yes' : 'No'}</div>
              <div>Recent Filings: {tabData.filings?.length ?? 0}</div>
            </div>
          )}

          {tab === 'documents' && tabData && (
            <div className="p-5 rounded-2xl border border-border/60 bg-card text-xs space-y-2">
              <div className="font-semibold text-sm">Authorized Source Documents ({tabData.count})</div>
              {(tabData.results || []).map((d: any) => (
                <div key={d.voucher_id} className="flex justify-between py-2 border-b border-border/40">
                  <span>{d.document_number} ({d.document_category})</span>
                  <span className="font-mono text-muted-foreground">{d.voucher_date}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </CALayout>
  );
}
