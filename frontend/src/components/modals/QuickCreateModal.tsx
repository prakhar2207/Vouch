"use client";
import { API_BASE_URL } from '@/utils/api';
import React, { useState, useEffect, useRef } from "react";
import axios from "axios";
import { useShortcuts } from "@/context/ShortcutContext";
import { getAccessToken } from "@/utils/auth";
import StateSelect from "@/components/StateSelect";
import { Sparkles, Loader2 } from "lucide-react";
import { gstApi } from "@/lib/api/gst";
import { FieldError, getFieldBorderClass } from "@/components/ui/FieldError";
import { getStateByCode } from "@/utils/gstStates";
import {
  FORM_MAX_LENGTHS,
  getFirstValidationError,
  sanitizeDigitsInput,
  sanitizeGstinInput,
  validateGSTIN,
  validateHSN,
  validateNumberRange,
  validateStateCode,
  validateTextField,
} from "@/lib/validation/form-validators";

export default function QuickCreateModal() {
  const { isAltCOpen, setIsAltCOpen, altCEntityType, notifyAltCCreated } = useShortcuts();

  const [activeTab, setActiveTab] = useState<"LEDGER" | "PRODUCT">("LEDGER");
  const [companyId, setCompanyId] = useState("");
  const [saving, setSaving] = useState(false);
  const [fetchingGst, setFetchingGst] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Ledger Form
  const [ledgerName, setLedgerName] = useState("");
  const [ledgerGroup, setLedgerGroup] = useState("Sundry Debtors");
  const [ledgerType, setLedgerType] = useState("CUSTOMER");
  const [gstin, setGstin] = useState("");
  const [stateCode, setStateCode] = useState("09");
  const [fieldErrors, setFieldErrors] = useState<Record<string, string | undefined>>({});

  const handleLookupGst = async () => {
    const targetGstin = sanitizeGstinInput(gstin);
    const gstErr = validateGSTIN(targetGstin, { required: true, stateCode });
    if (gstErr) {
      setFieldErrors((prev) => ({ ...prev, gstin: gstErr }));
      setError(gstErr);
      return;
    }
    setFetchingGst(true);
    setError(null);
    try {
      const res = await gstApi.lookupGSTIN(targetGstin, companyId);
      if (res.success) {
        if (!ledgerName || ledgerName.trim() === '') {
          setLedgerName(res.trade_name || res.legal_name);
        }
        if (res.state_code) {
          setStateCode(res.state_code);
        }
      } else {
        setError(res.error || "Could not fetch GST details");
      }
    } catch (err: any) {
      setError(err.response?.data?.error || err.message || "Failed to lookup GSTIN");
    } finally {
      setFetchingGst(false);
    }
  };

  // Product Form
  const [productName, setProductName] = useState("");
  const [sku, setSku] = useState("");
  const [hsnCode, setHsnCode] = useState("");
  const [gstRate, setGstRate] = useState(18);
  const [unit, setUnit] = useState("PCS");
  const [price, setPrice] = useState(0);

  const firstInputRef = useRef<HTMLInputElement>(null);
  const productInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (isAltCOpen) {
      setActiveTab(altCEntityType);
      setError(null);
      fetchCompany();
      setTimeout(() => {
        if (altCEntityType === "PRODUCT") {
          productInputRef.current?.focus();
        } else {
          firstInputRef.current?.focus();
        }
      }, 60);
    }
  }, [isAltCOpen, altCEntityType]);

  useEffect(() => {
    if (isAltCOpen) {
      setTimeout(() => {
        if (activeTab === "PRODUCT") {
          productInputRef.current?.focus();
        } else {
          firstInputRef.current?.focus();
        }
      }, 60);
    }
  }, [activeTab]);

  const fetchCompany = async () => {
    try {
      const resolvedCid = typeof window !== 'undefined' ? localStorage.getItem('vouch_active_company_id') : null;
      if (resolvedCid) {
        setCompanyId(resolvedCid);
        return;
      }
      const token = getAccessToken();
      const headers = { Authorization: `Bearer ${token}` };
      const compRes = await axios.get(`${API_BASE_URL}/api/v1/companies/`, { headers });
      const compList = Array.isArray(compRes.data) ? compRes.data : (compRes.data?.data || []);
      const cid = compList[0]?.id;
      if (cid) setCompanyId(cid);
    } catch (e) {
      console.error(e);
    }
  };

  if (!isAltCOpen) return null;

  const handleSaveLedger = async (e: React.FormEvent) => {
    e.preventDefault();
    const errs: Record<string, string | undefined> = {
      ledgerName: validateTextField(ledgerName, "Ledger / Party name", { required: true, maxLength: FORM_MAX_LENGTHS.name }),
      gstin: validateGSTIN(gstin, { stateCode }),
      stateCode: validateStateCode(stateCode),
    };
    const firstErr = getFirstValidationError(errs);
    if (firstErr) {
      setFieldErrors(errs);
      setError(firstErr);
      return;
    }
    if (!companyId) {
      setError("Company workspace is not selected.");
      return;
    }
    setFieldErrors({});

    setSaving(true);
    setError(null);
    try {
      const token = getAccessToken();
      const headers = { Authorization: `Bearer ${token}` };

      const payload = {
        name: ledgerName.trim(),
        group_name: ledgerGroup,
        ledger_type: ledgerType,
        gstin: gstin.trim().toUpperCase(),
        state_code: stateCode,
      };

      const res = await axios.post(`${API_BASE_URL}/api/v1/ledgers/${companyId}/`, payload, { headers });
      const created = res.data.data;
      notifyAltCCreated(created);
      setIsAltCOpen(false);

      // Reset form
      setLedgerName("");
      setGstin("");
    } catch (err: any) {
      setError(err.response?.data?.error || err.message || "Failed to create ledger.");
    } finally {
      setSaving(false);
    }
  };

  const handleSaveProduct = async (e: React.FormEvent) => {
    e.preventDefault();
    const errs: Record<string, string | undefined> = {
      productName: validateTextField(productName, "Product / Item name", { required: true, maxLength: FORM_MAX_LENGTHS.name }),
      hsnCode: validateHSN(hsnCode),
      unit: validateTextField(unit, "Unit of measurement", { required: true, maxLength: 20 }),
      price: validateNumberRange(price, "Standard rate", { min: 0 }),
    };
    const firstErr = getFirstValidationError(errs);
    if (firstErr) {
      setFieldErrors(errs);
      setError(firstErr);
      return;
    }
    if (!companyId) {
      setError("Company workspace is not selected.");
      return;
    }
    setFieldErrors({});

    setSaving(true);
    setError(null);
    try {
      const token = getAccessToken();
      const headers = { Authorization: `Bearer ${token}` };

      const payload = {
        name: productName.trim(),
        sku: sku.trim() || productName.trim().toUpperCase().slice(0, 4) + "-" + Math.floor(Math.random() * 1000),
        hsn_code: hsnCode.trim(),
        gst_rate: Number(gstRate),
        unit: unit.trim().toUpperCase(),
        selling_price: Number(price),
        purchase_price: Number(price),
      };

      const res = await axios.post(`${API_BASE_URL}/api/v1/inventory/products/${companyId}/`, payload, { headers });
      const created = res.data.data;
      notifyAltCCreated(created);
      setIsAltCOpen(false);

      // Reset form
      setProductName("");
      setSku("");
      setHsnCode("");
    } catch (err: any) {
      setError(err.response?.data?.error || err.message || "Failed to create product.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm animate-in fade-in duration-150 p-4">
      <div className="w-full max-w-lg bg-card border border-border/80 rounded-2xl shadow-2xl overflow-hidden text-foreground space-y-5 p-6 animate-in zoom-in-95 duration-200">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-border/60 pb-3">
          <div className="flex items-center gap-2.5">
            <span className="px-2 py-0.5 bg-purple-500/10 text-purple-600 dark:text-purple-400 border border-purple-500/25 rounded text-xs font-mono font-bold">
              Alt + C
            </span>
            <h3 className="text-lg font-bold text-foreground">Create Master on the Fly</h3>
          </div>
          <button 
            onClick={() => setIsAltCOpen(false)} 
            className="text-muted-foreground hover:text-foreground p-1 rounded-lg hover:bg-muted/70 transition-colors font-bold text-sm cursor-pointer"
          >
            ✕
          </button>
        </div>

        {/* Tab Switcher */}
        <div className="flex bg-muted/50 p-1 rounded-xl border border-border/60">
          <button
            onClick={() => { setActiveTab("LEDGER"); setFieldErrors({}); setError(null); }}
            type="button"
            className={`flex-1 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer ${
              activeTab === "LEDGER" ? "bg-primary text-primary-foreground shadow-xs" : "text-muted-foreground hover:text-foreground"
            }`}
          >
            Party / Ledger Master
          </button>
          <button
            onClick={() => { setActiveTab("PRODUCT"); setFieldErrors({}); setError(null); }}
            type="button"
            className={`flex-1 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer ${
              activeTab === "PRODUCT" ? "bg-primary text-primary-foreground shadow-xs" : "text-muted-foreground hover:text-foreground"
            }`}
          >
            Product / Item Master
          </button>
        </div>

        {error && (
          <div className="p-3 bg-red-500/10 border border-red-500/30 rounded-xl text-red-500 dark:text-red-400 text-xs font-medium">
            {error}
          </div>
        )}

        {/* Ledger Form */}
        {activeTab === "LEDGER" && (
          <form onSubmit={handleSaveLedger} noValidate className="space-y-4">
            <div>
              <label className="block text-xs font-semibold text-muted-foreground uppercase mb-1">Ledger / Party Name *</label>
              <input
                ref={firstInputRef}
                type="text"
                maxLength={FORM_MAX_LENGTHS.name}
                value={ledgerName}
                onChange={(e) => {
                  const val = e.target.value;
                  setLedgerName(val);
                  if (fieldErrors.ledgerName) setFieldErrors((p) => ({ ...p, ledgerName: validateTextField(val, "Ledger / Party name", { required: true, maxLength: FORM_MAX_LENGTHS.name }) }));
                }}
                placeholder="e.g. Shyam Traders"
                required
                aria-invalid={Boolean(fieldErrors.ledgerName)}
                className={`w-full bg-background border ${getFieldBorderClass(fieldErrors.ledgerName)} text-foreground p-2.5 rounded-xl text-sm font-semibold outline-none focus:ring-2 focus:ring-blue-500/20 focus:border-blue-500 transition-all`}
              />
              <FieldError message={fieldErrors.ledgerName} />
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-semibold text-muted-foreground uppercase mb-1">Account Group</label>
                <select
                  value={ledgerGroup}
                  onChange={(e) => {
                    setLedgerGroup(e.target.value);
                    if (e.target.value === "Sundry Debtors") setLedgerType("CUSTOMER");
                    else if (e.target.value === "Sundry Creditors") setLedgerType("SUPPLIER");
                    else if (e.target.value === "Direct Expenses" || e.target.value === "Indirect Expenses") setLedgerType("EXPENSE");
                    else setLedgerType("GENERAL");
                  }}
                  className="w-full bg-background border border-border text-foreground p-2.5 rounded-xl text-sm outline-none focus:ring-2 focus:ring-blue-500/20 focus:border-blue-500 font-medium transition-all cursor-pointer"
                >
                  <option value="Sundry Debtors" className="bg-card text-foreground">Sundry Debtors (Customer)</option>
                  <option value="Sundry Creditors" className="bg-card text-foreground">Sundry Creditors (Supplier)</option>
                  <option value="Direct Expenses" className="bg-card text-foreground">Direct Expenses (Cartage Inward / Freight In)</option>
                  <option value="Indirect Expenses" className="bg-card text-foreground">Indirect Expenses (Cartage Outward / Freight Out)</option>
                  <option value="Bank Accounts" className="bg-card text-foreground">Bank Accounts</option>
                  <option value="Cash-in-Hand" className="bg-card text-foreground">Cash-in-Hand</option>
                  <option value="Sales Accounts" className="bg-card text-foreground">Sales Accounts</option>
                  <option value="Purchase Accounts" className="bg-card text-foreground">Purchase Accounts</option>
                  <option value="Duties & Taxes" className="bg-card text-foreground">Duties & Taxes</option>
                </select>
              </div>

              <div>
                <div className="flex items-center justify-between mb-1">
                  <label className="block text-xs font-semibold text-muted-foreground uppercase">GSTIN (Optional)</label>
                  {gstin.length === 15 && (
                    <button
                      type="button"
                      onClick={handleLookupGst}
                      disabled={fetchingGst}
                      className="text-[11px] text-blue-600 dark:text-blue-400 hover:underline font-semibold flex items-center gap-1 cursor-pointer"
                    >
                      {fetchingGst ? <Loader2 className="w-3 h-3 animate-spin" /> : <Sparkles className="w-3 h-3" />}
                      Fetch GST
                    </button>
                  )}
                </div>
                <div className="relative flex items-center">
                  <input
                    type="text"
                    maxLength={FORM_MAX_LENGTHS.gstin}
                    value={gstin}
                    onChange={(e) => {
                      const val = sanitizeGstinInput(e.target.value);
                      setGstin(val);
                      if (val.length >= 2 && getStateByCode(val.slice(0, 2))) {
                        setStateCode(val.slice(0, 2));
                      }
                      if (fieldErrors.gstin) setFieldErrors((p) => ({ ...p, gstin: validateGSTIN(val, { stateCode }) }));
                    }}
                    placeholder="e.g. 09AADCB2230M1Z7"
                    aria-invalid={Boolean(fieldErrors.gstin)}
                    className={`w-full bg-background border ${getFieldBorderClass(fieldErrors.gstin)} text-foreground p-2.5 pr-16 rounded-xl text-sm font-mono uppercase outline-none focus:ring-2 focus:ring-blue-500/20 focus:border-blue-500 transition-all`}
                  />
                  {gstin.length === 15 && !fetchingGst && (
                    <button
                      type="button"
                      onClick={handleLookupGst}
                      className="absolute right-2 px-2.5 py-1 bg-blue-600 hover:bg-blue-500 text-white rounded-lg text-xs font-semibold shadow-xs cursor-pointer"
                    >
                      Fetch
                    </button>
                  )}
                </div>
                <FieldError message={fieldErrors.gstin} />
              </div>
            </div>

            <div>
              <StateSelect
                value={stateCode}
                onChange={(code) => {
                  setStateCode(code);
                  setFieldErrors((p) => ({
                    ...p,
                    stateCode: validateStateCode(code),
                    gstin: validateGSTIN(gstin, { stateCode: code }),
                  }));
                }}
                label="State Code / Place of Supply"
              />
              <FieldError message={fieldErrors.stateCode} />
            </div>

            <div className="flex items-center justify-end gap-3 pt-2">
              <button
                type="button"
                onClick={() => setIsAltCOpen(false)}
                className="px-4 py-2 bg-muted hover:bg-muted/80 text-foreground border border-border/60 rounded-xl text-xs font-semibold transition-colors cursor-pointer"
              >
                Cancel (Esc)
              </button>
              <button
                type="submit"
                disabled={saving}
                className="px-5 py-2 bg-blue-600 hover:bg-blue-500 text-white rounded-xl text-xs font-bold shadow-md shadow-blue-600/20 transition-all cursor-pointer disabled:opacity-50"
              >
                {saving ? "Creating..." : "Save & Auto-Select (Ctrl+A)"}
              </button>
            </div>
          </form>
        )}

        {/* Product Form */}
        {activeTab === "PRODUCT" && (
          <form onSubmit={handleSaveProduct} noValidate className="space-y-4">
            <div>
              <label className="block text-xs font-semibold text-muted-foreground uppercase mb-1">Product / Item Name *</label>
              <input
                ref={productInputRef}
                type="text"
                maxLength={FORM_MAX_LENGTHS.name}
                value={productName}
                onChange={(e) => {
                  const val = e.target.value;
                  setProductName(val);
                  if (fieldErrors.productName) setFieldErrors((p) => ({ ...p, productName: validateTextField(val, "Product / Item name", { required: true, maxLength: FORM_MAX_LENGTHS.name }) }));
                }}
                placeholder="e.g. Precision Industrial Bearing"
                required
                aria-invalid={Boolean(fieldErrors.productName)}
                className={`w-full bg-background border ${getFieldBorderClass(fieldErrors.productName)} text-foreground p-2.5 rounded-xl text-sm font-semibold outline-none focus:ring-2 focus:ring-blue-500/20 focus:border-blue-500 transition-all`}
              />
              <FieldError message={fieldErrors.productName} />
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-semibold text-muted-foreground uppercase mb-1">HSN / SAC Code</label>
                <input
                  type="text"
                  inputMode="numeric"
                  maxLength={FORM_MAX_LENGTHS.hsn}
                  value={hsnCode}
                  onChange={(e) => {
                    const val = sanitizeDigitsInput(e.target.value, FORM_MAX_LENGTHS.hsn);
                    setHsnCode(val);
                    if (fieldErrors.hsnCode) setFieldErrors((p) => ({ ...p, hsnCode: validateHSN(val) }));
                  }}
                  placeholder="e.g. 84821010"
                  aria-invalid={Boolean(fieldErrors.hsnCode)}
                  className={`w-full bg-background border ${getFieldBorderClass(fieldErrors.hsnCode)} text-foreground p-2.5 rounded-xl text-sm font-mono outline-none focus:ring-2 focus:ring-blue-500/20 focus:border-blue-500 transition-all`}
                />
                <FieldError message={fieldErrors.hsnCode} />
              </div>

              <div>
                <label className="block text-xs font-semibold text-muted-foreground uppercase mb-1">GST Rate (%)</label>
                <select
                  value={gstRate}
                  onChange={(e) => setGstRate(Number(e.target.value))}
                  className="w-full bg-background border border-border text-foreground p-2.5 rounded-xl text-sm outline-none focus:ring-2 focus:ring-blue-500/20 focus:border-blue-500 font-medium transition-all cursor-pointer"
                >
                  <option value={0} className="bg-card text-foreground">0%</option>
                  <option value={5} className="bg-card text-foreground">5%</option>
                  <option value={12} className="bg-card text-foreground">12%</option>
                  <option value={18} className="bg-card text-foreground">18%</option>
                  <option value={28} className="bg-card text-foreground">28%</option>
                </select>
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-semibold text-muted-foreground uppercase mb-1">Unit of Measurement</label>
                <input
                  type="text"
                  value={unit}
                  onChange={(e) => setUnit(e.target.value.toUpperCase())}
                  placeholder="PCS, KG, NOS"
                  className="w-full bg-background border border-border text-foreground p-2.5 rounded-xl text-sm font-mono outline-none focus:ring-2 focus:ring-blue-500/20 focus:border-blue-500 transition-all"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold text-muted-foreground uppercase mb-1">Standard Rate (₹)</label>
                <input
                  type="number"
                  min="0"
                  step="0.01"
                  value={price}
                  onChange={(e) => {
                    const num = Number(e.target.value);
                    setPrice(num);
                    if (fieldErrors.price) setFieldErrors((p) => ({ ...p, price: validateNumberRange(e.target.value, "Standard rate", { min: 0 }) }));
                  }}
                  placeholder="0.00"
                  aria-invalid={Boolean(fieldErrors.price)}
                  className={`w-full bg-background border ${getFieldBorderClass(fieldErrors.price)} text-foreground p-2.5 rounded-xl text-sm font-mono outline-none focus:ring-2 focus:ring-blue-500/20 focus:border-blue-500 transition-all`}
                />
                <FieldError message={fieldErrors.price} />
              </div>
            </div>

            <div className="flex items-center justify-end gap-3 pt-2">
              <button
                type="button"
                onClick={() => setIsAltCOpen(false)}
                className="px-4 py-2 bg-muted hover:bg-muted/80 text-foreground border border-border/60 rounded-xl text-xs font-semibold transition-colors cursor-pointer"
              >
                Cancel (Esc)
              </button>
              <button
                type="submit"
                disabled={saving}
                className="px-5 py-2 bg-blue-600 hover:bg-blue-500 text-white rounded-xl text-xs font-bold shadow-md shadow-blue-600/20 transition-all cursor-pointer disabled:opacity-50"
              >
                {saving ? "Creating..." : "Save & Auto-Select (Ctrl+A)"}
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}
