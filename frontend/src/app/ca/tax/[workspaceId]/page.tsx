"use client";

import React, { useEffect, useState } from 'react';
import { useParams } from 'next/navigation';
import { CheckCircle2, Plus, ShieldCheck } from 'lucide-react';
import { CALayout } from '@/components/ca/CALayout';
import { caApi } from '@/lib/api/ca';

export default function CATaxWorkspaceEditorPage() {
  const params = useParams<{ workspaceId: string }>();
  const workspaceId = params?.workspaceId || '';

  const [ws, setWs] = useState<any>(null);
  const [udin, setUdin] = useState('');
  const [clauseCode, setClauseCode] = useState('43B');
  const [description, setDescription] = useState('');
  const [adjAmount, setAdjAmount] = useState('0.00');
  const [legalBasis, setLegalBasis] = useState('');
  const [reason, setReason] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');

  const load = async () => {
    setLoading(true);
    try {
      const data = await caApi.getTaxWorkspace(workspaceId);
      setWs(data);
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Restricted tax workspace access denied.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (workspaceId) load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [workspaceId]);

  const handleAddAdjustment = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setMessage('');
    try {
      await caApi.addTaxAdjustment(workspaceId, {
        clause_code: clauseCode,
        description,
        original_value: '0.00',
        adjustment_amount: adjAmount,
        legal_basis: legalBasis,
        reason,
      });
      setDescription('');
      setReason('');
      setMessage('Separate tax adjustment recorded (original company vouchers unchanged).');
      await load();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to add adjustment.');
    }
  };

  const handleFinalize = async () => {
    setError('');
    setMessage('');
    try {
      await caApi.finalizeTaxWorkspace(workspaceId, { udin, notes: 'CA finalized for taxpayer review' });
      setMessage('Report finalized by CA and sent for separate taxpayer acceptance.');
      await load();
    } catch (err: any) {
      const d = err?.response?.data?.detail;
      setError(typeof d === 'string' ? d : JSON.stringify(d || 'Finalization failed.'));
    }
  };

  return (
    <CALayout>
      {loading ? (
        <div className="py-16 text-center text-sm text-muted-foreground">Verifying CA tax authorization...</div>
      ) : !ws ? (
        <div className="p-6 rounded-2xl border border-rose-500/30 bg-rose-500/10 text-sm text-rose-600">{error}</div>
      ) : (
        <div className="space-y-6 max-w-4xl">
          <div className="p-5 rounded-2xl border border-border/60 bg-card flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div>
              <h1 className="text-xl font-bold">{ws.company_name} — {ws.form_code}</h1>
              <div className="text-xs text-muted-foreground font-mono mt-1">
                TY {ws.tax_year} • {ws.legal_regime} • Schema {ws.schema_version} • v{ws.current_version}
              </div>
            </div>
            <span className="px-3 py-1 rounded-full text-xs font-mono border border-border self-start">{ws.status}</span>
          </div>

          {error && <div className="p-3 rounded-xl border border-rose-500/30 bg-rose-500/10 text-xs text-rose-600">{error}</div>}
          {message && <div className="p-3 rounded-xl border border-emerald-500/30 bg-emerald-500/10 text-xs text-emerald-700">{message}</div>}

          {/* Source-Mapped Accounting Provenance */}
          <div className="p-5 rounded-2xl border border-border/60 bg-card space-y-3">
            <div className="text-sm font-semibold">Authoritative Accounting-to-Tax Mappings</div>
            <div className="divide-y divide-border/50 text-xs">
              {(ws.workpaper?.source_mappings || []).map((m: any) => (
                <div key={m.field_code} className="py-2.5 flex items-center justify-between gap-4">
                  <div>
                    <div className="font-semibold">{m.label}</div>
                    <div className="text-[11px] text-muted-foreground font-mono">Source: {m.source_model} • {m.period}</div>
                  </div>
                  <div className="font-mono font-bold">₹{m.calculated_amount}</div>
                </div>
              ))}
            </div>
          </div>

          {/* Separate Tax Adjustments Layer */}
          <div className="p-5 rounded-2xl border border-border/60 bg-card space-y-4">
            <div className="text-sm font-semibold">Tax Adjustments Layer (Does Not Alter Original Vouchers)</div>
            <form onSubmit={handleAddAdjustment} className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
              <input type="text" placeholder="Clause (e.g., 43B)" value={clauseCode} onChange={(e) => setClauseCode(e.target.value)} className="px-3 py-2 rounded-lg border border-border bg-background" />
              <input type="text" placeholder="Amount (e.g., 25000.00)" value={adjAmount} onChange={(e) => setAdjAmount(e.target.value)} className="px-3 py-2 rounded-lg border border-border bg-background font-mono" />
              <input type="text" required placeholder="Description" value={description} onChange={(e) => setDescription(e.target.value)} className="px-3 py-2 rounded-lg border border-border bg-background" />
              <input type="text" required placeholder="Legal Basis (e.g., Sec 43B(h))" value={legalBasis} onChange={(e) => setLegalBasis(e.target.value)} className="px-3 py-2 rounded-lg border border-border bg-background" />
              <input type="text" required placeholder="Reason" value={reason} onChange={(e) => setReason(e.target.value)} className="sm:col-span-2 px-3 py-2 rounded-lg border border-border bg-background" />
              <button type="submit" className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-muted font-semibold justify-self-start">
                <Plus className="w-3.5 h-3.5" /> Add Tax Adjustment
              </button>
            </form>
            {(ws.adjustments || []).length > 0 && (
              <div className="divide-y divide-border/50 text-xs pt-2">
                {ws.adjustments.map((a: any) => (
                  <div key={a.id} className="py-2 flex justify-between">
                    <span>[{a.clause_code}] {a.description} ({a.legal_basis})</span>
                    <span className="font-mono font-semibold">₹{a.adjusted_value}</span>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* CA Sign-Off & Honest Filing Status */}
          <div className="p-5 rounded-2xl border border-border/60 bg-card space-y-3 text-xs">
            <div className="flex items-center gap-2 text-sm font-semibold">
              <ShieldCheck className="w-4 h-4 text-primary" />
              CA Sign-Off & Filing Status ({ws.filing_status?.submission_mode})
            </div>
            <p className="text-muted-foreground">{ws.filing_status?.notes}</p>
            <div className="flex flex-col sm:flex-row gap-3">
              <input
                type="text"
                placeholder="18-digit ICAI UDIN (optional for draft sign-off)"
                value={udin}
                onChange={(e) => setUdin(e.target.value)}
                className="flex-1 px-3 py-2 rounded-lg border border-border bg-background font-mono"
              />
              <button
                type="button"
                onClick={handleFinalize}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-primary text-primary-foreground font-semibold"
              >
                <CheckCircle2 className="w-4 h-4" /> Finalize & Request Taxpayer Acceptance
              </button>
            </div>
          </div>
        </div>
      )}
    </CALayout>
  );
}
