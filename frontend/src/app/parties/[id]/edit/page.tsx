"use client";
import { API_BASE_URL } from '@/utils/api';
import React, { useEffect, useState } from 'react';
import axios from 'axios';
import { useRouter, useParams } from 'next/navigation';
import Link from 'next/link';
import { getAccessToken, isAuthenticated } from '@/utils/auth';
import DashboardLayout from '@/components/DashboardLayout';
import { useCompany } from '@/context/CompanyContext';
import StateSelect from '@/components/StateSelect';
import ConfirmModal from '@/components/modals/ConfirmModal';
import { useToast } from '@/context/ToastContext';
import { Trash2 } from 'lucide-react';
import GSTINVerifyDialog from '@/components/gst/GSTINVerifyDialog';
import { FieldError, getFieldBorderClass } from '@/components/ui/FieldError';
import { getStateByCode } from '@/utils/gstStates';
import {
  FORM_MAX_LENGTHS,
  PartyFormErrors,
  getFirstValidationError,
  sanitizeGstinInput,
  sanitizePhoneInput,
  validatePartyForm,
} from '@/lib/validation/form-validators';

export default function EditPartyPage() {
  const router = useRouter();
  const params = useParams();
  const partyId = params.id;
  const { toast } = useToast();

  const { companyId: activeCompanyId } = useCompany();
  const [companyId, setCompanyId] = useState('');
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [isDeleteOpen, setIsDeleteOpen] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<PartyFormErrors>({});
  const [formData, setFormData] = useState({
    name: '',
    group: '',
    gstin: '',
    state_code: '',
    phone: '',
    email: '',
    address: '',
    discount_percent: '',
    opening_balance: '0',
    opening_balance_type: 'DEBIT',
    credit_period_days: '',
    credit_limit: '',
  });

  useEffect(() => {
    if (!isAuthenticated()) { router.push('/login'); return; }
    fetchParty();
  }, [router, partyId, activeCompanyId]);

  const fetchParty = async () => {
    try {
      const resolvedCid = activeCompanyId || (typeof window !== 'undefined' ? localStorage.getItem('vouch_active_company_id') : null);
      const token = getAccessToken();
      const headers: Record<string, string> = { Authorization: `Bearer ${token}` };
      if (resolvedCid) headers['X-Company-ID'] = resolvedCid;

      let cid = resolvedCid;
      if (!cid) {
        const compRes = await axios.get(`${API_BASE_URL}/api/v1/companies/`, { headers });
        const list = Array.isArray(compRes.data) ? compRes.data : (compRes.data?.data || []);
        cid = list[0]?.id;
      }
      if (!cid) return;
      setCompanyId(cid);

      const res = await axios.get(`${API_BASE_URL}/api/v1/ledgers/${cid}/${partyId}/`, { headers });
      const d = res.data.data;
      const isCust = (d.group || '').toLowerCase().includes('debtor') || d.ledger_type === 'CUSTOMER';
      setFormData({
        name: d.name || '',
        group: d.group || '',
        gstin: d.gstin || '',
        state_code: d.state_code || '',
        phone: d.phone || '',
        email: d.email || '',
        address: d.address || '',
        discount_percent: d.discount_percent !== undefined && d.discount_percent !== null ? String(d.discount_percent) : '',
        opening_balance: d.opening_balance !== undefined && d.opening_balance !== null ? String(d.opening_balance) : '0',
        opening_balance_type: d.opening_balance_type || (isCust ? 'DEBIT' : 'CREDIT'),
        credit_period_days: d.credit_period_days !== undefined && d.credit_period_days !== null ? String(d.credit_period_days) : '',
        credit_limit: d.credit_limit !== undefined && d.credit_limit !== null ? String(d.credit_limit) : '',
      });
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
        e.preventDefault();
        const form = document.getElementById('edit-party-form') as HTMLFormElement;
        if (form) form.requestSubmit();
      } else if (e.altKey && e.key.toLowerCase() === 'd') {
        e.preventDefault();
        setIsDeleteOpen(true);
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, []);

  const buildValidationInput = (overrideData = formData) => ({
    name: overrideData.name,
    nameLabel: 'Party name',
    gstin: overrideData.gstin,
    state_code: overrideData.state_code,
    phone: overrideData.phone,
    email: overrideData.email,
    address: overrideData.address,
    discount_percent: overrideData.discount_percent,
    credit_limit: overrideData.credit_limit,
    credit_period_days: overrideData.credit_period_days,
    opening_balance: overrideData.opening_balance,
    has_opening_balance: false,
  });

  const validateSingleField = (field: keyof PartyFormErrors, nextData = formData) => {
    const allErrors = validatePartyForm(buildValidationInput(nextData));
    setFieldErrors((prev) => ({
      ...prev,
      [field]: allErrors[field],
      ...(field === 'state_code' ? { gstin: allErrors.gstin } : {}),
    }));
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    const validationErrors = validatePartyForm(buildValidationInput());
    if (Object.keys(validationErrors).length > 0) {
      setFieldErrors(validationErrors);
      toast.error('Please fix form validation errors', getFirstValidationError(validationErrors) || 'Check highlighted fields.');
      return;
    }
    setFieldErrors({});
    setSaving(true);
    try {
      const token = getAccessToken();
      const headers = { Authorization: `Bearer ${token}` };

      const payload: any = {
        name: formData.name.trim(),
        gstin: formData.gstin.trim().toUpperCase(),
        state_code: formData.state_code,
        phone: formData.phone.trim(),
        email: formData.email.trim(),
        address: formData.address.trim(),
        discount_percent: formData.discount_percent ? parseFloat(formData.discount_percent) : 0,
        opening_balance: formData.opening_balance ? parseFloat(formData.opening_balance) : 0,
        opening_balance_type: formData.opening_balance_type,
        credit_period_days: formData.credit_period_days ? parseInt(formData.credit_period_days) : 0,
        credit_limit: formData.credit_limit ? parseFloat(formData.credit_limit) : null,
      };

      const res = await axios.patch(
        `${API_BASE_URL}/api/v1/ledgers/${companyId}/${partyId}/`,
        payload,
        { headers }
      );

      if (res.data.success) {
        toast.success(`Party '${formData.name}' updated successfully!`);
        router.push('/parties');
      } else {
        toast.error('Failed to update', res.data.error);
      }
    } catch (err: any) {
      toast.error('Update failed', err.response?.data?.error || err.message);
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async () => {
    setDeleting(true);
    try {
      const token = getAccessToken();
      const headers = { Authorization: `Bearer ${token}` };

      const res = await axios.delete(
        `${API_BASE_URL}/api/v1/ledgers/${companyId}/${partyId}/`,
        { headers }
      );

      if (res.data.success) {
        toast.success(res.data.message || `Party '${formData.name}' deleted successfully.`);
        router.push('/parties');
      } else {
        toast.error('Failed to delete', res.data.error);
      }
    } catch (err: any) {
      toast.error('Delete failed', err.response?.data?.error || err.message);
    } finally {
      setDeleting(false);
      setIsDeleteOpen(false);
    }
  };

  const isCustomer = formData.group.includes('Debtor');

  if (loading) return <DashboardLayout><div className="flex items-center justify-center py-20 text-gray-500">Loading profile...</div></DashboardLayout>;

  return (
    <DashboardLayout>
      <div className="space-y-6 max-w-3xl mx-auto pb-12">

        {/* Header */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-border pb-4">
          <div className="flex items-center gap-3 sm:gap-4">
            <Link href="/parties" className="text-gray-400 hover:text-white transition-colors p-1">
              <svg className="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M10 19l-7-7m0 0l7-7m-7 7h18"></path></svg>
            </Link>
            <div>
              <h1 className="text-2xl sm:text-3xl font-bold">Edit {formData.name}</h1>
              <p className="text-gray-400 mt-1 text-xs sm:text-sm">
                Update profile for this {isCustomer ? 'Customer' : 'Supplier'} &middot; <span className="text-zinc-500">{formData.group}</span>
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={() => setIsDeleteOpen(true)}
            className="w-full sm:w-auto justify-center px-3.5 py-2 rounded-xl bg-rose-500/10 hover:bg-rose-500/20 text-rose-400 border border-rose-500/20 text-xs font-bold flex items-center gap-1.5 transition-colors cursor-pointer"
            title="Delete Party (Alt+D)"
          >
            <Trash2 className="w-4 h-4" />
            <span>Delete Party</span>
          </button>
        </div>

        {/* Type Badge */}
        <div className={`inline-flex items-center gap-2 px-4 py-2 rounded-full border text-sm font-medium ${
          isCustomer 
            ? 'text-blue-400 bg-blue-400/10 border-blue-400/20' 
            : 'text-red-400 bg-red-400/10 border-red-400/20'
        }`}>
          <span className={`w-2 h-2 rounded-full ${isCustomer ? 'bg-blue-400' : 'bg-red-400'}`}></span>
          {isCustomer ? 'Customer (Sundry Debtor)' : 'Supplier (Sundry Creditor)'}
        </div>

        {/* Edit Form */}
        <form id="edit-party-form" onSubmit={handleSave} noValidate className="bg-card border border-border/80 rounded-2xl p-5 sm:p-8 shadow-sm space-y-6">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">

            {/* Name */}
            <div className="col-span-2">
              <label className="block text-xs font-semibold text-foreground/80 uppercase tracking-wider mb-1.5">Party / Business Name *</label>
              <input
                required
                type="text"
                maxLength={FORM_MAX_LENGTHS.name}
                value={formData.name}
                onChange={e => {
                  const next = { ...formData, name: e.target.value };
                  setFormData(next);
                  if (fieldErrors.name) validateSingleField('name', next);
                }}
                onBlur={() => validateSingleField('name')}
                aria-invalid={Boolean(fieldErrors.name)}
                className={`w-full bg-muted/40 border ${getFieldBorderClass(fieldErrors.name)} text-foreground p-3 rounded-xl focus:bg-background focus:ring-2 focus:ring-primary/20 focus:border-primary outline-none transition-all font-semibold`}
              />
              <FieldError message={fieldErrors.name} />
            </div>

            {/* GSTIN */}
            <div>
              <div className="flex items-center justify-between mb-1.5">
                <label className="block text-xs font-semibold text-foreground/80 uppercase tracking-wider">GSTIN Number</label>
                <GSTINVerifyDialog
                  gstin={formData.gstin}
                  partyId={partyId as string}
                  currentPartyName={formData.name}
                  currentStateCode={formData.state_code}
                  currentAddress={formData.address}
                  onApply={(updates) => {
                    setFormData(prev => ({
                      ...prev,
                      ...(updates.name ? { name: updates.name } : {}),
                      ...(updates.state_code ? { state_code: updates.state_code } : {}),
                      ...(updates.address ? { address: updates.address } : {})
                    }));
                  }}
                />
              </div>
              <input
                type="text"
                maxLength={FORM_MAX_LENGTHS.gstin}
                placeholder="e.g. 27AADCB2230M1ZT"
                value={formData.gstin}
                onChange={e => {
                  const val = sanitizeGstinInput(e.target.value);
                  const derivedState = val.length >= 2 && getStateByCode(val.slice(0, 2)) ? val.slice(0, 2) : '';
                  const next = {
                    ...formData,
                    gstin: val,
                    state_code: !formData.state_code && derivedState ? derivedState : formData.state_code,
                  };
                  setFormData(next);
                  if (fieldErrors.gstin || val.length === 15 || val.length === 0) {
                    validateSingleField('gstin', next);
                  }
                }}
                onBlur={() => validateSingleField('gstin')}
                aria-invalid={Boolean(fieldErrors.gstin)}
                className={`w-full bg-muted/40 border ${getFieldBorderClass(fieldErrors.gstin)} text-foreground p-3 rounded-xl focus:bg-background focus:ring-2 focus:ring-primary/20 focus:border-primary outline-none transition-all font-mono uppercase placeholder:text-muted-foreground`}
              />
              <FieldError message={fieldErrors.gstin} />
            </div>

            {/* State Code */}
            <div>
              <StateSelect
                value={formData.state_code}
                onChange={(code) => {
                  const next = { ...formData, state_code: code };
                  setFormData(next);
                  validateSingleField('state_code', next);
                }}
                label="State / Union Territory"
                placeholder="Search state by name or code..."
              />
              <FieldError message={fieldErrors.state_code} />
            </div>

            {/* Phone */}
            <div>
              <label className="block text-xs font-semibold text-foreground/80 uppercase tracking-wider mb-1.5">Phone Number</label>
              <input
                type="tel"
                inputMode="tel"
                maxLength={FORM_MAX_LENGTHS.phone}
                placeholder="+91 9876543210"
                value={formData.phone}
                onChange={e => {
                  const next = { ...formData, phone: sanitizePhoneInput(e.target.value) };
                  setFormData(next);
                  if (fieldErrors.phone) validateSingleField('phone', next);
                }}
                onBlur={() => validateSingleField('phone')}
                aria-invalid={Boolean(fieldErrors.phone)}
                className={`w-full bg-muted/40 border ${getFieldBorderClass(fieldErrors.phone)} text-foreground p-3 rounded-xl focus:bg-background focus:ring-2 focus:ring-primary/20 focus:border-primary outline-none transition-all font-mono placeholder:text-muted-foreground`}
              />
              <FieldError message={fieldErrors.phone} />
            </div>

            {/* Email */}
            <div>
              <label className="block text-xs font-semibold text-foreground/80 uppercase tracking-wider mb-1.5">Email Address</label>
              <input
                type="email"
                maxLength={FORM_MAX_LENGTHS.email}
                placeholder="party@example.com"
                value={formData.email}
                onChange={e => {
                  const next = { ...formData, email: e.target.value };
                  setFormData(next);
                  if (fieldErrors.email) validateSingleField('email', next);
                }}
                onBlur={() => validateSingleField('email')}
                aria-invalid={Boolean(fieldErrors.email)}
                className={`w-full bg-muted/40 border ${getFieldBorderClass(fieldErrors.email)} text-foreground p-3 rounded-xl focus:bg-background focus:ring-2 focus:ring-primary/20 focus:border-primary outline-none transition-all placeholder:text-muted-foreground`}
              />
              <FieldError message={fieldErrors.email} />
            </div>

            {/* Default Party / Customer Discount */}
            <div className="col-span-2 bg-muted/30 border border-border/60 p-5 rounded-2xl space-y-2.5">
              <div className="flex justify-between items-center">
                <label className="block text-xs font-bold text-foreground uppercase tracking-wider">
                  Default Discount (%)
                </label>
                <span className="text-[11px] text-primary bg-primary/10 border border-primary/20 px-2 py-0.5 rounded font-mono font-semibold">
                  Auto-applied in Invoices
                </span>
              </div>
              <div className="relative">
                <input
                  type="number"
                  min="0"
                  max="100"
                  step="0.01"
                  placeholder="e.g. 10.00"
                  value={formData.discount_percent}
                  onChange={e => {
                    const next = { ...formData, discount_percent: e.target.value };
                    setFormData(next);
                    if (fieldErrors.discount_percent) validateSingleField('discount_percent', next);
                  }}
                  onBlur={() => validateSingleField('discount_percent')}
                  aria-invalid={Boolean(fieldErrors.discount_percent)}
                  className={`w-full bg-background border ${getFieldBorderClass(fieldErrors.discount_percent)} text-foreground p-3 pr-10 rounded-xl focus:ring-2 focus:ring-primary/20 focus:border-primary outline-none transition-all font-mono font-semibold`}
                />
                <span className="absolute right-3.5 top-3 text-muted-foreground text-base font-bold">%</span>
              </div>
              <FieldError message={fieldErrors.discount_percent} />
              <p className="text-xs text-muted-foreground">
                This discount automatically populates on invoice line items whenever this customer is selected, and can still be edited or customized per order.
              </p>
            </div>

            {/* Opening Balance & Credit Terms Card */}
            <div className="col-span-2 bg-muted/20 border border-border/70 rounded-2xl p-5 sm:p-6 space-y-4">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-border/40 pb-3">
                <div>
                  <h3 className="text-xs font-bold text-foreground uppercase tracking-wider flex items-center gap-2">
                    <span>Opening Balance</span>
                    <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-primary/10 text-primary border border-primary/20">
                      Initial Accounting Balance
                    </span>
                  </h3>
                  <p className="text-xs text-muted-foreground mt-0.5">
                    {isCustomer 
                      ? 'Balance owed by this customer at start of financial year (Debit = Receivable)' 
                      : 'Balance owed to this supplier at start of financial year (Credit = Payable)'}
                  </p>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 pt-1">
                {/* Amount */}
                <div className="sm:col-span-2">
                  <label className="block text-xs font-semibold text-foreground/80 uppercase tracking-wider mb-1.5">
                    Opening Balance Amount (₹)
                  </label>
                  <div className="relative">
                    <span className="absolute left-3.5 top-3 text-muted-foreground text-sm font-bold font-mono">₹</span>
                    <input
                      type="number"
                      min="0"
                      step="0.01"
                      placeholder="0.00"
                      value={formData.opening_balance}
                      onChange={e => {
                        const next = { ...formData, opening_balance: e.target.value };
                        setFormData(next);
                        if (fieldErrors.opening_balance) validateSingleField('opening_balance', next);
                      }}
                      onBlur={() => validateSingleField('opening_balance')}
                      aria-invalid={Boolean(fieldErrors.opening_balance)}
                      className={`w-full bg-background border ${getFieldBorderClass(fieldErrors.opening_balance)} text-foreground p-3 pl-8 rounded-xl focus:ring-2 focus:ring-primary/20 focus:border-primary outline-none transition-all font-mono font-bold text-base`}
                    />
                  </div>
                  <FieldError message={fieldErrors.opening_balance} />
                </div>

                {/* Balance Type */}
                <div>
                  <label className="block text-xs font-semibold text-foreground/80 uppercase tracking-wider mb-1.5">
                    Balance Type
                  </label>
                  <div className="grid grid-cols-2 gap-2">
                    <button
                      type="button"
                      onClick={() => setFormData({ ...formData, opening_balance_type: 'DEBIT' })}
                      className={`p-2.5 rounded-xl border text-xs font-bold transition-all cursor-pointer flex flex-col items-center justify-center ${
                        formData.opening_balance_type === 'DEBIT'
                          ? 'bg-blue-500/15 border-blue-500 text-blue-400 shadow-xs'
                          : 'bg-muted/40 border-input text-muted-foreground hover:text-foreground'
                      }`}
                    >
                      <span>Dr (Debit)</span>
                      <span className="text-[10px] font-normal opacity-80">
                        {isCustomer ? 'To Collect' : 'Advance Paid'}
                      </span>
                    </button>
                    <button
                      type="button"
                      onClick={() => setFormData({ ...formData, opening_balance_type: 'CREDIT' })}
                      className={`p-2.5 rounded-xl border text-xs font-bold transition-all cursor-pointer flex flex-col items-center justify-center ${
                        formData.opening_balance_type === 'CREDIT'
                          ? 'bg-amber-500/15 border-amber-500 text-amber-400 shadow-xs'
                          : 'bg-muted/40 border-input text-muted-foreground hover:text-foreground'
                      }`}
                    >
                      <span>Cr (Credit)</span>
                      <span className="text-[10px] font-normal opacity-80">
                        {isCustomer ? 'Advance Rcvd' : 'To Pay'}
                      </span>
                    </button>
                  </div>
                </div>
              </div>

              {/* Credit Terms */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 pt-3 border-t border-border/40">
                <div>
                  <label className="block text-xs font-semibold text-foreground/80 uppercase tracking-wider mb-1.5">
                    Credit Period (Days)
                  </label>
                  <input
                    type="number"
                    min="0"
                    max="3650"
                    placeholder="e.g. 30"
                    value={formData.credit_period_days}
                    onChange={e => {
                      const next = { ...formData, credit_period_days: e.target.value };
                      setFormData(next);
                      if (fieldErrors.credit_period_days) validateSingleField('credit_period_days', next);
                    }}
                    onBlur={() => validateSingleField('credit_period_days')}
                    aria-invalid={Boolean(fieldErrors.credit_period_days)}
                    className={`w-full bg-background border ${getFieldBorderClass(fieldErrors.credit_period_days)} text-foreground p-3 rounded-xl focus:ring-2 focus:ring-primary/20 focus:border-primary outline-none transition-all font-mono`}
                  />
                  <p className="text-[11px] text-muted-foreground mt-1">Payment terms in days for invoices</p>
                  <FieldError message={fieldErrors.credit_period_days} />
                </div>
                <div>
                  <label className="block text-xs font-semibold text-foreground/80 uppercase tracking-wider mb-1.5">
                    Credit Limit (₹)
                  </label>
                  <input
                    type="number"
                    min="0"
                    step="0.01"
                    placeholder="e.g. 100000"
                    value={formData.credit_limit}
                    onChange={e => {
                      const next = { ...formData, credit_limit: e.target.value };
                      setFormData(next);
                      if (fieldErrors.credit_limit) validateSingleField('credit_limit', next);
                    }}
                    onBlur={() => validateSingleField('credit_limit')}
                    aria-invalid={Boolean(fieldErrors.credit_limit)}
                    className={`w-full bg-background border ${getFieldBorderClass(fieldErrors.credit_limit)} text-foreground p-3 rounded-xl focus:ring-2 focus:ring-primary/20 focus:border-primary outline-none transition-all font-mono`}
                  />
                  <p className="text-[11px] text-muted-foreground mt-1">Maximum allowed outstanding credit</p>
                  <FieldError message={fieldErrors.credit_limit} />
                </div>
              </div>
            </div>

            {/* Address */}
            <div className="col-span-2">
              <label className="block text-xs font-semibold text-foreground/80 uppercase tracking-wider mb-1.5">Billing Address</label>
              <textarea
                rows={3}
                maxLength={FORM_MAX_LENGTHS.address}
                value={formData.address}
                onChange={e => {
                  const next = { ...formData, address: e.target.value };
                  setFormData(next);
                  if (fieldErrors.address) validateSingleField('address', next);
                }}
                onBlur={() => validateSingleField('address')}
                aria-invalid={Boolean(fieldErrors.address)}
                className={`w-full bg-muted/40 border ${getFieldBorderClass(fieldErrors.address)} text-foreground p-3 rounded-xl focus:bg-background focus:ring-2 focus:ring-primary/20 focus:border-primary outline-none transition-all placeholder:text-muted-foreground resize-none`}
              />
              <FieldError message={fieldErrors.address} />
            </div>
          </div>

          <div className="flex flex-col-reverse sm:flex-row sm:items-center justify-between gap-3 pt-4 border-t border-border/60">
            <div className="flex items-center justify-between sm:justify-start gap-3">
              <Link href="/parties" className="text-muted-foreground hover:text-foreground text-sm font-medium transition-colors">
                ← Cancel
              </Link>
              <span className="text-border">•</span>
              <button
                type="button"
                onClick={() => setIsDeleteOpen(true)}
                className="text-rose-500 hover:text-rose-400 text-xs font-semibold transition-colors cursor-pointer"
              >
                Delete Party
              </button>
            </div>

            <button
              type="submit"
              disabled={saving}
              className="w-full sm:w-auto justify-center bg-primary hover:bg-primary/90 text-primary-foreground px-8 py-3 rounded-xl font-bold shadow-md shadow-primary/20 transition-all disabled:opacity-50 text-sm cursor-pointer"
            >
              {saving ? 'Saving...' : 'Save Changes'}
            </button>
          </div>
        </form>

        {/* Delete Confirmation Modal */}
        {isDeleteOpen && (
          <ConfirmModal
            isOpen={isDeleteOpen}
            onClose={() => setIsDeleteOpen(false)}
            onConfirm={handleDelete}
            title={`Delete "${formData.name}"?`}
            variant="danger"
            confirmText={deleting ? "Deleting..." : "Delete Party"}
            description={
              <div className="space-y-2 text-xs text-muted-foreground">
                <p>
                  Are you sure you want to permanently delete this party?
                </p>
                <p className="text-amber-400 bg-amber-500/10 p-2 rounded-lg border border-amber-500/20">
                  Note: If this party has associated vouchers or accounting entries, deletion will be blocked to preserve financial audit history.
                </p>
              </div>
            }
          />
        )}
      </div>
    </DashboardLayout>
  );
}
