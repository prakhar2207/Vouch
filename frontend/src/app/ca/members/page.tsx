"use client";

import React, { useEffect, useState } from 'react';
import { Trash2, UserPlus, Users } from 'lucide-react';
import { CALayout } from '@/components/ca/CALayout';
import { caApi, CAPractice, CAPracticeMembership, CAPracticeRole } from '@/lib/api/ca';

export default function CAMembersPage() {
  const [practices, setPractices] = useState<CAPractice[]>([]);
  const [selectedPracticeId, setSelectedPracticeId] = useState('');
  const [members, setMembers] = useState<CAPracticeMembership[]>([]);
  const [inviteEmail, setInviteEmail] = useState('');
  const [inviteRole, setInviteRole] = useState<CAPracticeRole>('CA_MEMBER');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');

  const loadMembers = async (practiceId: string) => {
    const list = await caApi.listMembers(practiceId);
    setMembers(list);
  };

  useEffect(() => {
    (async () => {
      try {
        const list = await caApi.listPractices();
        setPractices(list);
        if (list[0]) {
          setSelectedPracticeId(list[0].id);
          await loadMembers(list[0].id);
        }
      } finally {
        setLoading(false);
      }
    })();
  }, []);

  const currentPractice = practices.find((p) => p.id === selectedPracticeId);
  const canManage =
    currentPractice?.my_role === 'PRACTICE_OWNER' || currentPractice?.my_role === 'PRACTICE_ADMIN';

  const handlePracticeChange = async (id: string) => {
    setSelectedPracticeId(id);
    setError('');
    setMessage('');
    await loadMembers(id);
  };

  const handleInvite = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedPracticeId) return;
    setError('');
    setMessage('');
    try {
      await caApi.inviteMember(selectedPracticeId, { email: inviteEmail, role: inviteRole });
      setInviteEmail('');
      setMessage('Invitation sent to verified CA member.');
      await loadMembers(selectedPracticeId);
    } catch (err: any) {
      const detail = err?.response?.data?.detail;
      setError(typeof detail === 'string' ? detail : JSON.stringify(detail || 'Failed to invite member.'));
    }
  };

  const handleRemove = async (membershipId: string) => {
    if (!selectedPracticeId) return;
    setError('');
    setMessage('');
    try {
      await caApi.removeMember(selectedPracticeId, membershipId, 'Removed by practice admin');
      setMessage('Member removed from practice.');
      await loadMembers(selectedPracticeId);
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to remove member.');
    }
  };

  return (
    <CALayout selectedPracticeId={selectedPracticeId} onPracticeChange={handlePracticeChange}>
      {loading ? (
        <div className="py-16 text-center text-sm text-muted-foreground">Loading team members...</div>
      ) : !currentPractice ? (
        <div className="p-6 rounded-2xl border border-border bg-card text-xs text-muted-foreground">
          Create or join a CA practice first to manage team members.
        </div>
      ) : (
        <div className="space-y-6 max-w-4xl">
          <div>
            <h1 className="text-2xl font-bold tracking-tight">Practice Team & Members</h1>
            <p className="text-sm text-muted-foreground mt-1">
              Only verified CA accounts can be invited as practice members.
            </p>
          </div>

          {error && <div className="p-3 rounded-xl border border-rose-500/30 bg-rose-500/10 text-xs text-rose-600">{error}</div>}
          {message && <div className="p-3 rounded-xl border border-emerald-500/30 bg-emerald-500/10 text-xs text-emerald-700">{message}</div>}

          {canManage && currentPractice.practice_type === 'CA_FIRM' && (
            <form onSubmit={handleInvite} className="p-5 rounded-2xl border border-border/60 bg-card flex flex-col sm:flex-row gap-3 items-end">
              <div className="flex-1 w-full">
                <label className="block text-xs font-medium mb-1">Verified CA Email</label>
                <input
                  type="email"
                  required
                  value={inviteEmail}
                  onChange={(e) => setInviteEmail(e.target.value)}
                  placeholder="partner@cafirm.in"
                  className="w-full px-3 py-2 text-xs rounded-lg border border-border bg-background"
                />
              </div>
              <div className="w-full sm:w-44">
                <label className="block text-xs font-medium mb-1">Practice Role</label>
                <select
                  value={inviteRole}
                  onChange={(e) => setInviteRole(e.target.value as CAPracticeRole)}
                  className="w-full px-3 py-2 text-xs rounded-lg border border-border bg-background"
                >
                  <option value="CA_MEMBER">CA Member</option>
                  <option value="PRACTICE_ADMIN">Practice Admin</option>
                </select>
              </div>
              <button
                type="submit"
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-primary text-primary-foreground text-xs font-semibold shrink-0"
              >
                <UserPlus className="w-4 h-4" /> Invite CA
              </button>
            </form>
          )}

          <div className="p-5 rounded-2xl border border-border/60 bg-card space-y-3">
            <div className="flex items-center gap-2 text-sm font-semibold">
              <Users className="w-4 h-4 text-primary" />
              Members ({members.length})
            </div>
            <div className="divide-y divide-border/50">
              {members.map((m) => (
                <div key={m.id} className="py-3 flex items-center justify-between gap-4 text-xs">
                  <div>
                    <div className="font-semibold">
                      {m.professional_name} <span className="text-muted-foreground font-normal">({m.member_email})</span>
                    </div>
                    <div className="text-[11px] text-muted-foreground font-mono">
                      ICAI #{m.icai_membership_number} • Role: {m.role} • Status: {m.status}
                    </div>
                  </div>
                  {canManage && m.role !== 'PRACTICE_OWNER' && m.status === 'ACTIVE' && (
                    <button
                      type="button"
                      onClick={() => handleRemove(m.id)}
                      className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-rose-500/30 text-rose-600 hover:bg-rose-500/10 text-[11px]"
                    >
                      <Trash2 className="w-3.5 h-3.5" /> Remove
                    </button>
                  )}
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </CALayout>
  );
}
