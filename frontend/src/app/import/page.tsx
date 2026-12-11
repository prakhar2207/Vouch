"use client";

import React, { useState, useRef, useEffect } from "react";
import axios from "axios";
import Link from "next/link";
import { useSearchParams, useRouter } from "next/navigation";
import DashboardLayout from "@/components/DashboardLayout";
import api, { API_BASE_URL } from "@/utils/api";
import { getAccessToken } from "@/utils/auth";
import { useToast } from "@/context/ToastContext";
import { useCompany } from "@/context/CompanyContext";
import { shouldChunkXmlFile, splitTallyXmlFileIntoChunks } from "@/lib/import/tally-xml-chunker";
import {
  UploadCloud,
  FileSpreadsheet,
  FileCode2,
  CheckCircle2,
  AlertTriangle,
  RefreshCw,
  Sparkles,
  ArrowRight,
  Download,
  Users,
  Boxes,
  Scale,
  ShieldCheck,
  Building2,
  Check,
  ChevronRight,
  HelpCircle,
  Database,
  Sliders,
  Layers,
  Info,
  X,
} from "lucide-react";

interface PreviewData {
  platform: string;
  entity_type: string;
  total_detected: number;
  valid_records: number;
  duplicate_records: number;
  preview_samples: any[];
  equilibrium?: {
    total_debits: number;
    total_credits: number;
    difference: number;
    is_balanced: boolean;
  };
  summary?: {
    total_groups?: number;
    total_ledgers: number;
    total_stock_items: number;
    total_vouchers: number;
    valid_vouchers: number;
    imbalanced_vouchers_count: number;
    inventory_lines_count?: number;
    voucher_type_breakdown?: Record<string, number>;
  };
  summary_text?: string;
  status: string;
}

function UniversalImportContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const isWelcome = searchParams.get("welcome") === "1";
  const entityParam = searchParams.get("entity") || searchParams.get("type");

  const { toast } = useToast();
  const { activeCompany } = useCompany();
  const fileInputRef = useRef<HTMLInputElement>(null);
  const mastersInputRef = useRef<HTMLInputElement>(null);
  const transactionsInputRef = useRef<HTMLInputElement>(null);

  const [importMode, setImportMode] = useState<"tally_dual" | "standard">("tally_dual");
  const [dragActive, setDragActive] = useState(false);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [mastersFile, setMastersFile] = useState<File | null>(null);
  const [transactionsFile, setTransactionsFile] = useState<File | null>(null);
  const [xmlChunks, setXmlChunks] = useState<File[]>([]);
  const [chunkProgress, setChunkProgress] = useState<string | null>(null);
  const [analyzing, setAnalyzing] = useState(false);
  const [importing, setImporting] = useState(false);

  const [parsedInfo, setParsedInfo] = useState<any>(null);
  const [preview, setPreview] = useState<PreviewData | null>(null);
  const [customMappings, setCustomMappings] = useState<Record<string, string>>({});
  const [duplicateStrategy, setDuplicateStrategy] = useState<"MERGE" | "SKIP">("MERGE");
  const [importSuccess, setImportSuccess] = useState<any>(null);

  // Clear states when file is removed
  const resetUpload = () => {
    setSelectedFile(null);
    setMastersFile(null);
    setTransactionsFile(null);
    setXmlChunks([]);
    setChunkProgress(null);
    setParsedInfo(null);
    setPreview(null);
    setCustomMappings({});
    setImportSuccess(null);
    if (fileInputRef.current) fileInputRef.current.value = "";
    if (mastersInputRef.current) mastersInputRef.current.value = "";
    if (transactionsInputRef.current) transactionsInputRef.current.value = "";
  };

  const handleDrag = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    if (e.type === "dragenter" || e.type === "dragover") {
      setDragActive(true);
    } else if (e.type === "dragleave") {
      setDragActive(false);
    }
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setDragActive(false);
    if (e.dataTransfer.files && e.dataTransfer.files[0]) {
      handleFileSelected(e.dataTransfer.files[0]);
    }
  };

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      handleFileSelected(e.target.files[0]);
    }
  };

  const runChunkedPreview = async (inputFiles: File[], label: string) => {
    setXmlChunks([]);
    setChunkProgress(null);
    setAnalyzing(true);
    setImportSuccess(null);

    const token = getAccessToken();

    try {
      const filesToPreview: File[] = [];
      for (const f of inputFiles) {
        if (shouldChunkXmlFile(f)) {
          const chunks = await splitTallyXmlFileIntoChunks(f, {
            onProgress: (pct) => setChunkProgress(`Splitting ${f.name} (${pct}%)...`),
          });
          filesToPreview.push(...chunks);
        } else {
          filesToPreview.push(f);
        }
      }

      setXmlChunks(filesToPreview);

      let firstParsedInfo: any = null;
      let mergedPreview: PreviewData | null = null;

      for (let i = 0; i < filesToPreview.length; i++) {
        const chunkFile = filesToPreview[i];
        if (filesToPreview.length > 1) {
          setChunkProgress(`Analyzing part ${i + 1} of ${filesToPreview.length}...`);
        }

        const formData = new FormData();
        formData.append("file", chunkFile);
        if (activeCompany?.id) {
          formData.append("company_id", activeCompany.id);
        }

        const res = await api.post(`/api/v1/accounting/import/preview/`, formData, {
          headers: {
            ...(token ? { Authorization: `Bearer ${token}` } : {}),
            "Content-Type": "multipart/form-data",
          },
          timeout: 120000,
        });

        if (!res.data.success) {
          toast.error("Analysis Failed", res.data.error || "Unable to parse file.");
          resetUpload();
          return;
        }

        if (!firstParsedInfo) {
          firstParsedInfo = res.data.parsed_info;
          mergedPreview = res.data.preview as PreviewData;
        } else if (mergedPreview !== null && res.data.preview) {
          const currentPrev: PreviewData = mergedPreview;
          const nextPrev = res.data.preview as PreviewData;
          const totalDebits =
            (currentPrev.equilibrium?.total_debits || 0) + (nextPrev.equilibrium?.total_debits || 0);
          const totalCredits =
            (currentPrev.equilibrium?.total_credits || 0) + (nextPrev.equilibrium?.total_credits || 0);
          const diff = Math.abs(totalDebits - totalCredits);

          const mergedBreakdown: Record<string, number> = {
            ...(currentPrev.summary?.voucher_type_breakdown || {}),
          };
          for (const [k, v] of Object.entries(nextPrev.summary?.voucher_type_breakdown || {})) {
            mergedBreakdown[k] = (mergedBreakdown[k] || 0) + Number(v || 0);
          }

          const combinedSamples = [
            ...(currentPrev.preview_samples || []),
            ...(nextPrev.preview_samples || []),
          ];
          const nonZeroSamples = combinedSamples.filter((s) => (s.opening_balance || s.amount || 0) > 0);
          const zeroSamples = combinedSamples.filter((s) => (s.opening_balance || s.amount || 0) === 0);

          mergedPreview = {
            ...currentPrev,
            total_detected: (currentPrev.total_detected || 0) + (nextPrev.total_detected || 0),
            valid_records: (currentPrev.valid_records || 0) + (nextPrev.valid_records || 0),
            duplicate_records: (currentPrev.duplicate_records || 0) + (nextPrev.duplicate_records || 0),
            preview_samples: [...nonZeroSamples, ...zeroSamples].slice(0, 10),
            equilibrium:
              currentPrev.equilibrium || nextPrev.equilibrium
                ? {
                    total_debits: totalDebits,
                    total_credits: totalCredits,
                    difference: diff,
                    is_balanced: diff < 0.01,
                  }
                : undefined,
            summary:
              currentPrev.summary || nextPrev.summary
                ? {
                    total_groups: (currentPrev.summary?.total_groups || 0) + (nextPrev.summary?.total_groups || 0),
                    total_ledgers: (currentPrev.summary?.total_ledgers || 0) + (nextPrev.summary?.total_ledgers || 0),
                    total_stock_items: Math.max(
                      currentPrev.summary?.total_stock_items || 0,
                      nextPrev.summary?.total_stock_items || 0
                    ),
                    total_vouchers: (currentPrev.summary?.total_vouchers || 0) + (nextPrev.summary?.total_vouchers || 0),
                    valid_vouchers: (currentPrev.summary?.valid_vouchers || 0) + (nextPrev.summary?.valid_vouchers || 0),
                    imbalanced_vouchers_count:
                      (currentPrev.summary?.imbalanced_vouchers_count || 0) +
                      (nextPrev.summary?.imbalanced_vouchers_count || 0),
                    inventory_lines_count:
                      (currentPrev.summary?.inventory_lines_count || 0) +
                      (nextPrev.summary?.inventory_lines_count || 0),
                    voucher_type_breakdown: mergedBreakdown,
                  }
                : undefined,
          };
        }
      }

      if (firstParsedInfo && mergedPreview?.summary) {
        const s = mergedPreview.summary;
        firstParsedInfo = {
          ...firstParsedInfo,
          summary_text: `Tally XML (${s.total_ledgers} Ledgers, ${s.total_stock_items} Items, ${s.total_vouchers} Vouchers)${
            filesToPreview.length > 1 ? ` • ${filesToPreview.length} chunks` : ""
          }`,
        };
      } else if (filesToPreview.length > 1 && firstParsedInfo) {
        firstParsedInfo = {
          ...firstParsedInfo,
          summary_text: `${firstParsedInfo.summary_text || label} • Split into ${filesToPreview.length} chunks`,
        };
      }

      setParsedInfo(firstParsedInfo);
      setPreview(mergedPreview);
      setCustomMappings(firstParsedInfo?.mapped_columns || {});
      toast.success(
        "File Analyzed Successfully",
        firstParsedInfo?.summary_text || `Detected ${firstParsedInfo?.platform} format`
      );
    } catch (err: any) {
      console.error(err);
      toast.error(
        "File Error",
        err.response?.data?.error || "Could not read this file format. Please check the template."
      );
      resetUpload();
    } finally {
      setChunkProgress(null);
      setAnalyzing(false);
    }
  };

  const handleFileSelected = async (file: File) => {
    setSelectedFile(file);
    await runChunkedPreview([file], "Tally XML");
  };

  const handleAnalyzeTallyDual = async () => {
    const files = [mastersFile, transactionsFile].filter((f): f is File => Boolean(f));
    if (files.length === 0) return;
    await runChunkedPreview(files, "Tally 2-Part XML");
  };

  const handleExecuteImport = async () => {
    const fallbackFiles = [selectedFile, mastersFile, transactionsFile].filter((f): f is File => Boolean(f));
    if (xmlChunks.length === 0 && fallbackFiles.length === 0) return;
    setImporting(true);
    setChunkProgress(null);

    const token = getAccessToken();
    const filesToImport = xmlChunks.length > 0 ? xmlChunks : fallbackFiles;

    try {
      let totalCreated = 0;
      let totalMerged = 0;
      let totalSkipped = 0;
      const allErrors: string[] = [];
      let lastResData: any = null;

      for (let i = 0; i < filesToImport.length; i++) {
        if (filesToImport.length > 1) {
          setChunkProgress(`Importing part ${i + 1} of ${filesToImport.length}...`);
        }

        const formData = new FormData();
        formData.append("file", filesToImport[i]);
        if (activeCompany?.id) {
          formData.append("company_id", activeCompany.id);
        }
        formData.append("duplicate_strategy", duplicateStrategy);
        if (Object.keys(customMappings).length > 0) {
          formData.append("custom_mappings", JSON.stringify(customMappings));
        }

        const res = await api.post(`/api/v1/accounting/import/execute/`, formData, {
          headers: {
            ...(token ? { Authorization: `Bearer ${token}` } : {}),
            "Content-Type": "multipart/form-data",
          },
          timeout: 120000,
        });

        if (!res.data.success) {
          toast.error("Import Failed", res.data.error || `Failed on chunk ${i + 1}.`);
          return;
        }

        lastResData = res.data;
        totalCreated += Number(res.data.created_count || 0);
        totalMerged += Number(res.data.merged_count ?? res.data.updated_count ?? 0);
        totalSkipped += Number(res.data.skipped_count || 0);
        if (Array.isArray(res.data.errors)) {
          allErrors.push(...res.data.errors);
        }
      }

      const combinedResult =
        filesToImport.length > 1
          ? {
              ...(lastResData || {}),
              success: true,
              created_count: totalCreated,
              merged_count: totalMerged,
              skipped_count: totalSkipped,
              total_processed: totalCreated + totalMerged + totalSkipped,
              errors: allErrors.slice(0, 20),
              message: `Imported ${totalCreated} records across ${filesToImport.length} Tally XML chunks (${totalMerged} merged, ${totalSkipped} skipped).`,
            }
          : lastResData;

      setImportSuccess(combinedResult);
      toast.success("Import Complete!", combinedResult?.message || `Imported ${totalCreated} records.`);
    } catch (err: any) {
      console.error(err);
      toast.error(
        "Execution Error",
        err.response?.data?.error || "An error occurred while saving the imported data."
      );
    } finally {
      setChunkProgress(null);
      setImporting(false);
    }
  };

  const handleDownloadTemplate = (type: "parties" | "inventory" | "trial_balance") => {
    const token = getAccessToken();
    window.open(`${API_BASE_URL}/api/v1/accounting/import/templates/?type=${type}`, "_blank");
  };

  return (
    <DashboardLayout>
      <div className="max-w-6xl mx-auto space-y-8 pb-16">
        
        {/* Welcome Header for Newly Registered Users */}
        {isWelcome && (
          <div className="bg-gradient-to-r from-blue-600/15 via-primary/10 to-purple-600/15 border border-primary/20 rounded-2xl p-6 sm:p-8 relative overflow-hidden">
            <div className="max-w-2xl space-y-2 relative z-10">
              <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-primary/20 text-primary border border-primary/30">
                <Sparkles className="w-3.5 h-3.5" />
                <span>Quick Onboarding Setup</span>
              </div>
              <h1 className="text-2xl sm:text-3xl font-black tracking-tight text-foreground">
                Welcome to SriLekh, {activeCompany?.name || "Partner"}!
              </h1>
              <p className="text-sm text-muted-foreground leading-relaxed">
                Migrating from another software? You don&apos;t have to type your customers or stock again. 
                Upload your export file below from <strong>Tally</strong>, <strong>Vyapar</strong>, <strong>myBillBook</strong>, or <strong>Zoho Books</strong> and start invoicing immediately.
              </p>
            </div>
          </div>
        )}

        {/* Regular Header */}
        {!isWelcome && (
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-border/40 pb-5">
            <div>
              <div className="flex items-center gap-2 mb-1">
                <Database className="w-5 h-5 text-primary" />
                <h1 className="text-2xl sm:text-3xl font-black tracking-tight text-foreground">
                  Universal Import & Migration Hub
                </h1>
              </div>
              <p className="text-xs sm:text-sm text-muted-foreground">
                One-click ingestion for Tally XML, Vyapar, myBillBook, Zoho Books, Busy, and Custom Excel sheets.
              </p>
            </div>

            <div className="flex items-center gap-2">
              <button
                onClick={() => handleDownloadTemplate("parties")}
                className="px-3 py-1.5 rounded-lg text-xs font-medium border border-border/60 hover:bg-muted/60 transition-colors flex items-center gap-1.5 text-foreground cursor-pointer"
                title="Download Clean Customers & Suppliers Template"
              >
                <Download className="w-3.5 h-3.5 text-muted-foreground" />
                <span>Parties Template</span>
              </button>
              <button
                onClick={() => handleDownloadTemplate("inventory")}
                className="px-3 py-1.5 rounded-lg text-xs font-medium border border-border/60 hover:bg-muted/60 transition-colors flex items-center gap-1.5 text-foreground cursor-pointer"
                title="Download Clean Stock Items Template"
              >
                <Download className="w-3.5 h-3.5 text-muted-foreground" />
                <span>Stock Template</span>
              </button>
            </div>
          </div>
        )}

        {/* Supported Platforms Hero Bar */}
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
          {[
            { name: "TallyPrime / ERP 9", ext: ".xml / .xlsx", color: "text-amber-500 bg-amber-500/10 border-amber-500/20" },
            { name: "Vyapar", ext: ".xlsx / .csv", color: "text-blue-500 bg-blue-500/10 border-blue-500/20" },
            { name: "myBillBook", ext: ".xlsx", color: "text-emerald-500 bg-emerald-500/10 border-emerald-500/20" },
            { name: "Zoho Books", ext: ".csv / .xlsx", color: "text-rose-500 bg-rose-500/10 border-rose-500/20" },
            { name: "Busy / Marg", ext: ".xlsx", color: "text-purple-500 bg-purple-500/10 border-purple-500/20" },
            { name: "Custom Excel", ext: "All Spreadsheets", color: "text-cyan-500 bg-cyan-500/10 border-cyan-500/20" },
          ].map((item, idx) => (
            <div key={idx} className={`p-3 rounded-xl border flex flex-col justify-between ${item.color}`}>
              <div className="font-bold text-xs">{item.name}</div>
              <div className="text-[10px] opacity-75 font-mono mt-1">{item.ext}</div>
            </div>
          ))}
        </div>

        {/* Success Report Modal / Card */}
        {importSuccess && (
          <div className="bg-emerald-500/10 border border-emerald-500/30 rounded-2xl p-6 sm:p-8 space-y-4 animate-in fade-in zoom-in-95">
            <div className="flex items-center gap-3">
              <div className="w-12 h-12 rounded-xl bg-emerald-500/20 text-emerald-600 dark:text-emerald-400 flex items-center justify-center shrink-0">
                <CheckCircle2 className="w-6 h-6" />
              </div>
              <div>
                <h3 className="text-lg font-bold text-foreground">Import Completed Successfully!</h3>
                <p className="text-xs text-muted-foreground">{importSuccess.message}</p>
              </div>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-2">
              <div className="bg-card p-3 rounded-xl border border-border/40 text-center">
                <div className="text-2xl font-bold font-mono text-emerald-600 dark:text-emerald-400">
                  {importSuccess.created_count ?? 0}
                </div>
                <div className="text-[11px] text-muted-foreground mt-0.5">New Records Created</div>
              </div>
              <div className="bg-card p-3 rounded-xl border border-border/40 text-center">
                <div className="text-2xl font-bold font-mono text-blue-600 dark:text-blue-400">
                  {importSuccess.merged_count ?? 0}
                </div>
                <div className="text-[11px] text-muted-foreground mt-0.5">Existing Merged</div>
              </div>
              <div className="bg-card p-3 rounded-xl border border-border/40 text-center">
                <div className="text-2xl font-bold font-mono text-muted-foreground">
                  {importSuccess.skipped_count ?? 0}
                </div>
                <div className="text-[11px] text-muted-foreground mt-0.5">Skipped</div>
              </div>
              <div className="bg-card p-3 rounded-xl border border-border/40 text-center">
                <div className="text-2xl font-bold font-mono text-foreground">
                  {importSuccess.total_processed ?? ((importSuccess.created_count ?? 0) + (importSuccess.merged_count ?? 0))}
                </div>
                <div className="text-[11px] text-muted-foreground mt-0.5">Total Processed</div>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-3 pt-4 border-t border-emerald-500/20">
              <Link
                href="/parties"
                className="px-4 py-2 bg-primary text-primary-foreground font-semibold rounded-lg text-xs hover:opacity-90 transition-opacity flex items-center gap-1.5"
              >
                <Users className="w-3.5 h-3.5" />
                <span>View Parties Directory</span>
              </Link>
              <Link
                href="/inventory"
                className="px-4 py-2 bg-secondary text-secondary-foreground font-semibold rounded-lg text-xs hover:bg-secondary/80 transition-colors flex items-center gap-1.5"
              >
                <Boxes className="w-3.5 h-3.5" />
                <span>View Stock & Inventory</span>
              </Link>
              <Link
                href="/dashboard"
                className="px-4 py-2 border border-border rounded-lg text-xs hover:bg-muted/50 transition-colors text-foreground"
              >
                Go to Dashboard
              </Link>
              <button
                onClick={resetUpload}
                className="ml-auto text-xs text-primary hover:underline cursor-pointer"
              >
                Import Another File
              </button>
            </div>
          </div>
        )}

        {/* Upload Zone */}
        {!importSuccess && !preview && (
          <div className="space-y-4">
            <div className="inline-flex bg-muted/60 p-1 rounded-xl border border-border/50 text-xs">
              <button
                type="button"
                onClick={() => setImportMode("tally_dual")}
                className={`px-4 py-2 rounded-lg font-semibold transition-all cursor-pointer ${
                  importMode === "tally_dual"
                    ? "bg-primary text-primary-foreground shadow-xs"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                Tally 2-File Import (Masters + Transactions)
              </button>
              <button
                type="button"
                onClick={() => setImportMode("standard")}
                className={`px-4 py-2 rounded-lg font-semibold transition-all cursor-pointer ${
                  importMode === "standard"
                    ? "bg-primary text-primary-foreground shadow-xs"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                Single File (Excel / CSV / XML)
              </button>
            </div>

            {importMode === "tally_dual" ? (
              <div className="border border-border/60 rounded-2xl p-6 sm:p-8 bg-card/60 space-y-6">
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div className="border-2 border-dashed border-border/80 hover:border-primary/50 rounded-xl p-6 text-center space-y-3 bg-background/50">
                    <input
                      ref={mastersInputRef}
                      type="file"
                      accept=".xml"
                      onChange={(e) => setMastersFile(e.target.files?.[0] || null)}
                      className="hidden"
                    />
                    <div className="w-11 h-11 rounded-xl bg-amber-500/10 text-amber-500 flex items-center justify-center mx-auto">
                      <FileCode2 className="w-6 h-6" />
                    </div>
                    <div>
                      <div className="text-xs font-bold uppercase tracking-wider text-muted-foreground">Part 1 — Masters</div>
                      <div className="text-sm font-bold text-foreground mt-0.5">
                        {mastersFile ? mastersFile.name : "Select Master.xml"}
                      </div>
                      <p className="text-[11px] text-muted-foreground mt-1">
                        Groups, Ledgers, Opening Balances &amp; Stock Items
                      </p>
                    </div>
                    <div className="flex items-center justify-center gap-2">
                      <button
                        type="button"
                        disabled={analyzing}
                        onClick={() => mastersInputRef.current?.click()}
                        className="px-4 py-2 rounded-lg bg-secondary text-secondary-foreground font-semibold text-xs hover:bg-secondary/80 transition-colors cursor-pointer"
                      >
                        {mastersFile ? "Change Master.xml" : "Browse Master.xml"}
                      </button>
                      {mastersFile && (
                        <button
                          type="button"
                          onClick={() => {
                            setMastersFile(null);
                            if (mastersInputRef.current) mastersInputRef.current.value = "";
                          }}
                          className="p-2 rounded-lg border border-border hover:bg-muted text-muted-foreground cursor-pointer"
                          title="Clear Masters file"
                        >
                          <X className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </div>
                  </div>

                  <div className="border-2 border-dashed border-border/80 hover:border-primary/50 rounded-xl p-6 text-center space-y-3 bg-background/50">
                    <input
                      ref={transactionsInputRef}
                      type="file"
                      accept=".xml"
                      onChange={(e) => setTransactionsFile(e.target.files?.[0] || null)}
                      className="hidden"
                    />
                    <div className="w-11 h-11 rounded-xl bg-primary/10 text-primary flex items-center justify-center mx-auto">
                      <Layers className="w-6 h-6" />
                    </div>
                    <div>
                      <div className="text-xs font-bold uppercase tracking-wider text-muted-foreground">Part 2 — Transactions</div>
                      <div className="text-sm font-bold text-foreground mt-0.5">
                        {transactionsFile ? transactionsFile.name : "Select Transactions.xml"}
                      </div>
                      <p className="text-[11px] text-muted-foreground mt-1">
                        Sales, Purchases, Stock Journals, Payments &amp; Receipts
                      </p>
                    </div>
                    <div className="flex items-center justify-center gap-2">
                      <button
                        type="button"
                        disabled={analyzing}
                        onClick={() => transactionsInputRef.current?.click()}
                        className="px-4 py-2 rounded-lg bg-secondary text-secondary-foreground font-semibold text-xs hover:bg-secondary/80 transition-colors cursor-pointer"
                      >
                        {transactionsFile ? "Change Transactions.xml" : "Browse Transactions.xml"}
                      </button>
                      {transactionsFile && (
                        <button
                          type="button"
                          onClick={() => {
                            setTransactionsFile(null);
                            if (transactionsInputRef.current) transactionsInputRef.current.value = "";
                          }}
                          className="p-2 rounded-lg border border-border hover:bg-muted text-muted-foreground cursor-pointer"
                          title="Clear Transactions file"
                        >
                          <X className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </div>
                  </div>
                </div>

                <div className="flex flex-col sm:flex-row items-center justify-between gap-3 pt-2 border-t border-border/40">
                  <div className="text-[11px] text-muted-foreground flex items-center gap-2">
                    <ShieldCheck className="w-3.5 h-3.5 text-emerald-500 shrink-0" />
                    <span>Upload either or both Tally XML exports (auto-chunked &gt;5 MB, UTF-16LE supported).</span>
                  </div>
                  <button
                    type="button"
                    disabled={analyzing || (!mastersFile && !transactionsFile)}
                    onClick={handleAnalyzeTallyDual}
                    className="px-6 py-2.5 rounded-xl bg-primary text-primary-foreground font-semibold text-xs shadow-md hover:opacity-90 transition-all cursor-pointer disabled:opacity-50 flex items-center gap-2 w-full sm:w-auto justify-center"
                  >
                    {analyzing ? (
                      <>
                        <RefreshCw className="w-4 h-4 animate-spin" />
                        <span>{chunkProgress || "Analyzing Tally XML..."}</span>
                      </>
                    ) : (
                      <>
                        <ArrowRight className="w-4 h-4" />
                        <span>Analyze &amp; Preview Tally Data</span>
                      </>
                    )}
                  </button>
                </div>
              </div>
            ) : (
              <div
                onDragEnter={handleDrag}
                onDragLeave={handleDrag}
                onDragOver={handleDrag}
                onDrop={handleDrop}
                className={`border-2 border-dashed rounded-2xl p-8 sm:p-14 text-center transition-all ${
                  dragActive
                    ? "border-primary bg-primary/5 scale-[1.01]"
                    : "border-border/80 hover:border-primary/50 bg-card/60"
                }`}
              >
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".xlsx,.xls,.csv,.xml"
                  onChange={handleFileChange}
                  className="hidden"
                />

                <div className="flex flex-col items-center justify-center space-y-4 max-w-md mx-auto">
                  <div className="w-16 h-16 rounded-2xl bg-primary/10 text-primary flex items-center justify-center shadow-inner">
                    {analyzing ? (
                      <RefreshCw className="w-8 h-8 animate-spin" />
                    ) : (
                      <UploadCloud className="w-8 h-8" />
                    )}
                  </div>

                  <div>
                    <h3 className="text-lg font-bold text-foreground">
                      {analyzing ? (chunkProgress || "Analyzing File Structure...") : "Drop your export file here"}
                    </h3>
                    <p className="text-xs text-muted-foreground mt-1">
                      Supports Tally XML (auto-chunked &gt;5 MB), Vyapar / myBillBook / Zoho Excel reports, or custom CSV
                    </p>
                  </div>

                  <button
                    type="button"
                    disabled={analyzing}
                    onClick={() => fileInputRef.current?.click()}
                    className="px-6 py-2.5 rounded-xl bg-primary text-primary-foreground font-semibold text-xs shadow-md hover:opacity-90 transition-all cursor-pointer disabled:opacity-50"
                  >
                    {analyzing ? (chunkProgress || "Reading Headers...") : "Browse File from Computer"}
                  </button>

                  <div className="text-[11px] text-muted-foreground/80 flex items-center gap-2 pt-2">
                    <ShieldCheck className="w-3.5 h-3.5 text-emerald-500" />
                    <span>Zero Risk: Pre-flight audit lets you preview all data before saving</span>
                  </div>
                </div>
              </div>
            )}
          </div>
        )}

        {/* Pre-Flight Preview & Column Mapper */}
        {preview && !importSuccess && (
          <div className="space-y-6 animate-in fade-in duration-200">
            {/* Detection Summary Header */}
            <div className="bg-card border border-border/60 rounded-2xl p-5 sm:p-6 shadow-sm flex flex-col sm:flex-row sm:items-center justify-between gap-4">
              <div className="flex items-center gap-3">
                <div className="w-12 h-12 rounded-xl bg-primary/10 text-primary flex items-center justify-center font-bold text-sm shrink-0">
                  {parsedInfo?.file_type === "XML" ? <FileCode2 className="w-6 h-6" /> : <FileSpreadsheet className="w-6 h-6" />}
                </div>
                <div>
                  <div className="flex items-center gap-2">
                    <span className="text-base font-bold text-foreground">
                      {parsedInfo?.summary_text || `${preview.platform} File`}
                    </span>
                    <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-primary/10 text-primary uppercase">
                      {preview.platform}
                    </span>
                  </div>
                  <p className="text-xs text-muted-foreground mt-0.5">
                    File:{" "}
                    <span className="font-mono text-foreground font-medium">
                      {selectedFile?.name ||
                        [mastersFile?.name, transactionsFile?.name].filter(Boolean).join(" + ")}
                    </span>{" "}
                    • {preview.total_detected} total rows identified
                  </p>
                </div>
              </div>

              <div className="flex items-center gap-2">
                <button
                  onClick={resetUpload}
                  className="px-3 py-1.5 rounded-lg text-xs border border-border hover:bg-muted text-muted-foreground hover:text-foreground transition-colors cursor-pointer"
                >
                  Change File
                </button>
              </div>
            </div>

            {/* Tally Detailed Breakdown (if available) */}
            {preview.summary && (
              <div className="bg-card border border-border/60 rounded-xl p-4 space-y-3">
                <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 text-center">
                  <div className="p-2.5 rounded-lg bg-muted/40">
                    <div className="text-lg font-bold font-mono">{preview.summary.total_groups ?? 0}</div>
                    <div className="text-[11px] text-muted-foreground">Groups</div>
                  </div>
                  <div className="p-2.5 rounded-lg bg-muted/40">
                    <div className="text-lg font-bold font-mono">{preview.summary.total_ledgers}</div>
                    <div className="text-[11px] text-muted-foreground">Ledgers</div>
                  </div>
                  <div className="p-2.5 rounded-lg bg-muted/40">
                    <div className="text-lg font-bold font-mono text-amber-600 dark:text-amber-400">
                      {preview.summary.total_stock_items}
                    </div>
                    <div className="text-[11px] text-muted-foreground">Stock Items</div>
                  </div>
                  <div className="p-2.5 rounded-lg bg-muted/40">
                    <div className="text-lg font-bold font-mono text-primary">
                      {preview.summary.valid_vouchers} / {preview.summary.total_vouchers}
                    </div>
                    <div className="text-[11px] text-muted-foreground">Valid Vouchers</div>
                  </div>
                  <div className="p-2.5 rounded-lg bg-muted/40">
                    <div className="text-lg font-bold font-mono text-emerald-600 dark:text-emerald-400">
                      {preview.summary.inventory_lines_count ?? 0}
                    </div>
                    <div className="text-[11px] text-muted-foreground">Stock Lines</div>
                  </div>
                </div>
                {preview.summary.voucher_type_breakdown &&
                  Object.keys(preview.summary.voucher_type_breakdown).length > 0 && (
                    <div className="flex flex-wrap gap-1.5 pt-1">
                      {Object.entries(preview.summary.voucher_type_breakdown).map(([vt, cnt]) => (
                        <span
                          key={vt}
                          className="px-2.5 py-1 rounded-md bg-primary/10 text-primary text-[11px] font-mono font-semibold"
                        >
                          {vt}: {cnt}
                        </span>
                      ))}
                    </div>
                  )}
              </div>
            )}

            {/* Equilibrium Audit Card (if available) */}
            {preview.equilibrium && (
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div className="p-4 rounded-xl border border-border/50 bg-card">
                  <div className="text-xs text-muted-foreground font-medium">Total Opening Debits (Receivable)</div>
                  <div className="text-xl font-bold font-mono text-emerald-600 dark:text-emerald-400 mt-1">
                    ₹{preview.equilibrium.total_debits.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                  </div>
                </div>
                <div className="p-4 rounded-xl border border-border/50 bg-card">
                  <div className="text-xs text-muted-foreground font-medium">Total Opening Credits (Payable)</div>
                  <div className="text-xl font-bold font-mono text-blue-600 dark:text-blue-400 mt-1">
                    ₹{preview.equilibrium.total_credits.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                  </div>
                </div>
                <div className="p-4 rounded-xl border border-border/50 bg-card">
                  <div className="text-xs text-muted-foreground font-medium">Equilibrium Status</div>
                  <div className="flex items-center gap-1.5 mt-1">
                    {preview.equilibrium.is_balanced ? (
                      <span className="text-xs font-bold text-emerald-600 dark:text-emerald-400 flex items-center gap-1">
                        <CheckCircle2 className="w-4 h-4" /> Balanced Dr == Cr
                      </span>
                    ) : (
                      <span className="text-xs font-bold text-amber-500 flex items-center gap-1">
                        <Scale className="w-4 h-4" /> Difference: ₹{Math.abs(preview.equilibrium.difference).toFixed(2)}
                      </span>
                    )}
                  </div>
                </div>
              </div>
            )}

            {/* Duplicate Strategy Settings */}
            <div className="bg-card border border-border/60 rounded-xl p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs">
              <div>
                <span className="font-semibold text-foreground">Duplicate Conflict Handling:</span>
                <p className="text-muted-foreground text-[11px] mt-0.5">
                  Detected {preview.duplicate_records} records that already exist in your SriLekh company.
                </p>
              </div>
              <div className="inline-flex bg-muted/60 p-1 rounded-lg border border-border/40">
                <button
                  type="button"
                  onClick={() => setDuplicateStrategy("MERGE")}
                  className={`px-3 py-1 rounded-md font-medium transition-all cursor-pointer ${
                    duplicateStrategy === "MERGE"
                      ? "bg-primary text-primary-foreground shadow-xs"
                      : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  Merge / Update Missing
                </button>
                <button
                  type="button"
                  onClick={() => setDuplicateStrategy("SKIP")}
                  className={`px-3 py-1 rounded-md font-medium transition-all cursor-pointer ${
                    duplicateStrategy === "SKIP"
                      ? "bg-primary text-primary-foreground shadow-xs"
                      : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  Skip Existing
                </button>
              </div>
            </div>

            {/* Data Preview Table */}
            <div className="bg-card border border-border/60 rounded-2xl overflow-hidden shadow-sm">
              <div className="px-5 py-3 border-b border-border/40 flex items-center justify-between">
                <h4 className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
                  Pre-Flight Data Preview (First {preview.preview_samples?.length || 0} Records)
                </h4>
                <span className="text-xs text-muted-foreground">
                  {preview.valid_records} ready to import • {preview.duplicate_records} existing
                </span>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-muted/40 text-muted-foreground border-b border-border/40 font-semibold">
                    <tr>
                      <th className="px-4 py-2.5">#</th>
                      <th className="px-4 py-2.5">Name</th>
                      {preview.entity_type === "PARTIES" ? (
                        <>
                          <th className="px-4 py-2.5">Phone</th>
                          <th className="px-4 py-2.5">GSTIN</th>
                          <th className="px-4 py-2.5 text-right">Opening Balance</th>
                          <th className="px-4 py-2.5">Type</th>
                        </>
                      ) : preview.entity_type === "VOUCHERS" ? (
                        <>
                          <th className="px-4 py-2.5">Party</th>
                          <th className="px-4 py-2.5">Date</th>
                          <th className="px-4 py-2.5 text-right">Items</th>
                          <th className="px-4 py-2.5 text-right">Amount</th>
                        </>
                      ) : (
                        <>
                          <th className="px-4 py-2.5">SKU / Code</th>
                          <th className="px-4 py-2.5 text-right">Sale Price</th>
                          <th className="px-4 py-2.5 text-right">Purchase Price</th>
                          <th className="px-4 py-2.5 text-right">Opening Qty</th>
                          <th className="px-4 py-2.5">Unit</th>
                        </>
                      )}
                      <th className="px-4 py-2.5 text-center">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/30">
                    {preview.preview_samples?.map((row: any, idx: number) => (
                      <tr key={idx} className="hover:bg-muted/30 transition-colors">
                        <td className="px-4 py-2.5 font-mono text-muted-foreground">{row.row_num || idx + 1}</td>
                        <td className="px-4 py-2.5 font-medium text-foreground">{row.name}</td>
                        {preview.entity_type === "PARTIES" ? (
                          <>
                            <td className="px-4 py-2.5 font-mono text-muted-foreground">{row.phone || "—"}</td>
                            <td className="px-4 py-2.5 font-mono">{row.gstin || "—"}</td>
                            <td className="px-4 py-2.5 font-mono text-right font-medium">
                              ₹{(row.opening_balance || 0).toFixed(2)}
                            </td>
                            <td className="px-4 py-2.5">
                              <span className={`px-2 py-0.5 rounded text-[10px] font-bold ${
                                row.balance_type === "DEBIT"
                                  ? "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400"
                                  : "bg-blue-500/10 text-blue-600 dark:text-blue-400"
                              }`}>
                                {row.balance_type === "DEBIT" ? "Customer (Dr)" : "Supplier (Cr)"}
                              </span>
                            </td>
                          </>
                        ) : preview.entity_type === "VOUCHERS" ? (
                          <>
                            <td className="px-4 py-2.5 text-muted-foreground">{row.party || "—"}</td>
                            <td className="px-4 py-2.5 font-mono text-muted-foreground">{row.voucher_date || "—"}</td>
                            <td className="px-4 py-2.5 font-mono text-right">{row.items_count ?? 0}</td>
                            <td className="px-4 py-2.5 font-mono text-right font-medium">
                              ₹{(row.amount || 0).toFixed(2)}
                            </td>
                          </>
                        ) : (
                          <>
                            <td className="px-4 py-2.5 font-mono text-muted-foreground">{row.sku || "—"}</td>
                            <td className="px-4 py-2.5 font-mono text-right font-medium">₹{(row.sale_price || 0).toFixed(2)}</td>
                            <td className="px-4 py-2.5 font-mono text-right text-muted-foreground">₹{(row.purchase_price || 0).toFixed(2)}</td>
                            <td className="px-4 py-2.5 font-mono text-right font-bold text-foreground">{row.opening_qty || 0}</td>
                            <td className="px-4 py-2.5 text-muted-foreground">{row.unit || "PCS"}</td>
                          </>
                        )}
                        <td className="px-4 py-2.5 text-center">
                          {row.is_duplicate ? (
                            <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-amber-500/10 text-amber-500 border border-amber-500/20">
                              Merge
                            </span>
                          ) : (
                            <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border border-emerald-500/20">
                              New
                            </span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Ingestion Action Footer */}
            <div className="flex flex-col sm:flex-row items-center justify-between gap-4 pt-4 border-t border-border/40">
              <div className="text-xs text-muted-foreground">
                Clicking &quot;Confirm &amp; Import&quot; will write these records directly into your active company books.
              </div>

              <div className="flex items-center gap-3 w-full sm:w-auto">
                <button
                  type="button"
                  onClick={resetUpload}
                  disabled={importing}
                  className="px-4 py-2.5 rounded-xl border border-border text-xs font-semibold hover:bg-muted transition-colors cursor-pointer w-full sm:w-auto"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={handleExecuteImport}
                  disabled={importing}
                  className="px-6 py-2.5 rounded-xl bg-primary text-primary-foreground text-xs font-bold shadow-lg hover:opacity-90 transition-all flex items-center justify-center gap-2 cursor-pointer w-full sm:w-auto disabled:opacity-50"
                >
                  {importing ? (
                    <>
                      <RefreshCw className="w-4 h-4 animate-spin" />
                      <span>{chunkProgress || "Writing to Database..."}</span>
                    </>
                  ) : (
                    <>
                      <Check className="w-4 h-4" />
                      <span>Confirm &amp; Import All Records</span>
                    </>
                  )}
                </button>
              </div>
            </div>
          </div>
        )}
      </div>
    </DashboardLayout>
  );
}

export default function UniversalImportPage() {
  return (
    <React.Suspense
      fallback={
        <DashboardLayout>
          <div className="flex flex-col items-center justify-center min-h-[400px] space-y-3">
            <div className="w-9 h-9 border-3 border-primary border-t-transparent rounded-full animate-spin"></div>
            <div className="text-sm text-muted-foreground font-medium">Loading Universal Import Hub...</div>
          </div>
        </DashboardLayout>
      }
    >
      <UniversalImportContent />
    </React.Suspense>
  );
}
