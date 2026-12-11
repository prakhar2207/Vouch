"use client";
import { api } from '@/utils/api';
import React, { useState, useEffect, useMemo, useCallback, Suspense } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import Link from 'next/link';
import { isAuthenticated } from '@/utils/auth';
import DashboardLayout from '@/components/DashboardLayout';
import { useCompany } from '@/context/CompanyContext';
import { useFinancialYear } from '@/context/FinancialYearContext';
import { useToast } from '@/context/ToastContext';
import { 
  Plus, 
  Trash2, 
  ArrowLeft, 
  CheckCircle2, 
  Sparkles, 
  FileText, 
  Calendar, 
  User, 
  Truck, 
  Info, 
  ChevronDown, 
  Loader2, 
  Receipt,
  ArrowUpDown,
  ArrowUp,
  ArrowDown
} from 'lucide-react';
import { FieldError, getFieldBorderClass } from '@/components/ui/FieldError';
import { getStateByCode } from '@/utils/gstStates';
import {
  FORM_MAX_LENGTHS,
  getFirstValidationError,
  sanitizeDigitsInput,
  sanitizeGstinInput,
  sanitizePhoneInput,
  validateEmail,
  validateGSTIN,
  validatePhone,
  validateStateCode,
  validateTextField,
} from '@/lib/validation/form-validators';

interface LineItem {
  id: string;
  order_index?: number;
  product_id?: string;
  item_name: string;
  hsn_code: string;
  quantity: number;
  unit: string;
  rate: number;
  discount_percent: number;
  gst_rate: number;
  brand?: string;
  stock_quantity?: number;
}

function NewProformaQuotationForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { toast } = useToast();
  const { activeCompany, companyId: activeCompanyId } = useCompany();
  const { activeFY } = useFinancialYear();

  const editId = searchParams.get('edit');
  const [isEditing, setIsEditing] = useState(false);

  const initialType = searchParams.get('type')?.toUpperCase() === 'QUOTATION' ? 'QUOTATION' : 'PROFORMA';
  const [proformaType, setProformaType] = useState<'PROFORMA' | 'QUOTATION'>(initialType);

  const [companyId, setCompanyId] = useState('');
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  // Document metadata
  const [docNumber, setDocNumber] = useState('');
  const [autoNumber, setAutoNumber] = useState('');
  const [enableManualNumber, setEnableManualNumber] = useState(false);
  const [date, setDate] = useState(new Date().toISOString().split('T')[0]);
  const [validUntil, setValidUntil] = useState('');

  // Customer / Party details
  const [parties, setParties] = useState<any[]>([]);
  const [selectedPartyId, setSelectedPartyId] = useState('');
  const [buyerName, setBuyerName] = useState('');
  const [buyerAddress, setBuyerAddress] = useState('');
  const [buyerGstin, setBuyerGstin] = useState('');
  const [buyerStateCode, setBuyerStateCode] = useState('');
  const [buyerPhone, setBuyerPhone] = useState('');
  const [buyerEmail, setBuyerEmail] = useState('');
  const [showAdHocBuyer, setShowAdHocBuyer] = useState(false);
  const [buyerErrors, setBuyerErrors] = useState<Record<string, string | undefined>>({});

  // Inventory products for autocomplete
  const [products, setProducts] = useState<any[]>([]);
  const [activeSearch, setActiveSearch] = useState<string | null>(null);

  // Line items
  const [items, setItems] = useState<LineItem[]>([
    {
      id: '1',
      item_name: '',
      hsn_code: '',
      quantity: 1,
      unit: 'PCS',
      rate: 0,
      discount_percent: 0,
      gst_rate: 18,
    }
  ]);

  // Cartage / Freight
  const [cartageAmount, setCartageAmount] = useState<number | string>('');

  // Terms & Notes
  const [customerNotes, setCustomerNotes] = useState('');
  const [terms, setTerms] = useState(
    '1. Prices quoted are valid for 15 days from the date of issuance.\n' +
    '2. Delivery within 3-5 business days upon order confirmation.\n' +
    '3. 100% payment required prior to dispatch / delivery.\n' +
    '4. Applicable GST will be invoiced on the final Tax Invoice.'
  );

  // Determine Company State Code
  const companyStateCode = useMemo(() => {
    if (activeCompany?.gstin && activeCompany.gstin.length >= 2) {
      return activeCompany.gstin.substring(0, 2);
    }
    return '09'; // Uttar Pradesh fallback
  }, [activeCompany]);

  // Determine Inter-State vs Intra-State
  const isInterState = useMemo(() => {
    let partyState = buyerStateCode;
    if (!partyState && buyerGstin && buyerGstin.length >= 2) {
      partyState = buyerGstin.substring(0, 2);
    }
    if (!partyState && selectedPartyId) {
      const p = parties.find((x) => x.id === selectedPartyId);
      if (p?.state_code) partyState = p.state_code;
      else if (p?.gstin && p.gstin.length >= 2) partyState = p.gstin.substring(0, 2);
    }
    if (!partyState) return false;
    return partyState !== companyStateCode;
  }, [buyerStateCode, buyerGstin, selectedPartyId, parties, companyStateCode]);

  useEffect(() => {
    if (!isAuthenticated()) {
      router.push('/login');
      return;
    }

    let cid = activeCompanyId || '';
    if (!cid && typeof window !== 'undefined') {
      cid = localStorage.getItem('vouch_active_company_id') || '';
    }
    setCompanyId(cid);

    if (cid) {
      loadInitialData(cid);
    }
  }, [router, activeCompanyId]);

  const loadInitialData = async (cid: string) => {
    if (!cid) return;
    setLoading(true);
    try {
      // 1. Fetch parties (Sundry Debtors / Customers)
      const partiesRes = await api.get(`/api/v1/ledgers/${cid}/?limit=500`).catch(() => null);
      const rawParties = partiesRes?.data?.data || (Array.isArray(partiesRes?.data) ? partiesRes.data : []);
      if (Array.isArray(rawParties) && rawParties.length > 0) {
        const partyList = rawParties.filter((l: any) => {
          const grp = (l.group || l.group_name || '').toLowerCase();
          const lt = (l.ledger_type || '').toUpperCase();
          const role = (l.canonical_role || '').toUpperCase();

          // Explicitly exclude non-parties (Cash, Bank, Tax, Expenses, Incomes, etc.)
          const nonPartyTypes = ['BANK', 'CASH', 'TAX', 'EXPENSE', 'ROUND_OFF', 'SALES', 'PURCHASE', 'GENERAL', 'EQUITY', 'ASSET'];
          if (nonPartyTypes.includes(lt)) return false;
          if (
            grp.includes('bank') ||
            grp.includes('cash') ||
            grp.includes('tax') ||
            grp.includes('expense') ||
            grp.includes('income') ||
            grp.includes('duties')
          ) {
            if (!grp.includes('debtor') && !grp.includes('creditor') && !grp.includes('customer')) return false;
          }

          return (
            lt === 'CUSTOMER' ||
            lt === 'PARTY' ||
            lt === 'SUPPLIER' ||
            role === 'CUSTOMER' ||
            role === 'SUPPLIER' ||
            grp.includes('debtor') ||
            grp.includes('creditor') ||
            grp.includes('customer') ||
            grp.includes('party')
          );
        });

        partyList.sort((a: any, b: any) => (a.name || '').localeCompare(b.name || ''));
        setParties(partyList);
      }

      // 2. Fetch products
      const prodRes = await api.get(`/api/v1/inventory/products/${cid}/?limit=500`).catch(() => null);
      const rawProds = prodRes?.data?.data || (Array.isArray(prodRes?.data) ? prodRes.data : []);
      if (Array.isArray(rawProds)) {
        setProducts(rawProds);
      }
    } catch (e) {
      console.error(e);
    } finally {
      setLoading(false);
    }
  };

  // Load existing document if editing
  useEffect(() => {
    if (!editId) return;
    setIsEditing(true);

    const fetchEditDoc = async () => {
      try {
        setLoading(true);
        const res = await api.get(`/api/v1/accounting/proforma/detail/${editId}/`);
        if (res.data?.success && res.data.data) {
          const doc = res.data.data;
          if (doc.status === 'CONVERTED') {
            toast.error(
              'Cannot Edit Converted Document',
              'This document has already been converted into a GST Tax Invoice and cannot be modified.'
            );
            router.push(`/sales/proforma/${editId}`);
            return;
          }

          const targetCompanyId = doc.company_id || activeCompanyId || (typeof window !== 'undefined' ? localStorage.getItem('vouch_active_company_id') || localStorage.getItem('current_company_id') : '') || '';
          if (targetCompanyId) {
            setCompanyId(targetCompanyId);
            await loadInitialData(targetCompanyId);
          }

          setProformaType(doc.proforma_type === 'QUOTATION' ? 'QUOTATION' : 'PROFORMA');
          setDocNumber(doc.proforma_number || '');
          setEnableManualNumber(true);
          if (doc.date) setDate(doc.date.split('T')[0]);
          if (doc.valid_until) setValidUntil(doc.valid_until.split('T')[0]);

          const resolvedPartyId = doc.party_ledger_id || doc.party_ledger?.id || '';
          if (resolvedPartyId) {
            setSelectedPartyId(resolvedPartyId);
            setShowAdHocBuyer(false);
          } else if (doc.buyer_name || doc.buyer_gstin) {
            setShowAdHocBuyer(true);
          } else {
            setShowAdHocBuyer(false);
          }

          setBuyerName(doc.buyer_name || doc.party_name || '');
          setBuyerAddress(doc.buyer_address || '');
          setBuyerGstin(doc.buyer_gstin || '');
          setBuyerStateCode(doc.buyer_state_code || '');
          setBuyerPhone(doc.buyer_phone || '');
          setBuyerEmail(doc.buyer_email || '');
          if (doc.cartage_amount !== undefined && doc.cartage_amount !== null) {
            setCartageAmount(Number(doc.cartage_amount) || '');
          }
          if (doc.customer_notes !== undefined) setCustomerNotes(doc.customer_notes || '');
          if (doc.terms_and_conditions !== undefined) setTerms(doc.terms_and_conditions || '');

          if (Array.isArray(doc.items) && doc.items.length > 0) {
            setItems(doc.items.map((it: any, index: number) => ({
              id: it.id || String(index + 1),
              order_index: it.order_index !== undefined ? it.order_index : index,
              product_id: it.product_id || it.product || undefined,
              item_name: it.item_name || '',
              brand: it.brand || '',
              hsn_code: it.hsn_code || '',
              quantity: Number(it.quantity || 1),
              unit: it.unit || 'PCS',
              rate: Number(it.rate || 0),
              discount_percent: Number(it.discount_percent || 0),
              gst_rate: Number(it.gst_rate ?? 18),
            })));
          }
        }
      } catch (err: any) {
        console.error('Failed to load document for editing', err);
        const status = err?.response?.status;
        const msg = err?.response?.data?.error || (status === 403 ? 'Permission denied. Please ensure your active company is selected.' : 'Failed to load document for editing.');
        toast.error('Load Error', msg);
        router.push('/sales/proforma');
      } finally {
        setLoading(false);
      }
    };

    fetchEditDoc();
  }, [editId, router, toast]);

  // Preview Sequence Number
  useEffect(() => {
    if (isEditing) return;
    const fetchSeq = async () => {
      if (!companyId) return;
      try {
        const prefix = proformaType === 'PROFORMA' ? 'PI' : 'QTN';
        const res = await api.get(
          `/api/v1/financial-years/sequence-preview/?voucher_type=${proformaType}&date=${date}`
        ).catch(() => null);

        if (res?.data?.success && res.data.data?.preview_number) {
          setAutoNumber(res.data.data.preview_number);
        } else {
          const fyCode = activeFY?.code || '26-27';
          setAutoNumber(`${prefix}/${fyCode}/0001`);
        }
      } catch (err) {
        const prefix = proformaType === 'PROFORMA' ? 'PI' : 'QTN';
        setAutoNumber(`${prefix}/26-27/0001`);
      }
    };
    fetchSeq();
  }, [companyId, proformaType, date, activeFY, isEditing]);

  // Handle Party Selection
  const handleSelectParty = (ledgerId: string) => {
    setSelectedPartyId(ledgerId);
    if (!ledgerId) {
      setBuyerName('');
      setBuyerAddress('');
      setBuyerGstin('');
      setBuyerStateCode('');
      setBuyerPhone('');
      return;
    }

    const party = parties.find((p) => p.id === ledgerId);
    if (party) {
      setBuyerName(party.name || '');
      setBuyerAddress(party.address || '');
      setBuyerGstin(party.gstin || '');
      setBuyerStateCode(party.state_code || (party.gstin ? party.gstin.substring(0, 2) : ''));
      setBuyerPhone(party.phone || '');
    }
  };

  // Item Management
  const handleItemChange = (index: number, field: keyof LineItem, val: any) => {
    setItems((prev) => {
      const next = [...prev];
      next[index] = { ...next[index], [field]: val };
      return next;
    });
  };

  const handleSelectProduct = (index: number, productOrId: any) => {
    const prod = typeof productOrId === 'string' 
      ? products.find((p) => p.id === productOrId)
      : productOrId;
    if (!prod) return;

    setItems((prev) => {
      const next = [...prev];
      next[index] = {
        ...next[index],
        product_id: prod.id,
        item_name: prod.name,
        hsn_code: prod.hsn_code || '',
        rate: Number(prod.selling_price || prod.sale_price || prod.price || 0),
        unit: prod.unit || 'PCS',
        gst_rate: Number(prod.gst_rate ?? (prod.tax_rate ?? 18)),
        brand: prod.brand || '',
        stock_quantity: prod.stock_quantity ?? 0,
      };
      return next;
    });
  };

  const addItemRow = () => {
    setItems((prev) => [
      ...prev,
      {
        id: String(Date.now()),
        item_name: '',
        hsn_code: '',
        quantity: 1,
        unit: 'PCS',
        rate: 0,
        discount_percent: 0,
        gst_rate: 18,
      }
    ]);
  };

  const removeItemRow = (index: number) => {
    if (items.length <= 1) {
      toast.error('Item Required', 'A document must have at least one line item.');
      return;
    }
    setItems((prev) => prev.filter((_, i) => i !== index));
  };

  const sortItems = (direction: 'ASC' | 'DESC') => {
    setItems((prev) => {
      const copy = [...prev];
      copy.sort((a, b) => {
        const nameA = (a.item_name || '').trim();
        const nameB = (b.item_name || '').trim();
        const comp = nameA.localeCompare(nameB, undefined, { numeric: true, sensitivity: 'base' });
        return direction === 'ASC' ? comp : -comp;
      });
      return copy;
    });
    const label = direction === 'ASC' ? 'ascending natural order (A → Z)' : 'descending order (Z → A)';
    toast.success('Items Sorted', `Items arranged in ${label}.`);
  };

  const moveItemUp = (index: number) => {
    if (index === 0) return;
    setItems((prev) => {
      const next = [...prev];
      const temp = next[index - 1];
      next[index - 1] = next[index];
      next[index] = temp;
      return next;
    });
  };

  const moveItemDown = (index: number) => {
    setItems((prev) => {
      if (index >= prev.length - 1) return prev;
      const next = [...prev];
      const temp = next[index + 1];
      next[index + 1] = next[index];
      next[index] = temp;
      return next;
    });
  };

  // Computed Totals
  const totals = useMemo(() => {
    let taxableTotal = 0;
    let cgstTotal = 0;
    let sgstTotal = 0;
    let igstTotal = 0;

    items.forEach((it) => {
      const gross = Number(it.quantity || 0) * Number(it.rate || 0);
      const discount = gross * (Number(it.discount_percent || 0) / 100);
      const taxable = Math.max(0, gross - discount);
      const gstRate = Number(it.gst_rate || 0);

      taxableTotal += taxable;

      if (isInterState) {
        igstTotal += taxable * (gstRate / 100);
      } else {
        const halfRate = gstRate / 2;
        cgstTotal += taxable * (halfRate / 100);
        sgstTotal += taxable * (halfRate / 100);
      }
    });

    const taxTotal = cgstTotal + sgstTotal + igstTotal;
    const cartage = Number(cartageAmount || 0);
    const rawGrandTotal = taxableTotal + taxTotal + cartage;
    const roundedTotal = Math.round(rawGrandTotal);
    const roundOff = roundedTotal - rawGrandTotal;

    return {
      taxableTotal,
      cgstTotal,
      sgstTotal,
      igstTotal,
      taxTotal,
      cartage,
      roundOff,
      grandTotal: roundedTotal,
    };
  }, [items, isInterState, cartageAmount]);

  // Save Document
  const handleSave = async (convertImmediately = false) => {
    const errs: Record<string, string | undefined> = {
      buyerName: !selectedPartyId
        ? validateTextField(buyerName, 'Customer / Business name', { required: true, maxLength: FORM_MAX_LENGTHS.name })
        : undefined,
      buyerGstin: validateGSTIN(buyerGstin, { stateCode: buyerStateCode }),
      buyerStateCode: validateStateCode(buyerStateCode),
      buyerPhone: validatePhone(buyerPhone),
      buyerEmail: validateEmail(buyerEmail),
    };
    const firstBuyerErr = getFirstValidationError(errs);
    if (firstBuyerErr) {
      setBuyerErrors(errs);
      toast.error('Please fix customer details', firstBuyerErr);
      return;
    }
    setBuyerErrors({});

    const validItems = items.filter((it) => it.item_name.trim());
    if (validItems.length === 0) {
      toast.error('Items Required', 'Please enter at least one item with a valid description.');
      return;
    }
    for (let i = 0; i < validItems.length; i += 1) {
      const it = validItems[i];
      if (!Number.isFinite(Number(it.quantity)) || Number(it.quantity) <= 0) {
        toast.error('Invalid Item Quantity', `Item "${it.item_name.trim()}": quantity must be greater than zero.`);
        return;
      }
      if (!Number.isFinite(Number(it.rate)) || Number(it.rate) < 0) {
        toast.error('Invalid Item Rate', `Item "${it.item_name.trim()}": rate cannot be negative.`);
        return;
      }
      const disc = Number(it.discount_percent || 0);
      if (!Number.isFinite(disc) || disc < 0 || disc > 100) {
        toast.error('Invalid Discount', `Item "${it.item_name.trim()}": discount % must be between 0 and 100.`);
        return;
      }
    }

    setSaving(true);
    try {
      const payload: any = {
        company_id: companyId,
        proforma_type: proformaType,
        proforma_number: enableManualNumber && docNumber.trim() ? docNumber.trim() : undefined,
        date,
        valid_until: validUntil || undefined,
        party_ledger_id: selectedPartyId || undefined,
        buyer_name: buyerName.trim() || undefined,
        buyer_address: buyerAddress.trim() || undefined,
        buyer_gstin: buyerGstin.trim().toUpperCase() || undefined,
        buyer_state_code: buyerStateCode.trim() || undefined,
        buyer_phone: buyerPhone.trim() || undefined,
        buyer_email: buyerEmail.trim() || undefined,
        cartage_amount: totals.cartage,
        customer_notes: customerNotes.trim(),
        terms_and_conditions: terms.trim(),
        items: validItems.map((it, idx) => ({
          order_index: idx,
          product_id: it.product_id || undefined,
          brand: it.brand?.trim() || undefined,
          item_name: it.item_name.trim(),
          hsn_code: it.hsn_code.trim(),
          quantity: Number(it.quantity || 1),
          unit: it.unit || 'PCS',
          rate: Number(it.rate || 0),
          discount_percent: Number(it.discount_percent || 0),
          gst_rate: Number(it.gst_rate || 18),
        })),
      };

      if (isEditing && editId) {
        const res = await api.put(`/api/v1/accounting/proforma/detail/${editId}/`, payload);
        if (res.data?.success) {
          if (convertImmediately) {
            const convRes = await api.post(`/api/v1/accounting/proforma/${editId}/convert/`, {});
            if (convRes.data?.success) {
              toast.success(
                'Converted to GST Invoice!',
                `Updated ${proformaType} and converted to Tax Invoice ${convRes.data?.data?.voucher_number || 'INV'}!`
              );
              router.push('/sales');
              return;
            }
          }
          toast.success(
            `${proformaType === 'PROFORMA' ? 'Proforma Invoice' : 'Quotation'} Updated`,
            `Document #${docNumber || res.data.data?.proforma_number || editId} updated successfully.`
          );
          router.push(`/sales/proforma/${editId}`);
        }
      } else {
        payload.convert_immediately = convertImmediately;
        const res = await api.post('/api/v1/accounting/proforma/', payload);

        if (res.data?.success) {
          if (convertImmediately) {
            toast.success(
              'Converted to GST Invoice!',
              `Created ${proformaType} and converted to Tax Invoice ${res.data.conversion?.voucher_number || 'INV'}!`
            );
            router.push('/sales');
          } else {
            toast.success(
              `${proformaType === 'PROFORMA' ? 'Proforma Invoice' : 'Quotation'} Created`,
              `Document #${res.data.data?.proforma_number} saved successfully.`
            );
            router.push(`/sales/proforma/${res.data.data?.id}`);
          }
        }
      }
    } catch (err: any) {
      console.error(err);
      const errorMsg =
        err.response?.data?.error ||
        err.response?.data?.message ||
        (err.response?.status === 403
          ? 'Permission denied. Please ensure you have access to this company.'
          : 'Failed to save document. Please check your inputs and try again.');
      toast.error('Save Failed', errorMsg);
    } finally {
      setSaving(false);
    }
  };

  return (
    <DashboardLayout>
      <div className="max-w-6xl mx-auto space-y-6 pb-16">
        {/* Top Header / Breadcrumb */}
        <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4 border-b border-border pb-4">
          <div className="flex items-center gap-3">
            <Link
              href="/sales/proforma"
              className="p-2 rounded-xl bg-card border border-border hover:bg-muted text-muted-foreground hover:text-foreground transition-colors"
            >
              <ArrowLeft className="w-4 h-4" />
            </Link>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-xl font-bold text-foreground">
                  {isEditing ? 'Edit ' : 'New '}
                  {proformaType === 'PROFORMA' ? 'Proforma Invoice' : 'Quotation / Estimate'}
                </h1>
                <span className="text-xs px-2 py-0.5 rounded-full bg-blue-500/10 text-blue-600 dark:text-blue-400 font-semibold border border-blue-500/20">
                  Pre-Sale Document
                </span>
              </div>
              <p className="text-xs text-muted-foreground mt-0.5">
                Issued for commercial estimates without triggering GST liability until converted.
              </p>
            </div>
          </div>

          {/* Type Toggle */}
          <div className="flex items-center gap-1 bg-muted/60 p-1 rounded-xl border border-border text-xs">
            <button
              type="button"
              onClick={() => setProformaType('PROFORMA')}
              className={`px-3.5 py-1.5 rounded-lg font-bold transition-all cursor-pointer ${
                proformaType === 'PROFORMA'
                  ? 'bg-card text-foreground shadow-xs'
                  : 'text-muted-foreground hover:text-foreground'
              }`}
            >
              Proforma Invoice (PI)
            </button>
            <button
              type="button"
              onClick={() => setProformaType('QUOTATION')}
              className={`px-3.5 py-1.5 rounded-lg font-bold transition-all cursor-pointer ${
                proformaType === 'QUOTATION'
                  ? 'bg-card text-foreground shadow-xs'
                  : 'text-muted-foreground hover:text-foreground'
              }`}
            >
              Quotation / Estimate (QTN)
            </button>
          </div>
        </div>

        {/* Form Layout */}
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          {/* Main Form (Left 2 cols) */}
          <div className="lg:col-span-2 space-y-6">
            {/* Customer Information Card */}
            <div className="bg-card border border-border rounded-2xl p-5 shadow-xs space-y-4">
              <div className="flex items-center justify-between border-b border-border pb-3">
                <div className="flex items-center gap-2">
                  <User className="w-4 h-4 text-primary" />
                  <h2 className="text-sm font-bold text-foreground">Customer &amp; Billing Details</h2>
                </div>
                <button
                  type="button"
                  onClick={() => setShowAdHocBuyer(!showAdHocBuyer)}
                  className="text-xs font-semibold text-primary hover:underline cursor-pointer"
                >
                  {showAdHocBuyer ? 'Select Registered Customer' : '+ Walk-in / Ad-hoc Customer'}
                </button>
              </div>

              {!showAdHocBuyer ? (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                  <div className="sm:col-span-2">
                    <label className="block text-xs font-medium text-muted-foreground mb-1">
                      Customer (Sundry Debtor) <span className="text-rose-500">*</span>
                    </label>
                    <select
                      value={selectedPartyId}
                      onChange={(e) => handleSelectParty(e.target.value)}
                      className="w-full px-3 py-2 bg-background border border-border rounded-xl text-xs text-foreground focus:outline-hidden focus:ring-2 focus:ring-primary/30"
                    >
                      <option value="">-- Select Customer / Party --</option>
                      {selectedPartyId && !parties.some((p) => p.id === selectedPartyId) && (
                        <option value={selectedPartyId}>
                          {buyerName || 'Selected Customer'} (Current)
                        </option>
                      )}
                      {parties.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.name} {p.gstin ? `(${p.gstin})` : ''} {p.group ? `[${p.group}]` : ''}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div>
                    <label className="block text-xs font-medium text-muted-foreground mb-1">Buyer GSTIN</label>
                    <input
                      type="text"
                      value={buyerGstin}
                      onChange={(e) => {
                        const val = sanitizeGstinInput(e.target.value);
                        setBuyerGstin(val);
                        if (val.length >= 2 && !buyerStateCode && getStateByCode(val.slice(0, 2))) {
                          setBuyerStateCode(val.slice(0, 2));
                        }
                        if (buyerErrors.buyerGstin) setBuyerErrors((p) => ({ ...p, buyerGstin: validateGSTIN(val, { stateCode: buyerStateCode }) }));
                      }}
                      onBlur={() => setBuyerErrors((p) => ({ ...p, buyerGstin: validateGSTIN(buyerGstin, { stateCode: buyerStateCode }) }))}
                      placeholder="e.g. 09ABCDE1234F1Z5"
                      maxLength={FORM_MAX_LENGTHS.gstin}
                      aria-invalid={Boolean(buyerErrors.buyerGstin)}
                      className={`w-full px-3 py-2 bg-background border ${getFieldBorderClass(buyerErrors.buyerGstin)} rounded-xl text-xs font-mono uppercase text-foreground focus:outline-hidden`}
                    />
                    <FieldError message={buyerErrors.buyerGstin} />
                  </div>

                  <div>
                    <label className="block text-xs font-medium text-muted-foreground mb-1">State Code / Place of Supply</label>
                    <input
                      type="text"
                      inputMode="numeric"
                      value={buyerStateCode}
                      onChange={(e) => {
                        const v = sanitizeDigitsInput(e.target.value, 2);
                        setBuyerStateCode(v);
                        if (buyerErrors.buyerStateCode || buyerErrors.buyerGstin) {
                          setBuyerErrors((p) => ({
                            ...p,
                            buyerStateCode: validateStateCode(v),
                            buyerGstin: validateGSTIN(buyerGstin, { stateCode: v }),
                          }));
                        }
                      }}
                      onBlur={() => setBuyerErrors((p) => ({ ...p, buyerStateCode: validateStateCode(buyerStateCode), buyerGstin: validateGSTIN(buyerGstin, { stateCode: buyerStateCode }) }))}
                      placeholder="e.g. 09 (UP), 07 (Delhi)"
                      maxLength={2}
                      aria-invalid={Boolean(buyerErrors.buyerStateCode)}
                      className={`w-full px-3 py-2 bg-background border ${getFieldBorderClass(buyerErrors.buyerStateCode)} rounded-xl text-xs font-mono text-foreground focus:outline-hidden`}
                    />
                    <FieldError message={buyerErrors.buyerStateCode} />
                  </div>

                  <div className="sm:col-span-2">
                    <div className="flex items-center justify-between mb-1">
                      <label className="text-xs font-medium text-muted-foreground">Billing Address</label>
                      <span className="text-[10px] text-muted-foreground">Auto-expands with content</span>
                    </div>
                    <textarea
                      rows={Math.max(2, Math.min(8, (buyerAddress || '').split('\n').length + Math.floor((buyerAddress || '').length / 45)))}
                      value={buyerAddress}
                      onChange={(e) => setBuyerAddress(e.target.value)}
                      placeholder="Customer address..."
                      className="w-full px-3 py-2 bg-background border border-border rounded-xl text-xs text-foreground focus:outline-hidden resize-y min-h-[60px] leading-relaxed transition-all"
                    />
                  </div>
                </div>
              ) : (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                  <div>
                    <label className="block text-xs font-medium text-muted-foreground mb-1">
                      Customer / Business Name <span className="text-rose-500">*</span>
                    </label>
                    <input
                      type="text"
                      maxLength={FORM_MAX_LENGTHS.name}
                      value={buyerName}
                      onChange={(e) => {
                        setBuyerName(e.target.value);
                        if (buyerErrors.buyerName) setBuyerErrors((p) => ({ ...p, buyerName: validateTextField(e.target.value, 'Customer / Business name', { required: true, maxLength: FORM_MAX_LENGTHS.name }) }));
                      }}
                      onBlur={() => setBuyerErrors((p) => ({ ...p, buyerName: validateTextField(buyerName, 'Customer / Business name', { required: true, maxLength: FORM_MAX_LENGTHS.name }) }))}
                      placeholder="Enter customer name..."
                      aria-invalid={Boolean(buyerErrors.buyerName)}
                      className={`w-full px-3 py-2 bg-background border ${getFieldBorderClass(buyerErrors.buyerName)} rounded-xl text-xs text-foreground focus:outline-hidden`}
                    />
                    <FieldError message={buyerErrors.buyerName} />
                  </div>

                  <div>
                    <label className="block text-xs font-medium text-muted-foreground mb-1">Phone Number</label>
                    <input
                      type="tel"
                      inputMode="tel"
                      maxLength={FORM_MAX_LENGTHS.phone}
                      value={buyerPhone}
                      onChange={(e) => {
                        const v = sanitizePhoneInput(e.target.value);
                        setBuyerPhone(v);
                        if (buyerErrors.buyerPhone) setBuyerErrors((p) => ({ ...p, buyerPhone: validatePhone(v) }));
                      }}
                      onBlur={() => setBuyerErrors((p) => ({ ...p, buyerPhone: validatePhone(buyerPhone) }))}
                      placeholder="Mobile / Phone number..."
                      aria-invalid={Boolean(buyerErrors.buyerPhone)}
                      className={`w-full px-3 py-2 bg-background border ${getFieldBorderClass(buyerErrors.buyerPhone)} rounded-xl text-xs font-mono text-foreground focus:outline-hidden`}
                    />
                    <FieldError message={buyerErrors.buyerPhone} />
                  </div>

                  <div>
                    <label className="block text-xs font-medium text-muted-foreground mb-1">GSTIN (Optional)</label>
                    <input
                      type="text"
                      value={buyerGstin}
                      onChange={(e) => {
                        const val = sanitizeGstinInput(e.target.value);
                        setBuyerGstin(val);
                        if (val.length >= 2 && !buyerStateCode && getStateByCode(val.slice(0, 2))) {
                          setBuyerStateCode(val.slice(0, 2));
                        }
                        if (buyerErrors.buyerGstin) setBuyerErrors((p) => ({ ...p, buyerGstin: validateGSTIN(val, { stateCode: buyerStateCode }) }));
                      }}
                      onBlur={() => setBuyerErrors((p) => ({ ...p, buyerGstin: validateGSTIN(buyerGstin, { stateCode: buyerStateCode }) }))}
                      placeholder="15-digit GSTIN..."
                      maxLength={FORM_MAX_LENGTHS.gstin}
                      aria-invalid={Boolean(buyerErrors.buyerGstin)}
                      className={`w-full px-3 py-2 bg-background border ${getFieldBorderClass(buyerErrors.buyerGstin)} rounded-xl text-xs font-mono uppercase text-foreground focus:outline-hidden`}
                    />
                    <FieldError message={buyerErrors.buyerGstin} />
                  </div>

                  <div>
                    <label className="block text-xs font-medium text-muted-foreground mb-1">State Code</label>
                    <input
                      type="text"
                      inputMode="numeric"
                      value={buyerStateCode}
                      onChange={(e) => {
                        const v = sanitizeDigitsInput(e.target.value, 2);
                        setBuyerStateCode(v);
                        if (buyerErrors.buyerStateCode || buyerErrors.buyerGstin) {
                          setBuyerErrors((p) => ({
                            ...p,
                            buyerStateCode: validateStateCode(v),
                            buyerGstin: validateGSTIN(buyerGstin, { stateCode: v }),
                          }));
                        }
                      }}
                      onBlur={() => setBuyerErrors((p) => ({ ...p, buyerStateCode: validateStateCode(buyerStateCode), buyerGstin: validateGSTIN(buyerGstin, { stateCode: buyerStateCode }) }))}
                      placeholder="e.g. 09"
                      maxLength={2}
                      aria-invalid={Boolean(buyerErrors.buyerStateCode)}
                      className={`w-full px-3 py-2 bg-background border ${getFieldBorderClass(buyerErrors.buyerStateCode)} rounded-xl text-xs font-mono text-foreground focus:outline-hidden`}
                    />
                    <FieldError message={buyerErrors.buyerStateCode} />
                  </div>

                  <div className="sm:col-span-2">
                    <div className="flex items-center justify-between mb-1">
                      <label className="text-xs font-medium text-muted-foreground">Billing Address</label>
                      <span className="text-[10px] text-muted-foreground">Auto-expands with content</span>
                    </div>
                    <textarea
                      rows={Math.max(2, Math.min(8, (buyerAddress || '').split('\n').length + Math.floor((buyerAddress || '').length / 45)))}
                      value={buyerAddress}
                      onChange={(e) => setBuyerAddress(e.target.value)}
                      placeholder="Customer address..."
                      className="w-full px-3 py-2 bg-background border border-border rounded-xl text-xs text-foreground focus:outline-hidden resize-y min-h-[60px] leading-relaxed transition-all"
                    />
                  </div>
                </div>
              )}

              {/* Tax Supply Notice */}
              <div className="p-2.5 rounded-xl bg-muted/40 border border-border/60 text-xs flex items-center justify-between">
                <span className="text-muted-foreground">GST Supply Type:</span>
                <span className="font-semibold text-foreground font-mono">
                  {isInterState ? 'IGST (Inter-State Outward Supply)' : 'CGST + SGST (Intra-State Supply)'}
                </span>
              </div>
            </div>

            {/* Line Items Card */}
            <div className="bg-card border border-border rounded-2xl p-5 shadow-xs space-y-4">
              <div className="flex items-center justify-between border-b border-border pb-3 flex-wrap gap-2">
                <div className="flex items-center gap-2">
                  <FileText className="w-4 h-4 text-primary" />
                  <h2 className="text-sm font-bold text-foreground">Items, Products &amp; Price Breakdown</h2>
                  <span className="text-xs px-2 py-0.5 rounded-full bg-muted text-muted-foreground font-mono">
                    {items.length} {items.length === 1 ? 'item' : 'items'}
                  </span>
                </div>
                <div className="flex items-center gap-2">
                  {items.length > 1 && (
                    <div className="inline-flex items-center p-0.5 rounded-lg bg-amber-500/10 border border-amber-500/30 text-amber-600 dark:text-amber-400">
                      <button
                        type="button"
                        onClick={() => sortItems('ASC')}
                        className="px-2 py-1 rounded text-xs font-bold hover:bg-amber-500/20 transition-colors flex items-center gap-1 cursor-pointer"
                        title="Sort items Ascending (A → Z)"
                      >
                        <ArrowUpDown className="w-3 h-3" />
                        <span>A → Z</span>
                      </button>
                      <div className="w-[1px] h-3 bg-amber-500/30 my-auto" />
                      <button
                        type="button"
                        onClick={() => sortItems('DESC')}
                        className="px-2 py-1 rounded text-xs font-bold hover:bg-amber-500/20 transition-colors flex items-center gap-1 cursor-pointer"
                        title="Sort items Descending (Z → A)"
                      >
                        <span>Z → A</span>
                      </button>
                    </div>
                  )}
                  <button
                    type="button"
                    onClick={addItemRow}
                    className="px-3 py-1 bg-primary/10 hover:bg-primary/20 text-primary rounded-lg text-xs font-bold transition-colors flex items-center gap-1 cursor-pointer"
                  >
                    <Plus className="w-3.5 h-3.5" />
                    <span>Add Line</span>
                  </button>
                </div>
              </div>

              {/* Line items list */}
              <div className="space-y-3">
                {items.map((item, idx) => {
                  const gross = Number(item.quantity || 0) * Number(item.rate || 0);
                  const discount = gross * (Number(item.discount_percent || 0) / 100);
                  const taxable = Math.max(0, gross - discount);
                  const gstAmount = taxable * (Number(item.gst_rate || 0) / 100);
                  const lineTotal = taxable + gstAmount;

                  return (
                    <div
                      key={item.id}
                      className="p-3.5 bg-muted/20 hover:bg-muted/30 border border-border rounded-xl space-y-3 transition-colors"
                    >
                      <div className="flex items-center justify-between">
                        <div className="flex items-center gap-2">
                          <span className="text-xs font-bold text-muted-foreground uppercase">
                            Item #{idx + 1}
                          </span>
                        </div>
                        <div className="flex items-center gap-1">
                          {items.length > 1 && (
                            <>
                              <button
                                type="button"
                                onClick={() => moveItemUp(idx)}
                                disabled={idx === 0}
                                className="p-1 text-muted-foreground hover:text-foreground hover:bg-muted rounded transition-colors cursor-pointer disabled:opacity-30 disabled:cursor-not-allowed"
                                title="Move item up"
                              >
                                <ArrowUp className="w-3.5 h-3.5" />
                              </button>
                              <button
                                type="button"
                                onClick={() => moveItemDown(idx)}
                                disabled={idx === items.length - 1}
                                className="p-1 text-muted-foreground hover:text-foreground hover:bg-muted rounded transition-colors cursor-pointer disabled:opacity-30 disabled:cursor-not-allowed"
                                title="Move item down"
                              >
                                <ArrowDown className="w-3.5 h-3.5" />
                              </button>
                            </>
                          )}
                          {items.length > 1 && (
                            <button
                              type="button"
                              onClick={() => removeItemRow(idx)}
                              className="p-1 text-muted-foreground hover:text-rose-500 hover:bg-rose-500/10 rounded transition-colors cursor-pointer ml-1"
                              title="Remove line"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>
                          )}
                        </div>
                      </div>

                      {/* Product select + description + brand + HSN */}
                      <div className="grid grid-cols-1 sm:grid-cols-12 gap-3">
                        <div className="sm:col-span-6">
                          <label className="block text-[11px] font-medium text-muted-foreground mb-1">
                            Item Description / Product Name <span className="text-rose-500">*</span>
                          </label>
                          <div className="relative">
                            <input
                              type="text"
                              value={item.item_name}
                              onChange={(e) => {
                                handleItemChange(idx, 'item_name', e.target.value);
                                setActiveSearch(item.id);
                              }}
                              onFocus={() => setActiveSearch(item.id)}
                              onBlur={() => setTimeout(() => setActiveSearch(null), 250)}
                              placeholder="Type item description or choose catalog product..."
                              className="w-full px-3 py-2 bg-background border border-border focus:border-primary rounded-xl text-xs text-foreground focus:outline-hidden transition-all font-medium"
                            />

                            {/* Autocomplete Dropdown Popover */}
                            {activeSearch === item.id && (
                              <div
                                className="absolute left-0 top-full mt-1 z-50 w-full min-w-[340px] max-w-[500px] bg-card border border-border rounded-xl shadow-2xl overflow-hidden max-h-64 overflow-y-auto"
                                onMouseDown={(e) => e.preventDefault()}
                              >
                                {(() => {
                                  const query = String(item.item_name || '').trim().toLowerCase();
                                  const queryAlpha = query.replace(/[\s\-_/.]/g, '');
                                  const filteredProds = products.filter((p: any) => {
                                    if (!query) return true;
                                    const pName = (p.name || '').toLowerCase();
                                    const pAlpha = pName.replace(/[\s\-_/.]/g, '');
                                    const pBrand = (p.brand || '').toLowerCase();
                                    const pAlias = (p.alias || '').toLowerCase();
                                    const pSku = (p.sku || '').toLowerCase();
                                    const pHsn = (p.hsn_code || '').toLowerCase();
                                    return (
                                      pName.includes(query) ||
                                      pAlpha.includes(queryAlpha) ||
                                      pBrand.includes(query) ||
                                      pAlias.includes(query) ||
                                      pSku.includes(query) ||
                                      pHsn.includes(query)
                                    );
                                  });

                                  if (filteredProds.length === 0) {
                                    return (
                                      <div className="p-3 text-xs text-muted-foreground italic">
                                        No catalog product matching &ldquo;{item.item_name}&rdquo;. Type manually or check spelling.
                                      </div>
                                    );
                                  }

                                  return (
                                    <div className="divide-y divide-border">
                                      <div className="bg-muted px-3 py-1.5 text-[10px] font-semibold text-muted-foreground uppercase tracking-wider flex justify-between border-b border-border">
                                        <span>Catalog Products</span>
                                        <span>{filteredProds.length} match{filteredProds.length > 1 ? 'es' : ''}</span>
                                      </div>
                                      {filteredProds.slice(0, 30).map((p: any) => {
                                        const mrp = parseFloat(p.selling_price || p.price || 0);
                                        const stock = Number(p.stock_quantity ?? 0);
                                        const isSelected = item.product_id === p.id;
                                        return (
                                          <button
                                            key={p.id}
                                            type="button"
                                            onClick={() => {
                                              handleSelectProduct(idx, p);
                                              setActiveSearch(null);
                                            }}
                                            className={`w-full text-left p-2.5 hover:bg-muted/80 flex items-center justify-between gap-3 cursor-pointer transition-colors ${
                                              isSelected ? 'bg-primary/10 border-l-2 border-primary' : ''
                                            }`}
                                          >
                                            <div className="flex-1 min-w-0">
                                              <div className="flex items-center gap-2 flex-wrap">
                                                <span className="font-semibold text-foreground text-xs truncate">{p.name}</span>
                                                {p.brand && (
                                                  <span className="text-[10px] px-1.5 py-0.2 rounded font-bold uppercase bg-blue-500/20 text-blue-400 border border-blue-500/30">
                                                    {p.brand}
                                                  </span>
                                                )}
                                              </div>
                                              <div className="text-[10px] text-muted-foreground truncate mt-0.5">
                                                {p.category || 'General'} {p.hsn_code ? `• HSN: ${p.hsn_code}` : ''} {p.sku ? `• SKU: ${p.sku}` : ''}
                                              </div>
                                            </div>
                                            <div className="text-right whitespace-nowrap pl-2">
                                              <div className="text-xs font-mono font-bold text-foreground">
                                                {mrp > 0 ? `₹${mrp.toFixed(2)}` : '₹0.00'}
                                              </div>
                                              <div className={`text-[10px] font-mono font-medium ${stock > 0 ? 'text-emerald-500' : 'text-muted-foreground'}`}>
                                                Stock: {stock} {p.unit || 'PCS'}
                                              </div>
                                            </div>
                                          </button>
                                        );
                                      })}
                                    </div>
                                  );
                                })()}
                              </div>
                            )}

                            {/* Linked Catalog Badge */}
                            {item.product_id && (
                              <div className="flex items-center gap-2 mt-1.5 flex-wrap text-[10px]">
                                <span className="px-1.5 py-0.5 rounded bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border border-emerald-500/20 font-medium">
                                  ✓ Catalog Linked
                                </span>
                                {item.brand && (
                                  <span className="px-1.5 py-0.5 rounded bg-blue-500/10 text-blue-600 dark:text-blue-400 border border-blue-500/20">
                                    Brand: {item.brand}
                                  </span>
                                )}
                                {item.stock_quantity !== undefined && (
                                  <span className="text-muted-foreground font-mono">
                                    Stock: {item.stock_quantity} {item.unit}
                                  </span>
                                )}
                              </div>
                            )}
                          </div>
                        </div>

                        <div className="sm:col-span-3">
                          <label className="block text-[11px] font-medium text-muted-foreground mb-1">Brand</label>
                          <input
                            type="text"
                            value={item.brand || ''}
                            onChange={(e) => handleItemChange(idx, 'brand', e.target.value)}
                            placeholder="e.g. Samsung, Tata"
                            className="w-full px-3 py-2 bg-background border border-border rounded-xl text-xs text-foreground focus:outline-hidden"
                          />
                        </div>

                        <div className="sm:col-span-3">
                          <label className="block text-[11px] font-medium text-muted-foreground mb-1">HSN / SAC Code</label>
                          <input
                            type="text"
                            value={item.hsn_code}
                            onChange={(e) => handleItemChange(idx, 'hsn_code', e.target.value)}
                            placeholder="e.g. 4010"
                            className="w-full px-3 py-2 bg-background border border-border rounded-xl text-xs font-mono text-foreground focus:outline-hidden"
                          />
                        </div>
                      </div>

                      {/* Numbers grid: Qty, Unit, Rate, Disc %, GST % */}
                      <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 pt-1">
                        <div>
                          <label className="block text-[11px] font-medium text-muted-foreground mb-1">Qty</label>
                          <input
                            type="number"
                            min="0.01"
                            step="any"
                            value={item.quantity}
                            onChange={(e) => handleItemChange(idx, 'quantity', parseFloat(e.target.value) || 0)}
                            className="w-full px-2.5 py-1.5 bg-background border border-border rounded-lg text-xs font-mono text-foreground focus:outline-hidden"
                          />
                        </div>

                        <div>
                          <label className="block text-[11px] font-medium text-muted-foreground mb-1">Unit</label>
                          <select
                            value={item.unit}
                            onChange={(e) => handleItemChange(idx, 'unit', e.target.value)}
                            className="w-full px-2.5 py-1.5 bg-background border border-border rounded-lg text-xs text-foreground focus:outline-hidden"
                          >
                            <option value="PCS">PCS</option>
                            <option value="MTR">MTR</option>
                            <option value="KGS">KGS</option>
                            <option value="SET">SET</option>
                            <option value="NOS">NOS</option>
                            <option value="BOX">BOX</option>
                            <option value="ROLL">ROLL</option>
                          </select>
                        </div>

                        <div>
                          <label className="block text-[11px] font-medium text-muted-foreground mb-1">Unit Rate (₹)</label>
                          <input
                            type="number"
                            min="0"
                            step="any"
                            value={item.rate}
                            onChange={(e) => handleItemChange(idx, 'rate', parseFloat(e.target.value) || 0)}
                            className="w-full px-2.5 py-1.5 bg-background border border-border rounded-lg text-xs font-mono text-foreground focus:outline-hidden"
                          />
                        </div>

                        <div>
                          <label className="block text-[11px] font-medium text-muted-foreground mb-1">Disc %</label>
                          <input
                            type="number"
                            min="0"
                            max="100"
                            step="any"
                            value={item.discount_percent}
                            onChange={(e) => handleItemChange(idx, 'discount_percent', parseFloat(e.target.value) || 0)}
                            className="w-full px-2.5 py-1.5 bg-background border border-border rounded-lg text-xs font-mono text-foreground focus:outline-hidden"
                          />
                        </div>

                        <div>
                          <label className="block text-[11px] font-medium text-muted-foreground mb-1">GST Rate</label>
                          <select
                            value={item.gst_rate}
                            onChange={(e) => handleItemChange(idx, 'gst_rate', parseFloat(e.target.value) || 0)}
                            className="w-full px-2.5 py-1.5 bg-background border border-border rounded-lg text-xs font-mono text-foreground focus:outline-hidden"
                          >
                            <option value="0">0% (Nil)</option>
                            <option value="5">5%</option>
                            <option value="12">12%</option>
                            <option value="18">18%</option>
                            <option value="28">28%</option>
                          </select>
                        </div>
                      </div>

                      {/* Line Subtotal row */}
                      <div className="flex items-center justify-between text-xs pt-1 border-t border-border/40 font-mono">
                        <span className="text-muted-foreground">
                          Taxable: ₹{taxable.toFixed(2)} | GST: ₹{gstAmount.toFixed(2)}
                        </span>
                        <span className="font-bold text-foreground">
                          Total: ₹{lineTotal.toFixed(2)}
                        </span>
                      </div>
                    </div>
                  );
                })}
              </div>

              <div className="pt-2">
                <button
                  type="button"
                  onClick={addItemRow}
                  className="w-full py-2 border-2 border-dashed border-border hover:border-primary/50 text-muted-foreground hover:text-primary rounded-xl text-xs font-semibold transition-colors flex items-center justify-center gap-1.5 cursor-pointer"
                >
                  <Plus className="w-4 h-4" />
                  <span>Add Another Product Line</span>
                </button>
              </div>
            </div>

            {/* Freight & Cartage Card */}
            <div className="bg-card border border-border rounded-2xl p-5 shadow-xs space-y-3">
              <div className="flex items-center justify-between border-b border-border pb-3">
                <div className="flex items-center gap-2">
                  <Truck className="w-4 h-4 text-primary" />
                  <h2 className="text-sm font-bold text-foreground">Freight &amp; Delivery Charges (Cartage)</h2>
                </div>
                {Number(cartageAmount) > 0 && (
                  <span className="px-2 py-0.5 rounded-full text-[11px] font-bold bg-primary/10 text-primary border border-primary/20 font-mono">
                    +₹{Number(cartageAmount).toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                  </span>
                )}
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label className="block text-xs font-medium text-muted-foreground mb-1">
                    Cartage / Freight Outward (₹)
                  </label>
                  <div className="relative">
                    <span className="absolute left-3 top-1/2 -translate-y-1/2 text-muted-foreground font-mono text-xs font-bold">₹</span>
                    <input
                      type="number"
                      min="0"
                      step="any"
                      value={cartageAmount}
                      onChange={(e) => setCartageAmount(e.target.value)}
                      placeholder="0.00"
                      className="w-full pl-7 pr-3 py-2 bg-background border border-border rounded-xl text-xs font-mono font-bold text-foreground focus:outline-hidden"
                    />
                  </div>
                  <p className="text-[11px] text-muted-foreground mt-1">
                    Added to quotation grand total as freight/delivery charges.
                  </p>
                </div>
              </div>
            </div>

            {/* Terms & Notes Card */}
            <div className="bg-card border border-border rounded-2xl p-5 shadow-xs space-y-4">
              <h2 className="text-sm font-bold text-foreground">Commercial Terms &amp; Customer Notes</h2>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <div>
                  <label className="block text-xs font-medium text-muted-foreground mb-1">Customer Notes</label>
                  <textarea
                    rows={4}
                    value={customerNotes}
                    onChange={(e) => setCustomerNotes(e.target.value)}
                    placeholder="Notes visible on quotation (e.g. Thanks for your inquiry!)..."
                    className="w-full px-3 py-2 bg-background border border-border rounded-xl text-xs text-foreground focus:outline-hidden resize-none"
                  />
                </div>

                <div>
                  <label className="block text-xs font-medium text-muted-foreground mb-1">Terms &amp; Conditions</label>
                  <textarea
                    rows={4}
                    value={terms}
                    onChange={(e) => setTerms(e.target.value)}
                    className="w-full px-3 py-2 bg-background border border-border rounded-xl text-xs text-foreground focus:outline-hidden resize-none"
                  />
                </div>
              </div>
            </div>
          </div>

          {/* Right Sidebar (Summary, Date, Actions) */}
          <div className="space-y-6">
            {/* Document Meta Card */}
            <div className="bg-card border border-border rounded-2xl p-5 shadow-xs space-y-4">
              <h2 className="text-sm font-bold text-foreground">Document Details</h2>

              <div className="space-y-3">
                {/* Number */}
                <div>
                  <div className="flex items-center justify-between mb-1">
                    <label className="text-xs font-medium text-muted-foreground">Document Number</label>
                    <button
                      type="button"
                      onClick={() => setEnableManualNumber(!enableManualNumber)}
                      className="text-[10px] text-primary hover:underline cursor-pointer"
                    >
                      {enableManualNumber ? 'Auto Sequence' : 'Custom #'}
                    </button>
                  </div>
                  <input
                    type="text"
                    disabled={!enableManualNumber}
                    value={enableManualNumber ? docNumber : autoNumber}
                    onChange={(e) => setDocNumber(e.target.value)}
                    placeholder="Auto-generated..."
                    className="w-full px-3 py-2 bg-background border border-border rounded-xl text-xs font-mono font-bold text-foreground focus:outline-hidden disabled:opacity-75"
                  />
                </div>

                {/* Date */}
                <div>
                  <label className="block text-xs font-medium text-muted-foreground mb-1">
                    Document Date <span className="text-rose-500">*</span>
                  </label>
                  <input
                    type="date"
                    value={date}
                    onChange={(e) => setDate(e.target.value)}
                    className="w-full px-3 py-2 bg-background border border-border rounded-xl text-xs font-mono text-foreground focus:outline-hidden"
                  />
                </div>

                {/* Valid Until */}
                <div>
                  <label className="block text-xs font-medium text-muted-foreground mb-1">Valid Until (Expiry)</label>
                  <input
                    type="date"
                    value={validUntil}
                    onChange={(e) => setValidUntil(e.target.value)}
                    className="w-full px-3 py-2 bg-background border border-border rounded-xl text-xs font-mono text-foreground focus:outline-hidden"
                  />
                </div>

                {/* Freight / Cartage */}
                <div>
                  <label className="block text-xs font-medium text-muted-foreground mb-1">Cartage / Freight Outward (₹)</label>
                  <input
                    type="number"
                    min="0"
                    step="any"
                    value={cartageAmount}
                    onChange={(e) => setCartageAmount(e.target.value)}
                    placeholder="0.00"
                    className="w-full px-3 py-2 bg-background border border-border rounded-xl text-xs font-mono text-foreground focus:outline-hidden"
                  />
                </div>
              </div>
            </div>

            {/* Financial Summary Card */}
            <div className="bg-card border border-border rounded-2xl p-5 shadow-xs space-y-3 font-mono text-xs">
              <h2 className="text-sm font-bold font-sans text-foreground">Summary &amp; Taxes</h2>

              <div className="space-y-2 divide-y divide-border/40">
                <div className="flex justify-between pt-1">
                  <span className="text-muted-foreground font-sans">Taxable Subtotal:</span>
                  <span className="font-semibold text-foreground">
                    ₹{totals.taxableTotal.toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                  </span>
                </div>

                {isInterState ? (
                  <div className="flex justify-between pt-2">
                    <span className="text-muted-foreground font-sans">IGST:</span>
                    <span className="font-semibold text-blue-600 dark:text-blue-400">
                      ₹{totals.igstTotal.toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                    </span>
                  </div>
                ) : (
                  <>
                    <div className="flex justify-between pt-2">
                      <span className="text-muted-foreground font-sans">CGST:</span>
                      <span className="font-semibold text-emerald-600 dark:text-emerald-400">
                        ₹{totals.cgstTotal.toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                      </span>
                    </div>
                    <div className="flex justify-between pt-2">
                      <span className="text-muted-foreground font-sans">SGST:</span>
                      <span className="font-semibold text-emerald-600 dark:text-emerald-400">
                        ₹{totals.sgstTotal.toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                      </span>
                    </div>
                  </>
                )}

                <div className="flex justify-between items-center pt-2">
                  <span className="text-muted-foreground font-sans flex items-center gap-1.5">
                    <Truck className="w-3.5 h-3.5 text-muted-foreground" />
                    <span>Cartage / Freight:</span>
                  </span>
                  <span className={`font-semibold ${totals.cartage > 0 ? 'text-foreground' : 'text-muted-foreground'}`}>
                    {totals.cartage > 0 ? `+₹${totals.cartage.toLocaleString('en-IN', { minimumFractionDigits: 2 })}` : '₹0.00'}
                  </span>
                </div>

                {totals.roundOff !== 0 && (
                  <div className="flex justify-between pt-2 text-muted-foreground">
                    <span className="font-sans">Round Off:</span>
                    <span>₹{totals.roundOff.toFixed(2)}</span>
                  </div>
                )}

                <div className="flex justify-between pt-3 text-base font-black text-foreground">
                  <span className="font-sans">Total Quote:</span>
                  <span className="text-primary">
                    ₹{totals.grandTotal.toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                  </span>
                </div>
              </div>
            </div>

            {/* Action Buttons */}
            <div className="space-y-2.5">
              {/* 1-Click Convert Directly */}
              <button
                type="button"
                onClick={() => handleSave(true)}
                disabled={saving}
                className="w-full py-3 bg-emerald-600 hover:bg-emerald-700 text-white rounded-xl text-xs font-bold transition-all shadow-md flex items-center justify-center gap-2 cursor-pointer disabled:opacity-50"
              >
                {saving ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : (
                  <Sparkles className="w-4 h-4 text-amber-300" />
                )}
                <span>
                  {isEditing ? 'Update & Convert to GST Invoice' : 'Save & Convert to GST Invoice'}
                </span>
              </button>

              {/* Save as Proforma / Quote */}
              <button
                type="button"
                onClick={() => handleSave(false)}
                disabled={saving}
                className="w-full py-2.5 bg-primary hover:bg-primary/90 text-primary-foreground rounded-xl text-xs font-bold transition-colors shadow-xs flex items-center justify-center gap-2 cursor-pointer disabled:opacity-50"
              >
                {saving ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : (
                  <CheckCircle2 className="w-4 h-4" />
                )}
                <span>
                  {isEditing ? 'Update ' : 'Save '}
                  {proformaType === 'PROFORMA' ? 'Proforma Invoice' : 'Quotation'}
                </span>
              </button>

              <Link
                href="/sales/proforma"
                className="w-full py-2 bg-card hover:bg-muted/70 text-muted-foreground hover:text-foreground border border-border rounded-xl text-xs font-semibold transition-colors flex items-center justify-center cursor-pointer"
              >
                Cancel
              </Link>
            </div>
          </div>
        </div>
      </div>
    </DashboardLayout>
  );
}

export default function NewProformaQuotationPage() {
  return (
    <Suspense
      fallback={
        <DashboardLayout>
          <div className="flex items-center justify-center min-h-[60vh]">
            <div className="flex flex-col items-center gap-3">
              <div className="w-8 h-8 border-3 border-primary border-t-transparent rounded-full animate-spin"></div>
              <p className="text-sm text-muted-foreground font-medium">Loading form...</p>
            </div>
          </div>
        </DashboardLayout>
      }
    >
      <NewProformaQuotationForm />
    </Suspense>
  );
}
