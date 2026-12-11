"use client";

import React, { useEffect, useState } from 'react';
import { Check, Inbox, X } from 'lucide-react';
import { CALayout } from '@/components/ca/CALayout';
import { caApi, CAPracticeMembership } from '@/lib/api/ca';

export default function CAInvitationsPage() {
  const [invitations, setInvitations] = useState<CAPracticeMembership[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');

  const load = async () => {
    try {
      const list = await caApi.listInvitations();
      setInvitations(list);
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
      await caApi.respondInvitation(id, accept);
      setMessage(accept ? 'Invitation accepted. You are now an active member.' : 'Invitation declined.');
      await load();
    } catch (err: any) {
      const detail = err?.response?.data?.detail;
      setError(typeof detail === 'string' ? detail : JSON.stringify(detail || 'Action failed.'));
    }
  };

  return (
    <CALayout>
      <div className="space-y-6 max-w-3xl">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Practice Invitations</h1>
          <p className="text-sm text-muted-foreground mt-1">
            Review invitations to join CA firm practices. Accepting requires an active verified CA profile.
          </p>
        </div>

        {error && <div className="p-3 rounded-xl border border-rose-500/30 bg-rose-500/10 text-xs text-rose-600">{error}</div>}
        {message && <div className="p-3 rounded-xl border border-emerald-500/30 bg-emerald-500/10 text-xs text-emerald-700">{message}</div>}

        {loading ? (
          <div className="py-12 text-center text-sm text-muted-foreground">Loading invitations...</div>
        ) : invitations.length === 0 ? (
          <div className="p-8 rounded-2xl border border-border bg-card text-center space-y-2">
            <Inbox className="w-8 h-8 text-muted-foreground mx-auto" />
            <div className="text-sm font-semibold">No Pending Invitations</div>
            <p className="text-xs text-muted-foreground">Invitations from CA firms will appear here.</p>
          </div>
        ) : (
          <div className="space-y-3">
            {invitations.map((inv) => (
              <div key={inv.id} className="p-4 rounded-2xl border border-border/60 bg-card flex flex-col sm:flex-row sm:items-center justify-between gap-4">
                <div className="text-xs space-y-1">
                  <div className="font-semibold text-sm">{inv.practice_name}</div>
                  <div className="text-muted-foreground">
                    Role: <span className="font-mono font-semibold">{inv.role}</span> • Invited by: {inv.invited_by_email || 'Practice Admin'}
                  </div>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <button
                    type="button"
                    onClick={() => handleRespond(inv.id, true)}
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-emerald-600 text-white text-xs font-semibold"
                  >
                    <Check className="w-3.5 h-3.5" /> Accept
                  </button>
                  <button
                    type="button"
                    onClick={() => handleRespond(inv.id, false)}
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-border text-xs font-semibold hover:bg-muted"
                  >
                    <X className="w-3.5 h-3.5" /> Decline
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </CALayout>
  );
}
