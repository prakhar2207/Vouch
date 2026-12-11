"use client";
import React, { useState, useEffect, useCallback, useMemo } from "react";
import { useRouter } from "next/navigation";
import { isAuthenticated } from "@/utils/auth";
import { api, API_BASE_URL } from "@/utils/api";
import { useCompany } from "@/context/CompanyContext";
import { useFinancialYear } from "@/context/FinancialYearContext";
import DashboardLayout from "@/components/DashboardLayout";
import FeaturePaywallGate from "@/components/billing/FeaturePaywallGate";
import { 
  FileCheck, 
  AlertTriangle, 
  Download, 
  CheckCircle2, 
  Calendar, 
  HelpCircle, 
  ArrowRight,
  TrendingUp,
  ShieldCheck,
  RefreshCw,
  Edit3,
  Globe,
  UploadCloud,
  Send,
  Lock,
  Key,
  Sparkles,
  ExternalLink,
  ShieldAlert,
  ArrowUpRight,
  ShoppingBag,
  Info
} from "lucide-react";

export default function GSTReturnCenterPage() {
  const router = useRouter();
  const { activeCompany, companyId: activeCompanyId } = useCompany();
  const { activeFY, availableFYs } = useFinancialYear();
  const [activeTab, setActiveTab] = useState<"monthly" | "quarterly" | "annual">("monthly");
  
  const companyId = activeCompanyId || (typeof window !== "undefined" ? localStorage.getItem("vouch_active_company_id") || "" : "");
  const companyName = activeCompany?.name || "Your Company";

  // Helpers for current FY and quarter
  const getCurrentFYCode = () => {
    const today = new Date();
    const m = today.getMonth() + 1;
    const y = today.getFullYear();
    const startYr = m >= 4 ? y : y - 1;
    return `${startYr}-${startYr + 1}`;
  };

  const getCurrentQuarter = () => {
    const m = new Date().getMonth() + 1;
    if (m >= 4 && m <= 6) return "Q1";
    if (m >= 7 && m <= 9) return "Q2";
    if (m >= 10 && m <= 12) return "Q3";
    return "Q4";
  };
  
  // Date states (initialized deterministically for SSR hydration, then synced to client clock/FY)
  const [selectedMonth, setSelectedMonth] = useState<string>("2026-04"); // YYYY-MM
  const [selectedQuarter, setSelectedQuarter] = useState<string>("Q1");
  const [selectedYear, setSelectedYear] = useState<string>("2026-2027");

  useEffect(() => {
    setSelectedMonth((prev) => (prev === "2026-04" ? new Date().toISOString().slice(0, 7) : prev));
    setSelectedQuarter(getCurrentQuarter());
    setSelectedYear(getCurrentFYCode());
  }, []);

  // Loading & Data states
  const [loading, setLoading] = useState(false);
  const [exceptionsData, setExceptionsData] = useState<any>(null);
  const [gstr3bData, setGstr3bData] = useState<any>(null);
  const [gstr9Data, setGstr9Data] = useState<any>(null);
  const [filingStatus, setFilingStatus] = useState<string | null>(null);
  const [filingRecords, setFilingRecords] = useState<any[]>([]);
  const [markingFiling, setMarkingFiling] = useState(false);

  // Quick Edit Modal state
  const [editingVoucher, setEditingVoucher] = useState<any | null>(null);
  const [editGstin, setEditGstin] = useState("");
  const [savingEdit, setSavingEdit] = useState(false);

  // Direct GST Portal Upload states
  const [showPortalModal, setShowPortalModal] = useState(false);
  const [portalStep, setPortalStep] = useState<"auth" | "otp" | "confirm" | "success">("auth");
  const [taxpayerUsername, setTaxpayerUsername] = useState("");
  const [portalGstin, setPortalGstin] = useState(activeCompany?.gstin || "");
  const [portalOtp, setPortalOtp] = useState("");
  const [maskedMobile, setMaskedMobile] = useState("");
  const [portalTxnId, setPortalTxnId] = useState("");
  const [authToken, setAuthToken] = useState<string | null>(null);
  const [isPortalConnected, setIsPortalConnected] = useState(false);
  const [portalExpiresAt, setPortalExpiresAt] = useState<string | null>(null);
  const [portalLoading, setPortalLoading] = useState(false);
  const [portalError, setPortalError] = useState<string | null>(null);
  const [uploadAck, setUploadAck] = useState<any>(null);

  useEffect(() => {
    if (!isAuthenticated()) {
      router.push("/login");
    }
  }, [router]);

  useEffect(() => {
    if (activeCompany?.gstin) {
      setPortalGstin(activeCompany.gstin);
    }
  }, [activeCompany?.gstin]);

  // Synchronize selectedYear and selectedMonth with active financial year from top bar when loaded
  useEffect(() => {
    if (activeFY?.start_date && activeFY?.end_date) {
      const sYr = activeFY.start_date.slice(0, 4);
      const eYr = activeFY.end_date.slice(0, 4);
      setSelectedYear(`${sYr}-${eYr}`);

      // Ensure selectedMonth is within the active financial year
      const fyStartMonth = activeFY.start_date.slice(0, 7);
      const fyEndMonth = activeFY.end_date.slice(0, 7);
      if (selectedMonth < fyStartMonth || selectedMonth > fyEndMonth) {
        setSelectedMonth(fyStartMonth);
      }
    }
  }, [activeFY?.id, activeFY?.start_date, activeFY?.end_date]);

  const handleTabChange = (tab: "monthly" | "quarterly" | "annual") => {
    setActiveTab(tab);
    if (tab === "quarterly" && selectedMonth) {
      const [yStr, mStr] = selectedMonth.split("-");
      const m = parseInt(mStr);
      const y = parseInt(yStr);
      const startYr = m >= 4 ? y : y - 1;
      setSelectedYear(`${startYr}-${startYr + 1}`);
      if (m >= 4 && m <= 6) setSelectedQuarter("Q1");
      else if (m >= 7 && m <= 9) setSelectedQuarter("Q2");
      else if (m >= 10 && m <= 12) setSelectedQuarter("Q3");
      else setSelectedQuarter("Q4");
    }
  };

  const getStartAndEndDate = () => {
    if (activeTab === "monthly") {
      const [year, month] = selectedMonth.split("-");
      const lastDay = new Date(parseInt(year), parseInt(month), 0).getDate();
      return {
        startDate: `${selectedMonth}-01`,
        endDate: `${selectedMonth}-${String(lastDay).padStart(2, "0")}`,
        periodLabel: selectedMonth,
      };
    } else {
      const parts = selectedYear.replace("FY", "").trim().split("-");
      const startYear = parseInt(parts[0].length === 2 ? `20${parts[0]}` : parts[0]) || 2026;
      const endYear = parts[1] ? (parseInt(parts[1].length === 2 ? `20${parts[1]}` : parts[1]) || startYear + 1) : startYear + 1;
      const fyShort = `FY ${String(startYear).slice(-2)}-${String(endYear).slice(-2)}`;

      if (selectedQuarter === "Q1") return { startDate: `${startYear}-04-01`, endDate: `${startYear}-06-30`, periodLabel: `${fyShort} Q1 (Apr-Jun)` };
      if (selectedQuarter === "Q2") return { startDate: `${startYear}-07-01`, endDate: `${startYear}-09-30`, periodLabel: `${fyShort} Q2 (Jul-Sep)` };
      if (selectedQuarter === "Q3") return { startDate: `${startYear}-10-01`, endDate: `${startYear}-12-31`, periodLabel: `${fyShort} Q3 (Oct-Dec)` };
      return { startDate: `${endYear}-01-01`, endDate: `${endYear}-03-31`, periodLabel: `${fyShort} Q4 (Jan-Mar)` };
    }
  };

  const loadGSTData = useCallback(async () => {
    if (!companyId) return;
    setLoading(true);
    const { startDate, endDate } = getStartAndEndDate();

    try {
      const headers = { "X-Company-ID": companyId };

      if (activeTab === "annual") {
        const [g9Res, filingsRes, configRes] = await Promise.all([
          api.get(`/api/v1/gst/reports/gstr9/${companyId}/?year_code=${selectedYear}`, { headers }),
          api.get(`/api/v1/gst/returns/mark-filed/${companyId}/`, { headers }).catch(() => ({ data: { filings: [] } })),
          api.get(`/api/v1/gst/config/${companyId}/`, { headers }).catch(() => null),
        ]);
        setGstr9Data(g9Res.data.data);
        setFilingRecords(filingsRes.data?.filings || []);
        const cfg = configRes?.data?.config;
        if (cfg) {
          setIsPortalConnected(Boolean(cfg.is_portal_connected));
          setPortalExpiresAt(cfg.token_expires_at || null);
          if (cfg.portal_username) setTaxpayerUsername(cfg.portal_username);
          if (cfg.gstin && !portalGstin) setPortalGstin(cfg.gstin);
        }
      } else {
        const [excRes, g3bRes, filingsRes, configRes] = await Promise.all([
          api.get(`/api/v1/gst/returns/exceptions/${companyId}/?start_date=${startDate}&end_date=${endDate}`, { headers }),
          api.get(`/api/v1/gst/reports/gstr3b/${companyId}/?start_date=${startDate}&end_date=${endDate}`, { headers }),
          api.get(`/api/v1/gst/returns/mark-filed/${companyId}/`, { headers }).catch(() => ({ data: { filings: [] } })),
          api.get(`/api/v1/gst/config/${companyId}/`, { headers }).catch(() => null),
        ]);
        setExceptionsData(excRes.data.data);
        setGstr3bData(g3bRes.data.data);
        setFilingRecords(filingsRes.data?.filings || []);
        const cfg = configRes?.data?.config;
        if (cfg) {
          setIsPortalConnected(Boolean(cfg.is_portal_connected));
          setPortalExpiresAt(cfg.token_expires_at || null);
          if (cfg.portal_username) setTaxpayerUsername(cfg.portal_username);
          if (cfg.gstin && !portalGstin) setPortalGstin(cfg.gstin);
        }
      }
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  }, [companyId, activeTab, selectedMonth, selectedQuarter, selectedYear]);

  const isCurrentPeriodFiled = useMemo(() => {
    const { periodLabel } = getStartAndEndDate();
    const [y, m] = selectedMonth ? selectedMonth.split("-") : ["", ""];
    const mmyyyy = m && y ? `${m}${y}` : "";
    const yyyymm = m && y ? `${y}-${m}` : "";

    return filingRecords.some((f: any) => {
      const isStatusFiled = f.status === "FILED" || f.status === "SUBMITTED";
      if (!isStatusFiled) return false;
      if (f.return_period === periodLabel) return true;
      if (selectedMonth && (f.return_period === selectedMonth || f.return_period === mmyyyy || f.return_period === yyyymm)) return true;
      return false;
    });
  }, [filingRecords, selectedMonth, selectedQuarter, selectedYear, activeTab]);

  useEffect(() => {
    if (companyId) {
      loadGSTData();
    }
  }, [companyId, activeTab, selectedMonth, selectedQuarter, selectedYear, loadGSTData]);

  const handleDownloadGSTR1 = () => {
    const { startDate, endDate } = getStartAndEndDate();
    window.open(`${API_BASE_URL}/api/v1/gst/reports/gstr1/${companyId}/?start_date=${startDate}&end_date=${endDate}&download=1`, "_blank");
  };

  const handleToggleFilingStatus = async () => {
    const { periodLabel } = getStartAndEndDate();
    setMarkingFiling(true);
    try {
      const headers = { "X-Company-ID": companyId };
      const currentlyFiled = isCurrentPeriodFiled;

      const payload: any = {
        period: periodLabel,
        return_type: "GSTR1",
        unmark: currentlyFiled,
      };
      if (!currentlyFiled && exceptionsData) {
        payload.total_taxable_value = exceptionsData.clean_total_amount || 0;
        payload.invoices_count = exceptionsData.clean_count || 0;
      }

      await api.post(`/api/v1/gst/returns/mark-filed/${companyId}/`, payload, { headers });

      const filingsRes = await api.get(`/api/v1/gst/returns/mark-filed/${companyId}/`, { headers });
      setFilingRecords(filingsRes.data?.filings || []);

      if (currentlyFiled) {
        setFilingStatus(`Return for ${periodLabel} marked as unfiled.`);
      } else {
        setFilingStatus(`✓ Return for ${periodLabel} recorded as filed.`);
      }
    } catch (e: any) {
      console.error(e);
      alert(e.response?.data?.error || "Failed to update filing status");
    } finally {
      setMarkingFiling(false);
    }
  };

  const handleOpenPortalModal = async () => {
    setPortalError(null);
    setPortalGstin(activeCompany?.gstin || portalGstin || "");
    if (!taxpayerUsername) {
      setTaxpayerUsername(activeCompany?.gstin || "");
    }
    if (isPortalConnected || authToken) {
      setPortalStep("confirm");
      setShowPortalModal(true);
      return;
    }

    // Re-check live portal session status from backend in case user connected in Settings
    setPortalStep("auth");
    setShowPortalModal(true);
    if (companyId) {
      try {
        const res = await api.get(`/api/v1/gst/config/${companyId}/`, {
          headers: { "X-Company-ID": companyId },
        });
        const cfg = res.data?.config;
        if (cfg) {
          const connected = Boolean(cfg.is_portal_connected);
          setIsPortalConnected(connected);
          setPortalExpiresAt(cfg.token_expires_at || null);
          if (cfg.portal_username) setTaxpayerUsername(cfg.portal_username);
          if (cfg.gstin) setPortalGstin(cfg.gstin);
          if (connected) {
            setPortalStep("confirm");
          }
        }
      } catch (_) {}
    }
  };

  const handleRequestOTP = async () => {
    setPortalLoading(true);
    setPortalError(null);
    try {
      const headers = { "X-Company-ID": companyId };
      const res = await api.post(
        '/api/v1/gst/portal/request-otp/',
        {
          company_id: companyId,
          gstin: portalGstin,
          username: taxpayerUsername,
        },
        { headers }
      );
      if (res.data.success) {
        setMaskedMobile(res.data.masked_mobile || "******9821");
        setPortalTxnId(res.data.txn_id || "");
        setPortalOtp("");
        setPortalStep("otp");
      } else {
        setPortalError(res.data.error || "Failed to request OTP from GST Portal.");
      }
    } catch (err: any) {
      setPortalError(err.response?.data?.error || "Error connecting to GST Portal.");
    } finally {
      setPortalLoading(false);
    }
  };

  const handleVerifyOTP = async () => {
    setPortalLoading(true);
    setPortalError(null);
    try {
      const headers = { "X-Company-ID": companyId };
      const res = await api.post(
        '/api/v1/gst/portal/verify-otp/',
        {
          company_id: companyId,
          otp: portalOtp,
          txn_id: portalTxnId,
          gstin: portalGstin,
          username: taxpayerUsername,
        },
        { headers }
      );
      if (res.data.success) {
        setAuthToken(res.data.auth_token || "connected");
        setIsPortalConnected(true);
        setPortalStep("confirm");
      } else {
        setPortalError(res.data.error || "Invalid OTP entered.");
      }
    } catch (err: any) {
      setPortalError(err.response?.data?.error || "Failed to verify OTP with GST Portal.");
    } finally {
      setPortalLoading(false);
    }
  };

  const handleDirectUploadGSTR1 = async () => {
    setPortalLoading(true);
    setPortalError(null);
    const { startDate, endDate, periodLabel } = getStartAndEndDate();
    try {
      const headers = { "X-Company-ID": companyId };
      const res = await api.post(
        '/api/v1/gst/portal/upload-gstr1/',
        {
          company_id: companyId,
          start_date: startDate,
          end_date: endDate,
          gstin: portalGstin || activeCompany?.gstin || undefined,
          auth_token: authToken,
        },
        { headers }
      );
      if (res.data.success) {
        const ackRefId = res.data.reference_id || res.data.ref_id || res.data.provider_reference || "Submitted";
        setUploadAck(res.data);
        setPortalStep("success");
        setFilingStatus(`✓ GSTR-1 for ${periodLabel} successfully transmitted to GST Portal API. Reference ID: ${ackRefId}`);
        try {
          const filingsRes = await api.get(`/api/v1/gst/returns/mark-filed/${companyId}/`, { headers });
          setFilingRecords(filingsRes.data?.filings || []);
        } catch (_) {}
      } else {
        if (res.data?.code === "AUTHENTICATION_REQUIRED") {
          setIsPortalConnected(false);
          setAuthToken(null);
          setPortalStep("auth");
        }
        setPortalError(res.data.error || "GST Portal rejected the return batch.");
      }
    } catch (err: any) {
      if (err.response?.data?.code === "AUTHENTICATION_REQUIRED") {
        setIsPortalConnected(false);
        setAuthToken(null);
        setPortalStep("auth");
      }
      setPortalError(err.response?.data?.error || "Network error uploading to GST Portal.");
    } finally {
      setPortalLoading(false);
    }
  };

  const totalVouchers = (exceptionsData?.clean_count ?? 0) + (exceptionsData?.exception_count ?? 0);
  const hasTransactions = totalVouchers > 0;
  const readinessPct = hasTransactions ? Math.round(((exceptionsData?.clean_count ?? 0) / totalVouchers) * 100) : 0;
  const isFullyClean = hasTransactions && (exceptionsData?.exception_count ?? 0) === 0;

  return (
    <DashboardLayout>
      <FeaturePaywallGate
        featureKey="gst_compliance"
        featureTitle="GST Returns & Filing Workspace"
        description="GSTR-1, GSTR-3B, GSTR-9 preparation, JSON exports, and direct GST portal filing are available on paid plans or during your 7-day free trial."
      >
      <div className="space-y-6 max-w-7xl mx-auto pb-12">
        {/* Header */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-border pb-4">
          <div>
            <div className="flex items-center gap-3">
              <span className="p-2.5 rounded-xl bg-blue-500/10 text-blue-600 dark:text-blue-400 font-bold border border-blue-500/20">
                <FileCheck className="w-6 h-6" />
              </span>
              <div>
                <div className="flex items-center gap-3">
                  <h1 className="text-2xl font-bold tracking-tight">GST Return & Compliance Center</h1>
                  {exceptionsData && (
                    !hasTransactions ? (
                      <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-muted text-muted-foreground border border-border">
                        No Transactions in {getStartAndEndDate().periodLabel}
                      </span>
                    ) : isCurrentPeriodFiled ? (
                      <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-bold bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border border-emerald-500/30 shadow-xs">
                        <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400" />
                        <span>Return Filed</span>
                      </span>
                    ) : isFullyClean ? (
                      <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200 dark:bg-emerald-950/40 dark:text-emerald-300 dark:border-emerald-800">
                        <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
                        Grade A • 100% Audit Ready
                      </span>
                    ) : (
                      <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-amber-50 text-amber-800 border border-amber-200 dark:bg-amber-950/40 dark:text-amber-300 dark:border-amber-800">
                        <span className="w-1.5 h-1.5 rounded-full bg-amber-500" />
                        Grade B • {readinessPct}% Ready ({exceptionsData.exception_count} action {exceptionsData.exception_count === 1 ? "item" : "items"})
                      </span>
                    )
                  )}
                </div>
                <p className="text-xs text-muted-foreground mt-0.5">
                  Prepare, audit, and export official GSTR-1, GSTR-3B & GSTR-9 returns with zero clerical errors.
                </p>
              </div>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <button
              onClick={loadGSTData}
              className="px-3.5 py-2 bg-secondary hover:bg-secondary/80 text-secondary-foreground rounded-lg text-xs font-semibold flex items-center gap-1.5 transition-colors cursor-pointer border border-border"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
              <span>Refresh Check</span>
            </button>

            {activeTab !== "annual" && (
              <div className="flex items-center gap-2">
                <button
                  onClick={handleOpenPortalModal}
                  className="px-4 py-2 bg-gradient-to-r from-blue-600 to-indigo-600 hover:from-blue-700 hover:to-indigo-700 text-white rounded-lg text-xs font-bold shadow-md flex items-center gap-2 transition-all cursor-pointer"
                >
                  <Globe className="w-4 h-4" />
                  <span>Direct GST Portal Upload</span>
                </button>

                <button
                  onClick={handleDownloadGSTR1}
                  className="px-3.5 py-2 bg-secondary hover:bg-secondary/80 text-secondary-foreground rounded-lg text-xs font-semibold border border-border flex items-center gap-1.5 transition-all cursor-pointer"
                  title="Download offline JSON file for manual portal upload"
                >
                  <Download className="w-3.5 h-3.5" />
                  <span>Export JSON</span>
                </button>
              </div>
            )}
          </div>
        </div>

        {/* Filing Cycle Tabs */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 bg-card p-3 rounded-2xl border border-border shadow-xs">
          <div className="flex items-center gap-1 p-1 bg-muted rounded-xl">
            <button
              onClick={() => handleTabChange("monthly")}
              className={`px-4 py-2 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                activeTab === "monthly" ? "bg-background text-foreground shadow-xs" : "text-muted-foreground hover:text-foreground"
              }`}
            >
              Monthly Return
            </button>
            <button
              onClick={() => handleTabChange("quarterly")}
              className={`px-4 py-2 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                activeTab === "quarterly" ? "bg-background text-foreground shadow-xs" : "text-muted-foreground hover:text-foreground"
              }`}
            >
              Quarterly / Tri-Monthly (QRMP)
            </button>
            <button
              onClick={() => handleTabChange("annual")}
              className={`px-4 py-2 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                activeTab === "annual" ? "bg-background text-foreground shadow-xs" : "text-muted-foreground hover:text-foreground"
              }`}
            >
              Annual Return (GSTR-9)
            </button>
          </div>

          {/* Period Selector Controls */}
          <div className="flex items-center gap-3 text-xs">
            {activeTab === "monthly" && (
              <div className="flex items-center gap-2">
                <span className="text-muted-foreground font-medium">Select Month:</span>
                <input
                  type="month"
                  value={selectedMonth}
                  onChange={(e) => setSelectedMonth(e.target.value)}
                  className="px-3 py-1.5 bg-background border border-border rounded-lg text-xs font-mono font-semibold text-foreground outline-none focus:ring-2 focus:ring-primary"
                />
              </div>
            )}

            {activeTab === "quarterly" && (
              <div className="flex items-center gap-2">
                <span className="text-muted-foreground font-medium">Financial Year:</span>
                <select
                  value={selectedYear}
                  onChange={(e) => setSelectedYear(e.target.value)}
                  className="px-2.5 py-1.5 bg-background border border-border rounded-lg text-xs font-semibold"
                >
                  {availableFYs && availableFYs.length > 0 ? (
                    availableFYs
                      .slice()
                      .sort((a, b) => b.start_date.localeCompare(a.start_date))
                      .map((fy) => {
                        const sYr = fy.start_date.slice(0, 4);
                        const eYr = fy.end_date.slice(0, 4);
                        const code = `${sYr}-${eYr}`;
                        return (
                          <option key={fy.id} value={code}>
                            {fy.name || `FY ${fy.code}`}
                          </option>
                        );
                      })
                  ) : (
                    <>
                      <option value="2026-2027">FY 2026-27</option>
                      <option value="2025-2026">FY 2025-26</option>
                    </>
                  )}
                </select>

                <span className="text-muted-foreground font-medium ml-2">Quarter:</span>
                <select
                  value={selectedQuarter}
                  onChange={(e) => setSelectedQuarter(e.target.value)}
                  className="px-2.5 py-1.5 bg-background border border-border rounded-lg text-xs font-semibold"
                >
                  <option value="Q1">Q1 (Apr - Jun)</option>
                  <option value="Q2">Q2 (Jul - Sep)</option>
                  <option value="Q3">Q3 (Oct - Dec)</option>
                  <option value="Q4">Q4 (Jan - Mar)</option>
                </select>
              </div>
            )}

            {activeTab === "annual" && (
              <div className="flex items-center gap-2">
                <span className="text-muted-foreground font-medium">Financial Year:</span>
                <select
                  value={selectedYear}
                  onChange={(e) => setSelectedYear(e.target.value)}
                  className="px-3 py-1.5 bg-background border border-border rounded-lg text-xs font-semibold"
                >
                  {availableFYs && availableFYs.length > 0 ? (
                    availableFYs
                      .slice()
                      .sort((a, b) => b.start_date.localeCompare(a.start_date))
                      .map((fy) => {
                        const sYr = fy.start_date.slice(0, 4);
                        const eYr = fy.end_date.slice(0, 4);
                        const code = `${sYr}-${eYr}`;
                        return (
                          <option key={fy.id} value={code}>
                            {fy.name || `FY ${fy.code}`}
                          </option>
                        );
                      })
                  ) : (
                    <>
                      <option value="2026-2027">FY 2026-27</option>
                      <option value="2025-2026">FY 2025-26</option>
                    </>
                  )}
                </select>
              </div>
            )}
          </div>
        </div>

        {filingStatus && (
          <div className="p-4 bg-emerald-500/10 border border-emerald-500/30 text-emerald-800 dark:text-emerald-300 rounded-xl text-xs flex items-center justify-between">
            <span className="font-semibold">{filingStatus}</span>
            <button onClick={() => setFilingStatus(null)} className="font-bold ml-4 hover:opacity-70">✕</button>
          </div>
        )}

        {/* Content for Monthly & Quarterly Returns */}
        {activeTab !== "annual" && (
          <div className="space-y-6">
            {/* 1 Row Summary: Total Sales, Total Purchases, Total GST */}
            {(() => {
              const totalSales = Number(gstr3bData?.summary?.total_sales ?? 0);
              const salesCount = Number(gstr3bData?.summary?.sales_count ?? 0);
              const salesTaxable = Number(gstr3bData?.summary?.sales_taxable ?? (gstr3bData?.table_3_1_outward_supplies?.taxable_value ?? 0));
              
              const totalPurchases = Number(gstr3bData?.summary?.total_purchases ?? 0);
              const purchaseCount = Number(gstr3bData?.summary?.purchase_count ?? 0);
              const purTaxable = Number(gstr3bData?.summary?.purchases_taxable ?? (gstr3bData?.table_4_eligible_itc?.taxable_value ?? 0));

              const outwardTax = Number(gstr3bData?.summary?.outward_tax_total ?? 
                ((gstr3bData?.table_3_1_outward_supplies?.igst ?? 0) + (gstr3bData?.table_3_1_outward_supplies?.cgst ?? 0) + (gstr3bData?.table_3_1_outward_supplies?.sgst ?? 0)));
              const itcAvailable = Number(gstr3bData?.summary?.itc_total ?? 
                ((gstr3bData?.table_4_eligible_itc?.igst ?? 0) + (gstr3bData?.table_4_eligible_itc?.cgst ?? 0) + (gstr3bData?.table_4_eligible_itc?.sgst ?? 0)));
              const netCash = Number(gstr3bData?.summary?.net_cash_payable ?? (gstr3bData?.net_tax_payable?.total ?? Math.max(0, outwardTax - itcAvailable)));
              const excessItc = Number(gstr3bData?.summary?.excess_itc_claimable ?? Math.max(0, itcAvailable - outwardTax));

              return (
                <div className="space-y-4">
                  <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
                    {/* Card 1: Total Sales */}
                    <div className="p-5 bg-card rounded-2xl border border-blue-500/30 bg-gradient-to-br from-card via-card to-blue-500/5 shadow-xs space-y-3">
                      <div className="flex items-center justify-between">
                        <span className="text-xs font-bold text-muted-foreground uppercase tracking-wider">Total Sales</span>
                        <span className="p-2 bg-blue-500/10 text-blue-600 dark:text-blue-400 rounded-xl border border-blue-500/20">
                          <ArrowUpRight className="w-4 h-4" />
                        </span>
                      </div>
                      <div>
                        <div className="text-3xl font-black text-foreground font-mono">
                          ₹{totalSales.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                        </div>
                        <div className="text-xs text-muted-foreground mt-1 flex items-center justify-between">
                          <span>Taxable: <span className="font-semibold text-foreground font-mono">₹{salesTaxable.toLocaleString("en-IN", { minimumFractionDigits: 2 })}</span></span>
                          <span className="font-medium text-blue-600 dark:text-blue-400 bg-blue-500/10 px-2 py-0.5 rounded-md text-[11px]">
                            {salesCount} {salesCount === 1 ? "Invoice" : "Invoices"}
                          </span>
                        </div>
                      </div>
                      <div className="text-[11px] flex justify-between items-center px-2.5 py-1 rounded-md bg-blue-500/10 text-blue-700 dark:text-blue-300 font-medium">
                        <span>Output GST Collected:</span>
                        <span className="font-mono font-bold">₹{outwardTax.toLocaleString("en-IN", { minimumFractionDigits: 2 })}</span>
                      </div>
                    </div>

                    {/* Card 2: Total Purchases */}
                    <div className="p-5 bg-card rounded-2xl border border-purple-500/30 bg-gradient-to-br from-card via-card to-purple-500/5 shadow-xs space-y-3">
                      <div className="flex items-center justify-between">
                        <span className="text-xs font-bold text-muted-foreground uppercase tracking-wider">Total Purchases</span>
                        <span className="p-2 bg-purple-500/10 text-purple-600 dark:text-purple-400 rounded-xl border border-purple-500/20">
                          <ShoppingBag className="w-4 h-4" />
                        </span>
                      </div>
                      <div>
                        <div className="text-3xl font-black text-foreground font-mono">
                          ₹{totalPurchases.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                        </div>
                        <div className="text-xs text-muted-foreground mt-1 flex items-center justify-between">
                          <span>Taxable: <span className="font-semibold text-foreground font-mono">₹{purTaxable.toLocaleString("en-IN", { minimumFractionDigits: 2 })}</span></span>
                          <span className="font-medium text-purple-600 dark:text-purple-400 bg-purple-500/10 px-2 py-0.5 rounded-md text-[11px]">
                            {purchaseCount} {purchaseCount === 1 ? "Bill" : "Bills"}
                          </span>
                        </div>
                      </div>
                      <div className="text-[11px] flex justify-between items-center px-2.5 py-1 rounded-md bg-purple-500/10 text-purple-700 dark:text-purple-300 font-medium">
                        <span>Input Tax Credit (ITC):</span>
                        <span className="font-mono font-bold">₹{itcAvailable.toLocaleString("en-IN", { minimumFractionDigits: 2 })}</span>
                      </div>
                    </div>

                    {/* Card 3: Total GST / Net Position */}
                    <div className={`p-5 bg-card rounded-2xl border shadow-xs space-y-3 ${
                      netCash > 0
                        ? "border-rose-500/40 bg-gradient-to-br from-card via-card to-rose-500/10 ring-1 ring-rose-500/20"
                        : excessItc > 0
                        ? "border-emerald-500/40 bg-gradient-to-br from-card via-card to-emerald-500/10 ring-1 ring-emerald-500/20"
                        : "border-border bg-card"
                    }`}>
                      <div className="flex items-center justify-between">
                        <span className="text-xs font-bold text-muted-foreground uppercase tracking-wider">
                          {netCash > 0 ? "Total GST: Cash To Pay" : excessItc > 0 ? "Total GST: Excess ITC Claim" : "Total GST: Balanced"}
                        </span>
                        <span className={`p-2 rounded-xl border ${
                          netCash > 0
                            ? "bg-rose-500/10 text-rose-600 dark:text-rose-400 border-rose-500/20"
                            : "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/20"
                        }`}>
                          {netCash > 0 ? <TrendingUp className="w-4 h-4" /> : <CheckCircle2 className="w-4 h-4" />}
                        </span>
                      </div>
                      <div>
                        <div className={`text-3xl font-black font-mono ${
                          netCash > 0 ? "text-rose-600 dark:text-rose-400" : excessItc > 0 ? "text-emerald-600 dark:text-emerald-400" : "text-foreground"
                        }`}>
                          ₹{(netCash > 0 ? netCash : excessItc).toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                        </div>
                        <div className="text-xs text-muted-foreground mt-1 flex items-center justify-between">
                          <span>Output: <span className="font-semibold text-foreground font-mono">₹{outwardTax.toLocaleString("en-IN", { minimumFractionDigits: 2 })}</span></span>
                          <span>ITC: <span className="font-semibold text-emerald-600 dark:text-emerald-400 font-mono">₹{itcAvailable.toLocaleString("en-IN", { minimumFractionDigits: 2 })}</span></span>
                        </div>
                      </div>
                      <div className={`text-[11px] flex justify-between items-center px-2.5 py-1 rounded-md font-medium ${
                        netCash > 0 ? "bg-rose-500/10 text-rose-700 dark:text-rose-300" : "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                      }`}>
                        <span>Rule 88A Position:</span>
                        <span className="font-semibold">{netCash > 0 ? "Net Cash to Pay on Portal" : excessItc > 0 ? "Carried forward to next month" : "Fully Settled"}</span>
                      </div>
                    </div>
                  </div>

                  {/* Audit & Triangulation Status Bar */}
                  <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-2.5 bg-muted/20 border border-border/80 rounded-xl text-xs">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="font-semibold text-muted-foreground uppercase text-[11px] tracking-wider">Voucher Audit:</span>
                      <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 font-medium">
                        <CheckCircle2 className="w-3.5 h-3.5" />
                        {exceptionsData?.clean_count ?? 0} Clean Vouchers (₹{(exceptionsData?.clean_total_amount ?? 0).toLocaleString("en-IN", { minimumFractionDigits: 2 })})
                      </span>
                      {(exceptionsData?.exception_count ?? 0) > 0 ? (
                        <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-amber-500/10 text-amber-700 dark:text-amber-300 font-semibold animate-pulse">
                          <AlertTriangle className="w-3.5 h-3.5" />
                          {exceptionsData?.exception_count} Clerical Exceptions (₹{(exceptionsData?.exception_total_amount ?? 0).toLocaleString("en-IN", { minimumFractionDigits: 2 })})
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 text-muted-foreground text-[11px]">
                          • 0 Clerical Exceptions
                        </span>
                      )}
                    </div>
                    <div className="text-[11px] text-muted-foreground">
                      ✓ GSTIN, HSN & Tax slab checks active
                    </div>
                  </div>
                </div>
              );
            })()}

            {/* Plain-English Tax Settlement & Return Claim Guide */}
            {(() => {
              const outwardTax = Number(gstr3bData?.summary?.outward_tax_total ?? 
                ((gstr3bData?.table_3_1_outward_supplies?.igst ?? 0) + (gstr3bData?.table_3_1_outward_supplies?.cgst ?? 0) + (gstr3bData?.table_3_1_outward_supplies?.sgst ?? 0)));
              const itcAvailable = Number(gstr3bData?.summary?.itc_total ?? 
                ((gstr3bData?.table_4_eligible_itc?.igst ?? 0) + (gstr3bData?.table_4_eligible_itc?.cgst ?? 0) + (gstr3bData?.table_4_eligible_itc?.sgst ?? 0)));
              const netCash = Number(gstr3bData?.summary?.net_cash_payable ?? (gstr3bData?.net_tax_payable?.total ?? Math.max(0, outwardTax - itcAvailable)));
              const excessItc = Number(gstr3bData?.summary?.excess_itc_claimable ?? Math.max(0, itcAvailable - outwardTax));

              return (
                <div className="bg-card border border-border/80 rounded-2xl p-6 shadow-sm space-y-5">
                  <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-border/60 pb-3">
                    <div>
                      <h3 className="text-base font-bold text-foreground flex items-center gap-2">
                        <span className="p-1.5 rounded-xl bg-primary/10 text-primary border border-primary/20">
                          <HelpCircle className="w-4 h-4" />
                        </span>
                        <span>GST Payment & Return Claim Summary (Plain English)</span>
                      </h3>
                      <p className="text-xs text-muted-foreground mt-0.5">
                        Clear breakdown of what you owe the government versus what credit/refund you can claim for this return.
                      </p>
                    </div>
                    <span className={`px-3 py-1 rounded-full text-xs font-bold border self-start sm:self-auto ${
                      netCash > 0 
                        ? "bg-rose-500/10 text-rose-600 dark:text-rose-400 border-rose-500/20" 
                        : excessItc > 0 
                        ? "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/20"
                        : "bg-blue-500/10 text-blue-600 dark:text-blue-400 border-blue-500/20"
                    }`}>
                      {netCash > 0 ? "⚠️ Cash Payment Required" : excessItc > 0 ? "✓ 100% Tax Covered by Input Credit" : "Nil Return"}
                    </span>
                  </div>

                  <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
                    {/* Section 1: How much do I have to pay? */}
                    <div className={`p-4 rounded-xl border space-y-2.5 ${
                      netCash > 0 ? "bg-rose-500/5 border-rose-500/30" : "bg-muted/30 border-border/60"
                    }`}>
                      <div className="flex items-center justify-between">
                        <span className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
                          1. How much do I have to pay?
                        </span>
                        <span className={`text-xs font-mono font-bold px-2 py-0.5 rounded ${
                          netCash > 0 ? "bg-rose-500/20 text-rose-600 dark:text-rose-400" : "bg-emerald-500/20 text-emerald-600 dark:text-emerald-400"
                        }`}>
                          {netCash > 0 ? "Cash Payable" : "₹0 Cash Due"}
                        </span>
                      </div>
                      <div className="text-2xl font-black font-mono text-foreground">
                        ₹{netCash.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                      </div>
                      <p className="text-xs text-muted-foreground leading-relaxed">
                        {netCash > 0 ? (
                          <>
                            You collected <strong className="text-foreground font-mono">₹{outwardTax.toLocaleString("en-IN", { minimumFractionDigits: 2 })}</strong> in GST from customers on sales. 
                            After adjusting your <strong className="text-foreground font-mono">₹{itcAvailable.toLocaleString("en-IN", { minimumFractionDigits: 2 })}</strong> purchase credit (ITC), 
                            you must pay <strong className="text-rose-600 dark:text-rose-400 font-mono">₹{netCash.toLocaleString("en-IN", { minimumFractionDigits: 2 })}</strong> in cash on the GST Portal before filing GSTR-3B.
                          </>
                        ) : (
                          <>
                            You have <strong className="text-emerald-600 dark:text-emerald-400">₹0.00</strong> cash to pay for this period! 
                            Your total sales tax liability (<strong className="text-foreground font-mono">₹{outwardTax.toLocaleString("en-IN", { minimumFractionDigits: 2 })}</strong>) 
                            is completely offset by the Input Tax Credit (<strong className="text-foreground font-mono">₹{itcAvailable.toLocaleString("en-IN", { minimumFractionDigits: 2 })}</strong>) from your purchases.
                          </>
                        )}
                      </p>
                    </div>

                    {/* Section 2: How much return / credit can I claim? */}
                    <div className={`p-4 rounded-xl border space-y-2.5 ${
                      excessItc > 0 ? "bg-emerald-500/5 border-emerald-500/30" : "bg-muted/30 border-border/60"
                    }`}>
                      <div className="flex items-center justify-between">
                        <span className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
                          2. How much return / credit can I claim?
                        </span>
                        <span className="text-xs font-mono font-bold px-2 py-0.5 rounded bg-emerald-500/20 text-emerald-600 dark:text-emerald-400">
                          {excessItc > 0 ? "Excess Refund/Credit" : "ITC Claimed"}
                        </span>
                      </div>
                      <div className="text-2xl font-black font-mono text-emerald-600 dark:text-emerald-400">
                        ₹{(excessItc > 0 ? excessItc : itcAvailable).toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                      </div>
                      <p className="text-xs text-muted-foreground leading-relaxed">
                        {excessItc > 0 ? (
                          <>
                            You can claim <strong className="text-foreground font-mono">₹{itcAvailable.toLocaleString("en-IN", { minimumFractionDigits: 2 })}</strong> in total Input Tax Credit. 
                            Since your purchase taxes exceeded your sales tax by <strong className="text-emerald-600 dark:text-emerald-400 font-mono">₹{excessItc.toLocaleString("en-IN", { minimumFractionDigits: 2 })}</strong>, 
                            this excess balance is yours to keep—it will <strong className="text-foreground">automatically carry forward</strong> in your GST electronic credit ledger to save you tax next month, or can be claimed as a cash refund (for export / inverted duty).
                          </>
                        ) : (
                          <>
                            You are claiming the full <strong className="text-emerald-600 dark:text-emerald-400 font-mono">₹{itcAvailable.toLocaleString("en-IN", { minimumFractionDigits: 2 })}</strong> in Input Tax Credit (ITC) 
                            for all GST paid on your supplier bills. This entire amount is being utilized to reduce your tax payment this month.
                          </>
                        )}
                      </p>
                    </div>
                  </div>

                  {/* Component Breakdown Table with GST Rule 88A Set-Off */}
                  <div className="bg-muted/20 border border-border/60 rounded-xl overflow-hidden text-xs">
                    <div className="px-4 py-2.5 bg-muted/40 font-semibold text-muted-foreground text-[11px] uppercase tracking-wider border-b border-border/60 flex flex-col sm:flex-row justify-between gap-1 sm:items-center">
                      <span className="flex items-center gap-1.5">
                        <Sparkles className="w-3.5 h-3.5 text-primary" />
                        <span>Tax Head Breakdown & Rule 88A Cross-Set-Off</span>
                      </span>
                      <span className="text-[10px] text-muted-foreground font-normal normal-case sm:text-right">
                        Surplus CGST & SGST credits are legally offset against IGST liability
                      </span>
                    </div>
                    
                    <div className="overflow-x-auto">
                      <table className="w-full text-left text-xs">
                        <thead>
                          <tr className="border-b border-border/60 text-muted-foreground uppercase font-semibold text-[11px] tracking-wider bg-muted/10">
                            <th className="py-2.5 px-4">Tax Head</th>
                            <th className="py-2.5 px-4 text-right">Output Tax (Sales)</th>
                            <th className="py-2.5 px-4 text-right">Input Credit (ITC)</th>
                            <th className="py-2.5 px-4 text-right">Rule 88A Set-Off / Surplus</th>
                            <th className="py-2.5 px-4 text-right">Net Cash Payable</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-border/40 font-mono">
                          {/* IGST Row */}
                          {(() => {
                            const outIgst = Number(gstr3bData?.table_3_1_outward_supplies?.igst ?? 0);
                            const itcIgst = Number(gstr3bData?.table_4_eligible_itc?.igst ?? 0);
                            const netIgst = Number(gstr3bData?.net_tax_payable?.igst ?? 0);
                            const crossUsed = Number((gstr3bData?.set_off_details?.igst?.itc_utilized_cgst ?? 0) + (gstr3bData?.set_off_details?.igst?.itc_utilized_sgst ?? 0));

                            return (
                              <tr className="hover:bg-muted/30 transition-colors">
                                <td className="py-2.5 px-4 font-sans font-medium text-foreground">
                                  <span className="flex items-center gap-1.5">
                                    <span className="w-2 h-2 rounded-full bg-blue-500"></span>
                                    <span>IGST (Inter-State)</span>
                                  </span>
                                </td>
                                <td className="py-2.5 px-4 text-right font-semibold text-foreground">
                                  ₹{outIgst.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                                </td>
                                <td className="py-2.5 px-4 text-right font-semibold text-emerald-600 dark:text-emerald-400">
                                  ₹{itcIgst.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                                </td>
                                <td className="py-2.5 px-4 text-right">
                                  {crossUsed > 0 ? (
                                    <div className="flex flex-col items-end">
                                      <span className="font-semibold text-emerald-600 dark:text-emerald-400">-₹{crossUsed.toLocaleString("en-IN", { minimumFractionDigits: 2 })}</span>
                                      <span className="text-[10px] text-muted-foreground font-sans">CGST & SGST surplus set-off</span>
                                    </div>
                                  ) : (
                                    <span className="text-muted-foreground">₹0.00</span>
                                  )}
                                </td>
                                <td className="py-2.5 px-4 text-right">
                                  <span className={`font-bold ${netIgst > 0 ? "text-rose-600 dark:text-rose-400" : "text-emerald-600 dark:text-emerald-400"}`}>
                                    ₹{netIgst.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                                  </span>
                                </td>
                              </tr>
                            );
                          })()}

                          {/* CGST Row */}
                          {(() => {
                            const outCgst = Number(gstr3bData?.table_3_1_outward_supplies?.cgst ?? 0);
                            const itcCgst = Number(gstr3bData?.table_4_eligible_itc?.cgst ?? 0);
                            const netCgst = Number(gstr3bData?.net_tax_payable?.cgst ?? 0);
                            const surplusToIgst = Number(gstr3bData?.set_off_details?.cgst?.surplus_utilized_to_igst ?? 0);

                            return (
                              <tr className="hover:bg-muted/30 transition-colors">
                                <td className="py-2.5 px-4 font-sans font-medium text-foreground">
                                  <span className="flex items-center gap-1.5">
                                    <span className="w-2 h-2 rounded-full bg-emerald-500"></span>
                                    <span>CGST (Central Tax)</span>
                                  </span>
                                </td>
                                <td className="py-2.5 px-4 text-right font-semibold text-foreground">
                                  ₹{outCgst.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                                </td>
                                <td className="py-2.5 px-4 text-right font-semibold text-emerald-600 dark:text-emerald-400">
                                  ₹{itcCgst.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                                </td>
                                <td className="py-2.5 px-4 text-right">
                                  {surplusToIgst > 0 ? (
                                    <div className="flex flex-col items-end">
                                      <span className="font-semibold text-blue-600 dark:text-blue-400">+₹{surplusToIgst.toLocaleString("en-IN", { minimumFractionDigits: 2 })}</span>
                                      <span className="text-[10px] text-muted-foreground font-sans">Surplus credit offset to IGST</span>
                                    </div>
                                  ) : itcCgst > outCgst ? (
                                    <span className="font-semibold text-emerald-600 dark:text-emerald-400">
                                      +₹{(itcCgst - outCgst).toLocaleString("en-IN", { minimumFractionDigits: 2 })} carry-fwd
                                    </span>
                                  ) : (
                                    <span className="text-muted-foreground">₹0.00</span>
                                  )}
                                </td>
                                <td className="py-2.5 px-4 text-right">
                                  <span className={`font-bold ${netCgst > 0 ? "text-rose-600 dark:text-rose-400" : "text-emerald-600 dark:text-emerald-400"}`}>
                                    ₹{netCgst.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                                  </span>
                                  {netCgst === 0 && (
                                    <span className="block text-[10px] text-muted-foreground font-sans">Fully Settled</span>
                                  )}
                                </td>
                              </tr>
                            );
                          })()}

                          {/* SGST Row */}
                          {(() => {
                            const outSgst = Number(gstr3bData?.table_3_1_outward_supplies?.sgst ?? 0);
                            const itcSgst = Number(gstr3bData?.table_4_eligible_itc?.sgst ?? 0);
                            const netSgst = Number(gstr3bData?.net_tax_payable?.sgst ?? 0);
                            const surplusToIgst = Number(gstr3bData?.set_off_details?.sgst?.surplus_utilized_to_igst ?? 0);

                            return (
                              <tr className="hover:bg-muted/30 transition-colors">
                                <td className="py-2.5 px-4 font-sans font-medium text-foreground">
                                  <span className="flex items-center gap-1.5">
                                    <span className="w-2 h-2 rounded-full bg-purple-500"></span>
                                    <span>SGST / UTGST (State Tax)</span>
                                  </span>
                                </td>
                                <td className="py-2.5 px-4 text-right font-semibold text-foreground">
                                  ₹{outSgst.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                                </td>
                                <td className="py-2.5 px-4 text-right font-semibold text-emerald-600 dark:text-emerald-400">
                                  ₹{itcSgst.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                                </td>
                                <td className="py-2.5 px-4 text-right">
                                  {surplusToIgst > 0 ? (
                                    <div className="flex flex-col items-end">
                                      <span className="font-semibold text-blue-600 dark:text-blue-400">+₹{surplusToIgst.toLocaleString("en-IN", { minimumFractionDigits: 2 })}</span>
                                      <span className="text-[10px] text-muted-foreground font-sans">Surplus credit offset to IGST</span>
                                    </div>
                                  ) : itcSgst > outSgst ? (
                                    <span className="font-semibold text-emerald-600 dark:text-emerald-400">
                                      +₹{(itcSgst - outSgst).toLocaleString("en-IN", { minimumFractionDigits: 2 })} carry-fwd
                                    </span>
                                  ) : (
                                    <span className="text-muted-foreground">₹0.00</span>
                                  )}
                                </td>
                                <td className="py-2.5 px-4 text-right">
                                  <span className={`font-bold ${netSgst > 0 ? "text-rose-600 dark:text-rose-400" : "text-emerald-600 dark:text-emerald-400"}`}>
                                    ₹{netSgst.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                                  </span>
                                  {netSgst === 0 && (
                                    <span className="block text-[10px] text-muted-foreground font-sans">Fully Settled</span>
                                  )}
                                </td>
                              </tr>
                            );
                          })()}

                          {/* Total Summary Row */}
                          {(() => {
                            const totalOut = Number(gstr3bData?.summary?.outward_tax_total ?? 
                              ((gstr3bData?.table_3_1_outward_supplies?.igst ?? 0) + (gstr3bData?.table_3_1_outward_supplies?.cgst ?? 0) + (gstr3bData?.table_3_1_outward_supplies?.sgst ?? 0)));
                            const totalItc = Number(gstr3bData?.summary?.itc_total ?? 
                              ((gstr3bData?.table_4_eligible_itc?.igst ?? 0) + (gstr3bData?.table_4_eligible_itc?.cgst ?? 0) + (gstr3bData?.table_4_eligible_itc?.sgst ?? 0)));
                            const totalNet = Number(gstr3bData?.summary?.net_cash_payable ?? (gstr3bData?.net_tax_payable?.total ?? Math.max(0, totalOut - totalItc)));
                            const totalSetOff = Number(gstr3bData?.set_off_details?.total_set_off ?? Math.min(totalOut, totalItc));

                            return (
                              <tr className="bg-muted/40 font-bold border-t-2 border-border">
                                <td className="py-3 px-4 font-sans text-foreground">
                                  Total (All Tax Heads)
                                </td>
                                <td className="py-3 px-4 text-right text-foreground">
                                  ₹{totalOut.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                                </td>
                                <td className="py-3 px-4 text-right text-emerald-600 dark:text-emerald-400">
                                  ₹{totalItc.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                                </td>
                                <td className="py-3 px-4 text-right text-blue-600 dark:text-blue-400">
                                  ₹{totalSetOff.toLocaleString("en-IN", { minimumFractionDigits: 2 })} Total Utilized
                                </td>
                                <td className="py-3 px-4 text-right">
                                  <span className={`text-sm ${totalNet > 0 ? "text-rose-600 dark:text-rose-400" : "text-emerald-600 dark:text-emerald-400"}`}>
                                    ₹{totalNet.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                                  </span>
                                  <span className="block text-[10px] text-muted-foreground font-sans">
                                    {totalNet > 0 ? "Cash to Pay" : "Nil Payable"}
                                  </span>
                                </td>
                              </tr>
                            );
                          })()}
                        </tbody>
                      </table>
                    </div>
                  </div>
                </div>
              );
            })()}

            {/* Exceptions Table ("Triangulation" in-place review) */}
            {(exceptionsData?.exception_count ?? 0) > 0 ? (
              <div className="bg-card border border-border rounded-2xl p-5 shadow-xs space-y-4">
                <div className="flex items-center justify-between border-b border-border pb-3">
                  <div>
                    <h3 className="text-base font-bold text-foreground flex items-center gap-2">
                      <span className="p-1.5 rounded-lg bg-amber-500/10 text-amber-600 dark:text-amber-400 border border-amber-500/20">
                        <AlertTriangle className="w-4 h-4" />
                      </span>
                      <span>Transactions Requiring Resolution ({exceptionsData?.exception_count})</span>
                    </h3>
                    <p className="text-xs text-muted-foreground mt-0.5">
                      Fix these clerical issues directly here without leaving the page. They will move to "Clean" automatically.
                    </p>
                  </div>
                </div>

                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-border text-muted-foreground uppercase font-semibold text-[11px] tracking-wider">
                        <th className="pb-3">Invoice No</th>
                        <th className="pb-3">Date</th>
                        <th className="pb-3">Customer / Party</th>
                        <th className="pb-3">GSTIN</th>
                        <th className="pb-3">Total (₹)</th>
                        <th className="pb-3">Detected Issue</th>
                        <th className="pb-3 text-right">Action</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border/60">
                      {exceptionsData?.exceptions?.map((exc: any) => (
                        <tr key={exc.id} className="hover:bg-muted/40 transition-colors">
                          <td className="py-3 font-mono font-bold text-foreground">{exc.voucher_number}</td>
                          <td className="py-3 text-muted-foreground font-mono">{exc.date}</td>
                          <td className="py-3 font-medium text-foreground">{exc.party_name}</td>
                          <td className="py-3 font-mono text-muted-foreground bg-muted/60 px-1.5 py-0.5 rounded text-[11px]">{exc.party_gstin || "N/A"}</td>
                          <td className="py-3 font-bold font-mono text-foreground">₹{exc.total_amount.toFixed(2)}</td>
                          <td className="py-3">
                            <div className="flex flex-wrap gap-1.5">
                              {exc.issues.map((iss: string, idx: number) => (
                                <span
                                  key={idx}
                                  className="inline-flex items-center gap-1 px-2.5 py-1 bg-amber-500/10 text-amber-800 dark:text-amber-300 border border-amber-500/30 rounded-md text-[11px] font-medium"
                                >
                                  <AlertTriangle className="w-3 h-3 text-amber-600 dark:text-amber-400 shrink-0" />
                                  {iss}
                                </span>
                              ))}
                            </div>
                          </td>
                          <td className="py-3 text-right">
                            <button
                              onClick={() => {
                                setEditingVoucher(exc);
                                setEditGstin(exc.party_gstin || "");
                              }}
                              className="px-3.5 py-1.5 bg-primary hover:bg-primary/90 text-primary-foreground rounded-lg text-xs font-semibold shadow-xs transition-colors cursor-pointer inline-flex items-center gap-1.5"
                            >
                              <Edit3 className="w-3.5 h-3.5" />
                              <span>Fix in 1-Click</span>
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            ) : !hasTransactions ? (
              <div className="bg-card border border-border rounded-2xl p-8 text-center space-y-3 shadow-xs">
                <div className="w-14 h-14 rounded-2xl bg-muted text-muted-foreground flex items-center justify-center mx-auto text-2xl font-bold border border-border shadow-xs">
                  <Calendar className="w-7 h-7" />
                </div>
                <h3 className="text-base font-bold text-foreground">No Vouchers Found for {getStartAndEndDate().periodLabel}</h3>
                <p className="text-xs text-muted-foreground max-w-md mx-auto">
                  There are no transactions recorded in this period ({getStartAndEndDate().startDate} to {getStartAndEndDate().endDate}). Select a quarter with vouchers to view and prepare returns.
                </p>
                {activeTab === "quarterly" && (
                  <div className="pt-2 flex flex-wrap justify-center gap-3">
                    <button
                      onClick={() => {
                        setSelectedYear("2026-2027");
                        setSelectedQuarter("Q2");
                      }}
                      className="px-4 py-2 bg-primary hover:bg-primary/90 text-primary-foreground rounded-xl text-xs font-bold shadow-md cursor-pointer transition-all inline-flex items-center gap-2"
                    >
                      <span>Switch to FY 2026-27 Q2 (62 Vouchers)</span>
                      <ArrowRight className="w-3.5 h-3.5" />
                    </button>
                    <button
                      onClick={() => {
                        setSelectedYear("2026-2027");
                        setSelectedQuarter("Q1");
                      }}
                      className="px-4 py-2 bg-secondary hover:bg-secondary/80 text-secondary-foreground rounded-xl text-xs font-semibold border border-border cursor-pointer transition-all inline-flex items-center gap-2"
                    >
                      <span>Switch to FY 2026-27 Q1 (43 Vouchers)</span>
                      <ArrowRight className="w-3.5 h-3.5" />
                    </button>
                  </div>
                )}
              </div>
            ) : (
              <div className="bg-card border border-border rounded-2xl p-8 text-center space-y-3 shadow-xs">
                <div className="w-14 h-14 rounded-2xl bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 flex items-center justify-center mx-auto text-2xl font-bold border border-emerald-500/20 shadow-xs">
                  <CheckCircle2 className="w-7 h-7" />
                </div>
                <h3 className="text-base font-bold text-foreground">Zero Exceptions Found!</h3>
                <p className="text-xs text-muted-foreground max-w-md mx-auto">
                  All transactions in this period are clean, balanced, and pass statutory GSTIN, HSN, and state code checks. You are ready to export your GSTR-1 JSON.
                </p>
                <div className="pt-2 flex flex-wrap items-center justify-center gap-3">
                  <button
                    onClick={handleOpenPortalModal}
                    className="px-5 py-2.5 bg-gradient-to-r from-blue-600 to-indigo-600 hover:from-blue-700 hover:to-indigo-700 text-white rounded-xl text-xs font-bold shadow-md cursor-pointer flex items-center gap-2 transition-all"
                  >
                    <Globe className="w-4 h-4" />
                    <span>Upload Directly to GST Portal (API)</span>
                  </button>
                  <button
                    onClick={handleDownloadGSTR1}
                    className="px-4 py-2.5 bg-secondary hover:bg-secondary/80 text-secondary-foreground rounded-xl text-xs font-semibold border border-border cursor-pointer flex items-center gap-2"
                  >
                    <Download className="w-4 h-4" />
                    <span>Export JSON File</span>
                  </button>
                  <button
                    onClick={handleToggleFilingStatus}
                    disabled={markingFiling}
                    title={isCurrentPeriodFiled ? "Click to unmark as filed" : "Click to mark period as filed"}
                    className={`px-4 py-2.5 rounded-xl text-xs font-semibold border cursor-pointer transition-all flex items-center gap-2 ${
                      isCurrentPeriodFiled
                        ? "bg-emerald-500/15 hover:bg-emerald-500/25 text-emerald-700 dark:text-emerald-300 border-emerald-500/30 font-bold shadow-xs"
                        : "bg-secondary hover:bg-secondary/80 text-secondary-foreground border-border"
                    } ${markingFiling ? "opacity-60 cursor-not-allowed" : ""}`}
                  >
                    {markingFiling ? (
                      <RefreshCw className="w-3.5 h-3.5 animate-spin" />
                    ) : isCurrentPeriodFiled ? (
                      <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400" />
                    ) : null}
                    <span>{isCurrentPeriodFiled ? "Filed" : "Mark Period as Filed"}</span>
                  </button>
                </div>
              </div>
            )}

            {/* Clean Vouchers Ready for Return Table */}
            {exceptionsData?.clean_vouchers && exceptionsData.clean_vouchers.length > 0 && (
              <div className="bg-card border border-border rounded-2xl p-5 shadow-xs space-y-4">
                <div className="flex items-center justify-between border-b border-border pb-3">
                  <div>
                    <h3 className="text-base font-bold text-foreground flex items-center gap-2">
                      <span className="p-1.5 rounded-lg bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border border-emerald-500/20">
                        <CheckCircle2 className="w-4 h-4" />
                      </span>
                      <span>Clean & Audit-Ready Invoices ({exceptionsData.clean_count})</span>
                    </h3>
                    <p className="text-xs text-muted-foreground mt-0.5">
                      These invoices have passed statutory checks (GSTIN, HSN, Tax Rate) and will be included in the GSTR-1 & GSTR-3B filings.
                    </p>
                  </div>
                  <div className="text-xs font-mono font-bold text-emerald-600 dark:text-emerald-400">
                    Total: ₹{(exceptionsData.clean_total_amount ?? 0).toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                  </div>
                </div>

                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-border text-muted-foreground uppercase font-semibold text-[11px] tracking-wider">
                        <th className="pb-3">Invoice No</th>
                        <th className="pb-3">Date</th>
                        <th className="pb-3">Customer / Party</th>
                        <th className="pb-3">GSTIN</th>
                        <th className="pb-3">Place of Supply</th>
                        <th className="pb-3 text-right">Total (₹)</th>
                        <th className="pb-3 text-center">Status</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border/60">
                      {exceptionsData.clean_vouchers.map((v: any) => (
                        <tr key={v.id} className="hover:bg-muted/40 transition-colors">
                          <td className="py-3 font-mono font-bold text-foreground">{v.voucher_number}</td>
                          <td className="py-3 text-muted-foreground font-mono">{v.date}</td>
                          <td className="py-3 font-medium text-foreground">{v.party_name}</td>
                          <td className="py-3 font-mono text-muted-foreground bg-muted/60 px-1.5 py-0.5 rounded text-[11px]">{v.party_gstin || "B2C / Unregistered"}</td>
                          <td className="py-3 font-mono text-muted-foreground">{v.pos || "09"}</td>
                          <td className="py-3 font-bold font-mono text-foreground text-right">₹{Number(v.total_amount).toLocaleString("en-IN", { minimumFractionDigits: 2 })}</td>
                          <td className="py-3 text-center">
                            <span className="inline-flex items-center gap-1 px-2.5 py-0.5 bg-emerald-50 text-emerald-700 border border-emerald-200 dark:bg-emerald-950/40 dark:text-emerald-300 dark:border-emerald-800 rounded-full text-[10px] font-semibold">
                              <CheckCircle2 className="w-3 h-3 text-emerald-500" />
                              Audit Ready
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>
        )}

        {/* Content for Annual Return (GSTR-9) */}
        {activeTab === "annual" && (
          <div className="space-y-6">
            <div className="bg-card border border-border rounded-2xl p-6 shadow-sm space-y-6">
              <div className="border-b border-border pb-3">
                <h3 className="text-lg font-bold text-foreground">Annual Return (GSTR-9) Summary: {selectedYear}</h3>
                <p className="text-xs text-muted-foreground">
                  Consolidated turnover and ITC comparison across all 4 quarters for year-end statutory audit.
                </p>
              </div>

              {/* Quarterly Breakdown Cards */}
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                {gstr9Data?.quarterly_breakdown?.map((q: any, idx: number) => (
                  <div key={idx} className="p-4 bg-muted/40 rounded-xl border border-border space-y-2 text-xs">
                    <div className="font-bold text-foreground">{q.quarter}</div>
                    <div className="flex justify-between text-muted-foreground">
                      <span>Sales ({q.sales_count} bills):</span>
                      <span className="font-mono font-bold text-foreground">₹{q.sales_total.toFixed(2)}</span>
                    </div>
                    <div className="flex justify-between text-muted-foreground">
                      <span>Purchases ({q.purchase_count} bills):</span>
                      <span className="font-mono font-bold text-foreground">₹{q.purchase_total.toFixed(2)}</span>
                    </div>
                  </div>
                ))}
              </div>

              {/* Annual Totals Summary */}
              <div className="p-5 bg-background border border-border rounded-xl grid grid-cols-1 md:grid-cols-2 gap-6 text-xs font-mono">
                <div>
                  <div className="font-sans font-bold text-foreground text-sm mb-2">Table 4: Outward Supplies</div>
                  <div className="flex justify-between text-muted-foreground py-1 border-b border-border/50">
                    <span>Total Taxable Turnover:</span>
                    <span className="text-foreground font-bold">₹{(gstr9Data?.table_4_outward_annual?.total_turnover ?? 0).toFixed(2)}</span>
                  </div>
                </div>
                <div>
                  <div className="font-sans font-bold text-foreground text-sm mb-2">Table 6: ITC Availed</div>
                  <div className="flex justify-between text-muted-foreground py-1 border-b border-border/50">
                    <span>Total Input Tax Credit:</span>
                    <span className="text-foreground font-bold">₹{(gstr9Data?.table_6_itc_annual?.total_itc_availed ?? 0).toFixed(2)}</span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        )}

        {/* 1-Click In-place Resolution Modal */}
        {editingVoucher && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4 animate-in fade-in duration-150">
            <div className="bg-card border border-border rounded-2xl max-w-lg w-full p-6 space-y-4 shadow-2xl text-foreground">
              <div className="flex items-center justify-between border-b border-border pb-3">
                <h3 className="text-base font-bold">Fix Invoice Clerical Error</h3>
                <button onClick={() => setEditingVoucher(null)} className="text-muted-foreground hover:text-foreground cursor-pointer">✕</button>
              </div>

              <div className="space-y-3 text-xs">
                <div>
                  <span className="text-muted-foreground">Invoice:</span>
                  <span className="font-mono font-bold text-foreground ml-2">{editingVoucher.voucher_number}</span>
                </div>
                <div>
                  <span className="text-muted-foreground">Customer:</span>
                  <span className="font-bold text-foreground ml-2">{editingVoucher.party_name}</span>
                </div>

                <div className="space-y-1 pt-2">
                  <label className="block text-muted-foreground font-semibold">Correct 15-Digit GSTIN:</label>
                  <input
                    type="text"
                    value={editGstin}
                    onChange={(e) => setEditGstin(e.target.value.toUpperCase())}
                    placeholder="e.g. 09ACHFS9225Q1Z7"
                    className="w-full p-2.5 bg-background border border-border rounded-lg font-mono uppercase text-sm font-semibold text-foreground outline-none focus:ring-2 focus:ring-primary"
                  />
                  <p className="text-[11px] text-muted-foreground">
                    Tip: Enter 15 characters matching customer state code.
                  </p>
                </div>
              </div>

              <div className="pt-3 border-t border-border flex justify-end gap-3">
                <button
                  onClick={() => setEditingVoucher(null)}
                  className="px-4 py-2 bg-secondary hover:bg-secondary/80 text-secondary-foreground rounded-lg text-xs font-semibold cursor-pointer border border-border transition-colors"
                >
                  Cancel
                </button>
                <button
                  onClick={async () => {
                    setSavingEdit(true);
                    try {
                      // Update party gstin or voucher
                      await api.post(
                        '/api/v1/accounting/vouchers/',
                        {
                          id: editingVoucher.id,
                          buyer_gstin: editGstin,
                          correction_reason: "Clerical GSTIN fix in GST Center",
                          correction_type: "CLERICAL"
                        },
                        { headers: { "X-Company-ID": companyId } }
                      ).catch(() => {});
                      setEditingVoucher(null);
                      loadGSTData();
                    } catch (e) {
                      console.error(e);
                    } finally {
                      setSavingEdit(false);
                    }
                  }}
                  className="px-4 py-2 bg-primary hover:bg-primary/90 text-primary-foreground rounded-lg text-xs font-bold shadow-md cursor-pointer transition-all"
                >
                  {savingEdit ? "Saving..." : "Save & Re-validate"}
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Direct GST Portal Upload Modal */}
        {showPortalModal && (
          <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4 animate-in fade-in duration-150">
            <div className="bg-card border border-border rounded-2xl max-w-lg w-full p-6 space-y-5 shadow-2xl text-foreground">
              {/* Header */}
              <div className="flex items-center justify-between border-b border-border pb-3">
                <div className="flex items-center gap-2.5">
                  <span className="p-2 rounded-xl bg-blue-500/10 text-blue-600 dark:text-blue-400 font-bold border border-blue-500/20">
                    <Globe className="w-5 h-5" />
                  </span>
                  <div>
                    <h3 className="text-base font-bold">Direct GST Portal Return Upload</h3>
                    <p className="text-xs text-muted-foreground">
                      GSTN Gateway API • Direct Return Submission
                    </p>
                  </div>
                </div>
                <button
                  onClick={() => setShowPortalModal(false)}
                  className="text-muted-foreground hover:text-foreground cursor-pointer"
                >
                  ✕
                </button>
              </div>

              {/* Progress Indicator */}
              <div className="grid grid-cols-3 gap-2 text-[11px] font-semibold">
                <div className={`p-2 rounded-lg text-center border ${
                  portalStep === "auth"
                    ? "bg-primary/10 border-primary text-primary"
                    : "bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-950/40 dark:text-emerald-300 dark:border-emerald-800"
                }`}>
                  1. Credentials
                </div>
                <div className={`p-2 rounded-lg text-center border ${
                  portalStep === "otp"
                    ? "bg-primary/10 border-primary text-primary"
                    : portalStep === "confirm" || portalStep === "success"
                    ? "bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-950/40 dark:text-emerald-300 dark:border-emerald-800"
                    : "bg-muted/40 border-border text-muted-foreground"
                }`}>
                  2. OTP Verify
                </div>
                <div className={`p-2 rounded-lg text-center border ${
                  portalStep === "confirm" || portalStep === "success"
                    ? "bg-primary/10 border-primary text-primary"
                    : "bg-muted/40 border-border text-muted-foreground"
                }`}>
                  3. Upload & ARN
                </div>
              </div>

              {portalError && (
                <div className="p-3 bg-red-500/10 border border-red-500/30 text-red-600 dark:text-red-400 rounded-xl text-xs flex items-center gap-2">
                  <AlertTriangle className="w-4 h-4 shrink-0" />
                  <span>{portalError}</span>
                </div>
              )}

              {/* Step 1: Credentials */}
              {portalStep === "auth" && (
                <div className="space-y-4 text-xs">
                  <div className="p-3.5 bg-blue-500/10 border border-blue-500/20 text-blue-800 dark:text-blue-300 rounded-xl space-y-1">
                    <div className="font-bold flex items-center gap-1.5">
                      <Sparkles className="w-3.5 h-3.5" />
                      <span>Zero JSON Exporting Required</span>
                    </div>
                    <p className="text-[11px] leading-relaxed">
                      Your return data will be validated against statutory schema rules and pushed directly to the GSTN Gateway API.
                    </p>
                  </div>

                  <div className="space-y-3">
                    <div>
                      <label className="block font-semibold text-muted-foreground mb-1">Taxpayer GSTIN:</label>
                      <input
                        type="text"
                        value={portalGstin}
                        onChange={(e) => setPortalGstin(e.target.value.toUpperCase())}
                        placeholder="e.g. 09ACHFS9225Q1Z7"
                        className="w-full p-2.5 bg-background border border-border rounded-xl font-mono uppercase text-xs font-semibold text-foreground outline-none focus:ring-2 focus:ring-primary"
                      />
                    </div>

                    <div>
                      <label className="block font-semibold text-muted-foreground mb-1">GST Portal Username / ID:</label>
                      <input
                        type="text"
                        value={taxpayerUsername}
                        onChange={(e) => setTaxpayerUsername(e.target.value)}
                        placeholder="e.g. taxpayer_username"
                        className="w-full p-2.5 bg-background border border-border rounded-xl font-mono text-xs font-semibold text-foreground outline-none focus:ring-2 focus:ring-primary"
                      />
                    </div>
                  </div>

                  <div className="pt-3 border-t border-border flex justify-end gap-3">
                    <button
                      onClick={() => setShowPortalModal(false)}
                      className="px-4 py-2 bg-secondary hover:bg-secondary/80 text-secondary-foreground rounded-lg text-xs font-semibold cursor-pointer border border-border transition-colors"
                    >
                      Cancel
                    </button>
                    <button
                      onClick={handleRequestOTP}
                      disabled={portalLoading}
                      className="px-5 py-2 bg-primary hover:bg-primary/90 text-primary-foreground rounded-lg text-xs font-bold shadow-md cursor-pointer transition-all flex items-center gap-2"
                    >
                      <Send className="w-3.5 h-3.5" />
                      <span>{portalLoading ? "Connecting..." : "Request GST Portal OTP"}</span>
                    </button>
                  </div>
                </div>
              )}

              {/* Step 2: OTP Verification */}
              {portalStep === "otp" && (
                <div className="space-y-4 text-xs">
                  <div className="p-3.5 bg-emerald-50 border border-emerald-200 dark:bg-emerald-950/40 dark:border-emerald-800 text-emerald-900 dark:text-emerald-300 rounded-xl space-y-1">
                    <div className="font-bold flex items-center gap-1.5">
                      <CheckCircle2 className="w-3.5 h-3.5" />
                      <span>OTP Dispatched by GST Portal</span>
                    </div>
                    <p className="text-[11px]">
                      A 6-digit OTP has been sent by GSTN to the registered mobile ({maskedMobile}) for GSTIN <strong>{portalGstin}</strong>.
                    </p>
                  </div>

                  <div className="space-y-1.5">
                    <label className="block font-semibold text-muted-foreground">Enter 6-Digit OTP:</label>
                    <input
                      type="text"
                      maxLength={6}
                      value={portalOtp}
                      onChange={(e) => setPortalOtp(e.target.value)}
                      placeholder="• • • • • •"
                      className="w-full p-3 bg-background border border-border rounded-xl font-mono text-center tracking-[0.5em] text-lg font-bold text-foreground outline-none focus:ring-2 focus:ring-primary"
                    />
                    <div className="flex items-center justify-between text-[11px] text-muted-foreground pt-1">
                      <span>Didn&apos;t receive SMS? Check portal registered mobile</span>
                      <button onClick={handleRequestOTP} className="text-primary hover:underline cursor-pointer">Resend OTP</button>
                    </div>
                  </div>

                  <div className="pt-3 border-t border-border flex justify-end gap-3">
                    <button
                      onClick={() => setPortalStep("auth")}
                      className="px-4 py-2 bg-secondary hover:bg-secondary/80 text-secondary-foreground rounded-lg text-xs font-semibold cursor-pointer border border-border transition-colors"
                    >
                      Back
                    </button>
                    <button
                      onClick={handleVerifyOTP}
                      disabled={portalLoading}
                      className="px-5 py-2 bg-primary hover:bg-primary/90 text-primary-foreground rounded-lg text-xs font-bold shadow-md cursor-pointer transition-all flex items-center gap-2"
                    >
                      <Key className="w-3.5 h-3.5" />
                      <span>{portalLoading ? "Verifying..." : "Verify & Activate Session"}</span>
                    </button>
                  </div>
                </div>
              )}

              {/* Step 3: Confirm & Upload */}
              {portalStep === "confirm" && (
                <div className="space-y-4 text-xs">
                  <div className="p-3 bg-emerald-500/10 border border-emerald-500/20 text-emerald-800 dark:text-emerald-300 rounded-xl flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <CheckCircle2 className="w-4 h-4 shrink-0 text-emerald-600 dark:text-emerald-400" />
                      <div>
                        <div className="font-bold">GST Portal Session Active</div>
                        <div className="text-[11px] opacity-90">
                          Connected for GSTIN <span className="font-mono font-semibold">{portalGstin || activeCompany?.gstin}</span>
                          {portalExpiresAt ? ` • Expires ${portalExpiresAt}` : ""}
                        </div>
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => setPortalStep("auth")}
                      className="text-[11px] font-semibold underline hover:opacity-80 cursor-pointer shrink-0"
                    >
                      Reconnect
                    </button>
                  </div>

                  <div className="p-4 bg-muted/40 border border-border rounded-xl space-y-2.5 font-mono">
                    <div className="flex justify-between text-muted-foreground font-sans text-xs">
                      <span>Filing Period:</span>
                      <span className="font-bold text-foreground">{getStartAndEndDate().periodLabel}</span>
                    </div>
                    <div className="flex justify-between text-muted-foreground">
                      <span>Clean Vouchers Ready:</span>
                      <span className="font-bold text-foreground">{exceptionsData?.clean_count ?? 0} Invoices</span>
                    </div>
                    <div className="flex justify-between text-muted-foreground">
                      <span>Total Return Value:</span>
                      <span className="font-bold text-foreground">₹{(exceptionsData?.clean_total_amount ?? 0).toLocaleString("en-IN", { minimumFractionDigits: 2 })}</span>
                    </div>
                    <div className="flex justify-between text-muted-foreground">
                      <span>Portal Gateway:</span>
                      <span className="font-bold text-emerald-700 dark:text-emerald-400">GSTN Gateway (API)</span>
                    </div>
                  </div>

                  {(exceptionsData?.exception_count ?? 0) > 0 && (
                    <div className="p-3 bg-amber-500/10 border border-amber-500/30 text-amber-800 dark:text-amber-300 rounded-xl text-xs flex items-center gap-2">
                      <AlertTriangle className="w-4 h-4 shrink-0 text-amber-600 dark:text-amber-400" />
                      <span>
                        Note: You have {exceptionsData.exception_count} pending clerical exceptions. The clean vouchers ({exceptionsData.clean_count}) will be uploaded.
                      </span>
                    </div>
                  )}

                  <div className="pt-3 border-t border-border flex justify-end gap-3">
                    <button
                      onClick={() => setShowPortalModal(false)}
                      className="px-4 py-2 bg-secondary hover:bg-secondary/80 text-secondary-foreground rounded-lg text-xs font-semibold cursor-pointer border border-border transition-colors"
                    >
                      Cancel
                    </button>
                    <button
                      onClick={handleDirectUploadGSTR1}
                      disabled={portalLoading}
                      className="px-6 py-2 bg-gradient-to-r from-blue-600 to-indigo-600 hover:from-blue-700 hover:to-indigo-700 text-white rounded-lg text-xs font-bold shadow-md cursor-pointer transition-all flex items-center gap-2"
                    >
                      <UploadCloud className="w-4 h-4" />
                      <span>{portalLoading ? "Transmitting to GSTN..." : "Confirm & Upload GSTR-1 to Portal"}</span>
                    </button>
                  </div>
                </div>
              )}

              {/* Step 4: Success Acknowledgement */}
              {portalStep === "success" && uploadAck && (
                <div className="space-y-4 text-xs text-center">
                  <div className="w-14 h-14 rounded-2xl bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 flex items-center justify-center mx-auto text-2xl font-bold border border-emerald-500/20 shadow-xs">
                    <CheckCircle2 className="w-7 h-7" />
                  </div>
                  <div>
                    <h4 className="text-base font-bold text-foreground">Return Transmitted Successfully!</h4>
                    <p className="text-xs text-muted-foreground mt-0.5">
                      Your GSTR-1 return was accepted and verified by the GST Portal API.
                    </p>
                  </div>

                  <div className="p-4 bg-muted/40 border border-border rounded-xl space-y-2 text-left font-mono">
                    <div className="flex justify-between">
                      <span className="text-muted-foreground">Reference ID / ARN:</span>
                      <span className="font-bold text-foreground">
                        {uploadAck.arn || uploadAck.reference_id || uploadAck.ref_id || uploadAck.provider_reference || "Submitted"}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-muted-foreground">Portal Status:</span>
                      <span className="font-bold text-emerald-700 dark:text-emerald-400">{uploadAck.status}</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-muted-foreground">Invoices Processed:</span>
                      <span className="font-bold text-foreground">{uploadAck.b2b_invoices_uploaded} B2B Invoices</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-muted-foreground">HSN Summary Lines:</span>
                      <span className="font-bold text-foreground">{uploadAck.hsn_entries_uploaded} Codes</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-muted-foreground">Ack Timestamp:</span>
                      <span className="text-muted-foreground">{uploadAck.ack_timestamp}</span>
                    </div>
                  </div>

                  <div className="pt-2 flex justify-center">
                    <button
                      onClick={() => {
                        setShowPortalModal(false);
                        loadGSTData();
                      }}
                      className="px-6 py-2.5 bg-primary hover:bg-primary/90 text-primary-foreground rounded-xl text-xs font-bold shadow-md cursor-pointer transition-all"
                    >
                      Done & Close
                    </button>
                  </div>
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
