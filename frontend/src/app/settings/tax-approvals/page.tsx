"use client";

import React, { useEffect, useState } from 'react';
import DashboardLayout from '@/components/DashboardLayout';
import { caApi } from '@/lib/api/ca';
import { CheckCircle2, Upload, XCircle } from 'lucide-react';

export default function OwnerTaxApprovalsAndDocsPage() {
  const [docRequests, setDocRequests] = useState<any[]>([]);
  const [taxReports, setTaxReports] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  const load = async () => {
    setLoading(true);
    try {
      const [d, t] = await Promise.all([
        caApi.ownerListDocumentRequests(),
        caApi.ownerListTaxWorkspaces().catch(() => []),
      ]);
      setDocRequests(d);
      setTaxReports(t);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const handleUpload = async (requestId: string, file: File | null) => {
    if (!file) return;
    setError('');
    setMessage('');
    const fd = new FormData();
    fd.append('file', file);
    try {
      await caApi.ownerUploadDocumentRequest(requestId, fd);
      setMessage('Document uploaded for your CA.');
      await load();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Upload failed.');
    }
  };

  const handleTaxpayerAction = async (workspaceId: string, decision: 'ACCEPTED' | 'REJECTED') => {
    setError('');
    setMessage('');
    try {
      await caApi.ownerTaxpayerAction(workspaceId, { decision });
      setMessage(`Taxpayer action recorded (${decision}).`);
      await load();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to record taxpayer action.');
    }
  };

  return (
    <DashboardLayout>
      <div className="max-w-4xl mx-auto p-4 md:p-6 space-y-6">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">CA Document Requests & Taxpayer Sign-Off</h1>
          <p className="text-sm text-muted-foreground mt-1">
            Upload supporting documents requested by your CA and record statutory taxpayer acceptance on finalized reports.
          </p>
        </div>

        {error && <div className="p-3 rounded-xl border border-rose-500/30 bg-rose-500/10 text-xs text-rose-600">{error}</div>}
        {message && <div className="p-3 rounded-xl border border-emerald-500/30 bg-emerald-500/10 text-xs text-emerald-700">{message}</div>}

        {loading ? (
          <div className="py-12 text-center text-sm text-muted-foreground">Loading...</div>
        ) : (
          <>
            <div className="p-5 rounded-2xl border border-border/60 bg-card space-y-3">
              <div className="text-sm font-semibold">Documents Requested by Your CA ({docRequests.length})</div>
              {docRequests.length === 0 ? (
                <div className="text-xs text-muted-foreground">No pending document requests.</div>
              ) : (
                <div className="divide-y divide-border/50 text-xs">
                  {docRequests.map((r) => (
                    <div key={r.id} className="py-3 flex items-center justify-between gap-4">
                      <div>
                        <div className="font-semibold">{r.title} ({r.company_name})</div>
                        <div className="text-[11px] text-muted-foreground font-mono">{r.category} • {r.status}</div>
                      </div>
                      <label className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-primary text-primary-foreground text-xs font-semibold cursor-pointer">
                        <Upload className="w-3.5 h-3.5" />
                        Upload File
                        <input
                          type="file"
                          className="hidden"
                          onChange={(e) => handleUpload(r.id, e.target.files?.[0] || null)}
                        />
                      </label>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="p-5 rounded-2xl border border-border/60 bg-card space-y-3">
              <div className="text-sm font-semibold">Finalized CA Tax Reports — Taxpayer Acceptance ({taxReports.length})</div>
              {taxReports.length === 0 ? (
                <div className="text-xs text-muted-foreground">No CA tax reports awaiting taxpayer acceptance.</div>
              ) : (
                <div className="divide-y divide-border/50 text-xs">
                  {taxReports.map((w) => (
                    <div key={w.id} className="py-3 flex items-center justify-between gap-4">
                      <div>
                        <div className="font-semibold">{w.form_code} — {w.company_name} (TY {w.tax_year})</div>
                        <div className="text-[11px] text-muted-foreground font-mono">Status: {w.status}</div>
                      </div>
                      {w.status === 'AWAITING_TAXPAYER_ACTION' && (
                        <div className="flex gap-2">
                          <button type="button" onClick={() => handleTaxpayerAction(w.id, 'ACCEPTED')} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-emerald-600 text-white text-xs font-semibold">
                            <CheckCircle2 className="w-3.5 h-3.5" /> Accept
                          </button>
                          <button type="button" onClick={() => handleTaxpayerAction(w.id, 'REJECTED')} className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-rose-600 text-white text-xs font-semibold">
                            <XCircle className="w-3.5 h-3.5" /> Request Revision
                          </button>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </>
        )}
      </div>
    </DashboardLayout>
  );
}
