"use client";

import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import {
  Building2,
  CalendarClock,
  CheckCircle2,
  FileSpreadsheet,
  Inbox,
  LayoutDashboard,
  LogOut,
  Settings,
  ShieldCheck,
  SlidersHorizontal,
  UserCheck,
  Users,
  Briefcase,
  ArrowLeftRight,
  Lock,
} from 'lucide-react';
import { caApi, CAClientEngagement, CAPractice, CAProfile, CAWorkspaceContext } from '@/lib/api/ca';
import { getUser, removeTokens } from '@/utils/auth';

interface CALayoutProps {
  children: React.ReactNode;
  selectedPracticeId?: string;
  onPracticeChange?: (practiceId: string) => void;
  activeEngagementId?: string;
}

const STATUS_BADGE: Record<string, string> = {
  VERIFIED: 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/30',
  PENDING_VERIFICATION: 'bg-amber-500/15 text-amber-700 dark:text-amber-300 border-amber-500/30',
  VERIFICATION_REJECTED: 'bg-rose-500/15 text-rose-700 dark:text-rose-300 border-rose-500/30',
  VERIFICATION_EXPIRED: 'bg-orange-500/15 text-orange-700 dark:text-orange-300 border-orange-500/30',
  SUSPENDED: 'bg-red-500/15 text-red-700 dark:text-red-300 border-red-500/30',
};

export function CALayout({ children, selectedPracticeId, onPracticeChange, activeEngagementId }: CALayoutProps) {
  const pathname = usePathname();
  const router = useRouter();
  const [context, setContext] = useState<CAWorkspaceContext | null>(null);
  const [profile, setProfile] = useState<CAProfile | null>(null);
  const [practices, setPractices] = useState<CAPractice[]>([]);
  const [clients, setClients] = useState<CAClientEngagement[]>([]);
  const [isReviewer, setIsReviewer] = useState(false);

  useEffect(() => {
    const user = getUser();
    if (!user) {
      router.push('/login?next=/ca');
      return;
    }
    setIsReviewer(Boolean(user.is_staff || user.is_superuser));

    let active = true;
    (async () => {
      try {
        const ctx = await caApi.getContext();
        if (!active) return;
        setContext(ctx);
        if (ctx.has_ca_profile) {
          caApi.getProfile().then((p) => active && setProfile(p)).catch(() => {});
        }
        if (ctx.is_verified_ca) {
          caApi.listPractices().then((list) => active && setPractices(list)).catch(() => {});
          caApi.listClientPortfolio({ page_size: 50 }).then((res) => active && setClients(res.results)).catch(() => {});
        }
      } catch {
        // Handled by individual pages or auth interceptor
      }
    })();

    return () => {
      active = false;
    };
  }, [router]);

  const handleLogout = () => {
    removeTokens();
    router.push('/login');
  };

  const navItems = [
    { href: '/ca', label: 'Practice Overview', icon: LayoutDashboard, requiresVerified: true },
    { href: '/ca/clients', label: 'My Clients', icon: Briefcase, requiresVerified: true },
    { href: '/ca/compliance', label: 'Compliance Calendar', icon: CalendarClock, requiresVerified: true },
    { href: '/ca/tax', label: 'Tax & Form 26', icon: FileSpreadsheet, requiresVerified: true },
    { href: '/ca/work', label: 'Work Queue & Docs', icon: CheckCircle2, requiresVerified: true },
    { href: '/ca/profile', label: 'CA Identity & Profile', icon: UserCheck, requiresVerified: false },
    { href: '/ca/practice', label: 'Practice Details', icon: Building2, requiresVerified: true },
    { href: '/ca/members', label: 'Team & Members', icon: Users, requiresVerified: true },
    {
      href: '/ca/invitations',
      label: 'Invitations',
      icon: Inbox,
      requiresVerified: false,
      badge: context?.pending_invitations_count || 0,
    },
    { href: '/ca/settings', label: 'Workspace Preferences', icon: SlidersHorizontal, requiresVerified: true },
  ];

  const futureModules: { label: string; phase: string; icon: any }[] = [];

  const statusClass =
    (context?.verification_status && STATUS_BADGE[context.verification_status]) ||
    'bg-zinc-500/10 text-zinc-600 dark:text-zinc-300 border-zinc-500/30';

  const isAdminVerificationRoute = pathname.startsWith('/ca/admin');
  if (context && (!context.has_ca_profile || !context.is_verified_ca) && !(isReviewer && isAdminVerificationRoute)) {
    return (
      <div className="min-h-screen bg-background text-foreground flex items-center justify-center p-6">
        <div className="max-w-md w-full bg-card border border-border rounded-2xl p-6 text-center space-y-4 shadow-sm">
          <div className="w-12 h-12 rounded-2xl bg-amber-500/10 border border-amber-500/20 flex items-center justify-center mx-auto text-amber-500">
            <Lock className="w-6 h-6" />
          </div>
          <h1 className="text-lg font-bold">CA Profile Required</h1>
          <p className="text-xs text-muted-foreground leading-relaxed">
            The CA Practice Workspace is only accessible from an active CA Profile created or assigned by a Platform Administrator.
          </p>
          <Link
            href="/dashboard"
            className="inline-flex items-center justify-center px-4 py-2 rounded-xl bg-primary text-primary-foreground text-xs font-semibold hover:opacity-90 transition-opacity"
          >
            Return to Dashboard
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-background text-foreground flex flex-col md:flex-row">
      {/* CA Sidebar */}
      <aside className="w-full md:w-72 border-b md:border-b-0 md:border-r border-border/60 bg-card/60 backdrop-blur-xl flex flex-col shrink-0">
        <div className="p-4 border-b border-border/60 flex items-center justify-between gap-2">
          <Link href="/ca" className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-xl bg-primary/15 border border-primary/30 flex items-center justify-center text-primary">
              <ShieldCheck className="w-5 h-5" />
            </div>
            <div>
              <div className="text-sm font-bold tracking-tight">SriLekh CA</div>
              <div className="text-[11px] text-muted-foreground">Practice Workspace</div>
            </div>
          </Link>
          {context?.verification_status && (
            <span className={`px-2 py-0.5 text-[10px] font-mono font-semibold rounded-full border ${statusClass}`}>
              {context.verification_status === 'VERIFIED' ? 'VERIFIED' : context.verification_status.replace('VERIFICATION_', '')}
            </span>
          )}
        </div>

        {/* CA Identity Summary */}
        {profile && (
          <div className="px-4 py-3 border-b border-border/50 bg-muted/20">
            <div className="text-xs font-semibold truncate">{profile.professional_name}</div>
            <div className="text-[11px] text-muted-foreground font-mono">
              ICAI: {profile.icai_membership_number} ({profile.membership_category})
            </div>
          </div>
        )}

        {/* Active Practice Switcher */}
        {practices.length > 0 && (
          <div className="px-4 py-3 border-b border-border/50">
            <label className="block text-[10px] font-semibold uppercase tracking-wider text-muted-foreground mb-1.5">
              Active Practice
            </label>
            <select
              value={selectedPracticeId || practices[0]?.id || ''}
              onChange={(e) => onPracticeChange?.(e.target.value)}
              className="w-full text-xs bg-background border border-border rounded-lg px-2.5 py-1.5 focus:outline-none focus:ring-2 focus:ring-primary/30"
            >
              {practices.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name} ({p.practice_type === 'CA_FIRM' ? 'Firm' : 'Individual'})
                </option>
              ))}
            </select>
          </div>
        )}

        {/* Active Client Switcher (Authorized Engagements Only) */}
        {context?.is_verified_ca && (
          <div className="px-4 py-3 border-b border-border/50">
            <label className="block text-[10px] font-semibold uppercase tracking-wider text-muted-foreground mb-1.5">
              Client Switcher ({clients.length})
            </label>
            <select
              value={activeEngagementId || ''}
              onChange={(e) => {
                const nextId = e.target.value;
                if (nextId) {
                  router.push(`/ca/clients/${nextId}`);
                } else {
                  router.push('/ca/clients');
                }
              }}
              className="w-full text-xs bg-background border border-border rounded-lg px-2.5 py-1.5 focus:outline-none focus:ring-2 focus:ring-primary/30"
            >
              <option value="">-- Select Authorized Client --</option>
              {clients.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.company_name} ({c.engagement_code})
                </option>
              ))}
            </select>
          </div>
        )}

        {/* Navigation */}
        <nav className="flex-1 p-3 space-y-1 overflow-y-auto">
          {navItems.map((item) => {
            const Icon = item.icon;
            const disabled = item.requiresVerified && !context?.is_verified_ca;
            const active = pathname === item.href;
            if (disabled) {
              return (
                <div
                  key={item.href}
                  title="Requires verified CA profile"
                  className="flex items-center justify-between px-3 py-2 rounded-lg text-xs text-muted-foreground/50 cursor-not-allowed"
                >
                  <span className="flex items-center gap-2.5">
                    <Icon className="w-4 h-4" />
                    {item.label}
                  </span>
                  <Lock className="w-3 h-3" />
                </div>
              );
            }
            return (
              <Link
                key={item.href}
                href={item.href}
                className={`flex items-center justify-between px-3 py-2 rounded-lg text-xs font-medium transition-colors ${
                  active
                    ? 'bg-primary text-primary-foreground shadow-sm'
                    : 'text-foreground/80 hover:bg-muted/70 hover:text-foreground'
                }`}
              >
                <span className="flex items-center gap-2.5">
                  <Icon className="w-4 h-4" />
                  {item.label}
                </span>
                {item.badge ? (
                  <span className="px-1.5 py-0.5 text-[10px] rounded-full bg-amber-500 text-white font-bold">
                    {item.badge}
                  </span>
                ) : null}
              </Link>
            );
          })}

          {isReviewer && (
            <Link
              href="/ca/admin/verifications"
              className={`flex items-center gap-2.5 px-3 py-2 rounded-lg text-xs font-medium transition-colors mt-3 border border-border/50 ${
                pathname === '/ca/admin/verifications'
                  ? 'bg-purple-600 text-white'
                  : 'text-purple-600 dark:text-purple-400 hover:bg-purple-500/10'
              }`}
            >
              <CheckCircle2 className="w-4 h-4" />
              CA Verification Queue
            </Link>
          )}

          {/* Phase 2+ Roadmap Placeholders */}
          <div className="pt-4 mt-4 border-t border-border/50">
            <div className="px-3 mb-2 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
              Upcoming Modules
            </div>
            {futureModules.map((mod) => {
              const Icon = mod.icon;
              return (
                <div
                  key={mod.label}
                  className="flex items-center justify-between px-3 py-2 rounded-lg text-xs text-muted-foreground/60 cursor-not-allowed"
                >
                  <span className="flex items-center gap-2.5">
                    <Icon className="w-4 h-4" />
                    {mod.label}
                  </span>
                  <span className="text-[9px] font-mono px-1.5 py-0.5 rounded bg-muted text-muted-foreground">
                    {mod.phase}
                  </span>
                </div>
              );
            })}
          </div>
        </nav>

        {/* Footer Actions */}
        <div className="p-3 border-t border-border/60 space-y-1.5">
          {context?.has_business_access && (
            <Link
              href="/dashboard"
              className="flex items-center gap-2 px-3 py-2 rounded-lg text-xs font-medium text-foreground hover:bg-muted/70 transition-colors"
            >
              <ArrowLeftRight className="w-4 h-4 text-muted-foreground" />
              Switch to Business View
            </Link>
          )}
          <Link
            href="/ca/onboarding"
            className="flex items-center gap-2 px-3 py-2 rounded-lg text-xs text-muted-foreground hover:bg-muted/70 hover:text-foreground transition-colors"
          >
            <Settings className="w-4 h-4" />
            Verification Status
          </Link>
          <button
            type="button"
            onClick={handleLogout}
            className="w-full flex items-center gap-2 px-3 py-2 rounded-lg text-xs text-rose-600 dark:text-rose-400 hover:bg-rose-500/10 transition-colors"
          >
            <LogOut className="w-4 h-4" />
            Sign Out
          </button>
        </div>
      </aside>

      {/* Main Content */}
      <main className="flex-1 min-w-0 p-4 md:p-8 max-w-6xl">{children}</main>
    </div>
  );
}
