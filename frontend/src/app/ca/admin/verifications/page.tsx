"use client";

import React, { useEffect, useState } from 'react';
import { CheckCircle2, ShieldAlert, XCircle } from 'lucide-react';
import { CALayout } from '@/components/ca/CALayout';
import { caApi, CAProfile } from '@/lib/api/ca';

export default function AdminCAVerificationsPage() {
  const [profiles, setProfiles] = useState<CAProfile[]>([]);
  const [statusFilter, setStatusFilter] = useState('PENDING_VERIFICATION');
  const [reasonMap, setReasonMap] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');

  const load = async (filter: string) => {
    setLoading(true);
    setError('');
    try {
      const list = await caApi.adminListVerifications(filter || undefined);
      setProfiles(list);
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Only authorized platform CA reviewers can access this queue.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load(statusFilter);
  }, [statusFilter]);

  const handleReview = async (profileId: string, decision: string) => {
    setError('');
    setMessage('');
    try {
      await caApi.adminReviewVerification(profileId, {
        decision,
        reason: reasonMap[profileId] || '',
      });
      setMessage(`Application updated (${decision}).`);
      await load(statusFilter);
    } catch (err: any) {
      const detail = err?.response?.data?.detail;
      setError(typeof detail === 'string' ? detail : JSON.stringify(detail || 'Review action failed.'));
    }
  };

  return (
    <CALayout>
      <div className="space-y-6 max-w-4xl">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-bold tracking-tight">CA Verification Review Queue</h1>
            <p className="text-sm text-muted-foreground mt-1">
              Platform reviewer console. Self-approval is strictly blocked by the backend.
            </p>
          </div>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="px-3 py-2 text-xs rounded-lg border border-border bg-background"
          >
            <option value="PENDING_VERIFICATION">Pending Verification</option>
            <option value="VERIFIED">Verified</option>
            <option value="VERIFICATION_REJECTED">Rejected</option>
            <option value="SUSPENDED">Suspended</option>
            <option value="">All Applications</option>
          </select>
        </div>

        {error && <div className="p-3 rounded-xl border border-rose-500/30 bg-rose-500/10 text-xs text-rose-600">{error}</div>}
        {message && <div className="p-3 rounded-xl border border-emerald-500/30 bg-emerald-500/10 text-xs text-emerald-700">{message}</div>}

        {loading ? (
          <div className="py-12 text-center text-sm text-muted-foreground">Loading verification queue...</div>
        ) : profiles.length === 0 ? (
          <div className="p-8 rounded-2xl border border-border bg-card text-center text-xs text-muted-foreground">
            No CA applications match this filter.
          </div>
        ) : (
          <div className="space-y-4">
            {profiles.map((p) => (
              <div key={p.id} className="p-5 rounded-2xl border border-border/60 bg-card space-y-3">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                  <div>
                    <div className="text-sm font-bold">{p.professional_name}</div>
                    <div className="text-xs text-muted-foreground font-mono">
                      {p.email} • ICAI #{p.icai_membership_number} ({p.membership_category}) • CoP: {p.cop_status}
                    </div>
                  </div>
                  <span className="px-2.5 py-0.5 text-[10px] font-mono rounded-full border border-border self-start">
                    {p.verification_status}
                  </span>
                </div>

                {p.evidence_reference && (
                  <div className="text-xs text-muted-foreground">Evidence Ref: {p.evidence_reference}</div>
                )}

                <input
                  type="text"
                  placeholder="Reviewer reason / audit note (required for Reject or Suspend)"
                  value={reasonMap[p.id] || ''}
                  onChange={(e) => setReasonMap((prev) => ({ ...prev, [p.id]: e.target.value }))}
                  className="w-full px-3 py-2 text-xs rounded-lg border border-border bg-background"
                />

                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    onClick={() => handleReview(p.id, 'APPROVED')}
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-emerald-600 text-white text-xs font-semibold"
                  >
                    <CheckCircle2 className="w-3.5 h-3.5" /> Approve
                  </button>
                  <button
                    type="button"
                    onClick={() => handleReview(p.id, 'REJECTED')}
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-rose-600 text-white text-xs font-semibold"
                  >
                    <XCircle className="w-3.5 h-3.5" /> Reject
                  </button>
                  <button
                    type="button"
                    onClick={() => handleReview(p.id, 'SUSPENDED')}
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-amber-500/40 text-amber-700 dark:text-amber-300 text-xs font-semibold"
                  >
                    <ShieldAlert className="w-3.5 h-3.5" /> Suspend
                  </button>
                  {p.verification_status === 'SUSPENDED' && (
                    <button
                      type="button"
                      onClick={() => handleReview(p.id, 'REINSTATED')}
                      className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-primary/40 text-primary text-xs font-semibold"
                    >
                      Reinstate
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </CALayout>
  );
}
