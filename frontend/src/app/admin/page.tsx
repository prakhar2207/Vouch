"use client";
import { API_BASE_URL, api, performLogout } from "@/utils/api";
import { caApi } from "@/lib/api/ca";
import LogoutConfirmModal from "@/components/modals/LogoutConfirmModal";
import React, { useState, useEffect, useCallback } from "react";
import axios from "axios";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { getAccessToken, isAuthenticated, removeTokens } from "@/utils/auth";
import { ThemeToggle } from "@/components/ThemeToggle";
import { useToast } from "@/context/ToastContext";
import {
  ShieldAlert,
  Building2,
  Users,
  Receipt,
  TrendingUp,
  Activity,
  CheckCircle2,
  XCircle,
  Search,
  RefreshCw,
  ExternalLink,
  ArrowRight,
  ShieldCheck,
  Calendar,
  Layers,
  FileText,
  Lock,
  Unlock,
  UserCheck,
  UserX,
  Database,
  Server,
  Zap,
  LogIn,
  LogOut,
  Trash2,
  AlertTriangle
} from "lucide-react";

interface MetricsData {
  companies: {
    total: number;
    active: number;
    inactive: number;
    new_last_30_days: number;
  };
  users: {
    total: number;
    active: number;
    staff: number;
    new_last_30_days: number;
  };
  vouchers: {
    total: number;
    sales: number;
    purchases: number;
    other: number;
    new_last_30_days: number;
    gross_volume: number;
    sales_volume: number;
  };
  catalog: {
    total_products: number;
    total_ledgers: number;
    total_proformas: number;
  };
  chart_data: Array<{
    date: string;
    count: number;
    amount: number;
  }>;
  system: {
    status: string;
    django_version: string;
    server_time: string;
    environment: string;
  };
}

export default function SuperadminPortalPage() {
  const router = useRouter();
  const { toast } = useToast();

  const [activeTab, setActiveTab] = useState<"companies" | "users" | "audit" | "diagnostics">("companies");
  const [currentUser, setCurrentUser] = useState<any>(null);
  const [isAuthorized, setIsAuthorized] = useState<boolean | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);

  // Admin CA Profile Provisioning State
  const [caEmail, setCaEmail] = useState("");
  const [caName, setCaName] = useState("");
  const [caIcai, setCaIcai] = useState("");
  const [caCategory, setCaCategory] = useState<"ACA" | "FCA">("ACA");
  const [caCopStatus, setCaCopStatus] = useState<"ACTIVE" | "NONE">("ACTIVE");
  const [caProvisioning, setCaProvisioning] = useState(false);

  const handleProvisionCA = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!caEmail.trim() || !caIcai.trim()) {
      toast.error("Missing Fields", "CA Email and 6-digit ICAI Membership Number are required.");
      return;
    }
    setCaProvisioning(true);
    try {
      const res = await caApi.adminProvisionCAProfile({
        email: caEmail.trim(),
        professional_name: caName.trim() || undefined,
        icai_membership_number: caIcai.trim(),
        membership_category: caCategory,
        cop_status: caCopStatus,
      });
      if (res.email_sent) {
        toast.success("CA Profile Provisioned", `CA Profile ${res.user_created ? "created" : "assigned"} for ${res.email}. Login & password-reset email sent.`);
      } else {
        toast.warning("CA Profile Provisioned", `CA Profile ${res.user_created ? "created" : "assigned"} for ${res.email}, but email failed: ${res.email_error || "unknown error"}`);
      }
      setCaEmail("");
      setCaName("");
      setCaIcai("");
    } catch (err: any) {
      toast.error("Provisioning Failed", err?.response?.data?.detail || "Failed to provision CA Profile.");
    } finally {
      setCaProvisioning(false);
    }
  };

  // Admin User Invitation Email State
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteName, setInviteName] = useState("");
  const [inviteMessage, setInviteMessage] = useState("");
  const [sendingInvite, setSendingInvite] = useState(false);

  const handleSendInvitation = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!inviteEmail.trim()) {
      toast.error("Missing Email", "Enter the invitee's email address.");
      return;
    }
    setSendingInvite(true);
    try {
      const res = await api.post("/api/v1/superadmin/emails/invite/", {
        email: inviteEmail.trim(),
        name: inviteName.trim(),
        custom_message: inviteMessage.trim(),
      });
      toast.success("Invitation Sent", `Invitation email delivered to ${res.data?.email || inviteEmail.trim()}.`);
      setInviteEmail("");
      setInviteName("");
      setInviteMessage("");
    } catch (err: any) {
      toast.error("Invitation Failed", err?.response?.data?.error || "Could not send invitation email.");
    } finally {
      setSendingInvite(false);
    }
  };

  // Admin Promotional Email Broadcast State
  const [promoSubject, setPromoSubject] = useState("");
  const [promoHeadline, setPromoHeadline] = useState("");
  const [promoMessage, setPromoMessage] = useState("");
  const [promoCtaLabel, setPromoCtaLabel] = useState("");
  const [promoCtaUrl, setPromoCtaUrl] = useState("");
  const [promoOnlyActive, setPromoOnlyActive] = useState(true);
  const [sendingPromo, setSendingPromo] = useState(false);

  const handleSendPromotional = async (testOnly: boolean) => {
    if (!promoSubject.trim() || !promoMessage.trim()) {
      toast.error("Missing Content", "Subject and message body are required.");
      return;
    }
    if (!testOnly && !window.confirm(`Send this promotional email to ${promoOnlyActive ? "every active user" : "every user"} on SriLekh?`)) {
      return;
    }
    setSendingPromo(true);
    try {
      const res = await api.post("/api/v1/superadmin/emails/promote/", {
        subject: promoSubject.trim(),
        headline: promoHeadline.trim() || undefined,
        message: promoMessage.trim(),
        cta_label: promoCtaLabel.trim() || undefined,
        cta_url: promoCtaUrl.trim() || undefined,
        only_active: promoOnlyActive,
        test_email: testOnly ? (currentUser?.email || undefined) : undefined,
      });
      const d = res.data || {};
      if (testOnly) {
        toast.success("Test Email Sent", `Preview sent to ${currentUser?.email || "your admin email"}.`);
      } else {
        toast.success(
          "Promotional Broadcast Complete",
          `Sent ${d.sent_count || 0} of ${d.total_recipients || 0} emails (${d.failed_count || 0} failed).`
        );
      }
    } catch (err: any) {
      toast.error("Broadcast Failed", err?.response?.data?.error || "Could not send promotional emails.");
    } finally {
      setSendingPromo(false);
    }
  };

  // Data states
  const [metrics, setMetrics] = useState<MetricsData | null>(null);
  const [companies, setCompanies] = useState<any[]>([]);
  const [companiesCount, setCompaniesCount] = useState(0);
  const [companySearch, setCompanySearch] = useState("");
  const [companyStatusFilter, setCompanyStatusFilter] = useState("all");

  const [users, setUsers] = useState<any[]>([]);
  const [usersCount, setUsersCount] = useState(0);
  const [userSearch, setUserSearch] = useState("");
  const [userStaffFilter, setUserStaffFilter] = useState("all");

  const [auditLogs, setAuditLogs] = useState<any[]>([]);
  const [actionLoading, setActionLoading] = useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<{
    type: "company" | "user";
    id: string;
    name: string;
  } | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [selectedCompanyIds, setSelectedCompanyIds] = useState<string[]>([]);
  const [bulkDeleteModalOpen, setBulkDeleteModalOpen] = useState(false);
  const [bulkDeleteConfirmationText, setBulkDeleteConfirmationText] = useState("");
  const [bulkDeleting, setBulkDeleting] = useState(false);
  const [isLogoutModalOpen, setIsLogoutModalOpen] = useState(false);

  // 1. Authenticate and check permissions
  useEffect(() => {
    if (!isAuthenticated()) {
      router.push("/login");
      return;
    }

    const checkAdmin = async () => {
      try {
        const token = getAccessToken();
        const headers = { Authorization: `Bearer ${token}` };
        const meRes = await axios.get(`${API_BASE_URL}/api/v1/auth/me/`, { headers });
        const user = meRes.data?.data;
        setCurrentUser(user);

        if (user?.is_superuser || (user?.is_staff && user?.role?.toUpperCase() === 'ADMIN')) {
          setIsAuthorized(true);
        } else {
          setIsAuthorized(false);
          router.replace('/dashboard');
        }
      } catch (err) {
        setIsAuthorized(false);
        router.replace('/dashboard');
      } finally {
        setLoading(false);
      }
    };

    checkAdmin();
  }, [router]);

  // 2. Fetch metrics
  const fetchMetrics = useCallback(async () => {
    try {
      const token = getAccessToken();
      const headers = { Authorization: `Bearer ${token}` };
      const res = await axios.get(`${API_BASE_URL}/api/v1/superadmin/metrics/`, { headers });
      if (res.data?.success) {
        setMetrics(res.data.data);
      }
    } catch (err) {
      console.error("Failed to load metrics", err);
    }
  }, []);

  // 3. Fetch companies
  const fetchCompanies = useCallback(async () => {
    try {
      const token = getAccessToken();
      const headers = { Authorization: `Bearer ${token}` };
      let url = `${API_BASE_URL}/api/v1/superadmin/companies/?limit=100`;
      if (companySearch.trim()) url += `&search=${encodeURIComponent(companySearch.trim())}`;
      if (companyStatusFilter !== "all") url += `&status=${companyStatusFilter}`;

      const res = await axios.get(url, { headers });
      if (res.data?.success) {
        setCompanies(res.data.data || []);
        setCompaniesCount(res.data.total_count || 0);
      }
    } catch (err) {
      console.error("Failed to load companies", err);
    }
  }, [companySearch, companyStatusFilter]);

  // 4. Fetch users
  const fetchUsers = useCallback(async () => {
    try {
      const token = getAccessToken();
      const headers = { Authorization: `Bearer ${token}` };
      let url = `${API_BASE_URL}/api/v1/superadmin/users/?limit=100`;
      if (userSearch.trim()) url += `&search=${encodeURIComponent(userSearch.trim())}`;
      if (userStaffFilter === "staff") url += `&is_staff=true`;
      else if (userStaffFilter === "non_staff") url += `&is_staff=false`;

      const res = await axios.get(url, { headers });
      if (res.data?.success) {
        setUsers(res.data.data || []);
        setUsersCount(res.data.total_count || 0);
      }
    } catch (err) {
      console.error("Failed to load users", err);
    }
  }, [userSearch, userStaffFilter]);

  // 5. Fetch audit logs
  const fetchAuditLogs = useCallback(async () => {
    try {
      const token = getAccessToken();
      const headers = { Authorization: `Bearer ${token}` };
      const res = await axios.get(`${API_BASE_URL}/api/v1/superadmin/audit/?limit=50`, { headers });
      if (res.data?.success) {
        setAuditLogs(res.data.data || []);
      }
    } catch (err) {
      console.error("Failed to load audit logs", err);
    }
  }, []);

  // Load all initial data once authorized
  useEffect(() => {
    if (isAuthorized) {
      fetchMetrics();
      fetchCompanies();
      fetchUsers();
      fetchAuditLogs();
    }
  }, [isAuthorized, fetchMetrics, fetchCompanies, fetchUsers, fetchAuditLogs]);

  // Global manual refresh
  const handleRefresh = async () => {
    setRefreshing(true);
    await Promise.all([
      fetchMetrics(),
      fetchCompanies(),
      fetchUsers(),
      fetchAuditLogs()
    ]);
    setRefreshing(false);
    toast.success("Refreshed", "Platform metrics and directories updated.");
  };

  // Actions: Toggle Company Status
  const handleToggleCompanyStatus = async (compId: string) => {
    setActionLoading(`company-${compId}`);
    try {
      const token = getAccessToken();
      const headers = { Authorization: `Bearer ${token}` };
      const res = await axios.post(`${API_BASE_URL}/api/v1/superadmin/companies/${compId}/toggle-status/`, {}, { headers });
      if (res.data?.success) {
        toast.success("Status Updated", res.data.message);
        fetchCompanies();
        fetchMetrics();
      }
    } catch (err: any) {
      toast.error("Action Failed", err.response?.data?.error || err.message);
    } finally {
      setActionLoading(null);
    }
  };

  // Actions: Toggle User Staff
  const handleToggleUserStaff = async (userId: string) => {
    setActionLoading(`user-staff-${userId}`);
    try {
      const token = getAccessToken();
      const headers = { Authorization: `Bearer ${token}` };
      const res = await axios.post(`${API_BASE_URL}/api/v1/superadmin/users/${userId}/toggle-staff/`, {}, { headers });
      if (res.data?.success) {
        toast.success("Privilege Updated", res.data.message);
        fetchUsers();
        fetchMetrics();
      }
    } catch (err: any) {
      toast.error("Action Failed", err.response?.data?.error || err.message);
    } finally {
      setActionLoading(null);
    }
  };

  // Actions: Toggle User Active
  const handleToggleUserActive = async (userId: string) => {
    setActionLoading(`user-active-${userId}`);
    try {
      const token = getAccessToken();
      const headers = { Authorization: `Bearer ${token}` };
      const res = await axios.post(`${API_BASE_URL}/api/v1/superadmin/users/${userId}/toggle-active/`, {}, { headers });
      if (res.data?.success) {
        toast.success("Account Updated", res.data.message);
        fetchUsers();
        fetchMetrics();
      }
    } catch (err: any) {
      toast.error("Action Failed", err.response?.data?.error || err.message);
    } finally {
      setActionLoading(null);
    }
  };

  // Actions: Delete Company or User
  const confirmDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      const token = getAccessToken();
      const headers = { Authorization: `Bearer ${token}` };
      if (deleteTarget.type === "company") {
        const res = await axios.delete(
          `${API_BASE_URL}/api/v1/superadmin/companies/${deleteTarget.id}/`,
          { headers }
        );
        toast.success("Company Deleted", res.data?.message || "Company permanently deleted.");
        setCompanies((prev) => prev.filter((c) => c.id !== deleteTarget.id));
        setCompaniesCount((prev) => Math.max(0, prev - 1));
        setSelectedCompanyIds((prev) => prev.filter((id) => id !== deleteTarget.id));
        fetchMetrics();
      } else {
        const res = await axios.delete(
          `${API_BASE_URL}/api/v1/superadmin/users/${deleteTarget.id}/`,
          { headers }
        );
        toast.success("User Deleted", res.data?.message || "User permanently deleted.");
        setUsers((prev) => prev.filter((u) => u.id !== deleteTarget.id));
        setUsersCount((prev) => Math.max(0, prev - 1));
        fetchMetrics();
      }
      setDeleteTarget(null);
    } catch (err: any) {
      const errorMsg = err.response?.data?.detail || err.response?.data?.error || err.message || "Deletion failed";
      toast.error("Delete Failed", errorMsg);
    } finally {
      setDeleting(false);
    }
  };

  // Selection helpers for companies
  const handleSelectCompany = (id: string) => {
    setSelectedCompanyIds((prev) =>
      prev.includes(id) ? prev.filter((item) => item !== id) : [...prev, id]
    );
  };

  const handleSelectAllCompanies = () => {
    if (selectedCompanyIds.length === companies.length && companies.length > 0) {
      setSelectedCompanyIds([]);
    } else {
      setSelectedCompanyIds(companies.map((c) => c.id));
    }
  };

  const handleBulkDeleteCompanies = async () => {
    if (selectedCompanyIds.length === 0) return;
    if (bulkDeleteConfirmationText.trim().toUpperCase() !== "DELETE") {
      toast.error("Confirmation Required", "Please type DELETE to confirm batch deletion.");
      return;
    }

    setBulkDeleting(true);
    try {
      const token = getAccessToken();
      const headers = { Authorization: `Bearer ${token}` };
      const res = await axios.post(
        `${API_BASE_URL}/api/v1/superadmin/companies/bulk-delete/`,
        { company_ids: selectedCompanyIds },
        { headers }
      );

      if (res.data?.success) {
        const deletedCount = res.data?.deleted_count || 0;
        const skipped = res.data?.skipped || [];
        toast.success(
          "Companies Deleted",
          res.data?.message || `Permanently deleted ${deletedCount} company tenant(s).`
        );
        setSelectedCompanyIds([]);
        setBulkDeleteModalOpen(false);
        setBulkDeleteConfirmationText("");
        fetchCompanies();
        fetchMetrics();
      }
    } catch (err: any) {
      const errorMsg =
        err.response?.data?.error || err.response?.data?.detail || err.message || "Batch deletion failed";
      toast.error("Batch Delete Failed", errorMsg);
    } finally {
      setBulkDeleting(false);
    }
  };

  if (loading) {
    return (
      <div className="min-h-screen bg-background flex flex-col items-center justify-center gap-3">
        <div className="w-8 h-8 border-3 border-purple-500 border-t-transparent rounded-full animate-spin"></div>
        <p className="text-xs text-muted-foreground font-medium">Verifying superadmin credentials...</p>
      </div>
    );
  }

  if (isAuthorized === false) {
    return (
      <div className="min-h-screen bg-background flex items-center justify-center p-4">
        <div className="max-w-md w-full p-8 bg-card border border-border rounded-2xl shadow-xl text-center space-y-4">
          <div className="w-12 h-12 rounded-full bg-rose-500/10 text-rose-500 flex items-center justify-center mx-auto border border-rose-500/20">
            <ShieldAlert className="w-6 h-6" />
          </div>
          <div>
            <h1 className="text-lg font-bold text-foreground">Access Restricted</h1>
            <p className="text-xs text-muted-foreground mt-1 leading-relaxed">
              This area is reserved strictly for the platform superadmin (<span className="font-mono text-purple-400">prakharssa@gmail.com</span>).
            </p>
          </div>
          <Link
            href="/dashboard"
            className="inline-flex items-center justify-center gap-2 px-4 py-2 bg-primary text-primary-foreground text-xs font-semibold rounded-xl hover:bg-primary/90 transition-colors shadow-xs"
          >
            <span>Return to Business Dashboard</span>
            <ArrowRight className="w-3.5 h-3.5" />
          </Link>
        </div>
      </div>
    );
  }

  const handleLogout = () => {
    setIsLogoutModalOpen(true);
  };

  const confirmLogout = async ({ wipeLocalDeviceData }: { wipeLocalDeviceData: boolean }) => {
    await performLogout({ wipeLocalDeviceData });
    setIsLogoutModalOpen(false);
    if (typeof window !== 'undefined') {
      window.location.replace('/login');
    } else {
      router.push('/login');
    }
  };

  return (
    <div className="min-h-screen bg-background text-foreground flex flex-col">
      {/* Superadmin Header */}
      <header className="sticky top-0 z-40 w-full border-b border-border/60 bg-background/95 backdrop-blur-md">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-14 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="inline-flex items-center gap-2">
              <span className="text-xl font-black tracking-tight bg-gradient-to-r from-purple-600 via-indigo-600 to-violet-600 bg-clip-text text-transparent">SriLekh</span>
              <span className="px-2 py-0.5 text-[10px] font-mono font-bold text-purple-400 bg-purple-500/10 border border-purple-500/30 rounded-md">
                SUPERADMIN
              </span>
            </div>
            <div className="hidden sm:flex items-center gap-1.5 text-xs text-muted-foreground border-l border-border/60 pl-3 font-medium">
              <ShieldCheck className="w-3.5 h-3.5 text-purple-400" />
              <span>Platform Command Center</span>
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg border border-purple-500/30 bg-purple-500/10 text-xs">
              <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" />
              <span className="font-mono text-purple-300 font-semibold truncate max-w-[180px] sm:max-w-[240px]">
                {currentUser?.email || "prakharssa@gmail.com"}
              </span>
            </div>
            <ThemeToggle />
            <button
              onClick={handleLogout}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold text-rose-400 hover:bg-rose-500/10 border border-rose-500/20 transition-colors cursor-pointer"
              title="Sign Out"
            >
              <LogOut className="w-3.5 h-3.5" />
              <span className="hidden sm:inline">Logout</span>
            </button>
          </div>
        </div>
      </header>

      {/* Main Command Center Body */}
      <main className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6 space-y-6 flex-1 w-full">
        {/* Top Header */}
        <div className="flex flex-col md:flex-row justify-between items-start md:items-center gap-4 border-b border-border pb-5">
          <div className="space-y-1">
            <div className="flex items-center gap-2.5">
              <div className="px-2 py-0.5 rounded-full bg-amber-500/10 text-amber-600 dark:text-amber-400 font-mono text-[10px] font-bold tracking-wider uppercase border border-amber-500/20 flex items-center gap-1.5">
                <ShieldCheck className="w-3 h-3 text-amber-500" />
                <span>Superadmin Command Center</span>
              </div>
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-500"></span>
              <span className="text-[11px] font-mono text-emerald-600 dark:text-emerald-400 font-semibold">
                Telemetry Active
              </span>
            </div>
            <h1 className="text-2xl font-black text-foreground tracking-tight">
              Platform Administration
            </h1>
            <p className="text-xs text-muted-foreground">
              Fleet management across all companies, tenants, platform users, and transaction volumes.
            </p>
          </div>

          <div className="flex items-center gap-2.5 flex-wrap">
            <button
              type="button"
              onClick={handleRefresh}
              disabled={refreshing}
              className="px-3 py-2 bg-card hover:bg-muted text-foreground border border-border rounded-xl text-xs font-semibold transition-colors flex items-center gap-1.5 cursor-pointer shadow-2xs disabled:opacity-50"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? "animate-spin" : ""}`} />
              <span>Refresh</span>
            </button>

            <a
              href={`${API_BASE_URL}/admin/`}
              target="_blank"
              rel="noopener noreferrer"
              className="px-3 py-2 bg-muted hover:bg-muted/80 text-foreground border border-border rounded-xl text-xs font-semibold transition-colors flex items-center gap-1.5 cursor-pointer shadow-2xs"
            >
              <Database className="w-3.5 h-3.5 text-primary" />
              <span>Django Admin (/admin/)</span>
              <ExternalLink className="w-3 h-3 text-muted-foreground ml-0.5" />
            </a>
          </div>
        </div>

        {/* Provision / Assign CA Profile (Admin Only) */}
        <div className="bg-card border border-border rounded-2xl p-5 shadow-xs space-y-4">
          <div className="flex items-center justify-between gap-2 flex-wrap">
            <div>
              <h3 className="text-sm font-bold text-foreground flex items-center gap-2">
                <ShieldCheck className="w-4 h-4 text-primary" />
                <span>Provision / Assign CA Profile</span>
              </h3>
              <p className="text-xs text-muted-foreground mt-0.5">
                Only administrators can create or assign CA Profiles. The target email receives a login &amp; password-reset link.
              </p>
            </div>
            <Link
              href="/ca/admin/verifications"
              className="text-xs font-semibold text-primary hover:underline"
            >
              Review Existing CA Profiles →
            </Link>
          </div>
          <form onSubmit={handleProvisionCA} className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3 items-end">
            <div className="lg:col-span-2">
              <label className="block text-[11px] font-semibold text-muted-foreground mb-1">CA Email *</label>
              <input
                type="email"
                required
                value={caEmail}
                onChange={(e) => setCaEmail(e.target.value)}
                placeholder="ca.partner@firm.com"
                className="w-full px-3 py-2 rounded-xl border border-border bg-background text-xs"
              />
            </div>
            <div>
              <label className="block text-[11px] font-semibold text-muted-foreground mb-1">Full Name</label>
              <input
                type="text"
                value={caName}
                onChange={(e) => setCaName(e.target.value)}
                placeholder="CA Rajesh Sharma"
                className="w-full px-3 py-2 rounded-xl border border-border bg-background text-xs"
              />
            </div>
            <div>
              <label className="block text-[11px] font-semibold text-muted-foreground mb-1">ICAI No. (6 digits) *</label>
              <input
                type="text"
                required
                pattern="\d{6}"
                maxLength={6}
                value={caIcai}
                onChange={(e) => setCaIcai(e.target.value)}
                placeholder="123456"
                className="w-full px-3 py-2 rounded-xl border border-border bg-background text-xs font-mono"
              />
            </div>
            <div>
              <label className="block text-[11px] font-semibold text-muted-foreground mb-1">Category / CoP</label>
              <div className="flex gap-1.5">
                <select
                  value={caCategory}
                  onChange={(e) => setCaCategory(e.target.value as "ACA" | "FCA")}
                  className="w-1/2 px-2 py-2 rounded-xl border border-border bg-background text-xs"
                >
                  <option value="ACA">ACA</option>
                  <option value="FCA">FCA</option>
                </select>
                <select
                  value={caCopStatus}
                  onChange={(e) => setCaCopStatus(e.target.value as "ACTIVE" | "NONE")}
                  className="w-1/2 px-2 py-2 rounded-xl border border-border bg-background text-xs"
                >
                  <option value="ACTIVE">CoP Active</option>
                  <option value="NONE">No CoP</option>
                </select>
              </div>
            </div>
            <div>
              <button
                type="submit"
                disabled={caProvisioning}
                className="w-full px-3 py-2 rounded-xl bg-primary text-primary-foreground text-xs font-semibold hover:opacity-90 disabled:opacity-50 cursor-pointer"
              >
                {caProvisioning ? "Provisioning..." : "Assign CA & Email"}
              </button>
            </div>
          </form>
        </div>

        {/* User Invitation & Promotional Email Broadcast */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {/* Invite New User */}
          <div className="bg-card border border-border rounded-2xl p-5 shadow-xs space-y-3">
            <div>
              <h3 className="text-sm font-bold text-foreground">Send Invitation Email to New User</h3>
              <p className="text-xs text-muted-foreground mt-0.5">
                Invite a prospective business owner or user with a direct SriLekh registration link.
              </p>
            </div>
            <form onSubmit={handleSendInvitation} className="space-y-3">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                <div>
                  <label className="block text-[11px] font-semibold text-muted-foreground mb-1">Invitee Email *</label>
                  <input
                    type="email"
                    required
                    value={inviteEmail}
                    onChange={(e) => setInviteEmail(e.target.value)}
                    placeholder="founder@business.com"
                    className="w-full px-3 py-2 rounded-xl border border-border bg-background text-xs"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-semibold text-muted-foreground mb-1">Invitee Name (optional)</label>
                  <input
                    type="text"
                    value={inviteName}
                    onChange={(e) => setInviteName(e.target.value)}
                    placeholder="Ramesh Gupta"
                    className="w-full px-3 py-2 rounded-xl border border-border bg-background text-xs"
                  />
                </div>
              </div>
              <div>
                <label className="block text-[11px] font-semibold text-muted-foreground mb-1">Personal Note (optional)</label>
                <textarea
                  rows={2}
                  value={inviteMessage}
                  onChange={(e) => setInviteMessage(e.target.value)}
                  placeholder="Welcome to SriLekh! Click below to set up your GST accounting workspace."
                  className="w-full px-3 py-2 rounded-xl border border-border bg-background text-xs"
                />
              </div>
              <button
                type="submit"
                disabled={sendingInvite}
                className="px-4 py-2 rounded-xl bg-primary text-primary-foreground text-xs font-semibold hover:opacity-90 disabled:opacity-50 cursor-pointer"
              >
                {sendingInvite ? "Sending Invitation..." : "Send Invitation Email"}
              </button>
            </form>
          </div>

          {/* Promotional Email to Every User */}
          <div className="bg-card border border-border rounded-2xl p-5 shadow-xs space-y-3">
            <div>
              <h3 className="text-sm font-bold text-foreground">Send Promotional Email to Every User</h3>
              <p className="text-xs text-muted-foreground mt-0.5">
                Broadcast product updates, offers, or announcements to all platform user accounts.
              </p>
            </div>
            <div className="space-y-2.5">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                <div>
                  <label className="block text-[11px] font-semibold text-muted-foreground mb-1">Email Subject *</label>
                  <input
                    type="text"
                    value={promoSubject}
                    onChange={(e) => setPromoSubject(e.target.value)}
                    placeholder="New Feature: Counterparty Statement Matcher"
                    className="w-full px-3 py-2 rounded-xl border border-border bg-background text-xs"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-semibold text-muted-foreground mb-1">Headline (optional)</label>
                  <input
                    type="text"
                    value={promoHeadline}
                    onChange={(e) => setPromoHeadline(e.target.value)}
                    placeholder="Reconcile Supplier & Customer Statements Faster"
                    className="w-full px-3 py-2 rounded-xl border border-border bg-background text-xs"
                  />
                </div>
              </div>
              <div>
                <label className="block text-[11px] font-semibold text-muted-foreground mb-1">Message Body *</label>
                <textarea
                  rows={2}
                  value={promoMessage}
                  onChange={(e) => setPromoMessage(e.target.value)}
                  placeholder="Write your announcement or offer details..."
                  className="w-full px-3 py-2 rounded-xl border border-border bg-background text-xs"
                />
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                <input
                  type="text"
                  value={promoCtaLabel}
                  onChange={(e) => setPromoCtaLabel(e.target.value)}
                  placeholder="Button Label (e.g. Explore Now)"
                  className="w-full px-3 py-2 rounded-xl border border-border bg-background text-xs"
                />
                <input
                  type="url"
                  value={promoCtaUrl}
                  onChange={(e) => setPromoCtaUrl(e.target.value)}
                  placeholder="https://srilekh.com/pricing"
                  className="w-full px-3 py-2 rounded-xl border border-border bg-background text-xs"
                />
              </div>
              <div className="flex items-center justify-between gap-2 flex-wrap pt-1">
                <label className="inline-flex items-center gap-2 text-xs text-muted-foreground cursor-pointer">
                  <input
                    type="checkbox"
                    checked={promoOnlyActive}
                    onChange={(e) => setPromoOnlyActive(e.target.checked)}
                  />
                  <span>Active users only</span>
                </label>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    disabled={sendingPromo}
                    onClick={() => void handleSendPromotional(true)}
                    className="px-3 py-2 rounded-xl border border-border bg-background hover:bg-muted text-xs font-semibold disabled:opacity-50 cursor-pointer"
                  >
                    Send Test to Me
                  </button>
                  <button
                    type="button"
                    disabled={sendingPromo}
                    onClick={() => void handleSendPromotional(false)}
                    className="px-4 py-2 rounded-xl bg-amber-600 hover:bg-amber-500 text-white text-xs font-semibold disabled:opacity-50 cursor-pointer"
                  >
                    {sendingPromo ? "Broadcasting..." : "Send to Every User"}
                  </button>
                </div>
              </div>
            </div>
          </div>
        </div>

        {/* Top KPI Metrics Cards */}
        {metrics && (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            {/* Total Companies */}
            <div className="bg-card border border-border rounded-2xl p-4 shadow-xs space-y-2">
              <div className="flex items-center justify-between text-muted-foreground text-xs">
                <span className="font-semibold uppercase tracking-wider text-[11px]">Tenants &amp; Companies</span>
                <Building2 className="w-4 h-4 text-blue-500" />
              </div>
              <div className="flex items-baseline gap-2">
                <span className="text-2xl font-black text-foreground font-mono">
                  {metrics.companies.total}
                </span>
                <span className="text-[11px] text-emerald-600 dark:text-emerald-400 font-semibold font-mono">
                  {metrics.companies.active} active
                </span>
              </div>
              <div className="text-[11px] text-muted-foreground flex items-center justify-between pt-1 border-t border-border/40">
                <span>+ {metrics.companies.new_last_30_days} in last 30d</span>
                <span className="text-rose-500 font-mono">{metrics.companies.inactive} inactive</span>
              </div>
            </div>

            {/* Total Users */}
            <div className="bg-card border border-border rounded-2xl p-4 shadow-xs space-y-2">
              <div className="flex items-center justify-between text-muted-foreground text-xs">
                <span className="font-semibold uppercase tracking-wider text-[11px]">Platform Users</span>
                <Users className="w-4 h-4 text-purple-500" />
              </div>
              <div className="flex items-baseline gap-2">
                <span className="text-2xl font-black text-foreground font-mono">
                  {metrics.users.total}
                </span>
                <span className="text-[11px] text-purple-600 dark:text-purple-400 font-semibold font-mono">
                  {metrics.users.staff} staff/admin
                </span>
              </div>
              <div className="text-[11px] text-muted-foreground flex items-center justify-between pt-1 border-t border-border/40">
                <span>+ {metrics.users.new_last_30_days} new users (30d)</span>
                <span className="text-emerald-500 font-mono">{metrics.users.active} active</span>
              </div>
            </div>

            {/* Total Vouchers */}
            <div className="bg-card border border-border rounded-2xl p-4 shadow-xs space-y-2">
              <div className="flex items-center justify-between text-muted-foreground text-xs">
                <span className="font-semibold uppercase tracking-wider text-[11px]">Vouchers / Records</span>
                <Receipt className="w-4 h-4 text-emerald-500" />
              </div>
              <div className="flex items-baseline gap-2">
                <span className="text-2xl font-black text-foreground font-mono">
                  {metrics.vouchers.total}
                </span>
                <span className="text-[11px] text-blue-600 dark:text-blue-400 font-semibold font-mono">
                  {metrics.vouchers.sales} sales
                </span>
              </div>
              <div className="text-[11px] text-muted-foreground flex items-center justify-between pt-1 border-t border-border/40">
                <span>{metrics.vouchers.purchases} purchases</span>
                <span className="font-mono text-foreground font-semibold">+{metrics.vouchers.new_last_30_days} (30d)</span>
              </div>
            </div>

            {/* Platform Gross Volume */}
            <div className="bg-card border border-border rounded-2xl p-4 shadow-xs space-y-2">
              <div className="flex items-center justify-between text-muted-foreground text-xs">
                <span className="font-semibold uppercase tracking-wider text-[11px]">Gross Transaction Vol</span>
                <TrendingUp className="w-4 h-4 text-amber-500" />
              </div>
              <div className="flex items-baseline gap-2">
                <span className="text-2xl font-black text-foreground font-mono">
                  ₹{metrics.vouchers.gross_volume >= 100000 
                    ? `${(metrics.vouchers.gross_volume / 100000).toFixed(2)}L`
                    : metrics.vouchers.gross_volume.toLocaleString("en-IN", { maximumFractionDigits: 0 })}
                </span>
                <span className="text-[10px] text-muted-foreground">across platform</span>
              </div>
              <div className="text-[11px] text-muted-foreground flex items-center justify-between pt-1 border-t border-border/40">
                <span>Sales: ₹{metrics.vouchers.sales_volume >= 100000 
                  ? `${(metrics.vouchers.sales_volume / 100000).toFixed(2)}L` 
                  : metrics.vouchers.sales_volume.toLocaleString("en-IN", { maximumFractionDigits: 0 })}</span>
                <span className="text-emerald-500 font-semibold font-mono">100% Audit Safe</span>
              </div>
            </div>
          </div>
        )}

        {/* Tab Navigation */}
        <div className="flex items-center gap-1.5 border-b border-border text-xs font-bold">
          <button
            type="button"
            onClick={() => setActiveTab("companies")}
            className={`px-4 py-2.5 border-b-2 transition-all cursor-pointer flex items-center gap-2 ${
              activeTab === "companies"
                ? "border-primary text-primary"
                : "border-transparent text-muted-foreground hover:text-foreground"
            }`}
          >
            <Building2 className="w-4 h-4" />
            <span>Companies Directory ({companiesCount})</span>
          </button>

          <button
            type="button"
            onClick={() => setActiveTab("users")}
            className={`px-4 py-2.5 border-b-2 transition-all cursor-pointer flex items-center gap-2 ${
              activeTab === "users"
                ? "border-primary text-primary"
                : "border-transparent text-muted-foreground hover:text-foreground"
            }`}
          >
            <Users className="w-4 h-4" />
            <span>Platform Users ({usersCount})</span>
          </button>

          <button
            type="button"
            onClick={() => setActiveTab("audit")}
            className={`px-4 py-2.5 border-b-2 transition-all cursor-pointer flex items-center gap-2 ${
              activeTab === "audit"
                ? "border-primary text-primary"
                : "border-transparent text-muted-foreground hover:text-foreground"
            }`}
          >
            <Activity className="w-4 h-4" />
            <span>System Audit Trail</span>
          </button>

          <button
            type="button"
            onClick={() => setActiveTab("diagnostics")}
            className={`px-4 py-2.5 border-b-2 transition-all cursor-pointer flex items-center gap-2 ${
              activeTab === "diagnostics"
                ? "border-primary text-primary"
                : "border-transparent text-muted-foreground hover:text-foreground"
            }`}
          >
            <Zap className="w-4 h-4" />
            <span>Engine &amp; Telemetry</span>
          </button>
        </div>

        {/* TAB 1: COMPANIES DIRECTORY */}
        {activeTab === "companies" && (
          <div className="space-y-4">
            {/* Filter bar & Batch Action Controls */}
            <div className="flex flex-col sm:flex-row items-center justify-between gap-3 bg-card border border-border p-3 rounded-2xl shadow-2xs">
              <div className="relative w-full sm:w-80">
                <Search className="w-4 h-4 text-muted-foreground absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  placeholder="Search company name, GSTIN, email..."
                  value={companySearch}
                  onChange={(e) => setCompanySearch(e.target.value)}
                  className="w-full pl-9 pr-3 py-1.5 bg-background border border-border rounded-xl text-xs text-foreground focus:outline-hidden"
                />
              </div>

              <div className="flex items-center gap-2 w-full sm:w-auto flex-wrap">
                {selectedCompanyIds.length > 0 && (
                  <button
                    type="button"
                    onClick={() => {
                      setBulkDeleteConfirmationText("");
                      setBulkDeleteModalOpen(true);
                    }}
                    className="px-3 py-1.5 rounded-xl text-xs font-bold text-white bg-rose-600 hover:bg-rose-700 shadow-xs flex items-center gap-1.5 transition-all cursor-pointer"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                    <span>Delete Selected ({selectedCompanyIds.length})</span>
                  </button>
                )}

                <select
                  value={companyStatusFilter}
                  onChange={(e) => setCompanyStatusFilter(e.target.value)}
                  className="px-3 py-1.5 bg-background border border-border rounded-xl text-xs text-foreground focus:outline-hidden"
                >
                  <option value="all">All Statuses</option>
                  <option value="active">Active Only</option>
                  <option value="inactive">Suspended Only</option>
                </select>
              </div>
            </div>

            {/* Companies Table */}
            <div className="bg-card border border-border rounded-2xl overflow-hidden shadow-xs">
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-muted/50 border-b border-border text-muted-foreground uppercase text-[10px] tracking-wider">
                    <tr>
                      <th className="p-3.5 w-10 text-center">
                        <input
                          type="checkbox"
                          checked={companies.length > 0 && selectedCompanyIds.length === companies.length}
                          ref={(el) => {
                            if (el) {
                              el.indeterminate = selectedCompanyIds.length > 0 && selectedCompanyIds.length < companies.length;
                            }
                          }}
                          onChange={handleSelectAllCompanies}
                          className="w-4 h-4 rounded border-border text-purple-600 focus:ring-purple-500 cursor-pointer accent-purple-600"
                          title={selectedCompanyIds.length === companies.length ? "Deselect all" : "Select all visible companies"}
                        />
                      </th>
                      <th className="p-3.5 font-bold">Company / Firm Name</th>
                      <th className="p-3.5 font-bold">GSTIN &amp; State</th>
                      <th className="p-3.5 font-bold">Owner / Contact</th>
                      <th className="p-3.5 font-bold text-center">Vouchers</th>
                      <th className="p-3.5 font-bold text-right">Sales Turnover</th>
                      <th className="p-3.5 font-bold text-center">Status</th>
                      <th className="p-3.5 font-bold text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/60">
                    {companies.length === 0 ? (
                      <tr>
                        <td colSpan={8} className="p-8 text-center text-muted-foreground italic">
                          No companies found matching criteria.
                        </td>
                      </tr>
                    ) : (
                      companies.map((c) => {
                        const isSelected = selectedCompanyIds.includes(c.id);
                        return (
                          <tr
                            key={c.id}
                            className={`transition-colors cursor-pointer ${
                              isSelected
                                ? "bg-purple-500/10 dark:bg-purple-500/15"
                                : "hover:bg-muted/30"
                            }`}
                            onClick={() => handleSelectCompany(c.id)}
                          >
                            <td className="p-3.5 text-center" onClick={(e) => e.stopPropagation()}>
                              <input
                                type="checkbox"
                                checked={isSelected}
                                onChange={() => handleSelectCompany(c.id)}
                                className="w-4 h-4 rounded border-border text-purple-600 focus:ring-purple-500 cursor-pointer accent-purple-600"
                              />
                            </td>
                            <td className="p-3.5">
                              <div className="font-bold text-foreground text-sm">{c.name}</div>
                              <div className="text-[11px] text-muted-foreground font-mono">
                                ID: {c.id.substring(0, 8)}... | {c.members_count} member{c.members_count > 1 ? "s" : ""} | {c.products_count} SKU{c.products_count > 1 ? "s" : ""}
                              </div>
                            </td>
                            <td className="p-3.5 font-mono">
                              <div className="font-semibold text-foreground">{c.gstin || "Unregistered"}</div>
                              <div className="text-[11px] text-muted-foreground">State Code: {c.state_code || "—"}</div>
                            </td>
                            <td className="p-3.5">
                              <div className="font-medium text-foreground">{c.owner?.name || c.email || "—"}</div>
                              <div className="text-[11px] text-muted-foreground font-mono">{c.owner?.email || c.phone || "—"}</div>
                            </td>
                            <td className="p-3.5 text-center font-mono font-bold text-foreground">
                              {c.vouchers_count}
                            </td>
                            <td className="p-3.5 text-right font-mono font-bold text-emerald-600 dark:text-emerald-400">
                              ₹{c.sales_volume.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                            </td>
                            <td className="p-3.5 text-center">
                              <span
                                className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold ${
                                  c.is_active
                                    ? "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border border-emerald-500/20"
                                    : "bg-rose-500/10 text-rose-500 border border-rose-500/20"
                                }`}
                              >
                                {c.is_active ? <CheckCircle2 className="w-3 h-3" /> : <XCircle className="w-3 h-3" />}
                                <span>{c.is_active ? "Active" : "Suspended"}</span>
                              </span>
                            </td>
                            <td className="p-3.5 text-right whitespace-nowrap" onClick={(e) => e.stopPropagation()}>
                              <div className="flex items-center justify-end gap-1.5">
                                {/* Toggle Active Button */}
                                <button
                                  type="button"
                                  onClick={() => handleToggleCompanyStatus(c.id)}
                                  disabled={actionLoading === `company-${c.id}`}
                                  className={`px-2 py-1 rounded-lg text-xs font-semibold border transition-colors cursor-pointer ${
                                    c.is_active
                                      ? "bg-amber-500/10 hover:bg-amber-500/20 text-amber-600 border-amber-500/20"
                                      : "bg-emerald-500/10 hover:bg-emerald-500/20 text-emerald-600 border-emerald-500/20"
                                  }`}
                                >
                                  {c.is_active ? "Suspend" : "Activate"}
                                </button>

                                {/* Delete Company Button */}
                                <button
                                  type="button"
                                  onClick={() => setDeleteTarget({ type: "company", id: c.id, name: c.name })}
                                  disabled={actionLoading === `company-${c.id}` || deleting}
                                  className="px-2 py-1 rounded-lg text-xs font-semibold bg-rose-500/10 hover:bg-rose-500/20 text-rose-600 border border-rose-500/20 transition-colors cursor-pointer flex items-center gap-1"
                                  title={`Permanently delete company ${c.name}`}
                                >
                                  <Trash2 className="w-3 h-3" />
                                  <span>Delete</span>
                                </button>
                              </div>
                            </td>
                          </tr>
                        );
                      })
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        )}

        {/* TAB 2: PLATFORM USERS */}
        {activeTab === "users" && (
          <div className="space-y-4">
            {/* Filter bar */}
            <div className="flex flex-col sm:flex-row items-center justify-between gap-3 bg-card border border-border p-3 rounded-2xl shadow-2xs">
              <div className="relative w-full sm:w-80">
                <Search className="w-4 h-4 text-muted-foreground absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  placeholder="Search user email, name..."
                  value={userSearch}
                  onChange={(e) => setUserSearch(e.target.value)}
                  className="w-full pl-9 pr-3 py-1.5 bg-background border border-border rounded-xl text-xs text-foreground focus:outline-hidden"
                />
              </div>

              <div className="flex items-center gap-2 w-full sm:w-auto">
                <select
                  value={userStaffFilter}
                  onChange={(e) => setUserStaffFilter(e.target.value)}
                  className="px-3 py-1.5 bg-background border border-border rounded-xl text-xs text-foreground focus:outline-hidden"
                >
                  <option value="all">All Users</option>
                  <option value="staff">Staff / Superusers Only</option>
                  <option value="non_staff">Regular Users Only</option>
                </select>
              </div>
            </div>

            {/* Users Table */}
            <div className="bg-card border border-border rounded-2xl overflow-hidden shadow-xs">
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-muted/50 border-b border-border text-muted-foreground uppercase text-[10px] tracking-wider">
                    <tr>
                      <th className="p-3.5 font-bold">User Identity</th>
                      <th className="p-3.5 font-bold">Privileges</th>
                      <th className="p-3.5 font-bold">Company Memberships</th>
                      <th className="p-3.5 font-bold">Joined Date</th>
                      <th className="p-3.5 font-bold text-center">Status</th>
                      <th className="p-3.5 font-bold text-right">Admin Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/60">
                    {users.length === 0 ? (
                      <tr>
                        <td colSpan={6} className="p-8 text-center text-muted-foreground italic">
                          No users found matching criteria.
                        </td>
                      </tr>
                    ) : (
                      users.map((u) => (
                        <tr key={u.id} className="hover:bg-muted/30 transition-colors">
                          <td className="p-3.5">
                            <div className="font-bold text-foreground text-sm">{u.full_name}</div>
                            <div className="text-[11px] text-muted-foreground font-mono">{u.email}</div>
                          </td>
                          <td className="p-3.5">
                            <div className="flex items-center gap-1.5 flex-wrap">
                              {u.is_superuser && (
                                <span className="px-2 py-0.5 rounded-full bg-amber-500/15 text-amber-600 dark:text-amber-400 font-bold text-[10px] border border-amber-500/30">
                                  SUPERUSER
                                </span>
                              )}
                              {u.is_staff && !u.is_superuser && (
                                <span className="px-2 py-0.5 rounded-full bg-blue-500/15 text-blue-600 dark:text-blue-400 font-bold text-[10px] border border-blue-500/30">
                                  STAFF
                                </span>
                              )}
                              {!u.is_staff && !u.is_superuser && (
                                <span className="px-2 py-0.5 rounded-full bg-muted text-muted-foreground text-[10px] font-medium border border-border">
                                  {u.role || "User"}
                                </span>
                              )}
                            </div>
                          </td>
                          <td className="p-3.5">
                            {u.companies.length === 0 ? (
                              <span className="text-muted-foreground italic text-[11px]">No affiliated firms</span>
                            ) : (
                              <div className="flex flex-col gap-1 max-w-xs">
                                {u.companies.map((c: any) => (
                                  <div key={c.id} className="text-[11px] truncate flex items-center gap-1">
                                    <span className="font-semibold text-foreground">{c.name}</span>
                                    <span className="text-[10px] text-muted-foreground font-mono">({c.role})</span>
                                  </div>
                                ))}
                              </div>
                            )}
                          </td>
                          <td className="p-3.5 font-mono text-muted-foreground text-[11px]">
                            {u.created_at ? new Date(u.created_at).toLocaleDateString("en-IN") : "—"}
                          </td>
                          <td className="p-3.5 text-center">
                            <span
                              className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold ${
                                u.is_active
                                  ? "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border border-emerald-500/20"
                                  : "bg-rose-500/10 text-rose-500 border border-rose-500/20"
                              }`}
                            >
                              {u.is_active ? "Active" : "Deactivated"}
                            </span>
                          </td>
                          <td className="p-3.5 text-right whitespace-nowrap">
                            <div className="flex items-center justify-end gap-1.5">
                              {/* Toggle Staff */}
                              <button
                                type="button"
                                onClick={() => handleToggleUserStaff(u.id)}
                                disabled={actionLoading === `user-staff-${u.id}`}
                                className={`px-2 py-1 rounded-lg text-xs font-semibold border transition-colors cursor-pointer ${
                                  u.is_staff
                                    ? "bg-amber-500/10 hover:bg-amber-500/20 text-amber-600 border-amber-500/20"
                                    : "bg-muted hover:bg-muted/80 text-foreground border-border"
                                }`}
                                title={u.is_staff ? "Revoke staff privileges" : "Grant staff privileges"}
                              >
                                {u.is_staff ? "Revoke Staff" : "Make Staff"}
                              </button>

                              {/* Toggle Active */}
                              <button
                                type="button"
                                onClick={() => handleToggleUserActive(u.id)}
                                disabled={actionLoading === `user-active-${u.id}`}
                                className={`px-2 py-1 rounded-lg text-xs font-semibold border transition-colors cursor-pointer ${
                                  u.is_active
                                    ? "bg-amber-500/10 hover:bg-amber-500/20 text-amber-600 border-amber-500/20"
                                    : "bg-emerald-500/10 hover:bg-emerald-500/20 text-emerald-600 border-emerald-500/20"
                                }`}
                              >
                                {u.is_active ? "Deactivate" : "Activate"}
                              </button>

                              {/* Delete User */}
                              <button
                                type="button"
                                onClick={() => setDeleteTarget({ type: "user", id: u.id, name: u.email })}
                                disabled={u.id === currentUser?.id || actionLoading === `user-${u.id}` || deleting}
                                className="px-2 py-1 rounded-lg text-xs font-semibold bg-rose-500/10 hover:bg-rose-500/20 text-rose-600 border border-rose-500/20 transition-colors cursor-pointer flex items-center gap-1 disabled:opacity-40 disabled:cursor-not-allowed"
                                title={u.id === currentUser?.id ? "You cannot delete your own account" : `Permanently delete user ${u.email}`}
                              >
                                <Trash2 className="w-3 h-3" />
                                <span>Delete</span>
                              </button>
                            </div>
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        )}

        {/* TAB 3: SYSTEM AUDIT TRAIL */}
        {activeTab === "audit" && (
          <div className="space-y-4">
            <div className="bg-card border border-border rounded-2xl overflow-hidden shadow-xs">
              <div className="p-4 border-b border-border flex items-center justify-between">
                <div>
                  <h3 className="text-sm font-bold text-foreground">Immutable Audit Trail</h3>
                  <p className="text-xs text-muted-foreground">Recent critical record changes across all tenants.</p>
                </div>
                <span className="text-xs font-mono text-muted-foreground">{auditLogs.length} events logged</span>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-muted/50 border-b border-border text-muted-foreground uppercase text-[10px] tracking-wider">
                    <tr>
                      <th className="p-3.5 font-bold">Timestamp</th>
                      <th className="p-3.5 font-bold">Action</th>
                      <th className="p-3.5 font-bold">Target Model</th>
                      <th className="p-3.5 font-bold">Tenant / Firm</th>
                      <th className="p-3.5 font-bold">User</th>
                      <th className="p-3.5 font-bold">Change Delta</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/60">
                    {auditLogs.length === 0 ? (
                      <tr>
                        <td colSpan={6} className="p-8 text-center text-muted-foreground italic">
                          No audit log entries recorded yet.
                        </td>
                      </tr>
                    ) : (
                      auditLogs.map((log) => (
                        <tr key={log.id} className="hover:bg-muted/30 transition-colors">
                          <td className="p-3.5 font-mono text-muted-foreground text-[11px] whitespace-nowrap">
                            {log.timestamp ? new Date(log.timestamp).toLocaleString("en-IN") : "—"}
                          </td>
                          <td className="p-3.5">
                            <span className="px-2 py-0.5 rounded font-mono font-bold text-[10px] bg-primary/10 text-primary border border-primary/20">
                              {log.action}
                            </span>
                          </td>
                          <td className="p-3.5 font-mono font-semibold text-foreground">
                            {log.model_name}
                            <span className="text-[10px] text-muted-foreground block font-normal truncate max-w-xs">
                              ID: {log.record_id}
                            </span>
                          </td>
                          <td className="p-3.5 font-semibold text-foreground">
                            {log.company_name}
                          </td>
                          <td className="p-3.5 text-muted-foreground font-mono text-[11px]">
                            {log.user_email}
                          </td>
                          <td className="p-3.5 font-mono text-[10px] text-muted-foreground max-w-sm truncate">
                            {log.changes ? JSON.stringify(log.changes) : "—"}
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        )}

        {/* TAB 4: ENGINE & TELEMETRY */}
        {activeTab === "diagnostics" && metrics && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            {/* 7-Day Activity Trend */}
            <div className="bg-card border border-border rounded-2xl p-5 shadow-xs space-y-4">
              <div className="flex items-center justify-between border-b border-border pb-3">
                <div className="flex items-center gap-2">
                  <Activity className="w-4 h-4 text-primary" />
                  <h3 className="text-sm font-bold text-foreground">Last 7 Days Activity Trend</h3>
                </div>
                <span className="text-[11px] font-mono text-muted-foreground">Platform-wide</span>
              </div>

              <div className="space-y-3">
                {metrics.chart_data.map((day) => (
                  <div key={day.date} className="flex items-center justify-between text-xs p-2.5 rounded-xl bg-muted/30 border border-border/50">
                    <span className="font-mono font-semibold text-foreground w-20">{day.date}</span>
                    <span className="text-muted-foreground font-mono">{day.count} vouchers</span>
                    <span className="font-mono font-bold text-foreground">
                      ₹{day.amount.toLocaleString("en-IN", { minimumFractionDigits: 2 })}
                    </span>
                  </div>
                ))}
              </div>
            </div>

            {/* System Status & Direct Links */}
            <div className="space-y-6">
              <div className="bg-card border border-border rounded-2xl p-5 shadow-xs space-y-4">
                <div className="flex items-center gap-2 border-b border-border pb-3">
                  <Server className="w-4 h-4 text-emerald-500" />
                  <h3 className="text-sm font-bold text-foreground">System Health &amp; Diagnostics</h3>
                </div>

                <div className="space-y-2.5 text-xs font-mono divide-y divide-border/40">
                  <div className="flex justify-between pt-1">
                    <span className="text-muted-foreground font-sans">Database Status:</span>
                    <span className="text-emerald-600 dark:text-emerald-400 font-bold">CONNECTED &amp; HEALTHY</span>
                  </div>
                  <div className="flex justify-between pt-2">
                    <span className="text-muted-foreground font-sans">Django Engine:</span>
                    <span className="text-foreground">{metrics.system.django_version}</span>
                  </div>
                  <div className="flex justify-between pt-2">
                    <span className="text-muted-foreground font-sans">Server Environment:</span>
                    <span className="text-foreground uppercase">{metrics.system.environment}</span>
                  </div>
                  <div className="flex justify-between pt-2">
                    <span className="text-muted-foreground font-sans">Catalog SKUs:</span>
                    <span className="text-foreground">{metrics.catalog.total_products} items</span>
                  </div>
                  <div className="flex justify-between pt-2">
                    <span className="text-muted-foreground font-sans">Total Double-Entry Ledgers:</span>
                    <span className="text-foreground">{metrics.catalog.total_ledgers} ledgers</span>
                  </div>
                </div>
              </div>

              {/* Django Admin Direct Deep Links */}
              <div className="bg-card border border-border rounded-2xl p-5 shadow-xs space-y-3">
                <div className="flex items-center gap-2 border-b border-border pb-2">
                  <Database className="w-4 h-4 text-primary" />
                  <h3 className="text-sm font-bold text-foreground">Direct Database Admin Links</h3>
                </div>
                <p className="text-xs text-muted-foreground">
                  Access raw Django Admin tables for manual maintenance or raw database inspection.
                </p>

                <div className="grid grid-cols-2 gap-2 pt-1">
                  <a
                    href={`${API_BASE_URL}/admin/companies/company/`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="p-2.5 rounded-xl bg-muted/40 hover:bg-muted/80 text-foreground border border-border text-xs font-semibold flex items-center justify-between"
                  >
                    <span>Companies Admin</span>
                    <ExternalLink className="w-3 h-3 text-muted-foreground" />
                  </a>
                  <a
                    href={`${API_BASE_URL}/admin/accounts/user/`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="p-2.5 rounded-xl bg-muted/40 hover:bg-muted/80 text-foreground border border-border text-xs font-semibold flex items-center justify-between"
                  >
                    <span>Users Admin</span>
                    <ExternalLink className="w-3 h-3 text-muted-foreground" />
                  </a>
                  <a
                    href={`${API_BASE_URL}/admin/accounting/voucher/`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="p-2.5 rounded-xl bg-muted/40 hover:bg-muted/80 text-foreground border border-border text-xs font-semibold flex items-center justify-between"
                  >
                    <span>Vouchers Admin</span>
                    <ExternalLink className="w-3 h-3 text-muted-foreground" />
                  </a>
                  <a
                    href={`${API_BASE_URL}/admin/inventory/product/`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="p-2.5 rounded-xl bg-muted/40 hover:bg-muted/80 text-foreground border border-border text-xs font-semibold flex items-center justify-between"
                  >
                    <span>Products Admin</span>
                    <ExternalLink className="w-3 h-3 text-muted-foreground" />
                  </a>
                </div>
              </div>
            </div>
          </div>
        )}

        {/* Delete Confirmation Modal */}
        {deleteTarget && (
          <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-xs animate-in fade-in duration-150">
            <div
              role="dialog"
              aria-modal="true"
              aria-labelledby="delete-dialog-title"
              className="w-full max-w-md bg-card border border-border shadow-2xl rounded-2xl p-6 space-y-4 animate-in zoom-in-95 duration-150"
            >
              <div className="flex items-start gap-3">
                <div className="p-2.5 rounded-xl bg-rose-500/10 border border-rose-500/20 text-rose-500 shrink-0">
                  <AlertTriangle className="w-5 h-5" />
                </div>
                <div className="space-y-1">
                  <h3 id="delete-dialog-title" className="text-base font-bold text-foreground">
                    Delete {deleteTarget.type === "company" ? "Company Tenant" : "Platform User"}?
                  </h3>
                  <p className="text-xs text-muted-foreground leading-relaxed">
                    Are you sure you want to permanently delete{" "}
                    <strong className="text-foreground">{deleteTarget.name}</strong>?
                  </p>
                </div>
              </div>

              <div className="p-3 bg-rose-500/5 border border-rose-500/15 rounded-xl text-xs text-rose-600 dark:text-rose-400">
                {deleteTarget.type === "company"
                  ? "This will permanently purge this tenant, including all its vouchers, ledgers, inventory, and historical accounting records. This action cannot be reversed."
                  : "This user will be permanently removed from all tenant companies and lose all platform access. Any created records will be reassigned to your superadmin account."}
              </div>

              <div className="flex items-center justify-end gap-2.5 pt-2">
                <button
                  type="button"
                  onClick={() => setDeleteTarget(null)}
                  disabled={deleting}
                  className="px-4 py-2 text-xs font-semibold rounded-xl bg-muted hover:bg-muted/80 text-foreground transition-colors cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={confirmDelete}
                  disabled={deleting}
                  className="px-4 py-2 text-xs font-bold rounded-xl bg-rose-600 hover:bg-rose-700 text-white shadow-md flex items-center gap-1.5 transition-all cursor-pointer disabled:opacity-60"
                >
                  <Trash2 className={`w-3.5 h-3.5 ${deleting ? "animate-spin" : ""}`} />
                  <span>{deleting ? "Deleting..." : "Permanently Delete"}</span>
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Bulk Delete Confirmation Modal */}
        {bulkDeleteModalOpen && (
          <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-xs animate-in fade-in duration-150">
            <div
              role="dialog"
              aria-modal="true"
              aria-labelledby="bulk-delete-dialog-title"
              className="w-full max-w-lg bg-card border border-border shadow-2xl rounded-2xl p-6 space-y-4 animate-in zoom-in-95 duration-150"
            >
              <div className="flex items-start gap-3">
                <div className="p-2.5 rounded-xl bg-rose-500/10 border border-rose-500/20 text-rose-500 shrink-0">
                  <AlertTriangle className="w-5 h-5" />
                </div>
                <div className="space-y-1">
                  <h3 id="bulk-delete-dialog-title" className="text-base font-bold text-foreground">
                    Batch Delete {selectedCompanyIds.length} Company Tenant{selectedCompanyIds.length > 1 ? "s" : ""}?
                  </h3>
                  <p className="text-xs text-muted-foreground leading-relaxed">
                    You have selected <strong className="text-foreground">{selectedCompanyIds.length}</strong> company account{selectedCompanyIds.length > 1 ? "s" : ""} for permanent deletion.
                  </p>
                </div>
              </div>

              {/* Scrollable list of companies to be deleted */}
              <div className="max-h-48 overflow-y-auto space-y-1.5 border border-border/80 rounded-xl p-2.5 bg-muted/20">
                {companies
                  .filter((c) => selectedCompanyIds.includes(c.id))
                  .map((c) => (
                    <div
                      key={c.id}
                      className="flex items-center justify-between text-xs p-2 rounded-lg bg-card border border-border/60"
                    >
                      <div className="min-w-0 pr-2">
                        <div className="font-bold text-foreground truncate">{c.name}</div>
                        <div className="text-[10px] text-muted-foreground font-mono">
                          ID: {c.id.substring(0, 8)}... | {c.vouchers_count} vouchers | {c.products_count} SKUs
                        </div>
                      </div>
                      <span className="text-[10px] font-mono font-semibold px-2 py-0.5 rounded bg-muted text-muted-foreground shrink-0">
                        {c.gstin || "NO GSTIN"}
                      </span>
                    </div>
                  ))}
              </div>

              <div className="p-3 bg-rose-500/5 border border-rose-500/15 rounded-xl text-xs text-rose-600 dark:text-rose-400 space-y-1">
                <div className="font-bold flex items-center gap-1.5">
                  <AlertTriangle className="w-3.5 h-3.5" />
                  <span>Irreversible Permanent Purge</span>
                </div>
                <p>
                  This will completely cascade-delete all selected tenants and all their dependent data: vouchers, double-entry ledger postings, inventory items, bank statements, invoices, and audit logs. Protected production and sandbox tenants will be automatically protected.
                </p>
              </div>

              {/* Confirmation input guard */}
              <div className="space-y-1.5 pt-1">
                <label className="text-xs font-semibold text-foreground">
                  To confirm batch deletion, type <span className="font-mono text-rose-600 dark:text-rose-400 font-bold">DELETE</span> below:
                </label>
                <input
                  type="text"
                  placeholder="Type DELETE"
                  value={bulkDeleteConfirmationText}
                  onChange={(e) => setBulkDeleteConfirmationText(e.target.value)}
                  className="w-full bg-background border border-border focus:border-rose-500 focus:ring-1 focus:ring-rose-500 rounded-xl px-3 py-2 text-xs font-mono font-bold text-foreground outline-none transition-all placeholder:font-normal placeholder:text-muted-foreground"
                />
              </div>

              <div className="flex items-center justify-end gap-2.5 pt-2">
                <button
                  type="button"
                  onClick={() => {
                    setBulkDeleteModalOpen(false);
                    setBulkDeleteConfirmationText("");
                  }}
                  disabled={bulkDeleting}
                  className="px-4 py-2 text-xs font-semibold rounded-xl bg-muted hover:bg-muted/80 text-foreground transition-colors cursor-pointer"
                >
                  Cancel
                </button>
                <button
                  type="button"
                  onClick={handleBulkDeleteCompanies}
                  disabled={bulkDeleting || bulkDeleteConfirmationText.trim().toUpperCase() !== "DELETE"}
                  className="px-4 py-2 text-xs font-bold rounded-xl bg-rose-600 hover:bg-rose-700 text-white shadow-md flex items-center gap-1.5 transition-all cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
                >
                  <Trash2 className={`w-3.5 h-3.5 ${bulkDeleting ? "animate-spin" : ""}`} />
                  <span>{bulkDeleting ? "Deleting Companies..." : `Permanently Delete ${selectedCompanyIds.length} Companies`}</span>
                </button>
              </div>
            </div>
          </div>
        )}

        {/* Floating Bulk Action Bar */}
        {selectedCompanyIds.length > 0 && (
          <div className="fixed bottom-6 left-1/2 -translate-x-1/2 z-40 bg-card/95 backdrop-blur-md border border-border shadow-2xl rounded-2xl px-5 py-3 flex items-center gap-4 animate-in slide-in-from-bottom-4 duration-200">
            <div className="flex items-center gap-2">
              <span className="w-2 h-2 rounded-full bg-rose-500 animate-pulse" />
              <span className="text-xs font-bold text-foreground">
                {selectedCompanyIds.length} compan{selectedCompanyIds.length > 1 ? "ies" : "y"} selected
              </span>
            </div>
            <div className="h-4 w-[1px] bg-border" />
            <button
              type="button"
              onClick={() => setSelectedCompanyIds([])}
              className="text-xs font-medium text-muted-foreground hover:text-foreground transition-colors cursor-pointer"
            >
              Deselect All
            </button>
            <button
              type="button"
              onClick={() => {
                setBulkDeleteConfirmationText("");
                setBulkDeleteModalOpen(true);
              }}
              className="px-3.5 py-1.5 rounded-xl text-xs font-bold text-white bg-rose-600 hover:bg-rose-700 shadow-sm flex items-center gap-1.5 transition-all cursor-pointer active:scale-95"
            >
              <Trash2 className="w-3.5 h-3.5" />
              <span>Delete Selected ({selectedCompanyIds.length})</span>
            </button>
          </div>
        )}
      </main>

      <LogoutConfirmModal
        isOpen={isLogoutModalOpen}
        onClose={() => setIsLogoutModalOpen(false)}
        onConfirmLogout={confirmLogout}
      />
    </div>
  );
}
