"use client";

import React, { useEffect, useState } from 'react';
import { SlidersHorizontal } from 'lucide-react';
import { CALayout } from '@/components/ca/CALayout';
import { caApi, CAPractice } from '@/lib/api/ca';

export default function CASettingsPage() {
  const [practices, setPractices] = useState<CAPractice[]>([]);
  const [defaultPractice, setDefaultPractice] = useState('');
  const [landingPage, setLandingPage] = useState('/ca');
  const [timezone, setTimezone] = useState('Asia/Kolkata');
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    (async () => {
      try {
        const [pref, list] = await Promise.all([caApi.getPreferences(), caApi.listPractices()]);
        setPractices(list);
        setDefaultPractice(pref.default_practice || '');
        setLandingPage(pref.landing_page || '/ca');
        setTimezone(pref.preferred_timezone || 'Asia/Kolkata');
      } finally {
        setLoading(false);
      }
    })();
  }, []);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setMessage('');
    try {
      await caApi.updatePreferences({
        default_practice: defaultPractice || null,
        landing_page: landingPage,
        preferred_timezone: timezone,
      });
      setMessage('Workspace preferences saved.');
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to save preferences.');
    }
  };

  return (
    <CALayout>
      <div className="max-w-xl space-y-6">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">CA Workspace Preferences</h1>
          <p className="text-sm text-muted-foreground mt-1">
            Configure your default CA practice and workspace timezone.
          </p>
        </div>

        {error && <div className="p-3 rounded-xl border border-rose-500/30 bg-rose-500/10 text-xs text-rose-600">{error}</div>}
        {message && <div className="p-3 rounded-xl border border-emerald-500/30 bg-emerald-500/10 text-xs text-emerald-700">{message}</div>}

        {loading ? (
          <div className="py-12 text-center text-sm text-muted-foreground">Loading preferences...</div>
        ) : (
          <form onSubmit={handleSave} className="p-6 rounded-2xl border border-border/60 bg-card space-y-4">
            <div className="flex items-center gap-2 text-sm font-semibold">
              <SlidersHorizontal className="w-4 h-4 text-primary" />
              Preferences
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Default Practice</label>
              <select
                value={defaultPractice}
                onChange={(e) => setDefaultPractice(e.target.value)}
                className="w-full px-3 py-2 text-xs rounded-lg border border-border bg-background"
              >
                <option value="">Auto-select first active practice</option>
                {practices.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Preferred Landing Route</label>
              <select
                value={landingPage}
                onChange={(e) => setLandingPage(e.target.value)}
                className="w-full px-3 py-2 text-xs rounded-lg border border-border bg-background"
              >
                <option value="/ca">CA Practice Overview (/ca)</option>
                <option value="/ca/practice">Practice Details (/ca/practice)</option>
                <option value="/ca/members">Team & Members (/ca/members)</option>
              </select>
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Timezone</label>
              <input
                type="text"
                value={timezone}
                onChange={(e) => setTimezone(e.target.value)}
                className="w-full px-3 py-2 text-xs rounded-lg border border-border bg-background font-mono"
              />
            </div>
            <button
              type="submit"
              className="px-4 py-2 rounded-xl bg-primary text-primary-foreground text-xs font-semibold"
            >
              Save Preferences
            </button>
          </form>
        )}
      </div>
    </CALayout>
  );
}
