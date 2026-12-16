"use client";

import React, { Suspense, useEffect, useMemo, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import DashboardLayout from "@/components/DashboardLayout";
import { useCompany } from "@/context/CompanyContext";
import { api } from "@/utils/api";
import {
  confirmStatementMapping,
  createStatementReconciliation,
  extractStatementImagesOcr,
  generateInternalStatement,
  ReconciliationType,
  runStatementMatching,
  uploadClientParsedStatement,
  uploadStatementFile,
} from "@/lib/api/statement-reconciliation";
import { parseStatementFileOnClient } from "@/lib/reconciliation/client-statement-parser";
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  FileUp,
  Loader2,
  Play,
  Search,
  Table2,
} from "lucide-react";

interface PartyLedgerOption {
  id: string;
  name: string;
  ledger_type: string;
  gstin?: string;
  pan?: string;
  opening_balance?: string;
  opening_balance_type?: string;
  group_name?: string;
}

function NewStatementReconciliationInner() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { activeCompany } = useCompany();
  const activeCompanyId = activeCompany?.id;

  const initialType = (searchParams.get("type") === "CUSTOMER" ? "CUSTOMER" : "SUPPLIER") as ReconciliationType;
  const [step, setStep] = useState<number>(1);
  const [reconType, setReconType] = useState<ReconciliationType>(initialType);
  const [parties, setParties] = useState<PartyLedgerOption[]>([]);
  const [partyQuery, setPartyQuery] = useState("");
  const [selectedParty, setSelectedParty] = useState<PartyLedgerOption | null>(null);

  const today = new Date().toISOString().slice(0, 10);
  const fyStart = `${new Date().getFullYear()}-04-01`;
  const [periodStart, setPeriodStart] = useState(fyStart <= today ? fyStart : `${new Date().getFullYear() - 1}-04-01`);
  const [periodEnd, setPeriodEnd] = useState(today);
  const [statementDate, setStatementDate] = useState(today);
  const [currency, setCurrency] = useState("INR");
  const [perspectiveMode, setPerspectiveMode] = useState("AUTO_COUNTERPARTY_INVERTED");

  const [reconId, setReconId] = useState<string | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [uploadResult, setUploadResult] = useState<any>(null);
  const [colMapping, setColMapping] = useState<Record<string, number | null>>({});
  const [worksheetName, setWorksheetName] = useState("");
  const [dateFormatHint, setDateFormatHint] = useState("");
  const [extOpening, setExtOpening] = useState("0.00");
  const [extClosing, setExtClosing] = useState("0.00");
  const [saveTemplate, setSaveTemplate] = useState(false);
  const [templateName, setTemplateName] = useState("");
  const [manualMode, setManualMode] = useState(false);
  const [manualRows, setManualRows] = useState([
    { transaction_date: today, external_reference: "", description: "", document_type: "INVOICE", raw_debit: "0.00", raw_credit: "0.00" },
  ]);

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!activeCompanyId) return;
    api
      .get(`/api/v1/ledgers/?company_id=${activeCompanyId}`, { headers: { "X-Company-ID": activeCompanyId } })
      .then((res) => {
        const list = res.data?.data || res.data?.results || res.data || [];
        if (Array.isArray(list)) {
          setParties(list);
        }
      })
      .catch(() => {});
  }, [activeCompanyId]);

  const filteredParties = useMemo(() => {
    const q = partyQuery.trim().toLowerCase();
    return parties
      .filter((p) => {
        const lt = (p.ledger_type || "").toUpperCase();
        if (reconType === "SUPPLIER" && !["SUPPLIER", "CREDITOR", "BOTH", "GENERAL"].includes(lt)) {
          if (!(p.group_name || "").toLowerCase().includes("creditor")) return false;
        }
        if (reconType === "CUSTOMER" && !["CUSTOMER", "DEBTOR", "BOTH", "GENERAL"].includes(lt)) {
          if (!(p.group_name || "").toLowerCase().includes("debtor")) return false;
        }
        if (!q) return true;
        return (
          p.name.toLowerCase().includes(q) ||
          (p.gstin || "").toLowerCase().includes(q) ||
          (p.pan || "").toLowerCase().includes(q)
        );
      })
      .slice(0, 50);
  }, [parties, reconType, partyQuery]);

  const handleCreateAndUpload = async () => {
    if (!activeCompanyId || !selectedParty) {
      setError("Please select a counterparty ledger first.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      let currentReconId = reconId;
      if (!currentReconId) {
        const created = await createStatementReconciliation(activeCompanyId, {
          reconciliation_type: reconType,
          party_id: selectedParty.id,
          period_start: periodStart,
          period_end: periodEnd,
          statement_date: statementDate,
          currency,
          perspective_mode: perspectiveMode,
          external_opening_balance: extOpening,
          external_closing_balance: extClosing,
        });
        currentReconId = created.id;
        setReconId(created.id);
      }

      if (!manualMode) {
        if (!file) {
          setError("Please choose a PDF, XLSX, or CSV statement file, or switch to Manual Entry.");
          setBusy(false);
          return;
        }
        let up: any;
        try {
          const clientPayload = await parseStatementFileOnClient(file, {
            worksheet_name: worksheetName,
            date_format_hint: dateFormatHint,
            imageOcrExtractor: (images) => extractStatementImagesOcr(activeCompanyId, images),
          });
          up = await uploadClientParsedStatement(activeCompanyId, currentReconId, clientPayload);
        } catch (clientErr: any) {
          const status = clientErr?.response?.status;
          if (status === 403 || status === 400) {
            throw clientErr;
          }
          // Fallback to server-side upload/parsing for non-OCR parsing errors
          up = await uploadStatementFile(activeCompanyId, currentReconId, file, {
            worksheet_name: worksheetName,
            date_format_hint: dateFormatHint,
          });
        }
        setUploadResult(up);
        setColMapping(up.column_mapping || {});
        setWorksheetName(up.worksheet_name || "");
      }
      setStep(5);
    } catch (err: any) {
      setError(err?.response?.data?.error || err?.message || "Failed to process statement.");
    } finally {
      setBusy(false);
    }
  };

  const handleConfirmAndMatch = async () => {
    if (!activeCompanyId || !reconId) return;
    setBusy(true);
    setError(null);
    try {
      await confirmStatementMapping(activeCompanyId, reconId, {
        batch_id: uploadResult?.batch_id,
        column_mapping: colMapping,
        worksheet_name: worksheetName,
        date_format_hint: dateFormatHint,
        perspective_mode: perspectiveMode,
        external_opening_balance: extOpening,
        external_closing_balance: extClosing,
        save_template: saveTemplate,
        template_name: templateName,
        manual_rows: manualMode ? manualRows : undefined,
      });
      await generateInternalStatement(activeCompanyId, reconId);
      await runStatementMatching(activeCompanyId, reconId);
      router.push(`/reconciliation/statements/${reconId}`);
    } catch (err: any) {
      setError(err?.response?.data?.error || err?.message || "Failed to run matching.");
      setBusy(false);
    }
  };

  return (
    <DashboardLayout>
      <div className="p-4 sm:p-6 max-w-5xl mx-auto space-y-6">
        <div className="flex items-center justify-between border-b border-border/60 pb-4">
          <div>
            <Link href="/reconciliation/statements" className="text-xs text-muted-foreground hover:text-foreground inline-flex items-center gap-1 mb-1">
              <ArrowLeft className="w-3.5 h-3.5" />
              <span>Back to Reconciliation Centre</span>
            </Link>
            <h1 className="text-2xl font-black">New Counterparty Statement Reconciliation</h1>
          </div>
          <div className="text-xs font-mono px-3 py-1.5 rounded-xl bg-muted font-bold">Step {step} of 5</div>
        </div>

        {error && (
          <div className="bg-rose-500/10 border border-rose-500/30 text-rose-600 dark:text-rose-400 rounded-xl p-3 text-xs flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        {/* Step 1: Type */}
        <div className="bg-card border border-border/60 rounded-2xl p-5 space-y-4">
          <div className="text-sm font-bold">1. Choose Reconciliation Type</div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            {(["SUPPLIER", "CUSTOMER"] as ReconciliationType[]).map((t) => (
              <button
                key={t}
                type="button"
                onClick={() => {
                  setReconType(t);
                  setSelectedParty(null);
                  setStep(2);
                }}
                className={`p-4 rounded-xl border text-left transition ${
                  reconType === t ? "border-indigo-500 bg-indigo-500/10 ring-1 ring-indigo-500/30" : "border-border hover:bg-muted/40"
                }`}
              >
                <div className="font-bold text-sm">{t === "SUPPLIER" ? "Supplier Statement Reconciliation" : "Customer Statement Reconciliation"}</div>
                <div className="text-xs text-muted-foreground mt-1">
                  {t === "SUPPLIER"
                    ? "Compare a supplier's statement against SriLekh purchase bills, payments & debit/credit notes."
                    : "Compare a customer's statement against SriLekh sales invoices, receipts, TDS & credit notes."}
                </div>
              </button>
            ))}
          </div>
        </div>

        {/* Step 2: Party */}
        <div className="bg-card border border-border/60 rounded-2xl p-5 space-y-3">
          <div className="text-sm font-bold">2. Select Existing Counterparty Ledger</div>
          <div className="relative">
            <Search className="w-4 h-4 absolute left-3 top-2.5 text-muted-foreground" />
            <input
              type="text"
              value={partyQuery}
              onChange={(e) => setPartyQuery(e.target.value)}
              placeholder="Search party by name, GSTIN, or PAN..."
              className="w-full pl-9 pr-3 py-2 rounded-xl border border-border bg-background text-xs"
            />
          </div>
          <div className="max-h-48 overflow-y-auto divide-y divide-border/50 border border-border/60 rounded-xl">
            {filteredParties.map((p) => (
              <button
                key={p.id}
                type="button"
                onClick={() => {
                  setSelectedParty(p);
                  if (step < 3) setStep(3);
                }}
                className={`w-full px-3 py-2.5 text-left text-xs flex items-center justify-between hover:bg-muted/40 ${
                  selectedParty?.id === p.id ? "bg-indigo-500/10 font-bold" : ""
                }`}
              >
                <div>
                  <div>{p.name}</div>
                  <div className="text-[11px] text-muted-foreground font-mono">
                    {p.gstin ? `GSTIN: ${p.gstin}` : "No GSTIN"} {p.pan ? `· PAN: ${p.pan}` : ""} · {p.ledger_type}
                  </div>
                </div>
                {selectedParty?.id === p.id && <CheckCircle2 className="w-4 h-4 text-indigo-500" />}
              </button>
            ))}
            {filteredParties.length === 0 && (
              <div className="p-4 text-center text-xs text-muted-foreground">No matching party ledgers found.</div>
            )}
          </div>
        </div>

        {/* Step 3 & 4: Period + Upload */}
        <div className="bg-card border border-border/60 rounded-2xl p-5 space-y-4">
          <div className="text-sm font-bold">3 &amp; 4. Reporting Period, Perspective &amp; Statement Upload</div>
          <div className="grid grid-cols-1 sm:grid-cols-4 gap-3 text-xs">
            <div>
              <label className="block font-semibold mb-1">Period From</label>
              <input type="date" value={periodStart} onChange={(e) => setPeriodStart(e.target.value)} className="w-full px-3 py-2 rounded-xl border border-border bg-background" />
            </div>
            <div>
              <label className="block font-semibold mb-1">Period To</label>
              <input type="date" value={periodEnd} onChange={(e) => setPeriodEnd(e.target.value)} className="w-full px-3 py-2 rounded-xl border border-border bg-background" />
            </div>
            <div>
              <label className="block font-semibold mb-1">Statement Date</label>
              <input type="date" value={statementDate} onChange={(e) => setStatementDate(e.target.value)} className="w-full px-3 py-2 rounded-xl border border-border bg-background" />
            </div>
            <div>
              <label className="block font-semibold mb-1">Currency</label>
              <input type="text" value={currency} onChange={(e) => setCurrency(e.target.value)} className="w-full px-3 py-2 rounded-xl border border-border bg-background" />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
            <div>
              <label className="block font-semibold mb-1">Statement Accounting Perspective</label>
              <select value={perspectiveMode} onChange={(e) => setPerspectiveMode(e.target.value)} className="w-full px-3 py-2 rounded-xl border border-border bg-background">
                <option value="AUTO_COUNTERPARTY_INVERTED">Counterparty&apos;s Books (Their Credit = Our Debit)</option>
                <option value="SAME_AS_OUR_BOOKS">Same Perspective as Our Books (Our Debit = Debit)</option>
              </select>
            </div>
            <div className="flex items-end gap-2">
              <button
                type="button"
                onClick={() => setManualMode(false)}
                className={`px-3 py-2 rounded-xl border text-xs font-semibold ${!manualMode ? "bg-primary text-primary-foreground border-primary" : "bg-background border-border"}`}
              >
                Upload File (PDF / XLSX / CSV / Image)
              </button>
              <button
                type="button"
                onClick={() => setManualMode(true)}
                className={`px-3 py-2 rounded-xl border text-xs font-semibold ${manualMode ? "bg-primary text-primary-foreground border-primary" : "bg-background border-border"}`}
              >
                Manual Entry
              </button>
            </div>
          </div>

          {!manualMode ? (
            <div className="border-2 border-dashed border-border rounded-2xl p-6 text-center space-y-2">
              <FileUp className="w-8 h-8 mx-auto text-indigo-500" />
              <div className="text-xs font-semibold">Upload Counterparty Statement (.pdf, .xlsx, .csv, or .png/.jpg/.webp image — scanned PDF &amp; image OCR for subscribed accounts)</div>
              <input
                type="file"
                accept=".pdf,.xlsx,.csv,.png,.jpg,.jpeg,.webp"
                onChange={(e) => setFile(e.target.files?.[0] || null)}
                className="text-xs mx-auto block"
              />
              {file && <div className="text-xs text-emerald-600 font-mono">{file.name} ({(file.size / 1024).toFixed(1)} KB)</div>}
            </div>
          ) : (
            <div className="space-y-2">
              <div className="text-xs font-semibold">Manual Statement Rows</div>
              {manualRows.map((r, idx) => (
                <div key={idx} className="grid grid-cols-6 gap-2 text-xs">
                  <input type="date" value={r.transaction_date} onChange={(e) => { const n = [...manualRows]; n[idx].transaction_date = e.target.value; setManualRows(n); }} className="px-2 py-1.5 rounded border border-border bg-background" />
                  <input placeholder="Ref No" value={r.external_reference} onChange={(e) => { const n = [...manualRows]; n[idx].external_reference = e.target.value; setManualRows(n); }} className="px-2 py-1.5 rounded border border-border bg-background" />
                  <input placeholder="Description" value={r.description} onChange={(e) => { const n = [...manualRows]; n[idx].description = e.target.value; setManualRows(n); }} className="px-2 py-1.5 rounded border border-border bg-background col-span-2" />
                  <input placeholder="Debit" value={r.raw_debit} onChange={(e) => { const n = [...manualRows]; n[idx].raw_debit = e.target.value; setManualRows(n); }} className="px-2 py-1.5 rounded border border-border bg-background" />
                  <input placeholder="Credit" value={r.raw_credit} onChange={(e) => { const n = [...manualRows]; n[idx].raw_credit = e.target.value; setManualRows(n); }} className="px-2 py-1.5 rounded border border-border bg-background" />
                </div>
              ))}
              <button
                type="button"
                onClick={() => setManualRows([...manualRows, { transaction_date: today, external_reference: "", description: "", document_type: "INVOICE", raw_debit: "0.00", raw_credit: "0.00" }])}
                className="text-xs text-indigo-600 font-semibold"
              >
                + Add Row
              </button>
            </div>
          )}

          <div className="flex justify-end">
            <button
              type="button"
              disabled={busy || !selectedParty}
              onClick={handleCreateAndUpload}
              className="px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-white text-xs font-bold inline-flex items-center gap-1.5"
            >
              {busy ? <Loader2 className="w-4 h-4 animate-spin" /> : <ArrowRight className="w-4 h-4" />}
              <span>Parse &amp; Review Staging</span>
            </button>
          </div>
        </div>

        {/* Step 5: Column Mapping & Staging Review */}
        {step >= 5 && (
          <div className="bg-card border border-indigo-500/40 rounded-2xl p-5 space-y-4">
            <div className="flex items-center gap-2 text-sm font-bold text-indigo-600 dark:text-indigo-400">
              <Table2 className="w-4 h-4" />
              <span>5. Confirm Column Mapping, Balances &amp; Run Matching</span>
            </div>

            {uploadResult?.warnings?.length > 0 && (
              <div className="bg-amber-500/10 border border-amber-500/30 rounded-xl p-3 text-xs space-y-1 text-amber-700 dark:text-amber-300">
                {uploadResult.warnings.map((w: string, i: number) => (
                  <div key={i}>• {w}</div>
                ))}
              </div>
            )}

            {!manualMode && uploadResult?.headers?.length > 0 && (
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs">
                {["date", "reference", "description", "debit", "credit", "amount", "balance", "tds"].map((field) => (
                  <div key={field}>
                    <label className="block font-semibold capitalize mb-1">{field}</label>
                    <select
                      value={colMapping[field] ?? ""}
                      onChange={(e) => setColMapping({ ...colMapping, [field]: e.target.value === "" ? null : Number(e.target.value) })}
                      className="w-full px-2.5 py-1.5 rounded-lg border border-border bg-background"
                    >
                      <option value="">(None)</option>
                      {uploadResult.headers.map((h: string, idx: number) => (
                        <option key={idx} value={idx}>{h}</option>
                      ))}
                    </select>
                  </div>
                ))}
              </div>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
              <div>
                <label className="block font-semibold mb-1">External Opening Balance (Signed)</label>
                <input value={extOpening} onChange={(e) => setExtOpening(e.target.value)} className="w-full px-3 py-2 rounded-xl border border-border bg-background font-mono" />
              </div>
              <div>
                <label className="block font-semibold mb-1">External Closing Balance (Signed)</label>
                <input value={extClosing} onChange={(e) => setExtClosing(e.target.value)} className="w-full px-3 py-2 rounded-xl border border-border bg-background font-mono" />
              </div>
              <div>
                <label className="block font-semibold mb-1">Date Format Confirmation</label>
                <select value={dateFormatHint} onChange={(e) => setDateFormatHint(e.target.value)} className="w-full px-3 py-2 rounded-xl border border-border bg-background">
                  <option value="">Auto (DD/MM/YYYY default)</option>
                  <option value="DD/MM/YYYY">DD/MM/YYYY</option>
                  <option value="MM/DD/YYYY">MM/DD/YYYY</option>
                  <option value="YYYY-MM-DD">YYYY-MM-DD</option>
                </select>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-border/50">
              <label className="flex items-center gap-2 text-xs">
                <input type="checkbox" checked={saveTemplate} onChange={(e) => setSaveTemplate(e.target.checked)} />
                <span>Save mapping template</span>
                {saveTemplate && (
                  <input
                    placeholder="Template name"
                    value={templateName}
                    onChange={(e) => setTemplateName(e.target.value)}
                    className="px-2.5 py-1 rounded-lg border border-border bg-background text-xs"
                  />
                )}
              </label>
              <button
                type="button"
                disabled={busy}
                onClick={handleConfirmAndMatch}
                className="px-5 py-2.5 rounded-xl bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-xs font-bold inline-flex items-center gap-1.5"
              >
                {busy ? <Loader2 className="w-4 h-4 animate-spin" /> : <Play className="w-4 h-4" />}
                <span>Generate Internal Ledger &amp; Run Matching</span>
              </button>
            </div>
          </div>
        )}
      </div>
    </DashboardLayout>
  );
}

export default function NewStatementReconciliationPage() {
  return (
    <Suspense fallback={<div className="p-8 text-center text-sm">Loading wizard...</div>}>
      <NewStatementReconciliationInner />
    </Suspense>
  );
}
