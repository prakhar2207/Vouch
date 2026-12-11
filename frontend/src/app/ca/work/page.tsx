"use client";

import React, { useEffect, useState } from 'react';
import { Check, FileQuestion, Plus, X } from 'lucide-react';
import { CALayout } from '@/components/ca/CALayout';
import { caApi, CAClientEngagement } from '@/lib/api/ca';

export default function CAWorkAndDocumentsPage() {
  const [clients, setClients] = useState<CAClientEngagement[]>([]);
  const [workItems, setWorkItems] = useState<any[]>([]);
  const [docRequests, setDocRequests] = useState<any[]>([]);
  const [engagementId, setEngagementId] = useState('');
  const [docTitle, setDocTitle] = useState('');
  const [docCategory, setDocCategory] = useState('BANK_STATEMENT');
  const [loading, setLoading] = useState(true);

  const load = async () => {
    setLoading(true);
    try {
      const [cRes, wRes, dRes] = await Promise.all([
        caApi.listClientPortfolio({ page_size: 50 }),
        caApi.listWorkItems(),
        caApi.listDocumentRequests(),
      ]);
      setClients(cRes.results);
      if (cRes.results[0] && !engagementId) setEngagementId(cRes.results[0].id);
      setWorkItems(wRes);
      setDocRequests(dRes);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleRequestDoc = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!engagementId || !docTitle) return;
    await caApi.createDocumentRequest({
      engagement_id: engagementId,
      title: docTitle,
      category: docCategory,
    });
    setDocTitle('');
    await load();
  };

  const handleReviewDoc = async (id: string, decision: string) => {
    await caApi.reviewDocumentRequest(id, { decision });
    await load();
  };

  return (
    <CALayout>
      <div className="space-y-6 max-w-4xl">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Work Queue & Document Collection</h1>
          <p className="text-sm text-muted-foreground mt-1">
            Request missing evidence from clients and track CA work items.
          </p>
        </div>

        {clients.length > 0 && (
          <form onSubmit={handleRequestDoc} className="p-5 rounded-2xl border border-border/60 bg-card flex flex-col sm:flex-row gap-3 items-end">
            <div className="flex-1 w-full">
              <label className="block text-xs font-medium mb-1">Client</label>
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
            <div className="flex-1 w-full">
              <label className="block text-xs font-medium mb-1">Requested Document</label>
              <input
                type="text"
                required
                value={docTitle}
                onChange={(e) => setDocTitle(e.target.value)}
                placeholder="HDFC Bank Statement FY 2026-27"
                className="w-full px-3 py-2 text-xs rounded-lg border border-border bg-background"
              />
            </div>
            <select
              value={docCategory}
              onChange={(e) => setDocCategory(e.target.value)}
              className="px-3 py-2 text-xs rounded-lg border border-border bg-background"
            >
              <option value="BANK_STATEMENT">Bank Statement</option>
              <option value="SALES_INVOICE">Sales Invoices</option>
              <option value="PURCHASE_INVOICE">Purchase Invoices</option>
              <option value="LOAN_STATEMENT">Loan Statement</option>
              <option value="TAX_DOCUMENT">Tax Document</option>
            </select>
            <button type="submit" className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-primary text-primary-foreground text-xs font-semibold shrink-0">
              <Plus className="w-4 h-4" /> Request Document
            </button>
          </form>
        )}

        <div className="p-5 rounded-2xl border border-border/60 bg-card space-y-3">
          <div className="flex items-center gap-2 text-sm font-semibold">
            <FileQuestion className="w-4 h-4 text-primary" />
            Client Document Requests ({docRequests.length})
          </div>
          {loading ? (
            <div className="text-xs text-muted-foreground">Loading...</div>
          ) : docRequests.length === 0 ? (
            <div className="text-xs text-muted-foreground">No document requests yet.</div>
          ) : (
            <div className="divide-y divide-border/50 text-xs">
              {docRequests.map((r) => (
                <div key={r.id} className="py-3 flex items-center justify-between gap-4">
                  <div>
                    <div className="font-semibold">{r.title} <span className="text-muted-foreground">({r.company_name})</span></div>
                    <div className="text-[11px] text-muted-foreground font-mono">{r.category} • Status: {r.status}</div>
                  </div>
                  {r.status === 'UPLOADED' && (
                    <div className="flex gap-2">
                      <button type="button" onClick={() => handleReviewDoc(r.id, 'ACCEPTED')} className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-emerald-600 text-white text-[11px]">
                        <Check className="w-3 h-3" /> Accept
                      </button>
                      <button type="button" onClick={() => handleReviewDoc(r.id, 'RE_REQUESTED')} className="inline-flex items-center gap-1 px-2.5 py-1 rounded border border-border text-[11px]">
                        <X className="w-3 h-3" /> Re-request
                      </button>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="p-5 rounded-2xl border border-border/60 bg-card space-y-2 text-xs">
          <div className="text-sm font-semibold">CA Work Items ({workItems.length})</div>
          {workItems.length === 0 ? (
            <div className="text-muted-foreground">No active work items.</div>
          ) : (
            workItems.map((w) => (
              <div key={w.id} className="py-2 border-b border-border/40 flex justify-between">
                <span>{w.title} ({w.company_name})</span>
                <span className="font-mono">{w.status}</span>
              </div>
            ))
          )}
        </div>
      </div>
    </CALayout>
  );
}
