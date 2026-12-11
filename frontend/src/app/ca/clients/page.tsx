"use client";

import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import { Briefcase, Plus, Search, ArrowRight, Clock } from 'lucide-react';
import { CALayout } from '@/components/ca/CALayout';
import { caApi, CAClientEngagement } from '@/lib/api/ca';

export default function CAClientsPortfolioPage() {
  const [clients, setClients] = useState<CAClientEngagement[]>([]);
  const [pending, setPending] = useState<CAClientEngagement[]>([]);
  const [count, setCount] = useState(0);
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState('');
  const [entityType, setEntityType] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const loadPortfolio = async (targetPage = page, q = search, eType = entityType) => {
    setLoading(true);
    setError('');
    try {
      const [portfolioRes, pendingRes] = await Promise.all([
        caApi.listClientPortfolio({
          search: q || undefined,
          entity_type: eType || undefined,
          page: targetPage,
          page_size: 20,
        }),
        caApi.listEngagements('PENDING_CLIENT_ACCEPTANCE'),
      ]);
      setClients(portfolioRes.results);
      setCount(portfolioRes.count);
      setPending(pendingRes);
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to load client portfolio.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadPortfolio(1, '', '');
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault();
    setPage(1);
    loadPortfolio(1, search, entityType);
  };

  return (
    <CALayout>
      <div className="space-y-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div>
            <h1 className="text-2xl font-bold tracking-tight">My Clients</h1>
            <p className="text-sm text-muted-foreground mt-1">
              Active client companies where you are individually authorized. Access is read-only unless explicitly scoped.
            </p>
          </div>
          <Link
            href="/ca/clients/new"
            className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-primary text-primary-foreground text-xs font-semibold self-start"
          >
            <Plus className="w-4 h-4" />
            Add Client / Request Engagement
          </Link>
        </div>

        <form onSubmit={handleSearch} className="flex flex-col sm:flex-row gap-3">
          <div className="relative flex-1">
            <Search className="w-4 h-4 text-muted-foreground absolute left-3 top-2.5" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search by client name, GSTIN, or engagement code..."
              className="w-full pl-9 pr-3 py-2 text-xs rounded-xl border border-border bg-card"
            />
          </div>
          <select
            value={entityType}
            onChange={(e) => {
              setEntityType(e.target.value);
              loadPortfolio(1, search, e.target.value);
            }}
            className="px-3 py-2 text-xs rounded-xl border border-border bg-card"
          >
            <option value="">All Entity Types</option>
            <option value="PROPRIETORSHIP">Proprietorship</option>
            <option value="PARTNERSHIP">Partnership</option>
            <option value="LLP">LLP</option>
            <option value="PRIVATE_LIMITED">Private Limited</option>
            <option value="PUBLIC_LIMITED">Public Limited</option>
          </select>
          <button type="submit" className="px-4 py-2 rounded-xl bg-muted text-xs font-semibold">
            Filter
          </button>
        </form>

        {error && <div className="p-3 rounded-xl border border-rose-500/30 bg-rose-500/10 text-xs text-rose-600">{error}</div>}

        {loading ? (
          <div className="py-12 text-center text-sm text-muted-foreground">Loading authorized clients...</div>
        ) : clients.length === 0 ? (
          <div className="p-8 rounded-2xl border border-dashed border-border bg-card/50 text-center space-y-3">
            <Briefcase className="w-9 h-9 text-muted-foreground mx-auto" />
            <div className="text-sm font-semibold">No Active Client Engagements</div>
            <p className="text-xs text-muted-foreground max-w-md mx-auto">
              Request an engagement with a SriLekh company. Once the business owner approves your request, it will appear here.
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto rounded-2xl border border-border/60 bg-card">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border/60 bg-muted/30 text-[11px] uppercase tracking-wider text-muted-foreground">
                <tr>
                  <th className="px-4 py-3">Client / Entity</th>
                  <th className="px-4 py-3">PAN / GSTINs</th>
                  <th className="px-4 py-3">Authorized Scope</th>
                  <th className="px-4 py-3">Valid Until</th>
                  <th className="px-4 py-3 text-right">Workspace</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/50">
                {clients.map((c) => (
                  <tr key={c.id} className="hover:bg-muted/20">
                    <td className="px-4 py-3">
                      <div className="font-semibold text-sm">{c.company_name}</div>
                      <div className="text-[11px] text-muted-foreground font-mono">
                        {c.engagement_code} • {c.client_entity_type} • {c.practice_name}
                      </div>
                    </td>
                    <td className="px-4 py-3 font-mono text-[11px]">
                      <div>PAN: {c.client_pan_masked || '—'}</div>
                      <div className="text-muted-foreground">GSTINs: {c.gstin_count}</div>
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex flex-wrap gap-1">
                        {c.scope?.can_view_accounting && (
                          <span className="px-2 py-0.5 rounded-full bg-primary/10 text-primary text-[10px]">Accounting</span>
                        )}
                        {c.scope?.can_view_banking && (
                          <span className="px-2 py-0.5 rounded-full bg-blue-500/10 text-blue-600 text-[10px]">Banking</span>
                        )}
                        {c.scope?.can_view_documents && (
                          <span className="px-2 py-0.5 rounded-full bg-amber-500/10 text-amber-700 text-[10px]">Docs</span>
                        )}
                        {c.scope?.can_view_gst && (
                          <span className="px-2 py-0.5 rounded-full bg-emerald-500/10 text-emerald-700 text-[10px]">GST</span>
                        )}
                      </div>
                    </td>
                    <td className="px-4 py-3 font-mono text-[11px] text-muted-foreground">
                      {c.valid_to ? c.valid_to : 'No expiry'}
                    </td>
                    <td className="px-4 py-3 text-right">
                      <Link
                        href={`/ca/clients/${c.id}`}
                        className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-primary text-primary-foreground text-xs font-semibold"
                      >
                        Open <ArrowRight className="w-3.5 h-3.5" />
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {count > 20 && (
          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span>Showing page {page} ({count} total clients)</span>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={page <= 1}
                onClick={() => {
                  const p = page - 1;
                  setPage(p);
                  loadPortfolio(p, search, entityType);
                }}
                className="px-3 py-1 rounded-lg border border-border disabled:opacity-40"
              >
                Previous
              </button>
              <button
                type="button"
                disabled={page * 20 >= count}
                onClick={() => {
                  const p = page + 1;
                  setPage(p);
                  loadPortfolio(p, search, entityType);
                }}
                className="px-3 py-1 rounded-lg border border-border disabled:opacity-40"
              >
                Next
              </button>
            </div>
          </div>
        )}

        {pending.length > 0 && (
          <div className="p-4 rounded-2xl border border-amber-500/30 bg-amber-500/5 space-y-2">
            <div className="flex items-center gap-2 text-xs font-semibold text-amber-700 dark:text-amber-300">
              <Clock className="w-4 h-4" />
              Pending Client Approval ({pending.length})
            </div>
            <div className="divide-y divide-border/40">
              {pending.map((p) => (
                <div key={p.id} className="py-2 flex items-center justify-between text-xs">
                  <div>
                    <span className="font-semibold">{p.company_name || p.prospective_client_email}</span>
                    <span className="text-muted-foreground ml-2 font-mono">({p.engagement_code})</span>
                  </div>
                  <span className="font-mono text-[10px] px-2 py-0.5 rounded bg-amber-500/15 text-amber-700">
                    {p.status}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </CALayout>
  );
}
