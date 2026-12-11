"use client";

import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import { Archive, Building2, Plus } from 'lucide-react';
import { CALayout } from '@/components/ca/CALayout';
import { caApi, CAPractice } from '@/lib/api/ca';

export default function CAPracticeDetailPage() {
  const [practices, setPractices] = useState<CAPractice[]>([]);
  const [selectedId, setSelectedId] = useState('');
  const [name, setName] = useState('');
  const [city, setCity] = useState('');
  const [stateName, setStateName] = useState('');
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  const load = async () => {
    try {
      const list = await caApi.listPractices();
      setPractices(list);
      if (list[0]) {
        setSelectedId(list[0].id);
        setName(list[0].name);
        setCity(list[0].city || '');
        setStateName(list[0].state || '');
      }
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const current = practices.find((p) => p.id === selectedId) || practices[0];

  const handleSelect = (id: string) => {
    setSelectedId(id);
    const p = practices.find((x) => x.id === id);
    if (p) {
      setName(p.name);
      setCity(p.city || '');
      setStateName(p.state || '');
    }
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!current) return;
    setError('');
    setMessage('');
    try {
      const updated = await caApi.updatePractice(current.id, { name, city, state: stateName });
      setPractices((prev) => prev.map((p) => (p.id === updated.id ? updated : p)));
      setMessage('Practice details saved.');
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to update practice.');
    }
  };

  const handleArchive = async () => {
    if (!current) return;
    setError('');
    setMessage('');
    try {
      await caApi.archivePractice(current.id);
      setMessage('Practice archived.');
      await load();
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Only Practice Owners can archive a practice.');
    }
  };

  return (
    <CALayout selectedPracticeId={selectedId} onPracticeChange={handleSelect}>
      {loading ? (
        <div className="py-16 text-center text-sm text-muted-foreground">Loading practice details...</div>
      ) : !current ? (
        <div className="p-8 rounded-2xl border border-border bg-card text-center space-y-3 max-w-lg">
          <Building2 className="w-8 h-8 text-muted-foreground mx-auto" />
          <div className="text-sm font-semibold">No Active Practice</div>
          <Link
            href="/ca/practice/new"
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-primary text-primary-foreground text-xs font-semibold"
          >
            <Plus className="w-4 h-4" /> Create Practice
          </Link>
        </div>
      ) : (
        <div className="max-w-2xl space-y-6">
          <div className="flex items-center justify-between">
            <div>
              <h1 className="text-2xl font-bold tracking-tight">Practice Details</h1>
              <p className="text-xs text-muted-foreground mt-1 font-mono">
                {current.practice_code} • {current.practice_type} • Role: {current.my_role}
              </p>
            </div>
            <Link
              href="/ca/practice/new"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-border text-xs font-medium hover:bg-muted"
            >
              <Plus className="w-3.5 h-3.5" /> New Practice
            </Link>
          </div>

          {error && <div className="p-3 rounded-xl border border-rose-500/30 bg-rose-500/10 text-xs text-rose-600">{error}</div>}
          {message && <div className="p-3 rounded-xl border border-emerald-500/30 bg-emerald-500/10 text-xs text-emerald-700">{message}</div>}

          <form onSubmit={handleSave} className="p-6 rounded-2xl border border-border/60 bg-card space-y-4">
            <div>
              <label className="block text-xs font-medium mb-1">Practice Name</label>
              <input
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                className="w-full px-3 py-2 text-xs rounded-lg border border-border bg-background"
              />
            </div>
            <div className="grid grid-cols-2 gap-4">
              <div>
                <label className="block text-xs font-medium mb-1">City</label>
                <input
                  type="text"
                  value={city}
                  onChange={(e) => setCity(e.target.value)}
                  className="w-full px-3 py-2 text-xs rounded-lg border border-border bg-background"
                />
              </div>
              <div>
                <label className="block text-xs font-medium mb-1">State</label>
                <input
                  type="text"
                  value={stateName}
                  onChange={(e) => setStateName(e.target.value)}
                  className="w-full px-3 py-2 text-xs rounded-lg border border-border bg-background"
                />
              </div>
            </div>
            <div className="flex items-center justify-between pt-2">
              <button
                type="submit"
                className="px-4 py-2 rounded-xl bg-primary text-primary-foreground text-xs font-semibold"
              >
                Save Changes
              </button>
              {current.my_role === 'PRACTICE_OWNER' && (
                <button
                  type="button"
                  onClick={handleArchive}
                  className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-rose-500/30 text-rose-600 text-xs font-semibold hover:bg-rose-500/10"
                >
                  <Archive className="w-3.5 h-3.5" /> Archive Practice
                </button>
              )}
            </div>
          </form>
        </div>
      )}
    </CALayout>
  );
}
