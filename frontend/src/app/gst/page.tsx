"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import DashboardLayout from "@/components/DashboardLayout";
import { formatIndianDateTime } from "@/lib/format/indianFormat";
import FeaturePaywallGate from "@/components/billing/FeaturePaywallGate";
import PortalCreditLedgerCard from "@/components/gst/PortalCreditLedgerCard";
import GSTR3BEditor from "@/components/gst/GSTR3BEditor";
import FilingLifecyclePanel from "@/components/gst/FilingLifecyclePanel";
import GSTRegistrationsView from "@/components/settings/GSTRegistrationsView";
import GSTINVerifyDialog from "@/components/gst/GSTINVerifyDialog";
import { useCompany } from "@/context/CompanyContext";
import { useFinancialYear } from "@/context/FinancialYearContext";
import { useToast } from "@/context/ToastContext";
import { useRole } from "@/hooks/useRole";
import { isAuthenticated } from "@/utils/auth";
import { API_BASE_URL } from "@/utils/api";
import {
  gstApi,
  GSTAuditLogItem,
  GSTR2BRecordItem,
  GSTRegistration,
} from "@/lib/api/gst";
import {
  AlertTriangle,
  ArrowRight,
  Building2,
  Check,
  CheckCircle2,
  Clock,
  Download,
  ExternalLink,
  FileCheck,
  FileText,
  Globe,
  History,
  Info,
  Key,
  Layers,
  Receipt,
  RefreshCw,
  Search,
  Send,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Truck,
  UploadCloud,
  X,
} from "lucide-react";

type WorkspaceTab =
  | "overview"
  | "returns"
  | "itc"
  | "einvoice"
  | "ewaybill"
  | "registrations"
  | "audit";

type ReturnTypeKey = "GSTR1" | "GSTR3B" | "GSTR9";

const STATUS_STYLE: Record<string, string> = {
  Filed: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/30",
  Submitted: "bg-blue-500/15 text-blue-700 dark:text-blue-300 border-blue-500/30",
  "Submission available": "bg-indigo-500/15 text-indigo-700 dark:text-indigo-300 border-indigo-500/30",
  "Ready for review": "bg-cyan-500/15 text-cyan-700 dark:text-cyan-300 border-cyan-500/30",
  Draft: "bg-amber-500/15 text-amber-700 dark:text-amber-300 border-amber-500/30",
  "Validation required": "bg-rose-500/15 text-rose-700 dark:text-rose-300 border-rose-500/30",
  "Preparation available": "bg-slate-500/15 text-slate-700 dark:text-slate-300 border-slate-500/30",
  Available: "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/20",
  "Not supported": "bg-muted text-muted-foreground border-border",
  "Blocked by integration": "bg-amber-500/10 text-amber-700 dark:text-amber-300 border-amber-500/20",
};

const fmtINR = (val: number | undefined) =>
  Number(val || 0).toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });

export default function UnifiedGSTWorkspacePage() {
  const router = useRouter();
  const { activeCompany } = useCompany();
  const { activeFY } = useFinancialYear();
  const { toast } = useToast();
  const { isReadOnly } = useRole();
  const companyId = activeCompany?.id || null;

  // Navigation & Shared Header State
  const [activeTab, setActiveTab] = useState<WorkspaceTab>("overview");
  const [selectedReturn, setSelectedReturn] = useState<ReturnTypeKey>("GSTR1");
  const [registrations, setRegistrations] = useState<GSTRegistration[]>([]);
  const [selectedRegId, setSelectedRegId] = useState<string>("");

  // Deterministic SSR period state, synced on mount
  const [selectedMonth, setSelectedMonth] = useState<string>("2026-04"); // YYYY-MM
  const [selectedQuarter, setSelectedQuarter] = useState<string>("Q1");
  const [selectedYear, setSelectedYear] = useState<string>("2026-2027");

  useEffect(() => {
    if (!isAuthenticated()) {
      router.push("/login");
      return;
    }
    const now = new Date();
    const m = now.getMonth() + 1;
    const y = now.getFullYear();
    const fyStart = m >= 4 ? y : y - 1;
    setSelectedMonth(now.toISOString().slice(0, 7));
    setSelectedQuarter(m >= 4 && m <= 6 ? "Q1" : m >= 7 && m <= 9 ? "Q2" : m >= 10 && m <= 12 ? "Q3" : "Q4");
    setSelectedYear(`${fyStart}-${fyStart + 1}`);

    if (typeof window !== "undefined") {
      const sp = new URLSearchParams(window.location.search);
      const t = sp.get("tab") as WorkspaceTab | null;
      const r = sp.get("return") as ReturnTypeKey | null;
      const p = sp.get("period");
      if (t && ["overview", "returns", "itc", "einvoice", "ewaybill", "registrations", "audit"].includes(t)) {
        setActiveTab(t);
      }
      if (r && ["GSTR1", "GSTR3B", "GSTR9"].includes(r)) {
        setSelectedReturn(r);
      }
      if (p && /^\d{4}-\d{2}$/.test(p)) {
        setSelectedMonth(p);
      }
    }
  }, [router]);

  useEffect(() => {
    if (activeFY?.start_date && activeFY?.end_date) {
      const sYr = activeFY.start_date.slice(0, 4);
      const eYr = activeFY.end_date.slice(0, 4);
      setSelectedYear(`${sYr}-${eYr}`);
      const fyStartMonth = activeFY.start_date.slice(0, 7);
      const fyEndMonth = activeFY.end_date.slice(0, 7);
      setSelectedMonth((prev) => (prev < fyStartMonth || prev > fyEndMonth ? fyStartMonth : prev));
    }
  }, [activeFY?.id, activeFY?.start_date, activeFY?.end_date]);

  const selectedReg = useMemo(
    () => registrations.find((r) => r.id === selectedRegId) || registrations.find((r) => r.is_primary) || registrations[0] || null,
    [registrations, selectedRegId]
  );

  const isQRMP = selectedReg?.filing_frequency === "QRMP";

  // Canonical period range derived from shared header selector
  const periodContext = useMemo(() => {
    if (isQRMP) {
      const [startYear, endYear] = selectedYear.split("-");
      if (selectedQuarter === "Q1") return { startDate: `${startYear}-04-01`, endDate: `${startYear}-06-30`, mmYYYY: `06${startYear}`, label: `${selectedYear} Q1 (Apr–Jun)` };
      if (selectedQuarter === "Q2") return { startDate: `${startYear}-07-01`, endDate: `${startYear}-09-30`, mmYYYY: `09${startYear}`, label: `${selectedYear} Q2 (Jul–Sep)` };
      if (selectedQuarter === "Q3") return { startDate: `${startYear}-10-01`, endDate: `${startYear}-12-31`, mmYYYY: `12${startYear}`, label: `${selectedYear} Q3 (Oct–Dec)` };
      return { startDate: `${endYear}-01-01`, endDate: `${endYear}-03-31`, mmYYYY: `03${endYear}`, label: `${selectedYear} Q4 (Jan–Mar)` };
    }
    const [y, m] = selectedMonth.split("-");
    const yr = Number(y || 2026);
    const mo = Number(m || 4);
    const lastDay = new Date(yr, mo, 0).getDate();
    return {
      startDate: `${y}-${m}-01`,
      endDate: `${y}-${m}-${String(lastDay).padStart(2, "0")}`,
      mmYYYY: `${m}${y}`,
      label: selectedMonth,
    };
  }, [isQRMP, selectedMonth, selectedQuarter, selectedYear]);

  // Data States
  const [overviewData, setOverviewData] = useState<any>(null);
  const [loadingOverview, setLoadingOverview] = useState(false);

  // GSTR-1 States
  const [gstr1Data, setGstr1Data] = useState<any>(null);
  const [exceptionsData, setExceptionsData] = useState<any>(null);
  const [filingRecords, setFilingRecords] = useState<any[]>([]);
  const [loadingGstr1, setLoadingGstr1] = useState(false);
  const [markingFiled, setMarkingFiled] = useState(false);

  // GSTR-9 State
  const [gstr9Data, setGstr9Data] = useState<any>(null);
  const [loadingGstr9, setLoadingGstr9] = useState(false);

  // GSTR-2B Reconciliation State
  const [reconData, setReconData] = useState<any>(null);
  const [selectedCategory, setSelectedCategory] = useState<string>("ALL");
  const [loadingRecon, setLoadingRecon] = useState(false);
  const [syncing2B, setSyncing2B] = useState(false);

  // Audit & Lookup State
  const [auditLogs, setAuditLogs] = useState<GSTAuditLogItem[]>([]);
  const [loadingAudit, setLoadingAudit] = useState(false);
  const [searchGstin, setSearchGstin] = useState("");
  const [lookupResult, setLookupResult] = useState<any>(null);
  const [lookingUp, setLookingUp] = useState(false);

  // Direct GSTR-1 Portal Upload Modal
  const [showPortalModal, setShowPortalModal] = useState(false);
  const [portalStep, setPortalStep] = useState<"auth" | "otp" | "confirm" | "success">("auth");
  const [portalGstin, setPortalGstin] = useState("");
  const [taxpayerUsername, setTaxpayerUsername] = useState("");
  const [portalOtp, setPortalOtp] = useState("");
  const [maskedMobile, setMaskedMobile] = useState("");
  const [portalTxnId, setPortalTxnId] = useState("");
  const [portalLoading, setPortalLoading] = useState(false);
  const [portalError, setPortalError] = useState<string | null>(null);
  const [uploadAck, setUploadAck] = useState<any>(null);

  const navigateTab = (tab: WorkspaceTab, ret?: ReturnTypeKey) => {
    setActiveTab(tab);
    if (ret) setSelectedReturn(ret);
    if (typeof window !== "undefined") {
      const url = new URL(window.location.href);
      url.searchParams.set("tab", tab);
      if (ret) url.searchParams.set("return", ret);
      window.history.replaceState({}, "", url.toString());
    }
  };

  // Fetch Registrations
  const fetchRegistrations = useCallback(async () => {
    if (!companyId) return;
    try {
      const list = await gstApi.getRegistrations(companyId);
      setRegistrations(list);
      if (list.length > 0 && !selectedRegId) {
        const primary = list.find((r) => r.is_primary) || list[0];
        setSelectedRegId(primary.id);
      }
    } catch (err) {
      console.error("Failed to load GST registrations", err);
    }
  }, [companyId, selectedRegId]);

  // Fetch Overview
  const fetchOverview = useCallback(async () => {
    if (!companyId) return;
    setLoadingOverview(true);
    try {
      const data = await gstApi.getOverview(selectedRegId || undefined, companyId, periodContext.mmYYYY);
      setOverviewData(data);
    } catch (err) {
      console.error("Failed to load GST overview", err);
    } finally {
      setLoadingOverview(false);
    }
  }, [companyId, selectedRegId, periodContext.mmYYYY]);

  // Fetch GSTR-1
  const fetchGSTR1 = useCallback(async () => {
    if (!companyId) return;
    setLoadingGstr1(true);
    try {
      const [wsRes, excRes, filRes] = await Promise.all([
        gstApi.getGSTR1Workspace(periodContext.mmYYYY, selectedRegId || undefined, companyId),
        gstApi.getPreFilingExceptions(companyId, periodContext.startDate, periodContext.endDate).catch(() => null),
        gstApi.getFilingRecords(companyId).catch(() => ({ filings: [] })),
      ]);
      setGstr1Data(wsRes?.data || wsRes);
      setExceptionsData(excRes?.data || null);
      setFilingRecords(filRes?.filings || []);
    } catch (err: any) {
      toast.error("Failed to load GSTR-1", err.response?.data?.error || err.message);
    } finally {
      setLoadingGstr1(false);
    }
  }, [companyId, periodContext.mmYYYY, periodContext.startDate, periodContext.endDate, selectedRegId, toast]);

  // Fetch GSTR-9 Report
  const fetchGSTR9 = useCallback(async () => {
    if (!companyId) return;
    setLoadingGstr9(true);
    try {
      const res = await gstApi.getGSTR9Summary(companyId, selectedYear);
      setGstr9Data(res?.data || res);
    } catch (err: any) {
      toast.error("Failed to load GSTR-9 Annual Report", err.response?.data?.error || err.message);
    } finally {
      setLoadingGstr9(false);
    }
  }, [companyId, selectedYear, toast]);

  // Fetch GSTR-2B Reconciliation
  const fetchReconciliation = useCallback(async () => {
    if (!companyId) return;
    setLoadingRecon(true);
    try {
      const data = await gstApi.getGSTR2BReconciliation(
        {
          registration_id: selectedRegId || undefined,
          return_period: periodContext.mmYYYY,
          match_category: selectedCategory === "ALL" ? undefined : selectedCategory,
        },
        companyId
      );
      setReconData(data);
    } catch (err) {
      console.error("Failed to load GSTR-2B reconciliation", err);
    } finally {
      setLoadingRecon(false);
    }
  }, [companyId, selectedRegId, periodContext.mmYYYY, selectedCategory]);

  // Fetch Audit Logs
  const fetchAuditLogs = useCallback(async () => {
    if (!companyId) return;
    setLoadingAudit(true);
    try {
      const data = await gstApi.getAuditLogs(undefined, companyId);
      setAuditLogs(data.logs || data.results || []);
    } catch (err) {
      console.error("Failed to load GST audit logs", err);
    } finally {
      setLoadingAudit(false);
    }
  }, [companyId]);

  useEffect(() => {
    setOverviewData(null);
    setGstr1Data(null);
    setExceptionsData(null);
    setReconData(null);
    setGstr9Data(null);
  }, [companyId, selectedRegId]);

  useEffect(() => {
    fetchRegistrations();
  }, [fetchRegistrations]);

  useEffect(() => {
    fetchOverview();
  }, [fetchOverview]);

  useEffect(() => {
    if (activeTab === "returns") {
      if (selectedReturn === "GSTR1") fetchGSTR1();
      if (selectedReturn === "GSTR9") fetchGSTR9();
    } else if (activeTab === "itc") {
      fetchReconciliation();
    } else if (activeTab === "audit") {
      fetchAuditLogs();
    }
  }, [activeTab, selectedReturn, fetchGSTR1, fetchGSTR9, fetchReconciliation, fetchAuditLogs]);

  const gstr1Record = useMemo(() => {
    const [y, m] = selectedMonth.split("-");
    const alt1 = `${m}${y}`;
    const alt2 = `${y}-${m}`;
    return filingRecords.find(
      (f: any) =>
        f.return_type === "GSTR1" &&
        (f.return_period === periodContext.mmYYYY || f.return_period === periodContext.label || f.return_period === alt1 || f.return_period === alt2)
    );
  }, [filingRecords, periodContext, selectedMonth]);

  const isGstr1Filed = gstr1Record?.status === "FILED";
  const isGstr1Submitted = gstr1Record?.status === "SUBMITTED";

  const handleDownloadGSTR1JSON = () => {
    window.open(
      `${API_BASE_URL}/api/v1/gst/reports/gstr1/${companyId}/?start_date=${periodContext.startDate}&end_date=${periodContext.endDate}&download=1`,
      "_blank"
    );
  };

  const handleToggleGSTR1Filed = async () => {
    if (!companyId) return;
    setMarkingFiled(true);
    try {
      await gstApi.markReturnFiled(companyId, {
        period: periodContext.mmYYYY,
        return_type: "GSTR1",
        unmark: isGstr1Filed,
        total_taxable_value: gstr1Data?.summary?.total_taxable_value || 0,
        invoices_count: gstr1Data?.summary?.total_invoices || 0,
      });
      toast.success(isGstr1Filed ? "GSTR-1 unmarked" : "GSTR-1 marked as Filed");
      await fetchGSTR1();
      await fetchOverview();
    } catch (err: any) {
      toast.error("Failed to update filing status", err.response?.data?.error || err.message);
    } finally {
      setMarkingFiled(false);
    }
  };

  const handleOpenPortalUpload = async () => {
    if (!companyId) return;
    setPortalError(null);
    const activeGstin = selectedReg?.gstin || overviewData?.active_registration?.gstin || activeCompany?.gstin || "";
    setPortalGstin(activeGstin);
    setTaxpayerUsername(selectedReg?.taxpayer_username || activeGstin);
    setPortalStep(overviewData?.is_portal_connected ? "confirm" : "auth");
    setShowPortalModal(true);
  };

  const handleRequestOTP = async () => {
    if (!companyId) return;
    setPortalLoading(true);
    setPortalError(null);
    try {
      const res = await gstApi.requestPortalOTP(companyId, portalGstin, taxpayerUsername);
      if (res.success) {
        setMaskedMobile(res.masked_mobile || "registered mobile");
        setPortalTxnId(res.txn_id || "");
        setPortalOtp("");
        setPortalStep("otp");
      } else {
        setPortalError(res.error || "Failed to request OTP.");
      }
    } catch (err: any) {
      setPortalError(err.response?.data?.error || "Error contacting GST Portal.");
    } finally {
      setPortalLoading(false);
    }
  };

  const handleVerifyOTP = async () => {
    if (!companyId) return;
    setPortalLoading(true);
    setPortalError(null);
    try {
      const res = await gstApi.verifyPortalOTP(companyId, portalOtp, portalTxnId, portalGstin, taxpayerUsername);
      if (res.success) {
        setPortalStep("confirm");
        fetchOverview();
      } else {
        setPortalError(res.error || "Invalid OTP.");
      }
    } catch (err: any) {
      setPortalError(err.response?.data?.error || "Failed to verify OTP.");
    } finally {
      setPortalLoading(false);
    }
  };

  const handleDirectUploadGSTR1 = async () => {
    if (!companyId) return;
    setPortalLoading(true);
    setPortalError(null);
    try {
      const res = await gstApi.uploadGSTR1Direct(companyId, periodContext.startDate, periodContext.endDate, portalGstin || undefined);
      if (res.success) {
        setUploadAck(res);
        setPortalStep("success");
        await fetchGSTR1();
        await fetchOverview();
      } else {
        if (res.code === "AUTHENTICATION_REQUIRED") setPortalStep("auth");
        setPortalError(res.error || "GST Portal rejected return upload.");
      }
    } catch (err: any) {
      if (err.response?.data?.code === "AUTHENTICATION_REQUIRED") setPortalStep("auth");
      setPortalError(err.response?.data?.error || "Upload failed.");
    } finally {
      setPortalLoading(false);
    }
  };

  const handleSync2B = async () => {
    if (!companyId) return;
    const [y, m] = selectedMonth.split("-");
    setSyncing2B(true);
    try {
      const res = await gstApi.syncGSTR2BFromSandbox(
        {
          year: Number(y),
          month: Number(m),
          registration_id: selectedRegId || undefined,
        },
        companyId
      );
      toast.success("GSTR-2B Synced", `Processed ${res.total_invoices_ingested ?? res.records_created ?? 0} invoices.`);
      await fetchReconciliation();
      await fetchOverview();
    } catch (err: any) {
      toast.error("GSTR-2B Sync Failed", err.response?.data?.error || err.message);
    } finally {
      setSyncing2B(false);
    }
  };

  const handleReview2B = async (recordId: string, action: string) => {
    try {
      await gstApi.reviewGSTR2BRecord(recordId, action, undefined, companyId || undefined);
      toast.success("Record updated");
      fetchReconciliation();
    } catch (err: any) {
      toast.error("Action failed", err.response?.data?.error || err.message);
    }
  };

  const handleLookupGSTIN = async (e: React.FormEvent) => {
    e.preventDefault();
    const clean = searchGstin.trim().toUpperCase();
    if (clean.length !== 15) {
      toast.error("Invalid GSTIN", "GSTIN must be 15 characters.");
      return;
    }
    setLookingUp(true);
    try {
      const res = await gstApi.verifyGSTIN(clean, undefined, companyId || undefined);
      setLookupResult(res.data || res);
    } catch (err: any) {
      toast.error("Lookup Failed", err.response?.data?.error || err.message);
    } finally {
      setLookingUp(false);
    }
  };

  const activeGstin = selectedReg?.gstin || overviewData?.active_registration?.gstin || activeCompany?.gstin || "";
  const isConnected = Boolean(overviewData?.is_portal_connected);
  const applicableReturns: any[] = overviewData?.applicable_returns || [];
  const upcomingDeadlines: any[] = overviewData?.upcoming_deadlines || [];
  const pendingActions: any[] = overviewData?.pending_actions || [];

  return (
    <DashboardLayout>
      <FeaturePaywallGate
        featureKey="gst_compliance"
        featureTitle="GST Compliance, Portal & ITC Shield"
        description="Automated GSTR-1/2B/3B preparation, GSTIN verification, E-Invoicing, E-Waybills, and ITC Risk Shield are available on paid plans or during your 7-day free trial."
      >
      <div className="max-w-7xl mx-auto p-4 md:p-6 space-y-6 pb-16">
        {/* ================= UNIFIED WORKSPACE HEADER ================= */}
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4 border-b border-border/60 pb-5">
          <div className="space-y-1">
            <div className="flex items-center gap-2.5 flex-wrap">
              <div className="p-2 rounded-xl bg-primary/10 text-primary">
                <ShieldCheck className="w-6 h-6" />
              </div>
              <h1 className="text-2xl font-bold tracking-tight text-foreground">GST Workspace</h1>
              <span
                className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-semibold border ${
                  isConnected
                    ? "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/20"
                    : "bg-amber-500/10 text-amber-600 dark:text-amber-400 border-amber-500/20"
                }`}
              >
                <span className={`w-1.5 h-1.5 rounded-full ${isConnected ? "bg-emerald-500" : "bg-amber-500"}`} />
                <span>{isConnected ? "GST Portal Connected" : "Portal Disconnected"}</span>
              </span>
            </div>
            <p className="text-xs text-muted-foreground">
              {activeCompany?.name || "Select Company"} &bull; Unified GST return preparation, ITC reconciliation, e-Invoicing, and compliance
            </p>
          </div>

          {/* Shared Context Selectors (GSTIN + FY + Return Period) */}
          <div className="flex flex-wrap items-center gap-2.5">
            {registrations.length > 0 && (
              <div className="flex items-center gap-2 bg-card border border-border px-3 py-1.5 rounded-xl text-xs">
                <Building2 className="w-3.5 h-3.5 text-muted-foreground" />
                <select
                  aria-label="Active GSTIN"
                  value={selectedRegId}
                  onChange={(e) => setSelectedRegId(e.target.value)}
                  className="bg-transparent font-semibold text-foreground outline-none cursor-pointer"
                >
                  {registrations.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.gstin} ({r.filing_frequency || "MONTHLY"})
                    </option>
                  ))}
                </select>
              </div>
            )}

            <div className="flex items-center gap-2 bg-card border border-border px-3 py-1.5 rounded-xl text-xs">
              <span className="text-muted-foreground font-medium">FY:</span>
              <select
                aria-label="Financial Year"
                value={selectedYear}
                onChange={(e) => setSelectedYear(e.target.value)}
                className="bg-transparent font-semibold text-foreground outline-none cursor-pointer"
              >
                <option value="2024-2025">2024-25</option>
                <option value="2025-2026">2025-26</option>
                <option value="2026-2027">2026-27</option>
              </select>
            </div>

            {isQRMP ? (
              <div className="flex items-center gap-2 bg-card border border-border px-3 py-1.5 rounded-xl text-xs">
                <span className="text-muted-foreground font-medium">Quarter:</span>
                <select
                  aria-label="Return Quarter"
                  value={selectedQuarter}
                  onChange={(e) => setSelectedQuarter(e.target.value)}
                  className="bg-transparent font-semibold text-foreground outline-none cursor-pointer"
                >
                  <option value="Q1">Q1 (Apr–Jun)</option>
                  <option value="Q2">Q2 (Jul–Sep)</option>
                  <option value="Q3">Q3 (Oct–Dec)</option>
                  <option value="Q4">Q4 (Jan–Mar)</option>
                </select>
              </div>
            ) : (
              <div className="flex items-center gap-2 bg-card border border-border px-3 py-1.5 rounded-xl text-xs">
                <span className="text-muted-foreground font-medium">Period:</span>
                <input
                  aria-label="Return Period"
                  type="month"
                  value={selectedMonth}
                  onChange={(e) => setSelectedMonth(e.target.value)}
                  className="bg-transparent font-semibold text-foreground outline-none cursor-pointer"
                />
              </div>
            )}
          </div>
        </div>

        {/* ================= MAIN SECTION NAVIGATION ================= */}
        <div className="flex items-center gap-1.5 overflow-x-auto border-b border-border/60 pb-2 text-xs font-semibold">
          {[
            { id: "overview", label: "Overview", icon: Layers },
            { id: "returns", label: "Returns", icon: FileCheck },
            { id: "itc", label: "ITC & Reconciliation", icon: RefreshCw },
            { id: "einvoice", label: "E-Invoice", icon: Receipt },
            { id: "ewaybill", label: "E-Way Bill", icon: Truck },
            { id: "registrations", label: "GST Registration", icon: Building2 },
            { id: "audit", label: "Reports & Audit Trail", icon: History },
          ].map((tab) => {
            const Icon = tab.icon;
            const active = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                onClick={() => navigateTab(tab.id as WorkspaceTab)}
                className={`flex items-center gap-2 px-3.5 py-2 rounded-xl transition-all cursor-pointer whitespace-nowrap ${
                  active
                    ? "bg-primary text-primary-foreground shadow-xs font-bold"
                    : "text-muted-foreground hover:text-foreground hover:bg-muted/40"
                }`}
              >
                <Icon className="w-4 h-4" />
                <span>{tab.label}</span>
              </button>
            );
          })}
        </div>

        {/* ================= 1. OVERVIEW ================= */}
        {activeTab === "overview" && (
          <div className="space-y-6">
            {companyId && (
              <PortalCreditLedgerCard
                companyId={companyId}
                gstin={activeGstin || undefined}
                registrationId={selectedRegId || undefined}
              />
            )}

            {/* Primary CTA Card */}
            <div className="p-6 rounded-2xl bg-gradient-to-r from-primary/10 via-card to-card border border-border/80 flex flex-col md:flex-row items-start md:items-center justify-between gap-4">
              <div className="space-y-1">
                <div className="text-xs font-bold uppercase tracking-wider text-primary">
                  Active Filing Period: {periodContext.label}
                </div>
                <h2 className="text-lg font-bold text-foreground">
                  {activeGstin ? `Ready to prepare GST returns for ${activeGstin}` : "Set up your GSTIN to prepare returns"}
                </h2>
                <p className="text-xs text-muted-foreground max-w-2xl">
                  All outward sales, inward ITC, reverse charge, and credit/debit notes are compiled directly from your double-entry books.
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2.5">
                <button
                  onClick={() => navigateTab("returns", "GSTR1")}
                  className="px-5 py-2.5 rounded-xl bg-primary hover:bg-primary/90 text-primary-foreground text-xs font-bold shadow-sm flex items-center gap-2 cursor-pointer"
                >
                  <span>Prepare GST Return</span>
                  <ArrowRight className="w-4 h-4" />
                </button>
                <button
                  onClick={() => navigateTab("itc")}
                  className="px-4 py-2.5 rounded-xl bg-card border border-border text-foreground text-xs font-semibold hover:bg-muted/40 flex items-center gap-1.5 cursor-pointer"
                >
                  <RefreshCw className="w-3.5 h-3.5 text-primary" />
                  <span>Reconcile GSTR-2B</span>
                </button>
              </div>
            </div>

            {/* Key Status Cards */}
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              <div className="p-5 rounded-2xl bg-card border border-border/80 shadow-xs space-y-1.5">
                <div className="flex items-center justify-between text-xs text-muted-foreground">
                  <span>Registered GSTIN</span>
                  <Building2 className="w-4 h-4 text-primary" />
                </div>
                <div className="text-base font-mono font-bold text-foreground truncate">
                  {activeGstin || "Not Configured"}
                </div>
                <div className="text-[11px] text-muted-foreground">
                  {selectedReg?.taxpayer_type || "REGULAR"} &bull; {selectedReg?.filing_frequency || "MONTHLY"}
                </div>
              </div>

              {applicableReturns
                .filter((r) => ["GSTR1", "GSTR3B"].includes(r.return_type))
                .map((ret) => (
                  <div
                    key={ret.return_type}
                    onClick={() => navigateTab("returns", ret.return_type)}
                    className="p-5 rounded-2xl bg-card border border-border/80 shadow-xs space-y-1.5 cursor-pointer hover:border-primary/40 transition-colors"
                  >
                    <div className="flex items-center justify-between text-xs text-muted-foreground">
                      <span>{ret.return_type} Status</span>
                      <FileCheck className="w-4 h-4 text-blue-500" />
                    </div>
                    <div className="pt-0.5">
                      <span className={`inline-flex px-2.5 py-0.5 rounded-full text-[11px] font-bold border ${STATUS_STYLE[ret.status] || STATUS_STYLE["Preparation available"]}`}>
                        {ret.status}
                      </span>
                    </div>
                    <div className="text-[11px] text-muted-foreground">
                      {ret.due_date ? `Due: ${ret.due_date}` : ret.frequency_label}
                    </div>
                  </div>
                ))}

              <div
                onClick={() => navigateTab("itc")}
                className="p-5 rounded-2xl bg-card border border-border/80 shadow-xs space-y-1.5 cursor-pointer hover:border-primary/40 transition-colors"
              >
                <div className="flex items-center justify-between text-xs text-muted-foreground">
                  <span>ITC Reconciliation (2B)</span>
                  <ShieldAlert className="w-4 h-4 text-rose-500" />
                </div>
                <div className="text-base font-bold text-foreground">
                  {overviewData?.itc_reconciliation?.matched_records || 0} Matched
                </div>
                <div className="text-[11px] text-muted-foreground">
                  {overviewData?.itc_reconciliation?.mismatched_records || 0} pending / mismatched
                </div>
              </div>
            </div>

            {/* Upcoming Deadlines & Pending Actions */}
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
              <div className="bg-card border border-border rounded-2xl p-5 space-y-3">
                <h3 className="text-sm font-bold text-foreground flex items-center gap-2">
                  <Clock className="w-4 h-4 text-primary" />
                  <span>Upcoming Applicable Deadlines</span>
                </h3>
                {loadingOverview && !overviewData ? (
                  <div className="text-xs text-muted-foreground py-4">Loading deadlines...</div>
                ) : upcomingDeadlines.length === 0 ? (
                  <div className="text-xs text-muted-foreground py-4">
                    No monthly/quarterly GSTR-1/3B deadlines apply for this registration type.
                  </div>
                ) : (
                  <div className="space-y-2">
                    {upcomingDeadlines.map((d) => (
                      <div key={d.return_type} className="flex items-center justify-between p-3 rounded-xl bg-muted/40 border border-border/50 text-xs">
                        <div>
                          <div className="font-bold text-foreground">{d.label}</div>
                          <div className="text-[11px] text-muted-foreground">Due Date: {d.due_date}</div>
                        </div>
                        <span className={`px-2.5 py-0.5 rounded-full text-[10px] font-bold border ${STATUS_STYLE[d.status] || STATUS_STYLE["Preparation available"]}`}>
                          {d.status}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <div className="bg-card border border-border rounded-2xl p-5 space-y-3">
                <h3 className="text-sm font-bold text-foreground flex items-center gap-2">
                  <AlertTriangle className="w-4 h-4 text-amber-500" />
                  <span>Pending Actions</span>
                </h3>
                {pendingActions.length === 0 ? (
                  <div className="p-4 rounded-xl bg-emerald-500/10 border border-emerald-500/20 text-xs text-emerald-700 dark:text-emerald-300 flex items-center gap-2">
                    <CheckCircle2 className="w-4 h-4" />
                    <span>All compliance checks and filings look up to date for this period.</span>
                  </div>
                ) : (
                  <div className="space-y-2">
                    {pendingActions.map((act) => (
                      <button
                        key={act.code}
                        onClick={() => navigateTab((act.target_tab as WorkspaceTab) || "returns")}
                        className="w-full text-left flex items-center justify-between p-3 rounded-xl bg-amber-500/5 hover:bg-amber-500/10 border border-amber-500/20 text-xs transition-colors cursor-pointer"
                      >
                        <span className="font-medium text-foreground">{act.label}</span>
                        <ArrowRight className="w-3.5 h-3.5 text-amber-600 shrink-0" />
                      </button>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </div>
        )}

        {/* ================= 2. RETURNS HUB & PREPARATION ================= */}
        {activeTab === "returns" && (
          <div className="space-y-6">
            {/* Return Capability & Status Cards */}
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
              {applicableReturns.map((ret) => {
                const isSelected = selectedReturn === ret.return_type;
                const isActionable = ["GSTR1", "GSTR3B", "GSTR9"].includes(ret.return_type);
                return (
                  <div
                    key={ret.return_type}
                    onClick={() => {
                      if (ret.return_type === "GSTR2B") navigateTab("itc");
                      else if (isActionable) setSelectedReturn(ret.return_type as ReturnTypeKey);
                    }}
                    className={`p-4 rounded-2xl border transition-all cursor-pointer space-y-2.5 ${
                      isSelected
                        ? "bg-primary/5 border-primary shadow-xs"
                        : "bg-card border-border hover:border-primary/40"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-extrabold text-foreground">{ret.return_type}</span>
                      <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold border ${STATUS_STYLE[ret.status] || STATUS_STYLE["Preparation available"]}`}>
                        {ret.status}
                      </span>
                    </div>
                    <div className="text-xs font-semibold text-foreground line-clamp-1">{ret.title}</div>
                    <div className="text-[11px] text-muted-foreground line-clamp-2">{ret.notes}</div>
                    <div className="pt-1 flex items-center justify-between text-[11px] font-semibold text-primary">
                      <span>{ret.frequency_label}</span>
                      <span>
                        {ret.return_type === "GSTR2B"
                          ? "Open Reconciliation →"
                          : ret.return_type === "GSTR9"
                          ? "View Report →"
                          : ret.capabilities?.editable
                          ? "Prepare & Edit →"
                          : "Prepare & Submit →"}
                      </span>
                    </div>
                  </div>
                );
              })}
            </div>

            {/* Active Return Preparation Workflow */}
            {selectedReturn === "GSTR1" && (
              <div className="space-y-5">
                <div className="p-5 rounded-2xl bg-card border border-border flex flex-col md:flex-row md:items-center justify-between gap-4">
                  <div>
                    <div className="flex items-center gap-2">
                      <h3 className="text-base font-bold text-foreground">GSTR-1 Preparation &amp; Submission</h3>
                      <span
                        className={`px-2.5 py-0.5 rounded-full text-[11px] font-bold border ${
                          isGstr1Filed
                            ? STATUS_STYLE["Filed"]
                            : isGstr1Submitted
                            ? "bg-amber-500/15 text-amber-600 dark:text-amber-400 border-amber-500/30"
                            : STATUS_STYLE["Submission available"]
                        }`}
                      >
                        {isGstr1Filed ? "Filed" : isGstr1Submitted ? "Submitted • Pending Portal EVC" : "Ready"}
                      </span>
                    </div>
                    <p className="text-xs text-muted-foreground mt-0.5">
                      Period: {periodContext.label} ({periodContext.mmYYYY}) &bull; Compiled from Sales, Exports, Credit/Debit Notes &amp; HSN
                    </p>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      onClick={fetchGSTR1}
                      disabled={loadingGstr1}
                      className="px-3 py-2 rounded-xl bg-secondary hover:bg-secondary/80 text-secondary-foreground text-xs font-semibold border border-border flex items-center gap-1.5 cursor-pointer"
                    >
                      <RefreshCw className={`w-3.5 h-3.5 ${loadingGstr1 ? "animate-spin" : ""}`} />
                      <span>Refresh</span>
                    </button>
                    <button
                      onClick={handleDownloadGSTR1JSON}
                      className="px-3.5 py-2 rounded-xl bg-secondary hover:bg-secondary/80 text-secondary-foreground text-xs font-semibold border border-border flex items-center gap-1.5 cursor-pointer"
                    >
                      <Download className="w-3.5 h-3.5" />
                      <span>Export JSON</span>
                    </button>
                    {!isReadOnly && (
                      <>
                        <button
                          onClick={handleOpenPortalUpload}
                          className="px-4 py-2 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 hover:from-blue-700 hover:to-indigo-700 text-white text-xs font-bold shadow-sm flex items-center gap-1.5 cursor-pointer"
                        >
                          <Globe className="w-3.5 h-3.5" />
                          <span>Direct GST Portal Upload</span>
                        </button>
                        <button
                          onClick={handleToggleGSTR1Filed}
                          disabled={markingFiled}
                          className="px-3.5 py-2 rounded-xl bg-card hover:bg-muted text-foreground text-xs font-bold border border-border flex items-center gap-1.5 cursor-pointer"
                        >
                          <CheckCircle2 className="w-3.5 h-3.5" />
                          <span>{isGstr1Filed ? "Filed (Unmark)" : "Mark Period as Filed"}</span>
                        </button>
                      </>
                    )}
                  </div>
                </div>

                {/* Summary Cards */}
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
                  <div className="p-4 rounded-xl bg-card border border-border">
                    <div className="text-[11px] text-muted-foreground">Total Invoices</div>
                    <div className="text-xl font-bold mt-1">{gstr1Data?.summary?.total_invoices ?? 0}</div>
                  </div>
                  <div className="p-4 rounded-xl bg-card border border-border">
                    <div className="text-[11px] text-muted-foreground">Taxable Value</div>
                    <div className="text-xl font-bold font-mono mt-1">₹{fmtINR(gstr1Data?.summary?.total_taxable_value)}</div>
                  </div>
                  <div className="p-4 rounded-xl bg-card border border-border">
                    <div className="text-[11px] text-muted-foreground">Total Tax</div>
                    <div className="text-xl font-bold font-mono mt-1">₹{fmtINR(gstr1Data?.summary?.total_tax)}</div>
                  </div>
                  <div className="p-4 rounded-xl bg-card border border-border">
                    <div className="text-[11px] text-muted-foreground">Validation Exceptions</div>
                    <div className={`text-xl font-bold mt-1 ${(exceptionsData?.exception_count || 0) > 0 ? "text-amber-500" : "text-emerald-500"}`}>
                      {exceptionsData?.exception_count ?? 0}
                    </div>
                  </div>
                </div>

                {/* Exceptions list if any */}
                {exceptionsData?.exceptions && exceptionsData.exceptions.length > 0 && (
                  <div className="bg-card border border-amber-500/30 rounded-2xl p-5 space-y-3">
                    <div className="flex items-center gap-2 text-amber-600 dark:text-amber-400 font-bold text-sm">
                      <AlertTriangle className="w-4 h-4" />
                      <span>Pre-Filing Exceptions ({exceptionsData.exception_count})</span>
                    </div>
                    <div className="space-y-2 text-xs">
                      {exceptionsData.exceptions.slice(0, 10).map((ex: any, i: number) => (
                        <div key={i} className="p-3 rounded-xl bg-amber-500/5 border border-amber-500/20 flex items-center justify-between gap-3">
                          <div>
                            <span className="font-mono font-bold">{ex.voucher_number}</span> &bull;{" "}
                            <span className="text-muted-foreground">{ex.party_name}</span>
                            <div className="text-[11px] text-amber-700 dark:text-amber-300 mt-0.5">
                              {Array.isArray(ex.issues) ? ex.issues.join(" • ") : ex.issue || "Requires GSTIN/HSN review"}
                            </div>
                          </div>
                          <Link href={`/sales/${ex.id || ex.voucher_id}`} className="text-primary font-semibold underline shrink-0">
                            Fix Voucher →
                          </Link>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {companyId && (
                  <FilingLifecyclePanel
                    companyId={companyId}
                    returnType="GSTR1"
                    period={periodContext.mmYYYY}
                    registrationId={selectedRegId}
                    gstin={activeGstin}
                    isReadOnly={isReadOnly}
                    onStatusChange={fetchOverview}
                  />
                )}
              </div>
            )}

            {selectedReturn === "GSTR3B" && companyId && (
              <div className="space-y-5">
                <GSTR3BEditor
                  companyId={companyId}
                  period={periodContext.mmYYYY}
                  registrationId={selectedRegId || undefined}
                  isReadOnly={isReadOnly}
                  onStatusChange={fetchOverview}
                />
                <FilingLifecyclePanel
                  companyId={companyId}
                  returnType="GSTR3B"
                  period={periodContext.mmYYYY}
                  registrationId={selectedRegId}
                  gstin={activeGstin}
                  isReadOnly={isReadOnly}
                  onStatusChange={fetchOverview}
                />
              </div>
            )}

            {selectedReturn === "GSTR9" && (
              <div className="bg-card border border-border rounded-2xl p-6 space-y-4">
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-border pb-4">
                  <div>
                    <div className="flex items-center gap-2">
                      <h3 className="text-base font-bold text-foreground">GSTR-9 Annual Summary Report (FY {selectedYear})</h3>
                      <span className="px-2.5 py-0.5 rounded-full text-[10px] font-bold bg-muted text-muted-foreground border border-border">
                        Report Only &bull; Not a Filing Form
                      </span>
                    </div>
                    <p className="text-xs text-muted-foreground mt-0.5">
                      Annual summary aggregated from posted books for reference. Direct GSTR-9 editing, validation, and portal submission are not supported.
                    </p>
                  </div>
                  <button
                    onClick={fetchGSTR9}
                    disabled={loadingGstr9}
                    className="px-3.5 py-2 rounded-xl bg-secondary text-secondary-foreground text-xs font-semibold border border-border flex items-center gap-1.5 cursor-pointer"
                  >
                    <RefreshCw className={`w-3.5 h-3.5 ${loadingGstr9 ? "animate-spin" : ""}`} />
                    <span>Refresh Report</span>
                  </button>
                </div>

                {loadingGstr9 ? (
                  <div className="py-10 text-center text-xs text-muted-foreground">Loading annual summary...</div>
                ) : gstr9Data ? (
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 text-xs">
                    <div className="p-4 rounded-xl bg-muted/40 border border-border">
                      <div className="text-muted-foreground">Annual Outward Taxable</div>
                      <div className="text-lg font-bold font-mono mt-1">
                        ₹{fmtINR(gstr9Data?.outward_supplies?.taxable_value ?? gstr9Data?.total_outward_taxable)}
                      </div>
                    </div>
                    <div className="p-4 rounded-xl bg-muted/40 border border-border">
                      <div className="text-muted-foreground">Annual Outward Tax</div>
                      <div className="text-lg font-bold font-mono mt-1">
                        ₹{fmtINR(gstr9Data?.outward_supplies?.total_tax ?? gstr9Data?.total_outward_tax)}
                      </div>
                    </div>
                    <div className="p-4 rounded-xl bg-muted/40 border border-border">
                      <div className="text-muted-foreground">Annual Input Tax Credit (Books)</div>
                      <div className="text-lg font-bold font-mono mt-1">
                        ₹{fmtINR(gstr9Data?.inward_supplies?.total_itc ?? gstr9Data?.total_itc)}
                      </div>
                    </div>
                  </div>
                ) : (
                  <div className="py-8 text-center text-xs text-muted-foreground">No annual data found for FY {selectedYear}.</div>
                )}
              </div>
            )}
          </div>
        )}

        {/* ================= 3. ITC & RECONCILIATION ================= */}
        {activeTab === "itc" && (
          <div className="space-y-5">
            {companyId && (
              <PortalCreditLedgerCard
                companyId={companyId}
                gstin={activeGstin || undefined}
                registrationId={selectedRegId || undefined}
              />
            )}

            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 bg-card border border-border rounded-2xl p-4">
              <div>
                <h2 className="text-base font-bold text-foreground">GSTR-2B ITC Reconciliation</h2>
                <p className="text-xs text-muted-foreground">
                  Match purchase vouchers against supplier GSTR-2B statements for {periodContext.label}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <select
                  value={selectedCategory}
                  onChange={(e) => setSelectedCategory(e.target.value)}
                  className="bg-background border border-border rounded-xl px-3 py-2 text-xs font-semibold outline-none"
                >
                  <option value="ALL">All Categories</option>
                  <option value="EXACT_MATCH">Exact Match</option>
                  <option value="AMOUNT_MISMATCH">Amount Mismatch</option>
                  <option value="TAX_MISMATCH">Tax Mismatch</option>
                  <option value="MISSING_IN_BOOKS">Missing in Books</option>
                  <option value="MISSING_IN_GSTR2B">Missing in GSTR-2B</option>
                  <option value="INELIGIBLE_ITC">Ineligible ITC</option>
                </select>
                <button
                  onClick={handleSync2B}
                  disabled={syncing2B}
                  className="px-4 py-2 rounded-xl bg-primary text-primary-foreground text-xs font-bold flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${syncing2B ? "animate-spin" : ""}`} />
                  <span>{syncing2B ? "Syncing..." : "Sync GSTR-2B"}</span>
                </button>
                <Link
                  href="/gst/itc-shield"
                  className="px-3.5 py-2 rounded-xl bg-rose-500/10 hover:bg-rose-500/20 text-rose-600 dark:text-rose-400 border border-rose-500/20 text-xs font-bold flex items-center gap-1.5"
                >
                  <ShieldAlert className="w-3.5 h-3.5" />
                  <span>Open ITC Risk Shield</span>
                </Link>
              </div>
            </div>

            {loadingRecon ? (
              <div className="p-12 text-center text-xs text-muted-foreground bg-card border border-border rounded-2xl">
                Loading GSTR-2B reconciliation records...
              </div>
            ) : reconData?.records && reconData.records.length > 0 ? (
              <div className="rounded-2xl bg-card border border-border overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-border bg-muted/40 text-muted-foreground">
                      <th className="p-3">Supplier</th>
                      <th className="p-3">Invoice</th>
                      <th className="p-3 text-right">Taxable</th>
                      <th className="p-3 text-right">ITC</th>
                      <th className="p-3">Status</th>
                      <th className="p-3 text-right">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/50">
                    {reconData.records.map((rec: GSTR2BRecordItem) => (
                      <tr key={rec.id} className="hover:bg-muted/20">
                        <td className="p-3">
                          <div className="font-semibold">{rec.supplier_name || rec.supplier_trade_name || "Unknown"}</div>
                          <div className="text-[11px] font-mono text-muted-foreground">{rec.supplier_gstin}</div>
                        </td>
                        <td className="p-3 font-mono">{rec.invoice_number}</td>
                        <td className="p-3 text-right font-mono">₹{fmtINR(Number(rec.taxable_value || 0))}</td>
                        <td className="p-3 text-right font-mono text-emerald-600 dark:text-emerald-400 font-semibold">
                          ₹{fmtINR(Number(rec.igst_amount || 0) + Number(rec.cgst_amount || 0) + Number(rec.sgst_amount || 0))}
                        </td>
                        <td className="p-3">
                          <span className="px-2 py-0.5 rounded-md text-[10px] font-bold bg-muted text-foreground">
                            {rec.match_category || rec.match_status}
                          </span>
                        </td>
                        <td className="p-3 text-right">
                          <button
                            onClick={() => handleReview2B(rec.id, "ACCEPT")}
                            className="px-2.5 py-1 rounded-lg bg-emerald-500/10 hover:bg-emerald-500/20 text-emerald-600 dark:text-emerald-400 text-[11px] font-bold inline-flex items-center gap-1 cursor-pointer"
                          >
                            <Check className="w-3 h-3" /> Accept
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="p-10 text-center text-xs text-muted-foreground bg-card border border-border rounded-2xl">
                No GSTR-2B records found for {periodContext.label}. Click <strong>Sync GSTR-2B</strong> or open{" "}
                <Link href="/gst/itc-shield" className="text-primary underline font-semibold">ITC Risk Shield</Link> to import JSON/Excel.
              </div>
            )}
          </div>
        )}

        {/* ================= 4. E-INVOICE ================= */}
        {activeTab === "einvoice" && (
          <div className="bg-card border border-border rounded-2xl p-5 space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-border pb-4">
              <div>
                <h2 className="text-base font-bold text-foreground">E-Invoice (IRN) Lifecycle</h2>
                <p className="text-xs text-muted-foreground">Recent IRN generations &amp; cancellations via IRP Gateway</p>
              </div>
              <Link
                href="/sales"
                className="px-4 py-2 rounded-xl bg-primary text-primary-foreground text-xs font-bold inline-flex items-center gap-1.5 self-start"
              >
                <span>Open Sales Invoices</span>
                <ExternalLink className="w-3.5 h-3.5" />
              </Link>
            </div>
            {(overviewData?.recent_einvoices || []).length === 0 ? (
              <div className="py-10 text-center text-xs text-muted-foreground">
                No e-Invoices generated yet. Open any B2B Sales Invoice to generate an IRN.
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-xs text-left">
                  <thead>
                    <tr className="border-b border-border text-muted-foreground">
                      <th className="p-2.5">Ack No</th>
                      <th className="p-2.5">IRN</th>
                      <th className="p-2.5">Status</th>
                      <th className="p-2.5">Created</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/50">
                    {overviewData.recent_einvoices.map((e: any) => (
                      <tr key={e.id}>
                        <td className="p-2.5 font-mono">{e.ack_no || "-"}</td>
                        <td className="p-2.5 font-mono truncate max-w-[260px]">{e.irn || "-"}</td>
                        <td className="p-2.5 font-semibold">{e.status}</td>
                        <td className="p-2.5 text-muted-foreground">{e.created_at ? formatIndianDateTime(e.created_at) : "-"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}

        {/* ================= 5. E-WAY BILL ================= */}
        {activeTab === "ewaybill" && (
          <div className="bg-card border border-border rounded-2xl p-5 space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-border pb-4">
              <div>
                <h2 className="text-base font-bold text-foreground">E-Way Bill Management</h2>
                <p className="text-xs text-muted-foreground">Generated E-Way Bills, Part-B vehicle updates &amp; validity tracking</p>
              </div>
              <Link
                href="/sales"
                className="px-4 py-2 rounded-xl bg-primary text-primary-foreground text-xs font-bold inline-flex items-center gap-1.5 self-start"
              >
                <span>Generate from Sales Invoice</span>
                <ExternalLink className="w-3.5 h-3.5" />
              </Link>
            </div>
            {(overviewData?.recent_ewaybills || []).length === 0 ? (
              <div className="py-10 text-center text-xs text-muted-foreground">
                No E-Way Bills generated yet. Open any Sales Invoice above threshold to generate an E-Way Bill.
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-xs text-left">
                  <thead>
                    <tr className="border-b border-border text-muted-foreground">
                      <th className="p-2.5">EWB No</th>
                      <th className="p-2.5">Vehicle</th>
                      <th className="p-2.5">Status</th>
                      <th className="p-2.5">Created</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/50">
                    {overviewData.recent_ewaybills.map((ewb: any) => (
                      <tr key={ewb.id}>
                        <td className="p-2.5 font-mono font-bold">{ewb.eway_bill_number || "-"}</td>
                        <td className="p-2.5 font-mono">{ewb.vehicle_number || "-"}</td>
                        <td className="p-2.5 font-semibold">{ewb.status}</td>
                        <td className="p-2.5 text-muted-foreground">{ewb.created_at ? formatIndianDateTime(ewb.created_at) : "-"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}

        {/* ================= 6. GST REGISTRATION ================= */}
        {activeTab === "registrations" && companyId && (
          <div className="space-y-4">
            <GSTRegistrationsView companyId={companyId} companyName={activeCompany?.name || ""} />
          </div>
        )}

        {/* ================= 7. REPORTS & AUDIT TRAIL ================= */}
        {activeTab === "audit" && (
          <div className="space-y-6">
            {/* GSTIN Verifier */}
            <div className="bg-card border border-border rounded-2xl p-5 space-y-4">
              <h3 className="text-sm font-bold text-foreground">GSTIN Verifier</h3>
              <form onSubmit={handleLookupGSTIN} className="flex flex-col sm:flex-row gap-2.5 max-w-xl">
                <input
                  type="text"
                  maxLength={15}
                  value={searchGstin}
                  onChange={(e) => setSearchGstin(e.target.value.toUpperCase())}
                  placeholder="Enter 15-character GSTIN"
                  className="flex-1 bg-background border border-border rounded-xl px-3.5 py-2 text-xs font-mono uppercase outline-none focus:ring-1 focus:ring-primary"
                />
                <button
                  type="submit"
                  disabled={lookingUp}
                  className="px-4 py-2 rounded-xl bg-primary text-primary-foreground text-xs font-bold flex items-center gap-1.5 cursor-pointer"
                >
                  <Search className="w-3.5 h-3.5" />
                  <span>{lookingUp ? "Verifying..." : "Verify GSTIN"}</span>
                </button>
              </form>
              {lookupResult && (
                <div className="p-4 rounded-xl bg-muted/40 border border-border text-xs grid grid-cols-1 sm:grid-cols-3 gap-3">
                  <div>
                    <div className="text-muted-foreground">Legal Name</div>
                    <div className="font-bold">{lookupResult.legal_name || lookupResult.lgnm || "-"}</div>
                  </div>
                  <div>
                    <div className="text-muted-foreground">Trade Name</div>
                    <div className="font-bold">{lookupResult.trade_name || lookupResult.tradeNam || "-"}</div>
                  </div>
                  <div>
                    <div className="text-muted-foreground">Status</div>
                    <div className="font-bold text-emerald-600 dark:text-emerald-400">{lookupResult.status || lookupResult.sts || "-"}</div>
                  </div>
                </div>
              )}
            </div>

            {/* Audit Trail */}
            <div className="bg-card border border-border rounded-2xl p-5 space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-bold text-foreground">GST Compliance &amp; API Audit Trail</h3>
                <button
                  onClick={fetchAuditLogs}
                  disabled={loadingAudit}
                  className="px-3 py-1.5 rounded-lg bg-secondary text-secondary-foreground text-xs font-semibold border border-border cursor-pointer flex items-center gap-1.5"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${loadingAudit ? "animate-spin" : ""}`} />
                  <span>Refresh</span>
                </button>
              </div>
              {auditLogs.length === 0 ? (
                <div className="py-8 text-center text-xs text-muted-foreground">No GST audit logs recorded yet.</div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-xs text-left">
                    <thead>
                      <tr className="border-b border-border text-muted-foreground">
                        <th className="p-2.5">Timestamp</th>
                        <th className="p-2.5">Action</th>
                        <th className="p-2.5">Endpoint</th>
                        <th className="p-2.5">Outcome</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border/50">
                      {auditLogs.map((log) => (
                        <tr key={log.id}>
                          <td className="p-2.5 text-muted-foreground">{formatIndianDateTime(log.created_at)}</td>
                          <td className="p-2.5 font-semibold">{log.action}</td>
                          <td className="p-2.5 font-mono text-[11px]">{log.endpoint}</td>
                          <td className="p-2.5">
                            <span className={`px-2 py-0.5 rounded text-[10px] font-bold ${log.is_success ? "bg-emerald-500/10 text-emerald-600" : "bg-rose-500/10 text-rose-500"}`}>
                              {log.status_code} {log.is_success ? "OK" : "ERR"}
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>
        )}

        {/* ================= DIRECT GSTR-1 PORTAL UPLOAD MODAL ================= */}
        {showPortalModal && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4">
            <div className="bg-card border border-border rounded-2xl max-w-lg w-full p-6 space-y-5 shadow-2xl">
              <div className="flex items-center justify-between border-b border-border pb-3">
                <div className="flex items-center gap-2.5">
                  <span className="p-2 rounded-xl bg-blue-500/10 text-blue-500">
                    <Globe className="w-5 h-5" />
                  </span>
                  <div>
                    <h3 className="text-base font-bold">Direct GST Portal GSTR-1 Upload</h3>
                    <p className="text-xs text-muted-foreground">Period: {periodContext.label}</p>
                  </div>
                </div>
                <button onClick={() => setShowPortalModal(false)} className="p-1 rounded-lg hover:bg-muted cursor-pointer">
                  <X className="w-4 h-4" />
                </button>
              </div>

              {portalError && (
                <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-600 dark:text-rose-400 flex items-center gap-2">
                  <AlertTriangle className="w-4 h-4 shrink-0" />
                  <span>{portalError}</span>
                </div>
              )}

              {portalStep === "auth" && (
                <div className="space-y-4 text-xs">
                  <div>
                    <label className="block font-semibold text-muted-foreground mb-1">GSTIN</label>
                    <input
                      type="text"
                      value={portalGstin}
                      onChange={(e) => setPortalGstin(e.target.value.toUpperCase())}
                      className="w-full p-2.5 bg-background border border-border rounded-xl font-mono uppercase"
                    />
                  </div>
                  <div>
                    <label className="block font-semibold text-muted-foreground mb-1">GST Portal Username</label>
                    <input
                      type="text"
                      value={taxpayerUsername}
                      onChange={(e) => setTaxpayerUsername(e.target.value)}
                      className="w-full p-2.5 bg-background border border-border rounded-xl font-mono"
                    />
                  </div>
                  <div className="flex justify-end gap-2 pt-2 border-t border-border">
                    <button onClick={() => setShowPortalModal(false)} className="px-4 py-2 rounded-lg bg-secondary text-xs font-semibold border border-border cursor-pointer">
                      Cancel
                    </button>
                    <button onClick={handleRequestOTP} disabled={portalLoading} className="px-4 py-2 rounded-lg bg-primary text-primary-foreground text-xs font-bold flex items-center gap-1.5 cursor-pointer">
                      <Send className="w-3.5 h-3.5" />
                      <span>{portalLoading ? "Requesting..." : "Request OTP"}</span>
                    </button>
                  </div>
                </div>
              )}

              {portalStep === "otp" && (
                <div className="space-y-4 text-xs">
                  <div className="p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/20 text-emerald-700 dark:text-emerald-300">
                    OTP sent to {maskedMobile} for <strong>{portalGstin}</strong>.
                  </div>
                  <input
                    type="text"
                    maxLength={6}
                    value={portalOtp}
                    onChange={(e) => setPortalOtp(e.target.value)}
                    placeholder="Enter 6-digit OTP"
                    className="w-full p-3 bg-background border border-border rounded-xl font-mono text-center tracking-[0.4em] text-base font-bold"
                  />
                  <div className="flex justify-end gap-2 pt-2 border-t border-border">
                    <button onClick={() => setPortalStep("auth")} className="px-4 py-2 rounded-lg bg-secondary text-xs font-semibold border border-border cursor-pointer">
                      Back
                    </button>
                    <button onClick={handleVerifyOTP} disabled={portalLoading} className="px-4 py-2 rounded-lg bg-primary text-primary-foreground text-xs font-bold flex items-center gap-1.5 cursor-pointer">
                      <Key className="w-3.5 h-3.5" />
                      <span>{portalLoading ? "Verifying..." : "Verify OTP"}</span>
                    </button>
                  </div>
                </div>
              )}

              {portalStep === "confirm" && (
                <div className="space-y-4 text-xs">
                  <div className="p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/20 text-emerald-700 dark:text-emerald-300 flex items-center justify-between">
                    <span>Connected for <strong>{portalGstin}</strong></span>
                    <button onClick={() => setPortalStep("auth")} className="underline font-semibold cursor-pointer">
                      Reconnect
                    </button>
                  </div>
                  <div className="p-4 rounded-xl bg-muted/40 border border-border space-y-2 font-mono">
                    <div className="flex justify-between">
                      <span className="text-muted-foreground font-sans">Period:</span>
                      <span className="font-bold">{periodContext.label}</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-muted-foreground font-sans">Invoices:</span>
                      <span className="font-bold">{gstr1Data?.summary?.total_invoices ?? 0}</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-muted-foreground font-sans">Taxable Value:</span>
                      <span className="font-bold">₹{fmtINR(gstr1Data?.summary?.total_taxable_value)}</span>
                    </div>
                  </div>
                  <div className="flex justify-end gap-2 pt-2 border-t border-border">
                    <button onClick={() => setShowPortalModal(false)} className="px-4 py-2 rounded-lg bg-secondary text-xs font-semibold border border-border cursor-pointer">
                      Cancel
                    </button>
                    <button onClick={handleDirectUploadGSTR1} disabled={portalLoading} className="px-5 py-2 rounded-lg bg-gradient-to-r from-blue-600 to-indigo-600 text-white text-xs font-bold flex items-center gap-1.5 cursor-pointer">
                      <UploadCloud className="w-4 h-4" />
                      <span>{portalLoading ? "Uploading..." : "Confirm & Upload GSTR-1"}</span>
                    </button>
                  </div>
                </div>
              )}

              {portalStep === "success" && uploadAck && (
                <div className="space-y-4 text-xs text-center">
                  <div className="w-12 h-12 rounded-2xl bg-emerald-500/10 text-emerald-500 flex items-center justify-center mx-auto">
                    <CheckCircle2 className="w-6 h-6" />
                  </div>
                  <div className="font-bold text-base">GSTR-1 Transmitted!</div>
                  <div className="p-3 rounded-xl bg-muted/40 border border-border text-left font-mono space-y-1">
                    <div>Reference ID: <strong>{uploadAck.arn || uploadAck.reference_id || uploadAck.ref_id || uploadAck.provider_reference}</strong></div>
                    <div>Status: <strong>{uploadAck.status}</strong></div>
                  </div>
                  <p className="text-[11px] text-muted-foreground">
                    Complete EVC/DSC sign-off on <strong>services.gst.gov.in</strong> if required for final ARN generation.
                  </p>
                  <button onClick={() => setShowPortalModal(false)} className="px-5 py-2 rounded-xl bg-primary text-primary-foreground text-xs font-bold cursor-pointer">
                    Done
                  </button>
                </div>
              )}
            </div>
          </div>
        )}
      </div>
      </FeaturePaywallGate>
    </DashboardLayout>
  );
}
