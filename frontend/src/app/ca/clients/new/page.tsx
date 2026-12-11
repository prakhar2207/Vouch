"use client";

import React, { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { ShieldPlus } from 'lucide-react';
import { CALayout } from '@/components/ca/CALayout';
import { caApi, CAPractice } from '@/lib/api/ca';

export default function RequestCAEngagementPage() {
  const router = useRouter();
  const [practices, setPractices] = useState<CAPractice[]>([]);
  const [practiceId, setPracticeId] = useState('');
  const [gstin, setGstin] = useState('');
  const [clientEmail, setClientEmail] = useState('');
  const [prospectiveName, setProspectiveName] = useState('');
  const [entityType, setEntityType] = useState('PRIVATE_LIMITED');
  const [validTo, setValidTo] = useState('');
  const [notes, setNotes] = useState('');

  // Least-privilege scope defaults
  const [canViewAccounting, setCanViewAccounting] = useState(true);
  const [canViewInventory, setCanViewInventory] = useState(true);
  const [canViewBanking, setCanViewBanking] = useState(false);
  const [canViewDocuments, setCanViewDocuments] = useState(false);
  const [canDownloadDocuments, setCanDownloadDocuments] = useState(false);
  const [canViewGst, setCanViewGst] = useState(false);
  const [canPrepareGst, setCanPrepareGst] = useState(false);

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    caApi.listPractices().then((list) => {
      setPractices(list);
      if (list[0]) setPracticeId(list[0].id);
    });
  }, []);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError('');
    try {
      await caApi.requestEngagement({
        practice_id: practiceId,
        gstin: gstin || undefined,
        client_email: clientEmail || undefined,
        prospective_client_name: prospectiveName || undefined,
        client_entity_type: entityType,
        valid_to: validTo || undefined,
        notes,
        scope: {
          can_view_accounting: canViewAccounting,
          can_view_inventory: canViewInventory,
          can_view_banking: canViewBanking,
          can_view_documents: canViewDocuments,
          can_download_documents: canViewDocuments && canDownloadDocuments,
          can_view_gst: canViewGst,
          can_prepare_gst_returns: canViewGst && canPrepareGst,
          can_submit_gst_returns: false,
        },
      });
      router.push('/ca/clients');
    } catch (err: any) {
      const detail = err?.response?.data?.detail;
      setError(typeof detail === 'string' ? detail : JSON.stringify(detail || 'Failed to submit engagement request.'));
      setSubmitting(false);
    }
  };

  return (
    <CALayout>
      <div className="max-w-2xl space-y-6">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Request Client Engagement</h1>
          <p className="text-sm text-muted-foreground mt-1">
            Request explicit authorization from a SriLekh company owner. No data is accessible until the owner approves.
          </p>
        </div>

        {error && <div className="p-3 rounded-xl border border-rose-500/30 bg-rose-500/10 text-xs text-rose-600">{error}</div>}

        <form onSubmit={handleSubmit} className="p-6 rounded-2xl border border-border/60 bg-card space-y-5">
          <div className="flex items-center gap-2 text-sm font-semibold">
            <ShieldPlus className="w-4 h-4 text-primary" />
            Client & Scope Details
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-medium mb-1">CA Practice *</label>
              <select
                required
                value={practiceId}
                onChange={(e) => setPracticeId(e.target.value)}
                className="w-full px-3 py-2 text-xs rounded-lg border border-border bg-background"
              >
                {practices.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Entity Type</label>
              <select
                value={entityType}
                onChange={(e) => setEntityType(e.target.value)}
                className="w-full px-3 py-2 text-xs rounded-lg border border-border bg-background"
              >
                <option value="PRIVATE_LIMITED">Private Limited</option>
                <option value="PROPRIETORSHIP">Proprietorship</option>
                <option value="PARTNERSHIP">Partnership</option>
                <option value="LLP">LLP</option>
                <option value="PUBLIC_LIMITED">Public Limited</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Company GSTIN (for existing SriLekh company)</label>
              <input
                type="text"
                value={gstin}
                onChange={(e) => setGstin(e.target.value.toUpperCase())}
                placeholder="09ABCDE1234F1Z5"
                className="w-full px-3 py-2 text-xs rounded-lg border border-border bg-background font-mono"
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Client Owner Email *</label>
              <input
                type="email"
                required={!gstin}
                value={clientEmail}
                onChange={(e) => setClientEmail(e.target.value)}
                placeholder="owner@clientcompany.in"
                className="w-full px-3 py-2 text-xs rounded-lg border border-border bg-background"
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Client / Business Name</label>
              <input
                type="text"
                value={prospectiveName}
                onChange={(e) => setProspectiveName(e.target.value)}
                placeholder="Apex Trading Pvt Ltd"
                className="w-full px-3 py-2 text-xs rounded-lg border border-border bg-background"
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Valid Until (Optional)</label>
              <input
                type="date"
                value={validTo}
                onChange={(e) => setValidTo(e.target.value)}
                className="w-full px-3 py-2 text-xs rounded-lg border border-border bg-background"
              />
            </div>
          </div>

          <div className="space-y-2 pt-2 border-t border-border/50">
            <div className="text-xs font-semibold">Requested Least-Privilege Scope (Read-Only on Books)</div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs">
              <label className="flex items-center gap-2">
                <input type="checkbox" checked={canViewAccounting} onChange={(e) => setCanViewAccounting(e.target.checked)} />
                View Accounting & Financial Reports
              </label>
              <label className="flex items-center gap-2">
                <input type="checkbox" checked={canViewInventory} onChange={(e) => setCanViewInventory(e.target.checked)} />
                View Inventory & Stock Ledger
              </label>
              <label className="flex items-center gap-2">
                <input type="checkbox" checked={canViewBanking} onChange={(e) => setCanViewBanking(e.target.checked)} />
                View Bank Accounts & Statements
              </label>
              <label className="flex items-center gap-2">
                <input type="checkbox" checked={canViewDocuments} onChange={(e) => setCanViewDocuments(e.target.checked)} />
                View Source Documents
              </label>
              {canViewDocuments && (
                <label className="flex items-center gap-2">
                  <input type="checkbox" checked={canDownloadDocuments} onChange={(e) => setCanDownloadDocuments(e.target.checked)} />
                  Download Source Documents
                </label>
              )}
              <label className="flex items-center gap-2">
                <input type="checkbox" checked={canViewGst} onChange={(e) => setCanViewGst(e.target.checked)} />
                View GST Data
              </label>
              {canViewGst && (
                <label className="flex items-center gap-2">
                  <input type="checkbox" checked={canPrepareGst} onChange={(e) => setCanPrepareGst(e.target.checked)} />
                  Prepare GST Returns
                </label>
              )}
            </div>
          </div>

          <div>
            <label className="block text-xs font-medium mb-1">Notes for Client Owner</label>
            <textarea
              rows={2}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              className="w-full px-3 py-2 text-xs rounded-lg border border-border bg-background"
            />
          </div>

          <button
            type="submit"
            disabled={submitting}
            className="px-5 py-2.5 rounded-xl bg-primary text-primary-foreground text-xs font-semibold disabled:opacity-50"
          >
            {submitting ? 'Sending Request...' : 'Send Engagement Request'}
          </button>
        </form>
      </div>
    </CALayout>
  );
}
