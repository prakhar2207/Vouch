"use client";
import React, { useEffect, useState, useRef, useMemo } from "react";
import axios from "axios";
import Link from "next/link";
import { useRouter } from "next/navigation";
import api, { API_BASE_URL } from "@/utils/api";
import { getAccessToken, isAuthenticated, getUser } from "@/utils/auth";
import DashboardLayout from "@/components/DashboardLayout";
import DashboardGSTCard from "@/components/gst/DashboardGSTCard";
import { useShortcuts } from "@/context/ShortcutContext";
import { useCompany } from "@/context/CompanyContext";
import { useBillingEntitlements } from "@/hooks/useBillingEntitlements";
import { useFinancialYear } from "@/context/FinancialYearContext";
import { useAccountingPeriod } from "@/context/PeriodContext";
import {
  LocalAnalyticsEngine,
  LocalDashboardResult,
  SalesForecastResult,
} from "@/lib/analytics/analytics-engine";
import { pullIncrementalChanges, executeClientOutboxSync } from "@/lib/sync/sync-worker";
import { offlineDb } from "@/lib/db/offlineDb";
import { getCompanyFeatureEntitlements } from "@/lib/billing/entitlements";
import {
  Plus,
  Sparkles,
  TrendingUp,
  TrendingDown,
  Info,
  Users,
  Receipt,
  ShoppingCart,
  DollarSign,
  ArrowUpRight,
  ArrowDownRight,
  ArrowRight,
  HelpCircle,
  FileText,
  Boxes,
  Activity,
  CheckCircle2,
  AlertTriangle,
  RefreshCw,
  WifiOff,
  CloudUpload,
  ChevronRight,
  CreditCard,
  Building2,
  Calendar,
  Wallet,
  ShieldCheck,
  ShieldAlert,
  Search,
  Filter,
  BarChart3,
  ArrowLeftRight,
} from "lucide-react";
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  AreaChart,
  Area,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
  ReferenceLine,
} from "recharts";

function getVoucherTypeBadgeClass(type: string): string {
  switch (type) {
    case "SALES":
      return "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/20";
    case "PURCHASE":
      return "bg-blue-500/10 text-blue-600 dark:text-blue-400 border-blue-500/20";
    case "PAYMENT":
      return "bg-rose-500/10 text-rose-600 dark:text-rose-400 border-rose-500/20";
    case "RECEIPT":
      return "bg-teal-500/10 text-teal-600 dark:text-teal-400 border-teal-500/20";
    case "CONTRA":
      return "bg-amber-500/10 text-amber-600 dark:text-amber-400 border-amber-500/20";
    case "JOURNAL":
    default:
      return "bg-purple-500/10 text-purple-600 dark:text-purple-400 border-purple-500/20";
  }
}

function getVoucherStatusBadgeClass(status: string): string {
  switch (status) {
    case "POSTED":
    case "CORRECTED":
      return "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/20";
    case "DRAFT":
      return "bg-amber-500/10 text-amber-600 dark:text-amber-400 border-amber-500/20";
    case "CANCELLED":
    case "REVERSED":
      return "bg-rose-500/10 text-rose-600 dark:text-rose-400 border-rose-500/20";
    default:
      return "bg-muted text-muted-foreground border-border/50";
  }
}

function getCustomerTierBadgeClass(segment: string): string {
  const s = segment.toLowerCase();
  if (s.includes("vip") || s.includes("high")) {
    return "bg-purple-500/10 text-purple-600 dark:text-purple-400 border-purple-500/20";
  }
  if (s.includes("frequent") || s.includes("regular")) {
    return "bg-blue-500/10 text-blue-600 dark:text-blue-400 border-blue-500/20";
  }
  if (s.includes("moderate") || s.includes("growth")) {
    return "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/20";
  }
  return "bg-muted text-muted-foreground border-border/50";
}

function formatCurrencyShort(val: number): string {
  const num = Number(val || 0);
  const abs = Math.abs(num);
  if (abs >= 10000000) return `${(num / 10000000).toFixed(2)}Cr`;
  if (abs >= 100000) return `${(num / 100000).toFixed(1)}L`;
  if (abs >= 1000) return `${(num / 1000).toFixed(0)}k`;
  return `${num.toFixed(0)}`;
}

export type CoverageData = LocalDashboardResult["coverage"];

export interface DashboardVoucher {
  id?: string;
  voucher_number?: string;
  voucherNumber?: string;
  voucher_type?: string;
  voucherType?: string;
  voucher_date?: string;
  voucherDate?: string;
  date?: string;
  party_name?: string;
  partyName?: string;
  narration?: string;
  total_amount?: number | string;
  totalAmount?: number | string;
  status?: string;
  [key: string]: any;
}

export interface HealthReportData {
  health_score?: number;
  health_status?: string;
  status?: string;
  metrics?: {
    critical_findings_count?: number;
    [key: string]: any;
  };
  findings?: Array<any>;
  [key: string]: any;
}

function CustomDailyFlowTooltip({ active, payload }: any) {
  if (active && payload && payload.length) {
    const data = payload[0].payload;
    return (
      <div className="bg-popover/95 backdrop-blur-md border border-border/80 rounded-xl p-3 shadow-xl text-xs space-y-1.5 min-w-[170px] z-50">
        <div className="font-bold text-foreground border-b border-border/50 pb-1 flex items-center justify-between">
          <span>{data.label}</span>
          <span className="text-[10px] text-muted-foreground font-mono">{data.date}</span>
        </div>
        <div className="flex items-center justify-between gap-3 text-emerald-600 dark:text-emerald-400">
          <span className="flex items-center gap-1.5 font-medium">
            <span className="w-2 h-2 rounded-full bg-emerald-500" />
            Inflow (Sales):
          </span>
          <span className="font-mono font-bold">₹{data.inflow.toLocaleString("en-IN")}</span>
        </div>
        <div className="flex items-center justify-between gap-3 text-blue-600 dark:text-blue-400">
          <span className="flex items-center gap-1.5 font-medium">
            <span className="w-2 h-2 rounded-full bg-blue-500" />
            Outflow (Purchases):
          </span>
          <span className="font-mono font-bold">₹{data.outflow.toLocaleString("en-IN")}</span>
        </div>
        <div className="pt-1 border-t border-border/50 flex items-center justify-between gap-3 font-semibold">
          <span className="text-muted-foreground">Net Day Flow:</span>
          <span className={`font-mono ${data.netFlow >= 0 ? "text-emerald-600 dark:text-emerald-400" : "text-rose-600 dark:text-rose-400"}`}>
            {data.netFlow >= 0 ? "+₹" : "-₹"}{Math.abs(data.netFlow).toLocaleString("en-IN")}
          </span>
        </div>
      </div>
    );
  }
  return null;
}

export default function Dashboard() {
  const router = useRouter();
  const { setIsHelpOpen } = useShortcuts();
  const [insights, setInsights] = useState<LocalDashboardResult | null>(null);
  const [vouchers, setVouchers] = useState<DashboardVoucher[]>([]);
  const [coverage, setCoverage] = useState<CoverageData | null>(null);
  const [forecast, setForecast] = useState<SalesForecastResult | null>(null);
  const [healthReport, setHealthReport] = useState<HealthReportData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [syncStatus, setSyncStatus] = useState<"IDLE" | "SYNCING" | "ERROR">("IDLE");
  const [syncMessage, setSyncMessage] = useState("");
  const [pendingMutations, setPendingMutations] = useState(0);
  const [isOnline, setIsOnline] = useState(true);
  const [voucherFilter, setVoucherFilter] = useState<string>("ALL");
  const [voucherSearch, setVoucherSearch] = useState<string>("");
  const [dailyFlowDays, setDailyFlowDays] = useState<7 | 14 | 30>(14);
  const [dailyFlowMode, setDailyFlowMode] = useState<"FLOW" | "NET">("FLOW");
  const [isMigrationBannerDismissed, setIsMigrationBannerDismissed] = useState(false);
  const [hasMounted, setHasMounted] = useState(false);

  useEffect(() => {
    setHasMounted(true);
    // Hard failsafe: ensure full-page loading spinner is dismissed within 1200ms
    const timer = setTimeout(() => {
      setLoading(false);
    }, 1200);
    return () => clearTimeout(timer);
  }, []);

  const { activeCompany, companyId: activeCompanyId } = useCompany();
  const { loading: billingLoading, entitlements: billingEntitlements, trialEligible } = useBillingEntitlements();
  const { activeFY } = useFinancialYear();
  const { fromDate, toDate, displayPeriod, isCustomPeriod } = useAccountingPeriod();
  const loadedCompanyRef = useRef<string | null>(null);

  const effectiveStartDate = fromDate || activeFY?.start_date;
  const effectiveEndDate = toDate || activeFY?.end_date;

  const fyOptions = useMemo(() => ({
    startDate: effectiveStartDate,
    endDate: effectiveEndDate,
    financialYearId: activeFY?.id,
  }), [effectiveStartDate, effectiveEndDate, activeFY?.id]);

  // Load dashboard from local IndexedDB first (<15ms), then run incremental sync in background
  useEffect(() => {
    if (!isAuthenticated()) {
      router.push("/login");
      return;
    }

    const u = getUser();
    if (u?.is_superuser) {
      router.replace("/admin");
      return;
    }

    let isMounted = true;

    async function loadDashboard() {
      try {
        let cid = activeCompanyId;
        if (!cid && typeof window !== "undefined") {
          cid = localStorage.getItem("vouch_active_company_id");
        }
        if (!cid && typeof window !== "undefined") {
          try {
            const cachedListStr = localStorage.getItem("vouch_cached_companies_list");
            if (cachedListStr) {
              const cachedList = JSON.parse(cachedListStr);
              if (Array.isArray(cachedList) && cachedList.length > 0 && cachedList[0]?.id) {
                const firstId = String(cachedList[0].id);
                cid = firstId;
                localStorage.setItem("vouch_active_company_id", firstId);
              }
            }
          } catch {}
        }
        if (!cid) {
          try {
            const entry = await offlineDb.masters.get('all_companies');
            if (entry?.data && Array.isArray(entry.data) && entry.data.length > 0 && entry.data[0]?.id) {
              const firstId = String(entry.data[0].id);
              cid = firstId;
              if (typeof window !== "undefined") {
                localStorage.setItem("vouch_active_company_id", firstId);
              }
            }
          } catch {}
        }
        if (!cid) {
          try {
            const compRes = await api.get('/api/v1/companies/', { timeout: 5000 });
            const companies = Array.isArray(compRes.data) ? compRes.data : (compRes.data?.data || []);
            if (companies.length === 0) {
              if (isMounted) {
                setError("No companies found. Please create a company first.");
                setLoading(false);
              }
              return;
            }
            cid = companies[0].id;
            if (cid && typeof window !== "undefined") {
              localStorage.setItem("vouch_active_company_id", cid);
            }
          } catch (compErr) {
            console.warn("Could not fetch remote companies on startup:", compErr);
          }
        }

        if (!cid) {
          if (isMounted) setLoading(false);
          return;
        }
        const validCid = cid;

        // 1. Instant local read from IndexedDB (<15ms)
        let local: LocalDashboardResult;
        try {
          if (!offlineDb.isOpen()) {
            await offlineDb.open().catch(() => {});
          }
          local = await LocalAnalyticsEngine.getDashboardAnalytics(validCid, fyOptions);
        } catch (dbErr: any) {
          console.warn("Local IndexedDB read failed, attempting recovery:", dbErr);
          try {
            await offlineDb.open();
            local = await LocalAnalyticsEngine.getDashboardAnalytics(validCid, fyOptions);
          } catch (reopenErr) {
            console.error("Local analytics fallback after reopen error:", reopenErr);
            local = LocalAnalyticsEngine.getEmptyDashboard();
          }
        }
        if (isMounted) {
          setInsights(local);
          setVouchers(local.recent_vouchers || []);
          setCoverage(local.coverage);
          let hasCloudForecast = false;
          if (typeof localStorage !== "undefined") {
            try {
              const cachedStr = localStorage.getItem(`vouch_authoritative_forecast_${validCid}_30`);
              if (cachedStr) {
                const cached = JSON.parse(cachedStr);
                if (cached && isMounted) {
                  setForecast(cached);
                  hasCloudForecast = true;
                }
              }
            } catch (e) {}
          }
          if (local.forecast && !hasCloudForecast) {
            setForecast(local.forecast);
          }
          // Check pending outbox mutations
          const pendingCount = await offlineDb.vouchers
            .where("status")
            .equals("PENDING")
            .count()
            .catch(() => 0);
          setPendingMutations(pendingCount);

          // P0: Render immediately from local IndexedDB cache (<20ms).
          // Never block user on a 30-60s loading screen waiting for remote backend sync.
          setLoading(false);
        }

        // 2. Read cached health check from sessionStorage
        let hasValidHealthCache = false;
        if (typeof window !== "undefined") {
          try {
            const cachedHealthStr = sessionStorage.getItem(`vouch_health_${validCid}`);
            if (cachedHealthStr) {
              const cached = JSON.parse(cachedHealthStr);
              if (Date.now() - (cached._cachedAt || 0) < 5 * 60 * 1000) {
                if (isMounted) setHealthReport(cached);
                hasValidHealthCache = true;
              }
            }
          } catch (e) {}
        }

        const loadKey = `${validCid}_${activeFY?.id || ''}_${effectiveStartDate || ''}_${effectiveEndDate || ''}`;
        const isInitialCompanyLoad = loadedCompanyRef.current !== loadKey;
        loadedCompanyRef.current = loadKey;

        // 3. Trigger background incremental delta sync if online (non-blocking)
        if (typeof navigator !== "undefined" && navigator.onLine) {
          if (isInitialCompanyLoad) {
            if (isMounted) {
              setSyncStatus("SYNCING");
              setSyncMessage("Updating local books...");
            }
            
            // Also refresh canonical forecast from server if online and entitled in the background
            getCompanyFeatureEntitlements(validCid).then((features) => {
              if (!isMounted || features.bi_sales_forecast !== true) return;
              api.get(`/api/v1/analytics/forecast/${validCid}/?days=30&company_id=${validCid}`, {
                headers: { "X-Company-ID": validCid },
                timeout: 10000,
              }).then((fRes) => {
                if (isMounted && fRes.data?.success && fRes.data.data) {
                  const cloudForecast = { ...fRes.data.data, is_cloud_authoritative: true };
                  setForecast(cloudForecast);
                  if (typeof localStorage !== "undefined") {
                    try {
                      localStorage.setItem(`vouch_authoritative_forecast_${validCid}_30`, JSON.stringify(cloudForecast));
                    } catch (e) {}
                  }
                }
              }).catch(() => {});
            });

            pullIncrementalChanges(validCid, (msg) => {
              if (isMounted) setSyncMessage(msg);
            }).then(async (res) => {
              if (!isMounted) return;
              if (res.success) {
                const refreshed = await LocalAnalyticsEngine.getDashboardAnalytics(validCid, fyOptions);
                setInsights(refreshed);
                setVouchers(refreshed.recent_vouchers || []);
                setCoverage(refreshed.coverage);
                if (refreshed.forecast) {
                  setForecast((prev: any) => (prev?.is_cloud_authoritative ? prev : refreshed.forecast));
                }
                setSyncStatus("IDLE");
                setSyncMessage("");
              } else {
                setSyncStatus("ERROR");
                setSyncMessage(res.error || "Sync update paused");
              }
            }).catch(() => {
              if (isMounted) {
                setSyncStatus("ERROR");
              }
            });

            // Trigger outbox sync
            executeClientOutboxSync().then(async () => {
              if (isMounted) {
                const cnt = await offlineDb.vouchers
                  .where("status")
                  .equals("PENDING")
                  .count()
                  .catch(() => 0);
                setPendingMutations(cnt);
              }
            });
          }

          // Fetch health check if no valid cache exists
          if (!hasValidHealthCache) {
            api.get(`/api/v1/accounting/health/?company_id=${validCid}`, {
              headers: { "X-Company-ID": validCid },
              timeout: 10000,
            }).then((hRes) => {
              if (isMounted && hRes.data) {
                const reportWithTs = { ...hRes.data, _cachedAt: Date.now() };
                setHealthReport(reportWithTs);
                if (typeof window !== "undefined") {
                  sessionStorage.setItem(`vouch_health_${validCid}`, JSON.stringify(reportWithTs));
                }
              }
            }).catch(() => {});
          }
        } else {
          if (isMounted) {
            setIsOnline(false);
            setLoading(false);
          }
        }
      } catch (err: any) {
        console.error("Dashboard load error:", err);
        if (isMounted) {
          setError(err.message || "Failed to load dashboard data.");
          setLoading(false);
        }
      }
    }

    loadDashboard();

    const handleSyncComplete = async () => {
      const cid = activeCompanyId || (typeof window !== "undefined" ? localStorage.getItem("vouch_active_company_id") : null);
      if (cid) {
        const updated = await LocalAnalyticsEngine.getDashboardAnalytics(cid, fyOptions);
        if (isMounted) {
          setInsights(updated);
          setVouchers(updated.recent_vouchers || []);
          setCoverage(updated.coverage);
          if (updated.forecast) {
            setForecast((prev: any) => (prev?.is_cloud_authoritative ? prev : updated.forecast));
          }
          const cnt = await offlineDb.vouchers
            .where("status")
            .equals("PENDING")
            .count()
            .catch(() => 0);
          setPendingMutations(cnt);
          setSyncStatus("IDLE");
        }
      }
    };

    const handleOnline = () => {
      if (isMounted) setIsOnline(true);
      loadDashboard();
    };

    const handleOffline = () => {
      if (isMounted) setIsOnline(false);
    };

    window.addEventListener("srilekh:sync-complete", handleSyncComplete);
    window.addEventListener("online", handleOnline);
    window.addEventListener("offline", handleOffline);

    return () => {
      isMounted = false;
      window.removeEventListener("srilekh:sync-complete", handleSyncComplete);
      window.removeEventListener("online", handleOnline);
      window.removeEventListener("offline", handleOffline);
    };
  }, [router, activeCompanyId, activeFY?.id, fromDate, toDate, fyOptions]);

  const handleManualSync = async () => {
    const cid = activeCompanyId || (typeof window !== "undefined" ? localStorage.getItem("vouch_active_company_id") : null);
    if (!cid || typeof navigator === "undefined" || !navigator.onLine) return;
    setSyncStatus("SYNCING");
    setSyncMessage("Syncing local books...");
    await executeClientOutboxSync();
    await pullIncrementalChanges(cid, (msg) => setSyncMessage(msg), { force: true });
    const refreshed = await LocalAnalyticsEngine.getDashboardAnalytics(cid, fyOptions);
    setInsights(refreshed);
    setVouchers(refreshed.recent_vouchers || []);
    setCoverage(refreshed.coverage);
    if (refreshed.forecast) {
      setForecast((prev: any) => (prev?.is_cloud_authoritative ? prev : refreshed.forecast));
    }

    api.get(`/api/v1/accounting/health/?company_id=${cid}`, {
      headers: { "X-Company-ID": cid },
      timeout: 10000,
    }).then((hRes) => {
      if (hRes.data) {
        const reportWithTs = { ...hRes.data, _cachedAt: Date.now() };
        setHealthReport(reportWithTs);
        if (typeof window !== "undefined") {
          sessionStorage.setItem(`vouch_health_${cid}`, JSON.stringify(reportWithTs));
        }
      }
    }).catch(() => {});

    setSyncStatus("IDLE");
    setSyncMessage("");
  };

  // Daily Business Flow data computation (Inflow vs Outflow)
  const dailyFlowData = useMemo(() => {
    const series = forecast?.historical_daily_series;
    if (series && series.length > 0) {
      const slice = series.slice(-dailyFlowDays);
      return slice.map((item) => {
        const parts = item.date.split("-");
        let label = item.date;
        if (parts.length === 3) {
          const dObj = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
          label = dObj.toLocaleDateString("en-IN", { day: "numeric", month: "short" });
        }
        const sales = Math.round(Number(item.actual_sales || 0));
        const purchases = Math.round(Number(item.actual_purchases || 0));
        const net = sales - purchases;
        return {
          date: item.date,
          label,
          inflow: sales,
          outflow: purchases,
          netFlow: net,
        };
      });
    }

    // Fallback: build last N days from today if forecast series is empty
    const result: Array<{ date: string; label: string; inflow: number; outflow: number; netFlow: number }> = [];
    const now = new Date();
    for (let i = dailyFlowDays - 1; i >= 0; i--) {
      const d = new Date(now.getTime() - i * 24 * 60 * 60 * 1000);
      const iso = d.toISOString().slice(0, 10);
      const label = d.toLocaleDateString("en-IN", { day: "numeric", month: "short" });
      result.push({
        date: iso,
        label,
        inflow: 0,
        outflow: 0,
        netFlow: 0,
      });
    }
    return result;
  }, [forecast?.historical_daily_series, dailyFlowDays]);

  const dailyFlowSummary = useMemo(() => {
    let totalIn = 0;
    let totalOut = 0;
    let activeDaysCount = 0;
    for (const d of dailyFlowData) {
      totalIn += d.inflow;
      totalOut += d.outflow;
      if (d.inflow > 0 || d.outflow > 0) activeDaysCount++;
    }
    const net = totalIn - totalOut;
    const avgDailyIn = dailyFlowData.length > 0 ? Math.round(totalIn / dailyFlowData.length) : 0;
    return {
      totalIn,
      totalOut,
      net,
      avgDailyIn,
      activeDaysCount,
    };
  }, [dailyFlowData]);

  if (loading) {
    return (
      <DashboardLayout>
        <div className="flex flex-col items-center justify-center min-h-[400px] space-y-3">
          <div className="w-9 h-9 border-3 border-primary border-t-transparent rounded-full animate-spin"></div>
          <div className="text-sm text-muted-foreground font-medium">Opening your books...</div>
        </div>
      </DashboardLayout>
    );
  }

  if (error) {
    return (
      <DashboardLayout>
        <div className="p-6 bg-destructive/10 border border-destructive/20 rounded-2xl text-destructive text-sm max-w-lg mx-auto my-12">
          <div className="font-semibold mb-1">Notice</div>
          {error}
        </div>
      </DashboardLayout>
    );
  }

  const kpis = insights?.kpis || {
    today_sales: 0,
    today_collections: 0,
    money_to_collect: 0,
    bills_to_pay: 0,
    cash_and_bank: 0,
    total_sales: 0,
    total_purchases: 0,
    sales_vouchers_count: 0,
    purchase_vouchers_count: 0,
    total_stock_value: 0,
    total_in_stock_items: 0,
    total_stock_qty: 0,
  };

  const alerts = insights?.actionable_alerts || [];
  const rfmList = insights?.rfm_clusters || [];
  const hasTransactions = vouchers.length > 0;
  const momComparison = forecast?.monthly_comparison?.mom_comparison;
  const currentMonthData = forecast?.monthly_comparison?.current_month;

  // Tri-partite financial calculations (Standard GAAP NWC = Current Assets [Cash + Debtors + Stock] - Current Liabilities [Creditors])
  const netWorkingCapital = (kpis.cash_and_bank || 0) + (kpis.money_to_collect || 0) + (kpis.total_stock_value || 0) - (kpis.bills_to_pay || 0);
  const liquidCashGap = (kpis.cash_and_bank || 0) + (kpis.money_to_collect || 0) - (kpis.bills_to_pay || 0);

  // Derived audit health status
  const healthScore = healthReport?.health_score ?? (healthReport ? 100 : 100);
  const isHealthyAudit = healthScore >= 90;
  const isWarningAudit = healthScore >= 70 && healthScore < 90;
  const isCriticalAudit = healthScore < 70;
  const criticalAuditCount = healthReport?.critical_count ?? healthReport?.metrics?.critical_findings_count ?? (isCriticalAudit ? 1 : 0);
  const warningAuditCount = healthReport?.warning_count ?? 0;
  const passedChecksCount = healthReport?.passed_checks_count ?? (isHealthyAudit ? 11 : Math.max(1, 11 - (criticalAuditCount + warningAuditCount)));
  const auditFindings = healthReport?.findings || [];
  const topAuditFinding = auditFindings.find((f: any) => f.severity === "CRITICAL") || auditFindings[0];

  // Filtered transactions for quick search and type filtering
  const filteredVouchers = vouchers.filter((v: any) => {
    const vType = (v.voucherType || v.voucher_type || v.type || "GENERAL").toUpperCase();
    if (voucherFilter !== "ALL" && vType !== voucherFilter) {
      return false;
    }
    if (voucherSearch.trim()) {
      const q = voucherSearch.toLowerCase();
      const voucherNo = String(v.voucherNumber || v.voucher_number || "").toLowerCase();
      const party = String(v.partyName || v.party_name || v.narration || "").toLowerCase();
      return voucherNo.includes(q) || party.includes(q);
    }
    return true;
  });

  return (
    <DashboardLayout>
      <div className="space-y-8 pb-16 max-w-[1600px] mx-auto overflow-x-hidden w-full">
        
        {/* ========================================================= */}
        {/* Top Header & Actions Bar (Fully Responsive)             */}
        {/* ========================================================= */}
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 border-b border-border/40 pb-5">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="text-xl sm:text-2xl lg:text-3xl font-black tracking-tight text-foreground">
                {activeCompany?.name ? activeCompany.name : "Your Business"}
              </h1>

              {/* Live sync & connectivity status */}
              {syncStatus === "SYNCING" ? (
                <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-blue-500/10 text-blue-600 dark:text-blue-400 border border-blue-500/20">
                  <RefreshCw className="w-3 h-3 animate-spin" />
                  <span>Syncing...</span>
                </span>
              ) : !isOnline ? (
                <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-amber-500/10 text-amber-600 dark:text-amber-400 border border-amber-500/20">
                  <WifiOff className="w-3 h-3" />
                  <span>Offline Mode</span>
                </span>
              ) : pendingMutations > 0 ? (
                <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-amber-500/10 text-amber-600 border border-amber-500/20">
                  <CloudUpload className="w-3 h-3" />
                  <span>{pendingMutations} pending</span>
                </span>
              ) : coverage?.lastSyncAt ? (
                <span
                  className="w-2.5 h-2.5 rounded-full bg-emerald-500 ring-4 ring-emerald-500/20 shrink-0"
                  title={`Books synced · ${new Date(coverage.lastSyncAt).toLocaleTimeString()}`}
                />
              ) : null}

              {isOnline && (
                <button
                  type="button"
                  onClick={handleManualSync}
                  disabled={syncStatus === "SYNCING"}
                  className="p-1.5 rounded-lg text-muted-foreground hover:text-foreground hover:bg-muted/80 transition-colors cursor-pointer"
                  title="Refresh Books Data"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${syncStatus === "SYNCING" ? "animate-spin text-primary" : ""}`} />
                </button>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2 text-xs sm:text-sm text-muted-foreground">
              <span>Financial Cockpit</span>
              {isCustomPeriod ? (
                <>
                  <span>•</span>
                  <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-md font-semibold bg-blue-500/10 text-blue-400 border border-blue-500/20 text-xs">
                    <Calendar className="w-3 h-3 text-blue-400" />
                    <span>{displayPeriod}</span>
                  </span>
                </>
              ) : activeFY ? (
                <>
                  <span>•</span>
                  <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md font-semibold bg-muted text-foreground border border-border/60 text-xs">
                    <Calendar className="w-3 h-3 text-muted-foreground" />
                    <span>FY {activeFY.code}</span>
                  </span>
                </>
              ) : null}
              <button
                onClick={() => setIsHelpOpen(true)}
                className="p-1 text-muted-foreground hover:text-foreground rounded-md hover:bg-muted transition-colors cursor-pointer inline-flex items-center"
                title="Help & Shortcuts (F1)"
                aria-label="Help & Shortcuts (F1)"
              >
                <HelpCircle className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>

          {/* Quick Action Button Cluster */}
          <div className="grid grid-cols-2 sm:flex sm:flex-wrap items-center gap-2 w-full sm:w-auto">
            <Link
              id="tour-sales-btn"
              href="/sales/new"
              className="inline-flex items-center justify-center gap-1.5 px-3.5 py-2.5 sm:py-2 rounded-xl text-xs sm:text-sm font-semibold bg-emerald-600 hover:bg-emerald-700 text-white shadow-sm transition-all cursor-pointer w-full sm:w-auto"
            >
              <Plus className="w-4 h-4" />
              <span>Sale</span>
              <kbd className="hidden sm:inline-block ml-0.5 px-1 py-0.2 text-[10px] font-mono bg-emerald-700/70 text-emerald-100 rounded">
                F8
              </kbd>
            </Link>

            <Link
              id="tour-purchase-btn"
              href="/purchases/new"
              className="inline-flex items-center justify-center gap-1.5 px-3.5 py-2.5 sm:py-2 rounded-xl text-xs sm:text-sm font-semibold bg-blue-600 hover:bg-blue-700 text-white shadow-sm transition-all cursor-pointer w-full sm:w-auto"
            >
              <Plus className="w-4 h-4" />
              <span>Purchase</span>
              <kbd className="hidden sm:inline-block ml-0.5 px-1 py-0.2 text-[10px] font-mono bg-blue-700/70 text-blue-100 rounded">
                F9
              </kbd>
            </Link>

            <Link
              href="/vouchers?type=RECEIPT"
              className="inline-flex items-center justify-center gap-1.5 px-3 py-2.5 sm:py-2 rounded-xl text-xs sm:text-sm font-semibold bg-card hover:bg-muted text-foreground border border-border/70 transition-all cursor-pointer w-full sm:w-auto"
            >
              <ArrowDownRight className="w-4 h-4 text-emerald-500" />
              <span>Receive</span>
              <kbd className="hidden sm:inline-block ml-0.5 px-1 py-0.2 text-[10px] font-mono bg-muted text-muted-foreground rounded">
                F6
              </kbd>
            </Link>

            <Link
              href="/vouchers?type=PAYMENT"
              className="inline-flex items-center justify-center gap-1.5 px-3 py-2.5 sm:py-2 rounded-xl text-xs sm:text-sm font-semibold bg-card hover:bg-muted text-foreground border border-border/70 transition-all cursor-pointer w-full sm:w-auto"
            >
              <ArrowUpRight className="w-4 h-4 text-rose-500" />
              <span>Pay</span>
              <kbd className="hidden sm:inline-block ml-0.5 px-1 py-0.2 text-[10px] font-mono bg-muted text-muted-foreground rounded">
                F5
              </kbd>
            </Link>
          </div>
        </div>

        {/* Universal Migration Banner for New / Empty Books */}
        {!hasTransactions && !isMigrationBannerDismissed && (
          <div className="relative overflow-hidden rounded-2xl bg-gradient-to-r from-blue-600/10 via-indigo-600/10 to-purple-600/10 border border-blue-500/30 p-5 sm:p-6 shadow-sm animate-in fade-in">
            <div className="flex flex-col md:flex-row md:items-center justify-between gap-5 relative z-10">
              <div className="space-y-2 max-w-2xl">
                <div className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-blue-500/15 text-blue-600 dark:text-blue-400 border border-blue-500/30">
                  <Sparkles className="w-3.5 h-3.5" />
                  <span>Universal Migration Hub</span>
                </div>
                <h2 className="text-lg sm:text-xl font-black text-foreground tracking-tight">
                  Switching to SriLekh? Import your existing books in 1 minute.
                </h2>
                <p className="text-xs sm:text-sm text-muted-foreground leading-relaxed">
                  Seamlessly bring your existing customers, suppliers, inventory items, and opening balances. 
                  Our fault-tolerant parser automatically detects and ingests files from <strong>Tally</strong>, <strong>Vyapar</strong>, <strong>myBillBook</strong>, <strong>Zoho Books</strong>, and <strong>Excel</strong>.
                </p>
                <div className="flex flex-wrap gap-1.5 pt-1">
                  <span className="text-[11px] font-medium px-2 py-0.5 rounded-md bg-card/80 border border-border text-foreground">Tally XML</span>
                  <span className="text-[11px] font-medium px-2 py-0.5 rounded-md bg-card/80 border border-border text-foreground">Vyapar Excel/CSV</span>
                  <span className="text-[11px] font-medium px-2 py-0.5 rounded-md bg-card/80 border border-border text-foreground">myBillBook</span>
                  <span className="text-[11px] font-medium px-2 py-0.5 rounded-md bg-card/80 border border-border text-foreground">Zoho Books</span>
                  <span className="text-[11px] font-medium px-2 py-0.5 rounded-md bg-card/80 border border-border text-foreground">Custom Excel / CSV</span>
                </div>
              </div>

              <div className="flex flex-col sm:flex-row md:flex-col lg:flex-row items-stretch sm:items-center gap-2.5 shrink-0">
                <Link
                  href="/import?welcome=1"
                  className="inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl text-xs sm:text-sm font-bold bg-blue-600 hover:bg-blue-700 text-white shadow-md shadow-blue-600/20 transition-all cursor-pointer"
                >
                  <CloudUpload className="w-4 h-4" />
                  <span>Launch Importer</span>
                  <ArrowRight className="w-4 h-4" />
                </Link>
                <button
                  type="button"
                  onClick={() => setIsMigrationBannerDismissed(true)}
                  className="inline-flex items-center justify-center px-3 py-2 rounded-xl text-xs font-semibold text-muted-foreground hover:text-foreground hover:bg-muted/50 transition-colors cursor-pointer"
                >
                  Dismiss
                </button>
              </div>
            </div>
          </div>
        )}

        {/* ========================================================= */}
        {/* UPFRONT FREE TRIAL & UPGRADE BANNER                       */}
        {/* ========================================================= */}
        {!billingLoading && billingEntitlements && !billingEntitlements.has_paid_access && (
          <div className="rounded-2xl border border-amber-500/30 bg-gradient-to-r from-amber-500/10 via-amber-500/5 to-transparent p-4 sm:p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div className="space-y-1">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wider bg-amber-500/20 text-amber-700 dark:text-amber-300 border border-amber-500/30">
                  <Sparkles className="w-3 h-3" />
                  <span>Free Manual Accounting</span>
                </span>
                <span className="text-xs font-bold text-foreground">
                  {trialEligible
                    ? "Start your 7-Day Free Trial (UPI AutoPay or Card Autopay)"
                    : "Upgrade to Unlock GST, AI OCR & Bank Auto-Reconciliation"}
                </span>
              </div>
              <p className="text-xs text-muted-foreground">
                Manual vouchers, ledgers &amp; inventory are free forever. Unlock GST Portal &amp; ITC Shield, AI OCR scanning, Bank Statement Auto-Reconciliation, and B2B EDI Network with a plan or free trial.
              </p>
            </div>
            <div className="flex items-center gap-2 shrink-0">
              <Link
                href="/pricing"
                className="inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-xl text-xs font-bold bg-amber-500 hover:bg-amber-600 text-slate-950 shadow-sm transition-all whitespace-nowrap"
              >
                <ShieldCheck className="w-3.5 h-3.5" />
                <span>{trialEligible ? "Start 7-Day Free Trial" : "Upgrade Plan"}</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </Link>
            </div>
          </div>
        )}

        {!billingLoading && billingEntitlements?.in_trial && (
          <div className="rounded-2xl border border-emerald-500/30 bg-emerald-500/5 px-4 py-3 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs">
              <ShieldCheck className="w-4 h-4 text-emerald-500 shrink-0" />
              <span className="font-semibold text-foreground">7-Day Free Trial Active (Autopay)</span>
              <span className="text-muted-foreground hidden sm:inline">
                — Full GST, AI OCR &amp; Bank Reconciliation unlocked.
              </span>
            </div>
            <Link
              href="/settings/billing"
              className="text-xs font-semibold text-emerald-600 dark:text-emerald-400 hover:underline whitespace-nowrap"
            >
              Manage Billing →
            </Link>
          </div>
        )}

        {/* ========================================================= */}
        {/* PILLAR 1: 💰 MONEY (Liquidity & Working Capital)          */}
        {/* ========================================================= */}
        <section className="space-y-3.5">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <div className="w-7 h-7 rounded-lg bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 flex items-center justify-center">
                <Wallet className="w-4 h-4" />
              </div>
              <div>
                <h2 className="text-sm sm:text-base font-bold text-foreground">Money & Working Capital</h2>
                <p className="text-xs text-muted-foreground">Liquid cash, customer receivables, and supplier liabilities</p>
              </div>
            </div>
            <Link
              href="/ledgers"
              className="text-xs text-primary hover:underline font-semibold flex items-center gap-1"
            >
              <span>View Ledgers</span>
              <ChevronRight className="w-3.5 h-3.5" />
            </Link>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5">
            {/* 1. Cash & Bank */}
            <Link
              href="/ledgers"
              className="group relative bg-card hover:bg-card/80 border border-border/60 hover:border-blue-500/40 rounded-2xl p-4 sm:p-5 shadow-xs transition-all cursor-pointer overflow-hidden block"
            >
              <div className="absolute top-0 left-0 right-0 h-1 bg-gradient-to-r from-blue-500 to-indigo-500" />
              <div className="flex items-center justify-between text-muted-foreground mb-2">
                <span className="text-xs font-semibold uppercase tracking-wider">Cash & Bank</span>
                <div className="p-2 rounded-xl bg-blue-500/10 text-blue-600 dark:text-blue-400 group-hover:scale-105 transition-transform">
                  <Wallet className="w-4 h-4" />
                </div>
              </div>
              <div className="text-xl sm:text-2xl font-black font-mono tracking-tight text-foreground">
                ₹{(kpis.cash_and_bank || 0).toLocaleString("en-IN", { minimumFractionDigits: 2 })}
              </div>
              <div className="mt-2 pt-2 border-t border-border/40 flex items-center justify-between text-xs text-muted-foreground">
                <span>Available liquidity</span>
                <span className="group-hover:translate-x-0.5 transition-transform text-blue-600 dark:text-blue-400 font-medium">
                  Bank accounts →
                </span>
              </div>
            </Link>

            {/* 2. Sundry Debtors (Money to Collect) */}
            <Link
              href="/sales?filter=unpaid"
              className="group relative bg-card hover:bg-card/80 border border-border/60 hover:border-teal-500/40 rounded-2xl p-4 sm:p-5 shadow-xs transition-all cursor-pointer overflow-hidden block"
            >
              <div className="absolute top-0 left-0 right-0 h-1 bg-gradient-to-r from-teal-500 to-emerald-500" />
              <div className="flex items-center justify-between text-muted-foreground mb-2">
                <span className="text-xs font-semibold uppercase tracking-wider">Money to Collect</span>
                <div className="p-2 rounded-xl bg-teal-500/10 text-teal-600 dark:text-teal-400 group-hover:scale-105 transition-transform">
                  <Users className="w-4 h-4" />
                </div>
              </div>
              <div className="text-xl sm:text-2xl font-black font-mono tracking-tight text-teal-600 dark:text-teal-400">
                ₹{(kpis.money_to_collect || 0).toLocaleString("en-IN", { minimumFractionDigits: 2 })}
              </div>
              <div className="mt-2 pt-2 border-t border-border/40 flex items-center justify-between text-xs text-muted-foreground">
                <span>Customer receivables</span>
                <span className="group-hover:translate-x-0.5 transition-transform text-teal-600 dark:text-teal-400 font-medium">
                  Unpaid Invoices →
                </span>
              </div>
            </Link>

            {/* 3. Sundry Creditors (Bills to Pay) */}
            <Link
              href="/purchases?filter=unpaid"
              className="group relative bg-card hover:bg-card/80 border border-border/60 hover:border-rose-500/40 rounded-2xl p-4 sm:p-5 shadow-xs transition-all cursor-pointer overflow-hidden block"
            >
              <div className="absolute top-0 left-0 right-0 h-1 bg-gradient-to-r from-rose-500 to-orange-500" />
              <div className="flex items-center justify-between text-muted-foreground mb-2">
                <span className="text-xs font-semibold uppercase tracking-wider">Bills to Pay</span>
                <div className="p-2 rounded-xl bg-rose-500/10 text-rose-600 dark:text-rose-400 group-hover:scale-105 transition-transform">
                  <FileText className="w-4 h-4" />
                </div>
              </div>
              <div className="text-xl sm:text-2xl font-black font-mono tracking-tight text-rose-600 dark:text-rose-400">
                ₹{(kpis.bills_to_pay || 0).toLocaleString("en-IN", { minimumFractionDigits: 2 })}
              </div>
              <div className="mt-2 pt-2 border-t border-border/40 flex items-center justify-between text-xs text-muted-foreground">
                <span>Supplier liabilities</span>
                <span className="group-hover:translate-x-0.5 transition-transform text-rose-600 dark:text-rose-400 font-medium">
                  Unpaid Bills →
                </span>
              </div>
            </Link>

            {/* 4. Net Working Capital (True Accounting NWC: Assets - Payables) */}
            <div className="relative bg-card border border-border/60 rounded-2xl p-4 sm:p-5 shadow-xs overflow-hidden block">
              <div className={`absolute top-0 left-0 right-0 h-1 ${
                netWorkingCapital >= 0
                  ? "bg-gradient-to-r from-emerald-500 to-teal-500"
                  : "bg-gradient-to-r from-rose-500 to-amber-500"
              }`} />
              <div className="flex items-center justify-between text-muted-foreground mb-2">
                <span className="text-xs font-semibold uppercase tracking-wider">Working Capital</span>
                <div className={`p-2 rounded-xl ${
                  netWorkingCapital >= 0
                    ? "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400"
                    : "bg-rose-500/10 text-rose-600 dark:text-rose-400"
                }`}>
                  <DollarSign className="w-4 h-4" />
                </div>
              </div>
              <div className={`text-xl sm:text-2xl font-black font-mono tracking-tight ${
                netWorkingCapital >= 0 ? "text-emerald-600 dark:text-emerald-400" : "text-rose-600 dark:text-rose-400"
              }`}>
                {netWorkingCapital >= 0 ? "+₹" : "-₹"}{Math.abs(netWorkingCapital).toLocaleString("en-IN", { minimumFractionDigits: 2 })}
              </div>
              <div className="mt-2 pt-2 border-t border-border/40 flex items-center justify-between text-xs text-muted-foreground">
                <span title="(Cash + Debtors + Stock - Payables)">(Assets − Payables)</span>
                <span className={`font-semibold ${netWorkingCapital >= 0 ? "text-emerald-600 dark:text-emerald-400" : "text-rose-600 dark:text-rose-400"}`}>
                  {netWorkingCapital >= 0 ? "Healthy Surplus" : "Working Capital Deficit"}
                </span>
              </div>
              <div className="mt-1.5 pt-1.5 border-t border-border/30 text-[11px] text-muted-foreground flex items-center justify-between">
                <span>Liquid Runway:</span>
                <span className={`font-mono font-semibold ${liquidCashGap >= 0 ? "text-emerald-600 dark:text-emerald-400" : "text-amber-600 dark:text-amber-400"}`}>
                  {liquidCashGap >= 0 ? "+₹" : "-₹"}{Math.abs(liquidCashGap / 100000).toFixed(2)}L
                  <span className="text-muted-foreground font-normal ml-1 font-sans">
                    {liquidCashGap < 0 ? "(Stock backed)" : ""}
                  </span>
                </span>
              </div>
            </div>
          </div>
        </section>

        {/* ========================================================= */}
        {/* PILLAR 2: 📈 PERFORMANCE (Revenue, Run-Rate & Projections)  */}
        {/* ========================================================= */}
        <section className="space-y-3.5">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <div className="w-7 h-7 rounded-lg bg-purple-500/10 text-purple-600 dark:text-purple-400 flex items-center justify-center">
                <TrendingUp className="w-4 h-4" />
              </div>
              <div>
                <h2 className="text-sm sm:text-base font-bold text-foreground">Performance & Projections</h2>
                <p className="text-xs text-muted-foreground">Sales pacing, run-rate forecast, and daily business cash flow</p>
              </div>
            </div>
            <Link
              href="/analytics"
              className="text-xs text-primary hover:underline font-semibold flex items-center gap-1"
            >
              <span>Analytics Hub</span>
              <ChevronRight className="w-3.5 h-3.5" />
            </Link>
          </div>

          {/* Forecast & Sales Pace Banner */}
          <div className="relative overflow-hidden rounded-2xl border border-purple-500/20 bg-gradient-to-br from-purple-500/5 via-card to-blue-500/5 p-4 sm:p-5">
            <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
              <div className="space-y-1.5">
                <div className="flex items-center gap-2">
                  <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-bold bg-purple-500/15 text-purple-600 dark:text-purple-400 border border-purple-500/25">
                    <Sparkles className="w-3.5 h-3.5 text-purple-500" />
                    <span>Sales Pace & Projections</span>
                  </span>
                  {momComparison && (
                    <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-semibold border ${
                      momComparison.pace_status === "BEATING_LAST_MONTH"
                        ? "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/20"
                        : "bg-amber-500/10 text-amber-600 dark:text-amber-400 border-amber-500/20"
                    }`}>
                      {momComparison.pace_status === "BEATING_LAST_MONTH" ? (
                        <TrendingUp className="w-3 h-3" />
                      ) : (
                        <TrendingDown className="w-3 h-3" />
                      )}
                      <span>{momComparison.percentage_change >= 0 ? "+" : ""}{momComparison.percentage_change}% vs Last Month</span>
                    </span>
                  )}
                </div>

                <div className="text-sm sm:text-base font-semibold text-foreground">
                  {currentMonthData ? (
                    <span>
                      Projected Month Total: <strong className="font-mono text-purple-600 dark:text-purple-400">₹{currentMonthData.projected_month_total.toLocaleString("en-IN", { minimumFractionDigits: 2 })}</strong>
                      <span className="text-muted-foreground font-normal text-xs sm:text-sm ml-2">
                        (MTD Actual: ₹{formatCurrencyShort(currentMonthData.mtd_actual_sales)} + Projected: ₹{formatCurrencyShort(currentMonthData.remaining_projected_sales)})
                      </span>
                    </span>
                  ) : (
                    <span>Real-time sales tracking, stock movement, and customer purchasing cycles</span>
                  )}
                </div>

                <p className="text-xs text-muted-foreground max-w-3xl">
                  {momComparison?.summary || "Automated sales projections based on daily sales velocity, seasonal trends, and customer reorder patterns."}
                </p>
              </div>

              <div className="flex items-center gap-3 shrink-0">
                <Link
                  href="/analytics"
                  className="inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs sm:text-sm font-semibold bg-purple-600 hover:bg-purple-700 text-white shadow-sm transition-all cursor-pointer group"
                >
                  <span>Detailed Analytics</span>
                  <ArrowRight className="w-4 h-4 group-hover:translate-x-0.5 transition-transform" />
                </Link>
              </div>
            </div>
          </div>

          {/* Performance Sub-Grid: Left 3 Stats + Right Daily Flow Chart */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
            {/* Left 3 Stats (6 Cols) */}
            <div className="lg:col-span-6 grid grid-cols-1 sm:grid-cols-3 gap-3.5">
              {/* Total Sales */}
              <Link
                href="/sales"
                className="bg-card hover:bg-card/80 border border-border/60 hover:border-emerald-500/40 rounded-2xl p-4 shadow-xs transition-all cursor-pointer flex flex-col justify-between"
              >
                <div>
                  <div className="flex items-center justify-between text-muted-foreground mb-1.5">
                    <span className="text-xs font-semibold uppercase tracking-wider">Total Sales</span>
                    <div className="p-1.5 rounded-lg bg-emerald-500/10 text-emerald-600 dark:text-emerald-400">
                      <Receipt className="w-4 h-4" />
                    </div>
                  </div>
                  <div className="text-lg sm:text-xl font-black font-mono tracking-tight text-foreground">
                    ₹{(kpis.total_sales || 0).toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                  </div>
                </div>
                <div className="mt-2 pt-2 border-t border-border/40 flex items-center justify-between text-xs text-muted-foreground">
                  <span>Today: <strong className="text-foreground font-mono">₹{(kpis.today_sales || 0).toLocaleString("en-IN")}</strong></span>
                  <span className="text-emerald-600 dark:text-emerald-400 font-medium">
                    {kpis.sales_vouchers_count || 0} bills →
                  </span>
                </div>
              </Link>

              {/* Total Purchases */}
              <Link
                href="/purchases"
                className="bg-card hover:bg-card/80 border border-border/60 hover:border-blue-500/40 rounded-2xl p-4 shadow-xs transition-all cursor-pointer flex flex-col justify-between"
              >
                <div>
                  <div className="flex items-center justify-between text-muted-foreground mb-1.5">
                    <span className="text-xs font-semibold uppercase tracking-wider">Purchases</span>
                    <div className="p-1.5 rounded-lg bg-blue-500/10 text-blue-600 dark:text-blue-400">
                      <ShoppingCart className="w-4 h-4" />
                    </div>
                  </div>
                  <div className="text-lg sm:text-xl font-black font-mono tracking-tight text-foreground">
                    ₹{(kpis.total_purchases || 0).toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                  </div>
                </div>
                <div className="mt-2 pt-2 border-t border-border/40 flex items-center justify-between text-xs text-muted-foreground">
                  <span>Suppliers billed</span>
                  <span className="text-blue-600 dark:text-blue-400 font-medium">
                    {kpis.purchase_vouchers_count || 0} bills →
                  </span>
                </div>
              </Link>

              {/* Stock Valuation */}
              <Link
                href="/inventory"
                className="bg-card hover:bg-card/80 border border-border/60 hover:border-purple-500/40 rounded-2xl p-4 shadow-xs transition-all cursor-pointer flex flex-col justify-between"
              >
                <div>
                  <div className="flex items-center justify-between text-muted-foreground mb-1.5">
                    <span className="text-xs font-semibold uppercase tracking-wider">Inventory</span>
                    <div className="p-1.5 rounded-lg bg-purple-500/10 text-purple-600 dark:text-purple-400">
                      <Boxes className="w-4 h-4" />
                    </div>
                  </div>
                  <div className="text-lg sm:text-xl font-black font-mono tracking-tight text-foreground">
                    ₹{(kpis.total_stock_value || 0).toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                  </div>
                </div>
                <div className="mt-2 pt-2 border-t border-border/40 flex items-center justify-between text-xs text-muted-foreground">
                  <span>In stock items</span>
                  <span className="text-purple-600 dark:text-purple-400 font-medium">
                    {kpis.total_in_stock_items || 0} items →
                  </span>
                </div>
              </Link>
            </div>

            {/* Right: Daily Flow Chart Card (6 Cols) */}
            <div className="lg:col-span-6 bg-card border border-border/60 rounded-2xl p-4 sm:p-5 shadow-xs flex flex-col justify-between space-y-3">
              {/* Header with Title, Mode & Range Toggles */}
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2.5">
                <div className="flex items-center gap-2">
                  <div className="p-1.5 rounded-lg bg-emerald-500/10 text-emerald-600 dark:text-emerald-400">
                    <Activity className="w-4 h-4" />
                  </div>
                  <div>
                    <div className="flex items-center gap-2">
                      <h3 className="text-xs sm:text-sm font-bold text-foreground">Daily Business Flow</h3>
                      <span className="text-[10px] bg-muted px-2 py-0.5 rounded-full font-mono text-muted-foreground">
                        Last {dailyFlowDays} Days
                      </span>
                    </div>
                    <p className="text-[11px] text-muted-foreground">
                      Inflow (Sales) vs Outflow (Purchases) activity
                    </p>
                  </div>
                </div>

                {/* Range and Mode controls */}
                <div className="flex items-center gap-2 flex-wrap">
                  {/* Mode Toggle: Flow vs Net */}
                  <div className="flex items-center bg-muted/60 p-0.5 rounded-lg border border-border/40 text-[11px]">
                    <button
                      type="button"
                      onClick={() => setDailyFlowMode("FLOW")}
                      className={`px-2 py-0.5 rounded-md font-medium transition-all cursor-pointer ${
                        dailyFlowMode === "FLOW"
                          ? "bg-background text-foreground shadow-xs font-bold"
                          : "text-muted-foreground hover:text-foreground"
                      }`}
                    >
                      In / Out
                    </button>
                    <button
                      type="button"
                      onClick={() => setDailyFlowMode("NET")}
                      className={`px-2 py-0.5 rounded-md font-medium transition-all cursor-pointer ${
                        dailyFlowMode === "NET"
                          ? "bg-background text-foreground shadow-xs font-bold"
                          : "text-muted-foreground hover:text-foreground"
                      }`}
                    >
                      Net Flow
                    </button>
                  </div>

                  {/* Day range selectors */}
                  <div className="flex items-center bg-muted/60 p-0.5 rounded-lg border border-border/40 text-[11px]">
                    {( [7, 14, 30] as const ).map((days) => (
                      <button
                        key={days}
                        type="button"
                        onClick={() => setDailyFlowDays(days)}
                        className={`px-2 py-0.5 rounded-md font-medium transition-all cursor-pointer ${
                          dailyFlowDays === days
                            ? "bg-primary text-primary-foreground shadow-xs font-bold"
                            : "text-muted-foreground hover:text-foreground"
                        }`}
                      >
                        {days}D
                      </button>
                    ))}
                  </div>
                </div>
              </div>

              {/* KPI Mini-Row for the selected flow window */}
              <div className="flex items-center justify-between text-xs bg-muted/20 px-3 py-1.5 rounded-xl border border-border/30 font-mono">
                <div className="flex items-center gap-1.5 text-emerald-600 dark:text-emerald-400">
                  <span className="w-2 h-2 rounded-full bg-emerald-500" />
                  <span className="text-[11px] font-sans text-muted-foreground">Inflow:</span>
                  <span className="font-bold">₹{formatCurrencyShort(dailyFlowSummary.totalIn)}</span>
                </div>
                <div className="flex items-center gap-1.5 text-blue-600 dark:text-blue-400">
                  <span className="w-2 h-2 rounded-full bg-blue-500" />
                  <span className="text-[11px] font-sans text-muted-foreground">Outflow:</span>
                  <span className="font-bold">₹{formatCurrencyShort(dailyFlowSummary.totalOut)}</span>
                </div>
                <div className="flex items-center gap-1.5">
                  <span className="text-[11px] font-sans text-muted-foreground">Net:</span>
                  <span className={`font-bold ${
                    dailyFlowSummary.net >= 0 ? "text-emerald-600 dark:text-emerald-400" : "text-rose-600 dark:text-rose-400"
                  }`}>
                    {dailyFlowSummary.net >= 0 ? "+₹" : "-₹"}{formatCurrencyShort(Math.abs(dailyFlowSummary.net))}
                  </span>
                </div>
              </div>

              {/* Chart Canvas */}
              <div className="w-full h-[160px] min-w-0">
                {hasMounted ? (
                  dailyFlowMode === "FLOW" ? (
                    <ResponsiveContainer width="100%" height={160} minWidth={0}>
                      <BarChart data={dailyFlowData} margin={{ top: 8, right: 8, left: -20, bottom: 0 }}>
                        <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="hsl(var(--border) / 0.4)" />
                        <XAxis
                          dataKey="label"
                          tickLine={false}
                          axisLine={false}
                          tick={{ fontSize: 10, fill: "hsl(var(--muted-foreground))" }}
                        />
                        <YAxis
                          tickLine={false}
                          axisLine={false}
                          tickFormatter={(v) => v >= 1000 ? `₹${(v / 1000).toFixed(0)}k` : `₹${v}`}
                          tick={{ fontSize: 10, fill: "hsl(var(--muted-foreground))" }}
                        />
                        <Tooltip content={<CustomDailyFlowTooltip />} />
                        <Bar dataKey="inflow" name="Inflow (Sales)" fill="#10b981" radius={[3, 3, 0, 0]} />
                        <Bar dataKey="outflow" name="Outflow (Purchases)" fill="#3b82f6" radius={[3, 3, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  ) : (
                    <ResponsiveContainer width="100%" height={160} minWidth={0}>
                      <AreaChart data={dailyFlowData} margin={{ top: 8, right: 8, left: -20, bottom: 0 }}>
                        <defs>
                          <linearGradient id="netFlowGrad" x1="0" y1="0" x2="0" y2="1">
                            <stop offset="5%" stopColor="#8b5cf6" stopOpacity={0.35} />
                            <stop offset="95%" stopColor="#8b5cf6" stopOpacity={0.0} />
                          </linearGradient>
                        </defs>
                        <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="hsl(var(--border) / 0.4)" />
                        <XAxis
                          dataKey="label"
                          tickLine={false}
                          axisLine={false}
                          tick={{ fontSize: 10, fill: "hsl(var(--muted-foreground))" }}
                        />
                        <YAxis
                          tickLine={false}
                          axisLine={false}
                          tickFormatter={(v) => v >= 1000 || v <= -1000 ? `₹${(v / 1000).toFixed(0)}k` : `₹${v}`}
                          tick={{ fontSize: 10, fill: "hsl(var(--muted-foreground))" }}
                        />
                        <Tooltip content={<CustomDailyFlowTooltip />} />
                        <ReferenceLine y={0} stroke="hsl(var(--border))" strokeDasharray="2 2" />
                        <Area
                          type="monotone"
                          dataKey="netFlow"
                          name="Net Daily Flow"
                          stroke="#8b5cf6"
                          strokeWidth={2}
                          fill="url(#netFlowGrad)"
                        />
                      </AreaChart>
                    </ResponsiveContainer>
                  )
                ) : (
                  <div className="w-full h-full flex items-center justify-center text-xs text-muted-foreground animate-pulse">
                    Loading daily flow chart...
                  </div>
                )}
              </div>

              {/* Footer link to Analytics */}
              <div className="pt-2 border-t border-border/40 flex items-center justify-between text-xs text-muted-foreground">
                <span>Avg Daily Inflow: <strong className="text-foreground font-mono">₹{formatCurrencyShort(dailyFlowSummary.avgDailyIn)}</strong></span>
                <Link
                  href="/analytics"
                  className="text-primary hover:underline font-semibold flex items-center gap-1 transition-colors"
                >
                  <span>Detailed Analytics</span>
                  <ArrowRight className="w-3.5 h-3.5" />
                </Link>
              </div>
            </div>
          </div>
        </section>

        {/* ========================================================= */}
        {/* PILLAR 3: ⚠️ ATTENTION (The FIX Loop: Audits & Alerts)     */}
        {/* ========================================================= */}
        <section className="space-y-3.5">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <div className="w-7 h-7 rounded-lg bg-amber-500/10 text-amber-600 dark:text-amber-400 flex items-center justify-center">
                <AlertTriangle className="w-4 h-4" />
              </div>
              <div>
                <h2 className="text-sm sm:text-base font-bold text-foreground">Attention & Action Required</h2>
                <p className="text-xs text-muted-foreground">Accounting integrity, reconciliation queue, and operational flags</p>
              </div>
            </div>
            <Link
              href="/health"
              className="text-xs text-primary hover:underline font-semibold flex items-center gap-1"
            >
              <span>Audit Hub</span>
              <ChevronRight className="w-3.5 h-3.5" />
            </Link>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {/* Books Health & Accounting Audit Card */}
            <div className={`bg-card border rounded-2xl p-4 sm:p-5 shadow-xs flex flex-col justify-between transition-all ${
              isCriticalAudit
                ? "border-rose-500/30 ring-1 ring-rose-500/15"
                : isWarningAudit
                ? "border-amber-500/30"
                : "border-border/60"
            }`}>
              <div>
                {/* Header with Circular Score Gauge and Status */}
                <div className="flex items-start justify-between gap-3">
                  <div className="flex items-center gap-3.5 min-w-0">
                    {/* Circular Score Gauge */}
                    <div className="relative w-14 h-14 shrink-0 flex items-center justify-center">
                      <svg className="w-14 h-14 -rotate-90" viewBox="0 0 60 60">
                        {/* Background track */}
                        <circle
                          cx="30"
                          cy="30"
                          r="25"
                          className="stroke-muted/60"
                          strokeWidth="5"
                          fill="none"
                        />
                        {/* Progress Arc */}
                        <circle
                          cx="30"
                          cy="30"
                          r="25"
                          className={`transition-all duration-1000 ease-out ${
                            isHealthyAudit
                              ? "stroke-emerald-500"
                              : isWarningAudit
                              ? "stroke-amber-500"
                              : "stroke-rose-500"
                          }`}
                          strokeWidth="5"
                          strokeDasharray={2 * Math.PI * 25}
                          strokeDashoffset={2 * Math.PI * 25 * (1 - (healthReport ? healthScore / 100 : 1))}
                          strokeLinecap="round"
                          fill="none"
                        />
                      </svg>
                      <div className="absolute inset-0 flex flex-col items-center justify-center">
                        <span className={`text-xs font-black font-mono leading-none ${
                          isHealthyAudit
                            ? "text-emerald-600 dark:text-emerald-400"
                            : isWarningAudit
                            ? "text-amber-600 dark:text-amber-400"
                            : "text-rose-600 dark:text-rose-400"
                        }`}>
                          {healthReport ? `${healthScore}%` : "100%"}
                        </span>
                        <span className="text-[8px] text-muted-foreground uppercase font-semibold scale-90">Score</span>
                      </div>
                    </div>

                    <div className="space-y-1 min-w-0">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[10px] font-bold border tracking-wider uppercase ${
                          isCriticalAudit
                            ? "bg-rose-500/15 text-rose-600 dark:text-rose-400 border-rose-500/30"
                            : isWarningAudit
                            ? "bg-amber-500/15 text-amber-600 dark:text-amber-400 border-amber-500/30"
                            : "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 border-emerald-500/30"
                        }`}>
                          {isCriticalAudit && <span className="w-1.5 h-1.5 rounded-full bg-rose-500 animate-pulse" />}
                          {isCriticalAudit ? "CRITICAL RISK" : isWarningAudit ? "NEEDS REVIEW" : "HEALTHY"}
                        </span>
                        <span className="text-[11px] text-muted-foreground font-mono">
                          {passedChecksCount}/11 Checks Passed
                        </span>
                      </div>

                      <h3 className="text-sm font-bold text-foreground truncate">
                        {healthReport ? (
                          isHealthyAudit
                            ? "Books in Great Shape · Zero Discrepancies"
                            : `${criticalAuditCount || 1} Issue${(criticalAuditCount || 1) > 1 ? "s" : ""} Require Audit Action`
                        ) : (
                          "Continuous Double-Entry Verification"
                        )}
                      </h3>
                      <p className="text-xs text-muted-foreground line-clamp-1">
                        {healthReport ? (
                          isHealthyAudit
                            ? "Trial balance, GST tax ledgers, and cash balances verified."
                            : `${criticalAuditCount || 1} critical audit discrepancy affecting ledger integrity.`
                        ) : (
                          "Continuous background verification for debit-credit parity and ledger harmony"
                        )}
                      </p>
                    </div>
                  </div>

                  <Link
                    href="/health"
                    className={`px-3 py-1.5 rounded-xl text-xs font-bold flex items-center gap-1.5 transition-all shrink-0 cursor-pointer shadow-xs ${
                      isCriticalAudit
                        ? "bg-rose-600 hover:bg-rose-700 text-white"
                        : isWarningAudit
                        ? "bg-amber-600 hover:bg-amber-700 text-white"
                        : "bg-primary hover:bg-primary/90 text-primary-foreground"
                    }`}
                  >
                    <span>{isCriticalAudit ? "Fix Audit" : "Review Audit"}</span>
                    <ChevronRight className="w-3.5 h-3.5" />
                  </Link>
                </div>

                {/* Finding Spotlight Banner */}
                {topAuditFinding ? (
                  <div className="mt-3.5 p-3 rounded-xl bg-destructive/10 border border-destructive/20 flex items-start justify-between gap-3">
                    <div className="space-y-1 min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="px-1.5 py-0.2 rounded text-[9px] font-black uppercase tracking-wider bg-destructive/20 text-destructive border border-destructive/30">
                          {topAuditFinding.severity || "CRITICAL"}
                        </span>
                        <span className="text-xs font-bold text-foreground truncate">
                          {topAuditFinding.title}
                        </span>
                      </div>
                      <p className="text-[11px] text-muted-foreground line-clamp-1">
                        {topAuditFinding.suggested_action || topAuditFinding.description || "Discrepancy detected in ledger posting."}
                      </p>
                    </div>
                    <Link
                      href="/health"
                      className="text-xs font-bold text-destructive hover:underline shrink-0 self-center"
                    >
                      Resolve →
                    </Link>
                  </div>
                ) : (
                  <div className="mt-3.5 p-2.5 rounded-xl bg-emerald-500/5 border border-emerald-500/20 flex items-center justify-between text-xs text-emerald-600 dark:text-emerald-400">
                    <div className="flex items-center gap-2">
                      <ShieldCheck className="w-4 h-4 text-emerald-500 shrink-0" />
                      <span>Trial Balance, Debtors/Creditors &amp; Tax Ledgers are fully balanced</span>
                    </div>
                    <span className="text-[10px] text-muted-foreground font-mono">11/11 Verified</span>
                  </div>
                )}
              </div>

              {/* Bottom Multi-Check Status Pills */}
              <div className="mt-3.5 pt-3 border-t border-border/40 grid grid-cols-3 gap-2 text-[11px]">
                <div className="flex items-center gap-1.5 text-muted-foreground">
                  <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500 shrink-0" />
                  <span className="truncate">Trial Balance</span>
                </div>
                <div className="flex items-center gap-1.5 text-muted-foreground">
                  <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500 shrink-0" />
                  <span className="truncate">Debit=Credit</span>
                </div>
                <div className="flex items-center justify-end gap-1.5 text-muted-foreground">
                  {isCriticalAudit ? (
                    <span className="text-rose-500 dark:text-rose-400 font-bold flex items-center gap-1">
                      <AlertTriangle className="w-3 h-3" />
                      <span>Action Due</span>
                    </span>
                  ) : (
                    <span className="text-emerald-600 dark:text-emerald-400 font-semibold flex items-center gap-1">
                      <ShieldCheck className="w-3 h-3" />
                      <span>Engine Active</span>
                    </span>
                  )}
                </div>
              </div>
            </div>

            {/* GST Overview & Quick Return Access */}
            <DashboardGSTCard
              companyId={activeCompany?.id}
              fallbackGstin={activeCompany?.gstin}
            />

            {/* Operational Alerts / Priority Queue */}
            <div className="bg-card border border-border/60 rounded-2xl p-4 sm:p-5 shadow-xs flex flex-col justify-between">
              <div>
                <div className="flex items-center justify-between mb-2.5">
                  <h3 className="text-sm font-bold text-foreground flex items-center gap-1.5">
                    <span>Operational Alerts</span>
                    {alerts.length > 0 && (
                      <span className="px-1.5 py-0.2 rounded-full text-[10px] font-bold bg-amber-500/15 text-amber-600 dark:text-amber-400">
                        {alerts.length}
                      </span>
                    )}
                  </h3>
                  <Link href="/health" className="text-xs text-muted-foreground hover:text-foreground font-medium transition-colors">
                    All alerts →
                  </Link>
                </div>

                <div className="space-y-2">
                  {alerts.length > 0 ? (
                    alerts.slice(0, 3).map((alert: any, idx: number) => (
                      <div
                        key={idx}
                        className="flex items-center gap-2.5 text-xs text-foreground bg-muted/30 px-3 py-2 rounded-xl border border-border/40"
                      >
                        <span className={`w-2 h-2 rounded-full shrink-0 ${
                          alert.message?.toLowerCase().includes("overdue")
                            ? "bg-rose-500"
                            : alert.message?.toLowerCase().includes("low stock")
                            ? "bg-amber-500"
                            : "bg-blue-500"
                        }`} />
                        <span className="truncate">{alert.message}</span>
                      </div>
                    ))
                  ) : (
                    <div className="text-xs text-muted-foreground bg-muted/20 px-3 py-3 rounded-xl border border-dashed border-border/50 text-center">
                      ✓ All clear. No overdue invoices or urgent stock shortages.
                    </div>
                  )}
                </div>
              </div>

              <div className="mt-3 pt-2 text-[11px] text-muted-foreground flex items-center justify-between">
                <span>Health Monitoring</span>
                <span className="font-medium text-emerald-600 dark:text-emerald-400">Active</span>
              </div>
            </div>
          </div>
        </section>

        {/* ========================================================= */}
        {/* RECENT TRANSACTIONS (DO & REVIEW) with Search & Filter   */}
        {/* ========================================================= */}
        <section className="bg-card border border-border/60 rounded-2xl p-4 sm:p-5 shadow-xs space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div>
              <h2 className="text-sm sm:text-base font-bold text-foreground">Recent Transactions</h2>
              <p className="text-xs text-muted-foreground">Search and review posted vouchers in your books</p>
            </div>
            
            <div className="flex flex-wrap items-center gap-2">
              {/* Search Bar */}
              <div className="relative min-w-[200px] flex-1 sm:flex-initial">
                <Search className="w-3.5 h-3.5 text-muted-foreground absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
                <input
                  type="text"
                  placeholder="Search voucher or party..."
                  value={voucherSearch}
                  onChange={(e) => setVoucherSearch(e.target.value)}
                  className="w-full pl-8 pr-3 py-1.5 bg-muted/50 border border-border/60 rounded-xl text-xs text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-primary focus:bg-background transition-all"
                />
              </div>

              {/* Type Filter Buttons */}
              <div className="inline-flex items-center bg-muted/40 p-0.5 rounded-xl border border-border/50 text-xs">
                {(["ALL", "SALES", "PURCHASE", "RECEIPT", "PAYMENT"] as const).map((t) => (
                  <button
                    key={t}
                    type="button"
                    onClick={() => setVoucherFilter(t)}
                    className={`px-2 py-1 rounded-lg text-[11px] font-semibold transition-all cursor-pointer ${
                      voucherFilter === t
                        ? "bg-card text-foreground shadow-xs font-bold"
                        : "text-muted-foreground hover:text-foreground"
                    }`}
                  >
                    {t === "ALL" ? "All" : t.charAt(0) + t.slice(1).toLowerCase()}
                  </button>
                ))}
              </div>

              <Link
                href="/vouchers"
                className="text-xs text-primary hover:underline font-semibold flex items-center gap-1 pl-1"
              >
                <span>View All</span>
                <ChevronRight className="w-3.5 h-3.5" />
              </Link>
            </div>
          </div>

          {/* Mobile View (<640px): Responsive Cards (No sideways scroll required) */}
          <div className="block sm:hidden space-y-2.5">
            {filteredVouchers.slice(0, 8).map((v) => {
              const voucherNo = v.voucherNumber || v.voucher_number || "—";
              const rawDate = v.voucherDate || v.voucher_date || v.date;
              const formattedDate = rawDate
                ? (() => {
                    try {
                      const d = new Date(rawDate);
                      return isNaN(d.getTime())
                        ? rawDate
                        : d.toLocaleDateString("en-IN", { day: "2-digit", month: "short" });
                    } catch {
                      return rawDate;
                    }
                  })()
                : "—";
              const vType = (v.voucherType || v.voucher_type || v.type || "GENERAL").toUpperCase();
              const partyName = v.partyName || v.party_name || v.narration || "General Entry";
              const rawAmount = v.totalAmount !== undefined && v.totalAmount !== null
                ? v.totalAmount
                : (v.total_amount !== undefined && v.total_amount !== null ? v.total_amount : 0);
              const amount = Number(rawAmount) || 0;

              return (
                <div
                  key={v.id || voucherNo}
                  onClick={() => router.push(`/vouchers?search=${encodeURIComponent(voucherNo !== "—" ? voucherNo : "")}`)}
                  className="p-3 rounded-xl bg-muted/30 border border-border/50 hover:bg-muted/60 transition-colors cursor-pointer space-y-1.5"
                >
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <span className={`px-2 py-0.5 rounded text-[10px] font-mono font-bold uppercase border ${getVoucherTypeBadgeClass(vType)}`}>
                        {vType}
                      </span>
                      <span className="font-mono text-xs font-semibold text-foreground">
                        {voucherNo}
                      </span>
                    </div>
                    <span className="font-mono text-sm font-bold text-foreground">
                      ₹{amount.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                    </span>
                  </div>

                  <div className="flex items-center justify-between text-xs text-muted-foreground pt-1">
                    <span className="truncate max-w-[180px] font-medium text-foreground">
                      {partyName}
                    </span>
                    <span className="font-mono text-[11px] shrink-0">
                      {formattedDate}
                    </span>
                  </div>
                </div>
              );
            })}

            {filteredVouchers.length === 0 && (
              <div className="py-8 text-center text-muted-foreground text-xs border border-dashed border-border/60 rounded-xl">
                {voucherSearch || voucherFilter !== "ALL"
                  ? "No vouchers match your filter."
                  : "No vouchers recorded yet."}
              </div>
            )}
          </div>

          {/* Tablet & Desktop View (>=640px): Clean Table */}
          <div className="hidden sm:block overflow-x-auto">
            <table className="w-full text-left text-xs border-collapse">
              <thead>
                <tr className="border-b border-border/60 text-muted-foreground">
                  <th className="py-2.5 font-semibold">Voucher #</th>
                  <th className="py-2.5 font-semibold">Date</th>
                  <th className="py-2.5 font-semibold">Type</th>
                  <th className="py-2.5 font-semibold">Party / Details</th>
                  <th className="py-2.5 font-semibold">Status</th>
                  <th className="py-2.5 font-semibold text-right">Amount</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/30">
                {filteredVouchers.slice(0, 10).map((v) => {
                  const voucherNo = v.voucherNumber || v.voucher_number || "—";
                  const rawDate = v.voucherDate || v.voucher_date || v.date;
                  const formattedDate = rawDate
                    ? (() => {
                        try {
                          const d = new Date(rawDate);
                          return isNaN(d.getTime())
                            ? rawDate
                            : d.toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" });
                        } catch {
                          return rawDate;
                        }
                      })()
                    : "—";
                  const vType = (v.voucherType || v.voucher_type || v.type || "GENERAL").toUpperCase();
                  const partyName = v.partyName || v.party_name || v.narration || "General Entry";
                  const status = v.status || "POSTED";
                  const rawAmount = v.totalAmount !== undefined && v.totalAmount !== null
                    ? v.totalAmount
                    : (v.total_amount !== undefined && v.total_amount !== null ? v.total_amount : 0);
                  const amount = Number(rawAmount) || 0;

                  return (
                    <tr
                      key={v.id || voucherNo}
                      onClick={() => router.push(`/vouchers?search=${encodeURIComponent(voucherNo !== "—" ? voucherNo : "")}`)}
                      className="hover:bg-muted/40 transition-colors cursor-pointer group"
                    >
                      <td className="py-3 font-mono tabular-nums font-semibold text-foreground group-hover:text-primary transition-colors">
                        {voucherNo}
                      </td>
                      <td className="py-3 text-muted-foreground font-mono tabular-nums">
                        {formattedDate}
                      </td>
                      <td className="py-3">
                        <span className={`px-2 py-0.5 rounded text-[11px] font-mono font-semibold uppercase border ${getVoucherTypeBadgeClass(vType)}`}>
                          {vType}
                        </span>
                      </td>
                      <td className="py-3 text-foreground font-medium max-w-[200px] truncate" title={partyName}>
                        {partyName}
                      </td>
                      <td className="py-3">
                        <span className={`px-2 py-0.5 rounded text-[11px] font-semibold border ${getVoucherStatusBadgeClass(status)}`}>
                          {status}
                        </span>
                      </td>
                      <td className="py-3 text-right font-mono tabular-nums font-bold text-foreground">
                        ₹{amount.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                      </td>
                    </tr>
                  );
                })}
                {filteredVouchers.length === 0 && (
                  <tr>
                    <td colSpan={6} className="py-8 text-center text-muted-foreground text-xs">
                      {voucherSearch || voucherFilter !== "ALL" ? (
                        <span>No transactions match the selected filter.</span>
                      ) : (
                        <span>
                          No vouchers posted yet. Press <kbd className="font-mono text-xs bg-muted px-1.5 py-0.5 rounded border border-border/60 font-semibold">F8</kbd> for Sales or <kbd className="font-mono text-xs bg-muted px-1.5 py-0.5 rounded border border-border/60 font-semibold">F9</kbd> for Purchases.
                        </span>
                      )}
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </DashboardLayout>
  );
}
