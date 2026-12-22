"use client";

import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import {
  Activity,
  Building2,
  CheckCircle2,
  Inbox,
  Plus,
  ShieldCheck,
  Users,
  ArrowRight,
  Clock,
} from 'lucide-react';
import { CALayout } from '@/components/ca/CALayout';
import { CAActivityLog, caApi, CAPractice, CAWorkspaceContext } from '@/lib/api/ca';

export default function CAOverviewPage() {
  const router = useRouter();
  const [loading, setLoading] = useState(true);
  const [context, setContext] = useState<CAWorkspaceContext | null>(null);
  const [practices, setPractices] = useState<CAPractice[]>([]);
  const [selectedPracticeId, setSelectedPracticeId] = useState<string>('');
  const [logs, setLogs] = useState<CAActivityLog[]>([]);
  const [summary, setSummary] = useState<any>(null);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const ctx = await caApi.getContext();
        if (!active) return;
        setContext(ctx);
        if (!ctx.has_ca_profile || !ctx.is_verified_ca) {
          setError('CA Practice Workspace is only accessible from an admin-assigned CA Profile.');
          return;
        }
        const practiceList = await caApi.listPractices();
        if (!active) return;
        setPractices(practiceList);
        const firstId = practiceList[0]?.id || '';
        setSelectedPracticeId(firstId);
        const [activity, dashSummary] = await Promise.all([
          caApi.listActivityLogs(firstId || undefined),
          caApi.getDashboardSummary().catch(() => null),
        ]);
        if (active) {
          setLogs(activity);
          setSummary(dashSummary);
        }
      } catch (err: any) {
        if (active) {
          if (err?.response?.status === 401) {
            router.replace('/login?next=/ca');
            return;
          }
          setError(err?.response?.data?.detail || 'Failed to load CA Practice workspace.');
        }
      } finally {
        if (active) setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, [router]);

  const handlePracticeChange = async (practiceId: string) => {
    setSelectedPracticeId(practiceId);
    try {
      const activity = await caApi.listActivityLogs(practiceId);
      setLogs(activity);
    } catch {
      // ignore
    }
  };

  const selectedPractice = practices.find((p) => p.id === selectedPracticeId) || practices[0];

  return (
    <CALayout selectedPracticeId={selectedPracticeId} onPracticeChange={handlePracticeChange}>
      {loading ? (
        <div className="py-16 text-center text-sm text-muted-foreground">Loading CA Practice Workspace...</div>
      ) : error ? (
        <div className="p-4 rounded-xl border border-rose-500/30 bg-rose-500/10 text-sm text-rose-600 dark:text-rose-300">
          {error}
        </div>
      ) : (
        <div className="space-y-6">
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
            <div>
              <h1 className="text-2xl font-bold tracking-tight">CA Practice Overview</h1>
              <p className="text-sm text-muted-foreground mt-1">
                Verified professional workspace for managing your CA practice, firm members, and governance.
              </p>
            </div>
            <Link
              href="/ca/practice/new"
              className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-primary text-primary-foreground text-xs font-semibold hover:opacity-90 transition-opacity self-start"
            >
              <Plus className="w-4 h-4" />
              Create New Practice
            </Link>
          </div>

          {/* Real Consolidated Portfolio Aggregates */}
          {summary && (
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <Link href="/ca/clients" className="p-4 rounded-2xl border border-border/60 bg-card hover:border-primary/40">
                <div className="text-[11px] text-muted-foreground">Active Clients</div>
                <div className="text-2xl font-bold mt-1">{summary.active_clients_count}</div>
              </Link>
              <Link href="/ca/compliance" className="p-4 rounded-2xl border border-border/60 bg-card hover:border-primary/40">
                <div className="text-[11px] text-muted-foreground">Pending / Overdue Compliance</div>
                <div className="text-2xl font-bold mt-1">
                  {summary.pending_compliance_count}{' '}
                  <span className="text-xs font-mono text-rose-600">({summary.overdue_compliance_count} overdue)</span>
                </div>
              </Link>
              <Link href="/ca/work" className="p-4 rounded-2xl border border-border/60 bg-card hover:border-primary/40">
                <div className="text-[11px] text-muted-foreground">Documents Awaited</div>
                <div className="text-2xl font-bold mt-1">{summary.documents_awaited_count}</div>
              </Link>
              <Link href="/ca/tax" className="p-4 rounded-2xl border border-border/60 bg-card hover:border-primary/40">
                <div className="text-[11px] text-muted-foreground">Tax Workspaces (In Prep / Taxpayer)</div>
                <div className="text-2xl font-bold mt-1">
                  {summary.tax_under_preparation_count} / {summary.awaiting_taxpayer_action_count}
                </div>
              </Link>
            </div>
          )}

          {/* Summary Cards */}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <div className="p-4 rounded-2xl border border-border/60 bg-card">
              <div className="flex items-center justify-between text-xs text-muted-foreground">
                <span>Verification Status</span>
                <ShieldCheck className="w-4 h-4 text-emerald-500" />
              </div>
              <div className="mt-2 text-lg font-bold text-emerald-600 dark:text-emerald-400 flex items-center gap-1.5">
                <CheckCircle2 className="w-5 h-5" />
                {context?.verification_status}
              </div>
              <div className="text-[11px] text-muted-foreground mt-1">
                Platform-verified CA identity active
              </div>
            </div>

            <div className="p-4 rounded-2xl border border-border/60 bg-card">
              <div className="flex items-center justify-between text-xs text-muted-foreground">
                <span>Active Practices</span>
                <Building2 className="w-4 h-4 text-primary" />
              </div>
              <div className="mt-2 text-2xl font-bold">{practices.length}</div>
              <div className="text-[11px] text-muted-foreground mt-1">
                {selectedPractice ? `Current: ${selectedPractice.name}` : 'Create an Individual or CA Firm practice'}
              </div>
            </div>

            <div className="p-4 rounded-2xl border border-border/60 bg-card">
              <div className="flex items-center justify-between text-xs text-muted-foreground">
                <span>Pending Invitations</span>
                <Inbox className="w-4 h-4 text-amber-500" />
              </div>
              <div className="mt-2 text-2xl font-bold">{context?.pending_invitations_count ?? 0}</div>
              <Link href="/ca/invitations" className="text-[11px] text-primary hover:underline mt-1 inline-flex items-center gap-1">
                Review invitations <ArrowRight className="w-3 h-3" />
              </Link>
            </div>
          </div>

          {/* Active Practice Card */}
          {selectedPractice ? (
            <div className="p-5 rounded-2xl border border-border/60 bg-card space-y-4">
              <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <h2 className="text-lg font-bold">{selectedPractice.name}</h2>
                    <span className="px-2 py-0.5 text-[10px] font-mono rounded-full bg-primary/10 text-primary border border-primary/20">
                      {selectedPractice.practice_type}
                    </span>
                    <span className="px-2 py-0.5 text-[10px] font-mono rounded-full bg-emerald-500/10 text-emerald-600 dark:text-emerald-400">
                      {selectedPractice.status}
                    </span>
                  </div>
                  <div className="text-xs text-muted-foreground mt-1 font-mono">
                    Code: {selectedPractice.practice_code} • Role: {selectedPractice.my_role}
                    {selectedPractice.firm_registration_number ? ` • FRN: ${selectedPractice.firm_registration_number} (${selectedPractice.frn_verification_status})` : ''}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <Link
                    href="/ca/members"
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-border text-xs font-medium hover:bg-muted"
                  >
                    <Users className="w-3.5 h-3.5" />
                    Members ({selectedPractice.active_members_count})
                  </Link>
                  <Link
                    href="/ca/practice"
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-muted text-xs font-medium hover:bg-muted/80"
                  >
                    Manage Practice
                  </Link>
                </div>
              </div>
            </div>
          ) : (
            <div className="p-8 rounded-2xl border border-dashed border-border bg-card/50 text-center space-y-3">
              <Building2 className="w-10 h-10 text-muted-foreground mx-auto" />
              <h2 className="text-base font-semibold">No CA Practice Created Yet</h2>
              <p className="text-xs text-muted-foreground max-w-md mx-auto">
                Your CA profile is verified. Create an Individual Practice or a CA Firm Practice to manage your workspace and invite verified CA members.
              </p>
              <Link
                href="/ca/practice/new"
                className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-primary text-primary-foreground text-xs font-semibold"
              >
                <Plus className="w-4 h-4" />
                Create Your Practice
              </Link>
            </div>
          )}

          {/* Phase 2+ Notice */}
          <div className="p-4 rounded-2xl border border-border/60 bg-muted/30 flex items-start gap-3">
            <Clock className="w-5 h-5 text-primary shrink-0 mt-0.5" />
            <div className="text-xs text-muted-foreground space-y-1">
              <div className="font-semibold text-foreground">Phase 1 Foundation Active</div>
              <p>
                Client Engagements (Phase 2), Compliance Calendar (Phase 3), and Form 26 / Legacy Form 3CD Tax Workspaces (Phase 4) will unlock in subsequent phases on top of this verified CA identity and practice structure.
              </p>
            </div>
          </div>

          {/* Activity Audit Log */}
          <div className="p-5 rounded-2xl border border-border/60 bg-card space-y-3">
            <div className="flex items-center gap-2 text-sm font-semibold">
              <Activity className="w-4 h-4 text-primary" />
              Recent Practice & Identity Audit Log
            </div>
            {logs.length === 0 ? (
              <div className="text-xs text-muted-foreground py-4">No activity recorded yet.</div>
            ) : (
              <div className="divide-y divide-border/50">
                {logs.slice(0, 10).map((log) => (
                  <div key={log.id} className="py-2.5 flex items-center justify-between gap-4 text-xs">
                    <div>
                      <span className="font-mono font-semibold text-foreground">{log.action}</span>
                      {log.reason && <span className="text-muted-foreground ml-2">— {log.reason}</span>}
                      <div className="text-[11px] text-muted-foreground">Actor: {log.actor_email}</div>
                    </div>
                    <div className="text-[11px] text-muted-foreground font-mono shrink-0">
                      {new Date(log.created_at).toLocaleString('en-IN')}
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
