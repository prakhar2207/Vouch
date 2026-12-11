"use client";

import React, { useEffect, useState } from 'react';
import DashboardLayout from '@/components/DashboardLayout';
import { caApi, CAClientEngagement } from '@/lib/api/ca';
import { CheckCircle2, ShieldAlert, ShieldCheck, XCircle } from 'lucide-react';

export default function OwnerCARequestsPage() {
  const [engagements, setEngagements] = useState<CAClientEngagement[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');

  const load = async () => {
    setLoading(true);
    setError('');
    try {
      const list = await caApi.ownerListEngagements();
      setEngagements(list);
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to load CA access requests.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const handleRespond = async (id: string, accept: boolean) => {
    setError('');
    setMessage('');
    try {
      await caApi.ownerRespondEngagement(id, { accept });
      setMessage(accept ? 'CA engagement approved and activated.' : 'CA engagement request rejected.');
      await load();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Action failed.');
    }
  };

  const handleStatusChange = async (id: string, status: 'SUSPENDED' | 'ACTIVE' | 'REVOKED') => {
    setError('');
    setMessage('');
    try {
      await caApi.ownerChangeStatus(id, { status, reason: `Updated by company owner to ${status}` });
      setMessage(`Engagement status updated to ${status}.`);
      await load();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to update engagement status.');
    }
  };

  const handleAssignmentRespond = async (engagementId: string, assignmentId: string, approve: boolean) => {
    setError('');
    setMessage('');
    try {
      await caApi.ownerRespondAssignment(engagementId, assignmentId, approve);
      setMessage(approve ? 'CA member assignment approved.' : 'CA member assignment rejected.');
      await load();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to update CA assignment.');
    }
  };

  return (
    <DashboardLayout>
      <div className="max-w-4xl mx-auto p-4 md:p-6 space-y-6">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">CA Access Requests & Engagements</h1>
          <p className="text-sm text-muted-foreground mt-1">
            Review Chartered Accountant requests for your companies. CAs receive read-only access strictly within the permissions you approve, and you can revoke access immediately at any time.
          </p>
        </div>

        {error && <div className="p-3 rounded-xl border border-rose-500/30 bg-rose-500/10 text-xs text-rose-600">{error}</div>}
        {message && <div className="p-3 rounded-xl border border-emerald-500/30 bg-emerald-500/10 text-xs text-emerald-700">{message}</div>}

        {loading ? (
          <div className="py-12 text-center text-sm text-muted-foreground">Loading CA requests...</div>
        ) : engagements.length === 0 ? (
          <div className="p-8 rounded-2xl border border-border bg-card text-center text-xs text-muted-foreground">
            No CA engagement requests or active CA engagements for your companies.
          </div>
        ) : (
          <div className="space-y-4">
            {engagements.map((eng) => (
              <div key={eng.id} className="p-5 rounded-2xl border border-border/60 bg-card space-y-4">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-2">
                      <ShieldCheck className="w-4 h-4 text-primary" />
                      <span className="font-bold text-sm">{eng.practice_name}</span>
                      <span className="text-xs text-muted-foreground">→ {eng.company_name}</span>
                    </div>
                    <div className="text-[11px] text-muted-foreground font-mono mt-1">
                      {eng.engagement_code} • {eng.practice_type}
                    </div>
                  </div>
                  <span className="px-2.5 py-0.5 text-[10px] font-mono rounded-full border border-border self-start">
                    {eng.status}
                  </span>
                </div>

                <div className="p-3 rounded-xl bg-muted/40 text-xs space-y-1">
                  <div className="font-semibold">Requested / Approved Permissions:</div>
                  <ul className="list-disc pl-4 text-muted-foreground">
                    {(eng.scope?.human_summary || []).map((s) => (
                      <li key={s}>{s}</li>
                    ))}
                  </ul>
                  <div className="text-[11px] text-muted-foreground pt-1">
                    Note: The CA cannot edit or delete your accounting vouchers.
                  </div>
                </div>

                {eng.assigned_cas && eng.assigned_cas.length > 0 && (
                  <div className="space-y-2 text-xs">
                    <div className="font-semibold">Assigned Individual CAs:</div>
                    {eng.assigned_cas.map((a) => (
                      <div key={a.id} className="flex items-center justify-between py-1.5 border-b border-border/40">
                        <span>
                          {a.professional_name} ({a.ca_email}) • ICAI #{a.icai_membership_number} •{' '}
                          <span className="font-mono">{a.status}</span>
                        </span>
                        {a.status === 'PENDING' && eng.status === 'ACTIVE' && (
                          <div className="flex gap-2">
                            <button
                              type="button"
                              onClick={() => handleAssignmentRespond(eng.id, a.id, true)}
                              className="px-2.5 py-1 rounded bg-emerald-600 text-white text-[11px]"
                            >
                              Approve CA
                            </button>
                            <button
                              type="button"
                              onClick={() => handleAssignmentRespond(eng.id, a.id, false)}
                              className="px-2.5 py-1 rounded border border-border text-[11px]"
                            >
                              Reject
                            </button>
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}

                <div className="flex flex-wrap gap-2">
                  {eng.status === 'PENDING_CLIENT_ACCEPTANCE' && (
                    <>
                      <button
                        type="button"
                        onClick={() => handleRespond(eng.id, true)}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-600 text-white text-xs font-semibold"
                      >
                        <CheckCircle2 className="w-3.5 h-3.5" /> Approve Engagement
                      </button>
                      <button
                        type="button"
                        onClick={() => handleRespond(eng.id, false)}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-rose-600 text-white text-xs font-semibold"
                      >
                        <XCircle className="w-3.5 h-3.5" /> Reject
                      </button>
                    </>
                  )}
                  {eng.status === 'ACTIVE' && (
                    <>
                      <button
                        type="button"
                        onClick={() => handleStatusChange(eng.id, 'SUSPENDED')}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-amber-500/40 text-amber-700 text-xs font-semibold"
                      >
                        <ShieldAlert className="w-3.5 h-3.5" /> Suspend
                      </button>
                      <button
                        type="button"
                        onClick={() => handleStatusChange(eng.id, 'REVOKED')}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-rose-600 text-white text-xs font-semibold"
                      >
                        Revoke Access Immediately
                      </button>
                    </>
                  )}
                  {eng.status === 'SUSPENDED' && (
                    <button
                      type="button"
                      onClick={() => handleStatusChange(eng.id, 'ACTIVE')}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-emerald-600 text-white text-xs font-semibold"
                    >
                      Reactivate Engagement
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </DashboardLayout>
  );
}
