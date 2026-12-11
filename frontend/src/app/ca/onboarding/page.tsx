"use client";

import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { AlertTriangle, CheckCircle2, Clock, ShieldCheck, Upload } from 'lucide-react';
import { CALayout } from '@/components/ca/CALayout';
import { caApi, CAProfile, CAWorkspaceContext } from '@/lib/api/ca';

export default function CAOnboardingPage() {
  const router = useRouter();
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [context, setContext] = useState<CAWorkspaceContext | null>(null);
  const [profile, setProfile] = useState<CAProfile | null>(null);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');

  const [professionalName, setProfessionalName] = useState('');
  const [icaiNumber, setIcaiNumber] = useState('');
  const [category, setCategory] = useState<'ASSOCIATE' | 'FELLOW'>('ASSOCIATE');
  const [copNumber, setCopNumber] = useState('');
  const [copStatus, setCopStatus] = useState<'ACTIVE' | 'NOT_HELD' | 'EXPIRED' | 'SURRENDERED'>('ACTIVE');
  const [contactEmail, setContactEmail] = useState('');
  const [contactPhone, setContactPhone] = useState('');
  const [city, setCity] = useState('');
  const [stateName, setStateName] = useState('');
  const [evidenceReference, setEvidenceReference] = useState('');
  const [evidenceFile, setEvidenceFile] = useState<File | null>(null);

  const loadData = async () => {
    try {
      const ctx = await caApi.getContext();
      setContext(ctx);
      if (ctx.has_ca_profile) {
        const p = await caApi.getProfile();
        setProfile(p);
        setProfessionalName(p.professional_name);
        setIcaiNumber(p.icai_membership_number);
        setCategory(p.membership_category);
        setCopNumber(p.cop_number || '');
        setCopStatus(p.cop_status);
        setContactEmail(p.contact_email || '');
        setContactPhone(p.contact_phone || '');
        setCity(p.city || '');
        setStateName(p.state || '');
        setEvidenceReference(p.evidence_reference || '');
      }
    } catch (err: any) {
      if (err?.response?.status === 401) {
        router.replace('/login?next=/ca/onboarding');
        return;
      }
      setError('Failed to load CA verification status.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError('');
    setSuccess('');

    const formData = new FormData();
    formData.append('professional_name', professionalName);
    formData.append('icai_membership_number', icaiNumber);
    formData.append('membership_category', category);
    formData.append('cop_number', copNumber);
    formData.append('cop_status', copStatus);
    formData.append('contact_email', contactEmail);
    formData.append('contact_phone', contactPhone);
    formData.append('city', city);
    formData.append('state', stateName);
    formData.append('evidence_reference', evidenceReference);
    if (evidenceFile) {
      formData.append('evidence_file', evidenceFile);
    }

    try {
      const updated = await caApi.submitProfile(formData, Boolean(profile));
      setProfile(updated);
      const ctx = await caApi.getContext();
      setContext(ctx);
      setSuccess('CA verification application submitted for platform review.');
    } catch (err: any) {
      const detail = err?.response?.data?.detail;
      setError(typeof detail === 'string' ? detail : JSON.stringify(detail || 'Submission failed.'));
    } finally {
      setSubmitting(false);
    }
  };

  const canResubmit =
    !profile ||
    profile.verification_status === 'PENDING_VERIFICATION' ||
    profile.verification_status === 'VERIFICATION_REJECTED' ||
    profile.verification_status === 'VERIFICATION_EXPIRED';

  return (
    <CALayout>
      {loading ? (
        <div className="py-16 text-center text-sm text-muted-foreground">Loading CA onboarding...</div>
      ) : (
        <div className="max-w-2xl space-y-6">
          <div>
            <h1 className="text-2xl font-bold tracking-tight">CA Professional Verification</h1>
            <p className="text-sm text-muted-foreground mt-1">
              Submit your ICAI membership details and supporting evidence. Platform reviewers must verify your CA identity before practice tools unlock.
            </p>
          </div>

          {context?.is_verified_ca && (
            <div className="p-4 rounded-2xl border border-emerald-500/30 bg-emerald-500/10 flex items-center justify-between gap-4">
              <div className="flex items-center gap-3">
                <CheckCircle2 className="w-5 h-5 text-emerald-600 dark:text-emerald-400 shrink-0" />
                <div className="text-xs">
                  <div className="font-semibold text-emerald-700 dark:text-emerald-300">CA Profile Verified</div>
                  <div className="text-muted-foreground">Your professional CA identity is active.</div>
                </div>
              </div>
              <Link
                href="/ca"
                className="px-3 py-1.5 rounded-lg bg-emerald-600 text-white text-xs font-semibold shrink-0"
              >
                Open Practice Workspace
              </Link>
            </div>
          )}

          {profile?.verification_status === 'PENDING_VERIFICATION' && (
            <div className="p-4 rounded-2xl border border-amber-500/30 bg-amber-500/10 flex items-start gap-3">
              <Clock className="w-5 h-5 text-amber-600 dark:text-amber-400 shrink-0 mt-0.5" />
              <div className="text-xs space-y-1">
                <div className="font-semibold text-amber-700 dark:text-amber-300">Verification Pending Platform Review</div>
                <p className="text-muted-foreground">
                  Your application (ICAI #{profile.icai_membership_number}) is queued for manual verification by an authorized SriLekh reviewer.
                </p>
              </div>
            </div>
          )}

          {(profile?.verification_status === 'VERIFICATION_REJECTED' ||
            profile?.verification_status === 'SUSPENDED' ||
            profile?.verification_status === 'VERIFICATION_EXPIRED') && (
            <div className="p-4 rounded-2xl border border-rose-500/30 bg-rose-500/10 flex items-start gap-3">
              <AlertTriangle className="w-5 h-5 text-rose-600 dark:text-rose-400 shrink-0 mt-0.5" />
              <div className="text-xs space-y-1">
                <div className="font-semibold text-rose-700 dark:text-rose-300">
                  Status: {profile.verification_status}
                </div>
                <p className="text-muted-foreground">
                  {profile.rejection_reason || profile.suspension_reason || 'Please update your details and resubmit for verification.'}
                </p>
              </div>
            </div>
          )}

          {error && (
            <div className="p-3 rounded-xl border border-rose-500/30 bg-rose-500/10 text-xs text-rose-600 dark:text-rose-300">
              {error}
            </div>
          )}
          {success && (
            <div className="p-3 rounded-xl border border-emerald-500/30 bg-emerald-500/10 text-xs text-emerald-700 dark:text-emerald-300">
              {success}
            </div>
          )}

          {canResubmit && (
            <form onSubmit={handleSubmit} className="p-6 rounded-2xl border border-border/60 bg-card space-y-4">
              <div className="flex items-center gap-2 text-sm font-semibold">
                <ShieldCheck className="w-4 h-4 text-primary" />
                {profile ? 'Update & Resubmit Application' : 'Apply for CA Verification'}
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label className="block text-xs font-medium mb-1">Full Professional Name *</label>
                  <input
                    type="text"
                    required
                    value={professionalName}
                    onChange={(e) => setProfessionalName(e.target.value)}
                    placeholder="CA Rajesh Kumar Sharma"
                    className="w-full px-3 py-2 text-xs rounded-lg border border-border bg-background"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium mb-1">ICAI Membership Number (6 digits) *</label>
                  <input
                    type="text"
                    required
                    pattern="\d{6}"
                    value={icaiNumber}
                    onChange={(e) => setIcaiNumber(e.target.value)}
                    placeholder="123456"
                    className="w-full px-3 py-2 text-xs rounded-lg border border-border bg-background font-mono"
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium mb-1">Membership Category</label>
                  <select
                    value={category}
                    onChange={(e) => setCategory(e.target.value as 'ASSOCIATE' | 'FELLOW')}
                    className="w-full px-3 py-2 text-xs rounded-lg border border-border bg-background"
                  >
                    <option value="ASSOCIATE">Associate (ACA)</option>
                    <option value="FELLOW">Fellow (FCA)</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium mb-1">Certificate of Practice (CoP) Status</label>
                  <select
                    value={copStatus}
                    onChange={(e) => setCopStatus(e.target.value as any)}
                    className="w-full px-3 py-2 text-xs rounded-lg border border-border bg-background"
                  >
                    <option value="ACTIVE">Active CoP</option>
                    <option value="NOT_HELD">Not Held</option>
                    <option value="EXPIRED">Expired</option>
                    <option value="SURRENDERED">Surrendered</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium mb-1">CoP Number (if held)</label>
                  <input
                    type="text"
                    value={copNumber}
                    onChange={(e) => setCopNumber(e.target.value)}
                    className="w-full px-3 py-2 text-xs rounded-lg border border-border bg-background font-mono"
                  />
                </div>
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
                  <label className="block text-xs font-medium mb-1">City / State</label>
                  <div className="grid grid-cols-2 gap-2">
                    <input
                      type="text"
                      value={city}
                      onChange={(e) => setCity(e.target.value)}
                      placeholder="City"
                      className="w-full px-3 py-2 text-xs rounded-lg border border-border bg-background"
                    />
                    <input
                      type="text"
                      value={stateName}
                      onChange={(e) => setStateName(e.target.value)}
                      placeholder="State"
                      className="w-full px-3 py-2 text-xs rounded-lg border border-border bg-background"
                    />
                  </div>
                </div>
              </div>

              <div>
                <label className="block text-xs font-medium mb-1">Evidence Reference / Note</label>
                <input
                  type="text"
                  value={evidenceReference}
                  onChange={(e) => setEvidenceReference(e.target.value)}
                  placeholder="e.g., ICAI Membership Certificate #..."
                  className="w-full px-3 py-2 text-xs rounded-lg border border-border bg-background"
                />
              </div>

              <div>
                <label className="block text-xs font-medium mb-1">Upload Verification Evidence (PDF/JPG/PNG)</label>
                <label className="flex items-center gap-2 px-3 py-2.5 rounded-lg border border-dashed border-border bg-muted/30 text-xs cursor-pointer hover:bg-muted/50">
                  <Upload className="w-4 h-4 text-muted-foreground" />
                  <span>{evidenceFile ? evidenceFile.name : 'Choose certificate or ID document'}</span>
                  <input
                    type="file"
                    accept=".pdf,.jpg,.jpeg,.png"
                    className="hidden"
                    onChange={(e) => setEvidenceFile(e.target.files?.[0] || null)}
                  />
                </label>
              </div>

              <button
                type="submit"
                disabled={submitting}
                className="w-full sm:w-auto px-5 py-2.5 rounded-xl bg-primary text-primary-foreground text-xs font-semibold hover:opacity-90 disabled:opacity-50"
              >
                {submitting ? 'Submitting...' : 'Submit for Platform Review'}
              </button>
            </form>
          )}
        </div>
      )}
    </CALayout>
  );
}
