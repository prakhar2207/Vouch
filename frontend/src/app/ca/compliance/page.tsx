"use client";

import React, { useEffect, useState } from 'react';
import { CalendarClock, RefreshCw } from 'lucide-react';
import { CALayout } from '@/components/ca/CALayout';
import { caApi, CAClientEngagement } from '@/lib/api/ca';

export default function CAComplianceCalendarPage() {
  const [clients, setClients] = useState<CAClientEngagement[]>([]);
  const [obligations, setObligations] = useState<any[]>([]);
  const [rules, setRules] = useState<any[]>([]);
  const [selectedEng, setSelectedEng] = useState('');
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState('');

  const load = async () => {
    setLoading(true);
    try {
      const [cRes, oRes, rRes] = await Promise.all([
        caApi.listClientPortfolio({ page_size: 50 }),
        caApi.listComplianceObligations(),
        caApi.listComplianceRules(),
      ]);
      setClients(cRes.results);
      if (cRes.results[0] && !selectedEng) setSelectedEng(cRes.results[0].id);
      setObligations(oRes);
      setRules(rRes);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleGenerate = async () => {
    if (!selectedEng) return;
    const res = await caApi.generateComplianceObligations({
      engagement_id: selectedEng,
      financial_year: '2026-27',
      tax_year: '2026-27',
      period_month: '2026-04',
    });
    setMessage(`Generated/synced ${res.generated_count} compliance obligations.`);
    await load();
  };

  return (
    <CALayout>
      <div className="space-y-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl font-bold tracking-tight">Compliance Calendar & Deadlines</h1>
            <p className="text-sm text-muted-foreground mt-1">
              Versioned statutory obligations across authorized client companies. Original due dates are preserved when extensions are recorded.
            </p>
          </div>
          {clients.length > 0 && (
            <div className="flex items-center gap-2">
              <select
                value={selectedEng}
                onChange={(e) => setSelectedEng(e.target.value)}
                className="px-3 py-2 text-xs rounded-xl border border-border bg-card"
              >
                {clients.map((c) => (
                  <option key={c.id} value={c.id}>{c.company_name}</option>
                ))}
              </select>
              <button
                type="button"
                onClick={handleGenerate}
                className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-primary text-primary-foreground text-xs font-semibold"
              >
                <RefreshCw className="w-3.5 h-3.5" /> Sync Obligations
              </button>
            </div>
          )}
        </div>

        {message && <div className="p-3 rounded-xl border border-emerald-500/30 bg-emerald-500/10 text-xs text-emerald-700">{message}</div>}

        {loading ? (
          <div className="py-12 text-center text-sm text-muted-foreground">Loading compliance obligations...</div>
        ) : obligations.length === 0 ? (
          <div className="p-8 rounded-2xl border border-border bg-card text-center space-y-2">
            <CalendarClock className="w-8 h-8 text-muted-foreground mx-auto" />
            <div className="text-sm font-semibold">No Compliance Obligations Generated Yet</div>
            <p className="text-xs text-muted-foreground">Select an active client engagement and click Sync Obligations.</p>
          </div>
        ) : (
          <div className="overflow-x-auto rounded-2xl border border-border/60 bg-card">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border/60 bg-muted/30 text-[11px] uppercase">
                <tr>
                  <th className="px-4 py-3">Client / Period</th>
                  <th className="px-4 py-3">Compliance</th>
                  <th className="px-4 py-3">Applicability</th>
                  <th className="px-4 py-3">Original Due</th>
                  <th className="px-4 py-3">Effective Due</th>
                  <th className="px-4 py-3">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/50">
                {obligations.map((o) => (
                  <tr key={o.id}>
                    <td className="px-4 py-3">
                      <div className="font-semibold">{o.company_name}</div>
                      <div className="text-[11px] text-muted-foreground font-mono">{o.reporting_period} • {o.gstin || 'Direct Tax'}</div>
                    </td>
                    <td className="px-4 py-3">
                      <div className="font-semibold">{o.title}</div>
                      <div className="text-[10px] text-muted-foreground">{o.official_source}</div>
                    </td>
                    <td className="px-4 py-3 font-mono">{o.applicability}</td>
                    <td className="px-4 py-3 font-mono">{o.original_due_date || '—'}</td>
                    <td className="px-4 py-3 font-mono font-semibold">{o.current_effective_due_date || '—'}</td>
                    <td className="px-4 py-3 font-mono">{o.task_status}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <div className="p-5 rounded-2xl border border-border/60 bg-card space-y-2">
          <div className="text-sm font-semibold">Registered Statutory Rules ({rules.length})</div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
            {rules.map((r) => (
              <div key={r.id} className="p-3 rounded-xl border border-border/50 bg-muted/20">
                <div className="font-semibold">{r.title} ({r.rule_code})</div>
                <div className="text-[11px] text-muted-foreground mt-0.5">
                  {r.category} • {r.periodicity} • Status: <span className="font-mono">{r.verification_status}</span>
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </CALayout>
  );
}
