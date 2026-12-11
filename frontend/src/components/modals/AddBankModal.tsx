"use client";
import React, { useState } from "react";
import axios from "axios";
import { API_BASE_URL } from "@/utils/api";
import { getAccessToken } from "@/utils/auth";
import { useToast } from "@/context/ToastContext";
import { X, Landmark, Check } from "lucide-react";
import { FieldError, getFieldBorderClass } from "@/components/ui/FieldError";
import {
  FORM_MAX_LENGTHS,
  getFirstValidationError,
  sanitizeDigitsInput,
  sanitizeIfscInput,
  validateBankAccountNumber,
  validateIFSC,
  validateNumberRange,
  validateTextField,
  validateUPI,
} from "@/lib/validation/form-validators";

interface AddBankModalProps {
  isOpen: boolean;
  onClose: () => void;
  companyId: string;
  onSuccess: (newLedger: any) => void;
}

export default function AddBankModal({
  isOpen,
  onClose,
  companyId,
  onSuccess,
}: AddBankModalProps) {
  const { toast } = useToast();
  const [saving, setSaving] = useState(false);

  const [bankName, setBankName] = useState("");
  const [accountNumber, setAccountNumber] = useState("");
  const [ifscCode, setIfscCode] = useState("");
  const [upiId, setUpiId] = useState("");
  const [openingBalance, setOpeningBalance] = useState("");
  const [setAsDefault, setSetAsDefault] = useState(true);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string | undefined>>({});

  if (!isOpen) return null;

  const validateBankForm = () => ({
    bankName: validateTextField(bankName, "Bank / Account name", { required: true, maxLength: FORM_MAX_LENGTHS.name }),
    accountNumber: validateBankAccountNumber(accountNumber),
    ifscCode: validateIFSC(ifscCode),
    upiId: validateUPI(upiId),
    openingBalance: validateNumberRange(openingBalance, "Opening balance", { min: 0 }),
  });

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const errs = validateBankForm();
    const firstErr = getFirstValidationError(errs);
    if (firstErr) {
      setFieldErrors(errs);
      toast.warning("Invalid bank details", firstErr);
      return;
    }
    if (!companyId) {
      toast.error("Company information missing.");
      return;
    }
    setFieldErrors({});

    setSaving(true);
    try {
      const token = getAccessToken();
      const headers = { Authorization: `Bearer ${token}` };

      // Compile helpful name if account number is provided (e.g., "HDFC Bank (A/c ...1234)")
      let ledgerDisplayName = bankName.trim();
      if (accountNumber.trim() && !ledgerDisplayName.includes(accountNumber.trim().slice(-4))) {
        ledgerDisplayName += ` (A/c ...${accountNumber.trim().slice(-4)})`;
      }

      const payload = {
        name: ledgerDisplayName,
        bank_name: bankName.trim(),
        bank_account_number: accountNumber.trim(),
        bank_ifsc: ifscCode.trim().toUpperCase(),
        upi_id: upiId.trim(),
        group_name: "Bank Accounts",
        ledger_type: "BANK",
        opening_balance: parseFloat(openingBalance || "0") || 0,
        opening_balance_type: "DEBIT",
        set_as_company_default: setAsDefault,
      };

      const res = await axios.post(`${API_BASE_URL}/api/v1/ledgers/${companyId}/`, payload, { headers });

      if (res.data.success) {
        toast.success(`Bank Account '${ledgerDisplayName}' created successfully!`);
        onSuccess(res.data.data);
        handleClose();
      } else {
        toast.error("Failed to create bank ledger", res.data.error);
      }
    } catch (err: any) {
      toast.error("Error creating bank ledger", err.response?.data?.error || err.message);
    } finally {
      setSaving(false);
    }
  };

  const handleClose = () => {
    setBankName("");
    setAccountNumber("");
    setIfscCode("");
    setUpiId("");
    setOpeningBalance("");
    setSetAsDefault(true);
    setFieldErrors({});
    onClose();
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/70 backdrop-blur-sm animate-in fade-in duration-150">
      <div className="bg-card border border-border w-full max-w-md rounded-2xl shadow-2xl overflow-hidden animate-in zoom-in-95 duration-150">
        
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-border bg-muted/30">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-blue-500/10 text-blue-400 flex items-center justify-center">
              <Landmark className="w-4 h-4" />
            </div>
            <div>
              <h3 className="font-bold text-foreground text-base">Add New Bank Account</h3>
              <p className="text-xs text-muted-foreground">Creates a Bank Account ledger in Chart of Accounts</p>
            </div>
          </div>
          <button
            type="button"
            onClick={handleClose}
            className="p-1 rounded-lg text-muted-foreground hover:text-foreground hover:bg-muted transition-colors cursor-pointer"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Form */}
        <form onSubmit={handleSubmit} noValidate className="p-6 space-y-4">
          <div>
            <label className="block text-xs font-semibold uppercase tracking-wider text-muted-foreground mb-1.5">
              Bank / Account Name *
            </label>
            <input
              type="text"
              required
              autoFocus
              maxLength={FORM_MAX_LENGTHS.name}
              value={bankName}
              onChange={(e) => {
                const v = e.target.value;
                setBankName(v);
                if (fieldErrors.bankName) setFieldErrors((p) => ({ ...p, bankName: validateTextField(v, "Bank / Account name", { required: true, maxLength: FORM_MAX_LENGTHS.name }) }));
              }}
              onBlur={() => setFieldErrors((p) => ({ ...p, bankName: validateTextField(bankName, "Bank / Account name", { required: true, maxLength: FORM_MAX_LENGTHS.name }) }))}
              aria-invalid={Boolean(fieldErrors.bankName)}
              placeholder="e.g. HDFC Bank Current A/c, State Bank of India"
              className={`w-full bg-muted/50 border ${getFieldBorderClass(fieldErrors.bankName)} text-foreground px-3.5 py-2.5 rounded-lg text-sm focus:ring-2 focus:ring-blue-500 outline-none transition-all`}
            />
            <FieldError message={fieldErrors.bankName} />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-semibold uppercase tracking-wider text-muted-foreground mb-1.5">
                Account Number
              </label>
              <input
                type="text"
                inputMode="numeric"
                maxLength={FORM_MAX_LENGTHS.bankAccount}
                value={accountNumber}
                onChange={(e) => {
                  const v = sanitizeDigitsInput(e.target.value, FORM_MAX_LENGTHS.bankAccount);
                  setAccountNumber(v);
                  if (fieldErrors.accountNumber) setFieldErrors((p) => ({ ...p, accountNumber: validateBankAccountNumber(v) }));
                }}
                onBlur={() => setFieldErrors((p) => ({ ...p, accountNumber: validateBankAccountNumber(accountNumber) }))}
                aria-invalid={Boolean(fieldErrors.accountNumber)}
                placeholder="e.g. 50200012345678"
                className={`w-full bg-muted/50 border ${getFieldBorderClass(fieldErrors.accountNumber)} text-foreground px-3 py-2 rounded-lg text-sm font-mono focus:ring-2 focus:ring-blue-500 outline-none transition-all`}
              />
              <FieldError message={fieldErrors.accountNumber} />
            </div>

            <div>
              <label className="block text-xs font-semibold uppercase tracking-wider text-muted-foreground mb-1.5">
                IFSC Code
              </label>
              <input
                type="text"
                maxLength={FORM_MAX_LENGTHS.ifsc}
                value={ifscCode}
                onChange={(e) => {
                  const v = sanitizeIfscInput(e.target.value);
                  setIfscCode(v);
                  if (fieldErrors.ifscCode) setFieldErrors((p) => ({ ...p, ifscCode: validateIFSC(v) }));
                }}
                onBlur={() => setFieldErrors((p) => ({ ...p, ifscCode: validateIFSC(ifscCode) }))}
                aria-invalid={Boolean(fieldErrors.ifscCode)}
                placeholder="e.g. HDFC0001234"
                className={`w-full bg-muted/50 border ${getFieldBorderClass(fieldErrors.ifscCode)} text-foreground px-3 py-2 rounded-lg text-sm font-mono uppercase focus:ring-2 focus:ring-blue-500 outline-none transition-all`}
              />
              <FieldError message={fieldErrors.ifscCode} />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-semibold uppercase tracking-wider text-muted-foreground mb-1.5">
                UPI ID / VPA (Optional)
              </label>
              <input
                type="text"
                maxLength={FORM_MAX_LENGTHS.upiId}
                value={upiId}
                onChange={(e) => {
                  const v = e.target.value;
                  setUpiId(v);
                  if (fieldErrors.upiId) setFieldErrors((p) => ({ ...p, upiId: validateUPI(v) }));
                }}
                onBlur={() => setFieldErrors((p) => ({ ...p, upiId: validateUPI(upiId) }))}
                aria-invalid={Boolean(fieldErrors.upiId)}
                placeholder="e.g. business@okhdfcbank"
                className={`w-full bg-muted/50 border ${getFieldBorderClass(fieldErrors.upiId)} text-foreground px-3 py-2 rounded-lg text-sm font-mono focus:ring-2 focus:ring-blue-500 outline-none transition-all`}
              />
              <FieldError message={fieldErrors.upiId} />
            </div>
            <div>
              <label className="block text-xs font-semibold uppercase tracking-wider text-muted-foreground mb-1.5">
                Opening Balance (₹)
              </label>
              <input
                type="number"
                min="0"
                step="0.01"
                value={openingBalance}
                onChange={(e) => {
                  const v = e.target.value;
                  setOpeningBalance(v);
                  if (fieldErrors.openingBalance) setFieldErrors((p) => ({ ...p, openingBalance: validateNumberRange(v, "Opening balance", { min: 0 }) }));
                }}
                onBlur={() => setFieldErrors((p) => ({ ...p, openingBalance: validateNumberRange(openingBalance, "Opening balance", { min: 0 }) }))}
                aria-invalid={Boolean(fieldErrors.openingBalance)}
                placeholder="0.00"
                className={`w-full bg-muted/50 border ${getFieldBorderClass(fieldErrors.openingBalance)} text-foreground px-3 py-2 rounded-lg text-sm font-mono tabular-nums focus:ring-2 focus:ring-blue-500 outline-none transition-all`}
              />
              <FieldError message={fieldErrors.openingBalance} />
            </div>
          </div>

          <label className="flex items-start gap-2.5 p-3 rounded-xl bg-blue-500/5 border border-blue-500/20 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={setAsDefault}
              onChange={(e) => setSetAsDefault(e.target.checked)}
              className="mt-0.5 rounded border-blue-500 text-blue-600 focus:ring-blue-500"
            />
            <div className="text-xs">
              <span className="font-semibold text-foreground">Print on Invoices & Proformas</span>
              <p className="text-muted-foreground mt-0.5 text-[11px]">
                Sets this as your firm's primary bank account for invoice payment QR codes and customer transfers.
              </p>
            </div>
          </label>

          <div className="flex items-center justify-end gap-3 pt-3 border-t border-border">
            <button
              type="button"
              onClick={handleClose}
              className="px-4 py-2 text-sm rounded-lg text-muted-foreground hover:text-foreground hover:bg-muted transition-colors cursor-pointer"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving || !bankName.trim()}
              className="px-5 py-2 text-sm font-semibold rounded-lg bg-blue-600 hover:bg-blue-700 text-foreground transition-all flex items-center gap-1.5 shadow cursor-pointer disabled:opacity-50"
            >
              {saving ? "Saving..." : (
                <>
                  <Check className="w-4 h-4" />
                  <span>Create Bank Account</span>
                </>
              )}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
