"use client";
import { API_BASE_URL } from '@/utils/api';
import React, { useEffect, useState } from 'react';
import axios from 'axios';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import { getAccessToken, isAuthenticated } from '@/utils/auth';
import DashboardLayout from '@/components/DashboardLayout';
import { useCompany } from '@/context/CompanyContext';
import { useToast } from '@/context/ToastContext';
import { FieldError, getFieldBorderClass } from '@/components/ui/FieldError';
import {
  FORM_MAX_LENGTHS,
  getFirstValidationError,
  sanitizeDigitsInput,
  validateHSN,
  validateTextField,
} from '@/lib/validation/form-validators';

export default function NewCategoryPage() {
  const router = useRouter();
  const { toast } = useToast();
  const { activeCompany, companyId: activeCompanyId } = useCompany();
  const [saving, setSaving] = useState(false);
  const [complexityLevel, setComplexityLevel] = useState(1);
  const [enableLedgerMapping, setEnableLedgerMapping] = useState(false);
  const [companyId, setCompanyId] = useState('');
  const [formData, setFormData] = useState({
    name: '',
    hsn_code: '',
    gst_rate: 18,
    sales_ledger_id: '',
    purchase_ledger_id: '',
  });
  const [ledgers, setLedgers] = useState<any[]>([]);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string | undefined>>({});

  useEffect(() => {
    if (!isAuthenticated()) { router.push('/login'); return; }
    fetchLedgers();
  }, [router, activeCompanyId]);

  const fetchLedgers = async () => {
    try {
      const resolvedCid = activeCompanyId || (typeof window !== 'undefined' ? localStorage.getItem('vouch_active_company_id') : null);
      const token = getAccessToken();
      const headers: Record<string, string> = { Authorization: `Bearer ${token}` };
      if (resolvedCid) headers['X-Company-ID'] = resolvedCid;

      const compRes = await axios.get(`${API_BASE_URL}/api/v1/companies/`, { headers });
      const compList = Array.isArray(compRes.data) ? compRes.data : (compRes.data?.data || []);
      const comp = (resolvedCid ? compList.find((c: any) => c.id === resolvedCid) : null) || compList[0];
      if (!comp) return;

      setCompanyId(comp.id);
      setComplexityLevel(comp.settings?.complexity_level || 1);
      setEnableLedgerMapping(comp.settings?.enable_ledger_mapping || false);

      const ledRes = await axios.get(`${API_BASE_URL}/api/v1/ledgers/${comp.id}/`, { headers });
      setLedgers(ledRes.data?.data || (Array.isArray(ledRes.data) ? ledRes.data : []));
    } catch (err) {
      console.error(err);
    }
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    const errs: Record<string, string | undefined> = {
      name: validateTextField(formData.name, 'Category name', { required: true, maxLength: FORM_MAX_LENGTHS.name }),
      hsn_code: validateHSN(formData.hsn_code),
    };
    const firstErr = getFirstValidationError(errs);
    if (firstErr) {
      setFieldErrors(errs);
      toast.error('Please fix form validation errors', firstErr);
      return;
    }
    setFieldErrors({});
    setSaving(true);
    try {
      const targetCid = companyId || activeCompanyId || (typeof window !== 'undefined' ? localStorage.getItem('vouch_active_company_id') : null);
      if (!targetCid) {
        toast.error('No company selected');
        setSaving(false);
        return;
      }
      const token = getAccessToken();
      const headers: Record<string, string> = { Authorization: `Bearer ${token}`, 'X-Company-ID': targetCid };

      const payload: any = { ...formData };
      if (formData.sales_ledger_id === '') delete payload.sales_ledger_id;
      if (formData.purchase_ledger_id === '') delete payload.purchase_ledger_id;

      const res = await axios.post(`${API_BASE_URL}/api/v1/inventory/categories/${targetCid}/`, payload, { headers });
      if (res.data.success) {
        toast.success(`Category "${res.data.data.name}" created successfully!`);
        router.push('/inventory');
        router.refresh();
      } else {
        toast.error('Error creating category', res.data.error);
      }
    } catch (err: any) {
      toast.error('Error creating category', err.response?.data?.error || err.message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <DashboardLayout>
      <div className="space-y-6 max-w-2xl mx-auto pb-12">
        
        {/* Header */}
        <div className="flex items-center gap-4 border-b border-border pb-4">
          <Link href="/inventory" className="text-muted-foreground hover:text-foreground transition-colors">
            <svg className="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M10 19l-7-7m0 0l7-7m-7 7h18"></path></svg>
          </Link>
          <div>
            <h1 className="text-3xl font-bold">New Category</h1>
            <p className="text-muted-foreground mt-1 text-sm">Create a product category like V-Belt, Bearings, Phones, etc.</p>
          </div>
        </div>

        <form onSubmit={handleSave} noValidate className="bg-card border border-border rounded-xl shadow-sm p-6 space-y-6">
          
          {/* Category Name */}
          <div>
            <label className="block text-sm font-medium text-muted-foreground mb-1.5">Category Name *</label>
            <input
              required
              type="text"
              maxLength={FORM_MAX_LENGTHS.name}
              placeholder="e.g. V-Belt, Bearings, Mobile Phones"
              value={formData.name}
              onChange={e => {
                const next = { ...formData, name: e.target.value };
                setFormData(next);
                if (fieldErrors.name) setFieldErrors((p) => ({ ...p, name: validateTextField(e.target.value, 'Category name', { required: true, maxLength: FORM_MAX_LENGTHS.name }) }));
              }}
              onBlur={() => setFieldErrors((p) => ({ ...p, name: validateTextField(formData.name, 'Category name', { required: true, maxLength: FORM_MAX_LENGTHS.name }) }))}
              aria-invalid={Boolean(fieldErrors.name)}
              className={`w-full bg-muted/50 border ${getFieldBorderClass(fieldErrors.name)} text-foreground p-3 rounded-lg focus:ring-2 focus:ring-blue-500 outline-none transition-all text-lg`}
            />
            <FieldError message={fieldErrors.name} />
          </div>

          {/* Row 2: HSN and unified GST Rate (with explicit breakdown) */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 sm:gap-6">
            <div>
              <label className="block text-sm font-medium text-muted-foreground mb-1.5">HSN Code</label>
              <input
                type="text"
                inputMode="numeric"
                maxLength={FORM_MAX_LENGTHS.hsn}
                placeholder="e.g. 8471"
                value={formData.hsn_code}
                onChange={e => {
                  const clean = sanitizeDigitsInput(e.target.value, FORM_MAX_LENGTHS.hsn);
                  setFormData({ ...formData, hsn_code: clean });
                  if (fieldErrors.hsn_code) setFieldErrors((p) => ({ ...p, hsn_code: validateHSN(clean) }));
                }}
                onBlur={() => setFieldErrors((p) => ({ ...p, hsn_code: validateHSN(formData.hsn_code) }))}
                aria-invalid={Boolean(fieldErrors.hsn_code)}
                className={`w-full bg-muted/50 border ${getFieldBorderClass(fieldErrors.hsn_code)} text-foreground p-3 rounded-lg focus:ring-2 focus:ring-blue-500 outline-none transition-all font-mono`}
              />
              <p className="text-xs text-muted-foreground mt-1">Harmonized System of Nomenclature code (4–8 digits)</p>
              <FieldError message={fieldErrors.hsn_code} />
            </div>
            <div>
              <label className="block text-sm font-medium text-muted-foreground mb-1.5">Total GST Rate (%)</label>
              <select
                value={formData.gst_rate}
                onChange={e => setFormData({ ...formData, gst_rate: Number(e.target.value) })}
                className="w-full bg-muted/50 border border-input text-foreground p-3 rounded-lg focus:ring-2 focus:ring-blue-500 outline-none transition-all"
              >
                <option value={0}>0% (Exempt)</option>
                <option value={5}>5%</option>
                <option value={12}>12%</option>
                <option value={18}>18%</option>
                <option value={28}>28%</option>
              </select>
              
              {/* GST Visual Breakdown */}
              <div className="mt-3 bg-muted/40 border border-border rounded-lg p-3">
                <p className="text-xs text-muted-foreground mb-2">System automatically applies tax based on customer state:</p>
                <div className="grid grid-cols-2 gap-2 text-sm text-foreground/80">
                    <div className="bg-background px-2.5 py-1.5 rounded flex justify-between border border-border shadow-xs">
                        <span className="text-muted-foreground">CGST (Local)</span>
                        <span className="font-semibold text-foreground">{(formData.gst_rate / 2).toFixed(1)}%</span>
                    </div>
                    <div className="bg-background px-2.5 py-1.5 rounded flex justify-between border border-border shadow-xs">
                        <span className="text-muted-foreground">SGST (Local)</span>
                        <span className="font-semibold text-foreground">{(formData.gst_rate / 2).toFixed(1)}%</span>
                    </div>
                    <div className="col-span-2 bg-blue-500/10 px-2.5 py-1.5 rounded flex justify-between border border-blue-500/20">
                        <span className="text-blue-600 dark:text-blue-400 font-medium">IGST (Inter-state)</span>
                        <span className="font-bold text-blue-700 dark:text-blue-300">{formData.gst_rate.toFixed(1)}%</span>
                    </div>
                </div>
              </div>
            </div>
          </div>

          <div className="border-t border-border pt-6">
            <div className="flex items-center justify-between mb-4">
              <div>
                <h3 className="text-lg font-medium text-foreground">Ledger Mapping (Auto-Accounting)</h3>
                <p className="text-xs text-muted-foreground mt-1">Advanced users can map specific income/expense accounts.</p>
              </div>
              <button 
                type="button" 
                onClick={() => setEnableLedgerMapping(!enableLedgerMapping)} 
                className={`w-12 h-7 rounded-full transition-all relative cursor-pointer ${enableLedgerMapping ? 'bg-primary' : 'bg-muted-foreground/30'}`}
              >
                <div className={`w-5 h-5 bg-white rounded-full absolute top-1 transition-all shadow-sm ${enableLedgerMapping ? 'left-6' : 'left-1'}`}></div>
              </button>
            </div>
            
            {enableLedgerMapping && (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-6 mt-6 bg-muted/30 dark:bg-muted/10 p-4 rounded-xl border border-border">
                <div>
                  <label className="block text-sm font-medium text-muted-foreground mb-1.5">Sales Ledger</label>
                  <select
                    value={formData.sales_ledger_id || ''}
                    onChange={e => setFormData({ ...formData, sales_ledger_id: e.target.value })}
                    className="w-full bg-background border border-input text-foreground p-3 rounded-lg focus:ring-2 focus:ring-blue-500 outline-none transition-all shadow-xs cursor-pointer"
                  >
                    <option value="" className="bg-background text-foreground">-- Default Sales Account --</option>
                    {ledgers.filter(l => l.group_name && l.group_name.includes('Sales')).map(l => (
                      <option key={l.id} value={l.id} className="bg-background text-foreground">{l.name}</option>
                    ))}
                  </select>
                  <p className="text-xs text-muted-foreground mt-1">Income account for selling items in this category</p>
                </div>
                <div>
                  <label className="block text-sm font-medium text-muted-foreground mb-1.5">Purchase Ledger</label>
                  <select
                    value={formData.purchase_ledger_id || ''}
                    onChange={e => setFormData({ ...formData, purchase_ledger_id: e.target.value })}
                    className="w-full bg-background border border-input text-foreground p-3 rounded-lg focus:ring-2 focus:ring-blue-500 outline-none transition-all shadow-xs cursor-pointer"
                  >
                    <option value="" className="bg-background text-foreground">-- Default Purchase Account --</option>
                    {ledgers.filter(l => l.group_name && l.group_name.includes('Purchase')).map(l => (
                      <option key={l.id} value={l.id} className="bg-background text-foreground">{l.name}</option>
                    ))}
                  </select>
                  <p className="text-xs text-muted-foreground mt-1">Expense account for buying items in this category</p>
                </div>
              </div>
            )}
          </div>

          {/* Preview */}
          {formData.name && (
            <div className="bg-muted/30 dark:bg-muted/10 border border-border rounded-xl p-5">
              <p className="text-xs text-muted-foreground uppercase tracking-wider font-semibold mb-3">Preview</p>
              <div className="flex items-center gap-4">
                <div className="w-12 h-12 bg-blue-500/10 text-blue-600 dark:text-blue-400 rounded-full flex items-center justify-center">
                  <svg className="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M19 11H5m14 0a2 2 0 012 2v6a2 2 0 01-2 2H5a2 2 0 01-2-2v-6a2 2 0 012-2m14 0V9a2 2 0 00-2-2M5 11V9a2 2 0 012-2m0 0V5a2 2 0 012-2h6a2 2 0 012 2v2M7 7h10"></path></svg>
                </div>
                <div>
                  <p className="text-foreground font-bold text-lg">{formData.name}</p>
                  <p className="text-muted-foreground text-sm font-mono">HSN: {formData.hsn_code || '—'} &middot; GST: {formData.gst_rate}%</p>
                </div>
              </div>
            </div>
          )}


          <div className="flex justify-end pt-2">
            <button
              type="submit"
              disabled={saving}
              className="bg-blue-600 hover:bg-blue-700 text-foreground px-8 py-3 rounded-lg font-semibold shadow-lg transition-all disabled:opacity-50"
            >
              {saving ? 'Creating...' : 'Create Category'}
            </button>
          </div>
        </form>
      </div>
    </DashboardLayout>
  );
}
