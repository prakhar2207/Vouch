"use client";

import React, { useEffect, useState } from 'react';
import { History, ShieldCheck } from 'lucide-react';
import { CALayout } from '@/components/ca/CALayout';
import { caApi, CAProfile, CAVerificationRecord } from '@/lib/api/ca';

export default function CAProfilePage() {
  const [profile, setProfile] = useState<CAProfile | null>(null);
  const [history, setHistory] = useState<CAVerificationRecord[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const [p, h] = await Promise.all([
          caApi.getProfile().catch(() => null),
          caApi.getVerificationHistory().catch(() => []),
        ]);
        if (active) {
          setProfile(p);
          setHistory(h);
        }
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  return (
    <CALayout>
      {loading ? (
        <div className="py-16 text-center text-sm text-muted-foreground">Loading CA profile...</div>
      ) : !profile ? (
        <div className="p-6 rounded-2xl border border-border bg-card text-sm">
          No CA profile found. Please complete <a href="/ca/onboarding" className="text-primary underline">CA onboarding</a>.
        </div>
      ) : (
        <div className="space-y-6 max-w-3xl">
          <div>
            <h1 className="text-2xl font-bold tracking-tight">CA Identity & Profile</h1>
            <p className="text-sm text-muted-foreground mt-1">
              Your individual professional CA identity is independent of any client company.
            </p>
          </div>

          <div className="p-6 rounded-2xl border border-border/60 bg-card grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs">
            <div>
              <div className="text-muted-foreground">Professional Name</div>
              <div className="font-semibold text-sm mt-0.5">{profile.professional_name}</div>
            </div>
            <div>
              <div className="text-muted-foreground">Verification Status</div>
              <div className="font-mono font-semibold text-sm mt-0.5 flex items-center gap-1.5">
                <ShieldCheck className="w-4 h-4 text-primary" />
                {profile.verification_status}
              </div>
            </div>
            <div>
              <div className="text-muted-foreground">ICAI Membership Number</div>
              <div className="font-mono font-semibold mt-0.5">{profile.icai_membership_number}</div>
            </div>
            <div>
              <div className="text-muted-foreground">Category / CoP</div>
              <div className="mt-0.5">
                {profile.membership_category} • CoP: {profile.cop_status} {profile.cop_number ? `(${profile.cop_number})` : ''}
              </div>
            </div>
            <div>
              <div className="text-muted-foreground">Verification Method</div>
              <div className="mt-0.5 font-mono">{profile.verification_method}</div>
            </div>
            <div>
              <div className="text-muted-foreground">Verified / Reverification Due</div>
              <div className="mt-0.5">
                {profile.verification_date ? new Date(profile.verification_date).toLocaleDateString('en-IN') : 'Pending'}
                {profile.reverification_due_at ? ` → Due ${new Date(profile.reverification_due_at).toLocaleDateString('en-IN')}` : ''}
              </div>
            </div>
          </div>

          <div className="p-5 rounded-2xl border border-border/60 bg-card space-y-3">
            <div className="flex items-center gap-2 text-sm font-semibold">
              <History className="w-4 h-4 text-primary" />
              Immutable Verification Audit Trail
            </div>
            {history.length === 0 ? (
              <div className="text-xs text-muted-foreground">No verification events recorded yet.</div>
            ) : (
              <div className="divide-y divide-border/50">
                {history.map((rec) => (
                  <div key={rec.id} className="py-2.5 flex items-center justify-between gap-4 text-xs">
                    <div>
                      <div className="font-semibold font-mono">
                        {rec.action}: {rec.previous_status || 'NEW'} → {rec.new_status}
                      </div>
                      {rec.reason && <div className="text-muted-foreground">{rec.reason}</div>}
                      <div className="text-[11px] text-muted-foreground">
                        Reviewer: {rec.reviewer_email || 'Applicant / System'}
                      </div>
                    </div>
                    <div className="text-[11px] text-muted-foreground font-mono shrink-0">
                      {new Date(rec.created_at).toLocaleString('en-IN')}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </CALayout>
  );
}
