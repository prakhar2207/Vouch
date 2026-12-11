"use client";

import React, { useState } from 'react';
import { useRouter } from 'next/navigation';
import { Building2 } from 'lucide-react';
import { CALayout } from '@/components/ca/CALayout';
import { caApi, CAPracticeType } from '@/lib/api/ca';

export default function NewCAPracticePage() {
  const router = useRouter();
  const [name, setName] = useState('');
  const [practiceType, setPracticeType] = useState<CAPracticeType>('INDIVIDUAL');
  const [frn, setFrn] = useState('');
  const [contactEmail, setContactEmail] = useState('');
  const [contactPhone, setContactPhone] = useState('');
  const [city, setCity] = useState('');
  const [stateName, setStateName] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError('');
    try {
      await caApi.createPractice({
        name,
        practice_type: practiceType,
        firm_registration_number: practiceType === 'CA_FIRM' ? frn : '',
        contact_email: contactEmail,
        contact_phone: contactPhone,
        city,
        state: stateName,
      });
      router.push('/ca');
    } catch (err: any) {
      const detail = err?.response?.data?.detail;
      setError(typeof detail === 'string' ? detail : JSON.stringify(detail || 'Failed to create practice.'));
      setSubmitting(false);
    }
  };

  return (
    <CALayout>
      <div className="max-w-xl space-y-6">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Create CA Practice</h1>
          <p className="text-sm text-muted-foreground mt-1">
            Establish an Individual Practitioner workspace or a multi-member CA Firm practice.
          </p>
        </div>

        {error && (
          <div className="p-3 rounded-xl border border-rose-500/30 bg-rose-500/10 text-xs text-rose-600 dark:text-rose-300">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="p-6 rounded-2xl border border-border/60 bg-card space-y-4">
          <div className="flex items-center gap-2 text-sm font-semibold">
            <Building2 className="w-4 h-4 text-primary" />
            Practice Details
          </div>

          <div>
            <label className="block text-xs font-medium mb-1">Practice Name *</label>
            <input
              type="text"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Sharma & Associates"
              className="w-full px-3 py-2 text-xs rounded-lg border border-border bg-background"
            />
          </div>

          <div>
            <label className="block text-xs font-medium mb-1">Practice Type *</label>
            <select
              value={practiceType}
              onChange={(e) => setPracticeType(e.target.value as CAPracticeType)}
              className="w-full px-3 py-2 text-xs rounded-lg border border-border bg-background"
            >
              <option value="INDIVIDUAL">Individual Practitioner</option>
              <option value="CA_FIRM">CA Firm</option>
            </select>
          </div>

          {practiceType === 'CA_FIRM' && (
            <div>
              <label className="block text-xs font-medium mb-1">Firm Registration Number (FRN) — Optional</label>
              <input
                type="text"
                value={frn}
                onChange={(e) => setFrn(e.target.value)}
                placeholder="e.g., 012345N (stored as UNVERIFIED until verified)"
                className="w-full px-3 py-2 text-xs rounded-lg border border-border bg-background font-mono"
              />
            </div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs font-medium mb-1">Contact Email</label>
              <input
                type="email"
                value={contactEmail}
                onChange={(e) => setContactEmail(e.target.value)}
                className="w-full px-3 py-2 text-xs rounded-lg border border-border bg-background"
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Contact Phone</label>
              <input
                type="text"
                value={contactPhone}
                onChange={(e) => setContactPhone(e.target.value)}
                className="w-full px-3 py-2 text-xs rounded-lg border border-border bg-background"
              />
            </div>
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

          <button
            type="submit"
            disabled={submitting}
            className="px-5 py-2.5 rounded-xl bg-primary text-primary-foreground text-xs font-semibold hover:opacity-90 disabled:opacity-50"
          >
            {submitting ? 'Creating Practice...' : 'Create Practice'}
          </button>
        </form>
      </div>
    </CALayout>
  );
}
