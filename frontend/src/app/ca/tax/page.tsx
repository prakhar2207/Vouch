"use client";

import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import { FileSpreadsheet, Plus, ShieldCheck } from 'lucide-react';
import { CALayout } from '@/components/ca/CALayout';
import { caApi, CAClientEngagement } from '@/lib/api/ca';

export default function CATaxWorkspaceIndexPage() {
  const [clients, setClients] = useState<CAClientEngagement[]>([]);
  const [workspaces, setWorkspaces] = useState<any[]>([]);
  const [engagementId, setEngagementId] = useState('');
  const [taxYear, setTaxYear] = useState('2026-27');
  const [periodRegime, setPeriodRegime] = useState<'NEW_ACT_TAX_YEAR' | 'OLD_ACT_ASSESSMENT_YEAR'>('NEW_ACT_TAX_YEAR');
  const [formCode, setFormCode] = useState('FORM_26');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const load = async () => {
    setLoading(true);
    try {
      const [cRes, wRes] = await Promise.all([
        caApi.listClientPortfolio({ page_size: 50 }),
        caApi.listTaxWorkspaces(),
      ]);
      setClients(cRes.results);
      if (cRes.results[0] && !engagementId) setEngagementId(cRes.results[0].id);
      setWorkspaces(wRes);
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'CA-only tax workspace access denied.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!engagementId) return;
    setError('');
    try {
      await caApi.createTaxWorkspace({
        engagement_id: engagementId,
        financial_year: periodRegime === 'OLD_ACT_ASSESSMENT_YEAR' && taxYear === '2026-27' ? '2025-26' : taxYear,
        tax_year: taxYear,
        period_regime: periodRegime,
        form_code: formCode,
      });
      await load();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to create tax workspace.');
    }
  };

  return (
    <CALayout>
      <div className="space-y-6">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-2xl font-bold tracking-tight">CA-Exclusive Tax Workspace</h1>
            <span className="px-2 py-0.5 text-[10px] font-mono rounded-full bg-primary/15 text-primary border border-primary/30">
              CA-ONLY
            </span>
          </div>
          <p className="text-sm text-muted-foreground mt-1">
            Form 26 (Tax Year 2026–27+, ITA 2025 Sec 63 / Rule 47), Legacy Forms 3CA/3CB/3CD (historical periods), ITR, and TDS/TCS preparation. Inaccessible to business owners and accountants.
          </p>
        </div>

        {error && <div className="p-3 rounded-xl border border-rose-500/30 bg-rose-500/10 text-xs text-rose-600">{error}</div>}

        {clients.length > 0 && (
          <form onSubmit={handleCreate} className="p-5 rounded-2xl border border-border/60 bg-card flex flex-col sm:flex-row gap-3 items-end">
            <div className="flex-1 w-full">
              <label className="block text-xs font-medium mb-1">Authorized Client</label>
              <select
                value={engagementId}
                onChange={(e) => setEngagementId(e.target.value)}
                className="w-full px-3 py-2 text-xs rounded-lg border border-border bg-background"
              >
                {clients.map((c) => (
                  <option key={c.id} value={c.id}>{c.company_name}</option>
                ))}
              </select>
            </div>
            <div className="w-full sm:w-52">
              <label className="block text-xs font-medium mb-1">Reporting Period & Regime</label>
              <select
                value={`${periodRegime}:${taxYear}`}
                onChange={(e) => {
                  const [reg, yr] = e.target.value.split(':');
                  setPeriodRegime(reg as 'NEW_ACT_TAX_YEAR' | 'OLD_ACT_ASSESSMENT_YEAR');
                  setTaxYear(yr);
                  if (reg === 'NEW_ACT_TAX_YEAR') setFormCode('FORM_26');
                  else setFormCode('FORM_3CB_3CD');
                }}
                className="w-full px-3 py-2 text-xs rounded-lg border border-border bg-background"
              >
                <option value="NEW_ACT_TAX_YEAR:2026-27">Tax Year 2026-27 (ITA 2025)</option>
                <option value="OLD_ACT_ASSESSMENT_YEAR:2026-27">FY 2025-26 / AY 2026-27 (ITA 1961)</option>
                <option value="OLD_ACT_ASSESSMENT_YEAR:2025-26">FY 2024-25 / AY 2025-26 (ITA 1961)</option>
              </select>
            </div>
            <div className="w-full sm:w-48">
              <label className="block text-xs font-medium mb-1">Form / Workflow</label>
              <select
                value={formCode}
                onChange={(e) => setFormCode(e.target.value)}
                className="w-full px-3 py-2 text-xs rounded-lg border border-border bg-background"
              >
                <option value="FORM_26">Form No. 26 (2026-27+)</option>
                <option value="FORM_3CB_3CD">Legacy 3CB + 3CD</option>
                <option value="FORM_3CA_3CD">Legacy 3CA + 3CD</option>
                <option value="ITR">ITR & Computation</option>
                <option value="TDS_26Q">TDS Form 26Q</option>
              </select>
            </div>
            <button
              type="submit"
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-primary text-primary-foreground text-xs font-semibold shrink-0"
            >
              <Plus className="w-4 h-4" /> Open / Create
            </button>
          </form>
        )}

        {loading ? (
          <div className="py-12 text-center text-sm text-muted-foreground">Loading tax workspaces...</div>
        ) : workspaces.length === 0 ? (
          <div className="p-8 rounded-2xl border border-border bg-card text-center space-y-2">
            <FileSpreadsheet className="w-8 h-8 text-muted-foreground mx-auto" />
            <div className="text-sm font-semibold">No Tax Workspaces Created</div>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {workspaces.map((w) => (
              <Link
                key={w.id}
                href={`/ca/tax/${w.id}`}
                className="p-5 rounded-2xl border border-border/60 bg-card hover:border-primary/50 transition-colors space-y-2"
              >
                <div className="flex items-center justify-between">
                  <span className="font-bold text-sm">{w.company_name}</span>
                  <span className="px-2 py-0.5 text-[10px] font-mono rounded-full border border-border">{w.status}</span>
                </div>
                <div className="text-xs text-muted-foreground font-mono">
                  {w.form_code} • TY {w.tax_year} • {w.legal_regime} • v{w.current_version}
                </div>
                <div className="text-[11px] text-primary flex items-center gap-1">
                  <ShieldCheck className="w-3.5 h-3.5" /> Open Restricted Editor →
                </div>
              </Link>
            ))}
          </div>
        )}
      </div>
    </CALayout>
  );
}
