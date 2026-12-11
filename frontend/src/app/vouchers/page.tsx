"use client";
import { API_BASE_URL } from '@/utils/api';
import React, { useEffect, useState } from 'react';
import axios from 'axios';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import { getAccessToken, isAuthenticated } from '@/utils/auth';
import DashboardLayout from '@/components/DashboardLayout';
import { formatIndianDate } from '@/lib/format/indianFormat';

import { ChevronLeft, ChevronRight, Edit2, Trash2, Scale, AlertCircle, Download, Printer, Loader2 } from 'lucide-react';
import { useToast } from '@/context/ToastContext';
import { useCompany } from '@/context/CompanyContext';
import { useFinancialYear } from '@/context/FinancialYearContext';
import { useAccountingPeriod } from '@/context/PeriodContext';
import { vouchersRepository } from '@/lib/data';
import { pullIncrementalChanges } from '@/lib/sync/sync-worker';
import EditPaymentReceiptModal from '@/components/modals/EditPaymentReceiptModal';
import ConfirmModal from '@/components/modals/ConfirmModal';

export default function VouchersPage() {
  const router = useRouter();
  const { toast } = useToast();
  const { companyId: activeCompanyId } = useCompany();
  const { activeFY } = useFinancialYear();
  const { fromDate, toDate, displayPeriod, isCustomPeriod } = useAccountingPeriod();
  const [vouchers, setVouchers] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [fetchError, setFetchError] = useState<string | null>(null);
  const [filter, setFilter] = useState<'ALL' | 'PAYMENT' | 'RECEIPT'>('ALL');
  const [page, setPage] = useState<number>(1);
  const [pagination, setPagination] = useState<any>(null);
  const pageSize = 50;

  const effectiveStartDate = fromDate || activeFY?.start_date;
  const effectiveEndDate = toDate || activeFY?.end_date;

  // Edit and Delete state
  const [editingVoucher, setEditingVoucher] = useState<any | null>(null);
  const [isEditModalOpen, setIsEditModalOpen] = useState(false);
  const [deleteConfirmParams, setDeleteConfirmParams] = useState<{ id: string; number: string; type: string } | null>(null);
  const [summaryTotals, setSummaryTotals] = useState<{ totalPayments: number; totalReceipts: number; totalCount: number }>({
    totalPayments: 0,
    totalReceipts: 0,
    totalCount: 0,
  });

  useEffect(() => {
    if (!isAuthenticated()) { router.push('/login'); return; }
    fetchVouchers('ALL', 1);
  }, [router, activeCompanyId, activeFY?.id, fromDate, toDate]);

  const fetchVouchers = async (typeFilter: string = filter, targetPage: number = page) => {
    setLoading(true);
    setFetchError(null);
    try {
      let companyId = activeCompanyId;
      if (!companyId && typeof window !== 'undefined') {
        companyId = localStorage.getItem('vouch_active_company_id');
      }
      if (!companyId) {
        const token = getAccessToken();
        const headers = { Authorization: `Bearer ${token}` };
        const compRes = await axios.get(`${API_BASE_URL}/api/v1/companies/`, { headers });
        const list = Array.isArray(compRes.data) ? compRes.data : (compRes.data?.data || []);
        companyId = list[0]?.id;
      }
      if (!companyId) return;

      const result = await vouchersRepository.getPaymentReceipts(companyId, {
        page: targetPage,
        pageSize,
        type: typeFilter !== 'ALL' ? typeFilter : ['PAYMENT', 'RECEIPT'],
        financialYearId: activeFY?.id,
        startDate: effectiveStartDate,
        endDate: effectiveEndDate,
      });

      setVouchers(result.data);
      setPagination({
        page: result.page,
        limit: result.pageSize,
        offset: result.offset ?? (targetPage - 1) * pageSize,
        total_count: result.totalCount,
        total_pages: result.totalPages,
        has_more: result.hasMore ?? (targetPage < result.totalPages),
      });
      setSummaryTotals({
        totalPayments: result.totalPayments ?? 0,
        totalReceipts: result.totalReceipts ?? 0,
        totalCount: result.totalCount ?? 0,
      });
      setPage(targetPage);

      // Background incremental sync to ensure server cancellations/reversals sync to IndexedDB
      pullIncrementalChanges(companyId).then((pullRes) => {
        if (pullRes.success && pullRes.totalRecords > 0) {
          const typeOpt = typeFilter === 'ALL' ? ['PAYMENT', 'RECEIPT'] : typeFilter;
          vouchersRepository.getPaymentReceipts(companyId, {
            page: targetPage,
            pageSize,
            type: typeOpt,
            financialYearId: activeFY?.id,
            startDate: effectiveStartDate,
            endDate: effectiveEndDate,
          }).then((fresh) => {
            setVouchers(fresh.data);
            setPagination({
              page: fresh.page,
              limit: fresh.pageSize,
              offset: fresh.offset ?? (targetPage - 1) * pageSize,
              total_count: fresh.totalCount,
              total_pages: fresh.totalPages,
              has_more: fresh.hasMore ?? (targetPage < fresh.totalPages),
            });
          });
        }
      }).catch(() => {});
    } catch (err: unknown) {
      console.error(err);
      setFetchError(err instanceof Error ? err.message : "Failed to load vouchers. Please check your connection.");
    } finally {
      setLoading(false);
    }
  };

  const handleFilter = (f: 'ALL' | 'PAYMENT' | 'RECEIPT') => {
    setFilter(f);
    fetchVouchers(f, 1);
  };

  const [downloadingSlipId, setDownloadingSlipId] = useState<string | null>(null);

  const handleDownloadSlip = async (voucher: any) => {
    if (!voucher?.id) return;
    setDownloadingSlipId(voucher.id);
    try {
      const token = getAccessToken();
      const activeCo = (typeof window !== 'undefined' ? localStorage.getItem('vouch_active_company_id') || '' : '') || voucher.companyId || voucher.company_id || '';
      const res = await axios.get(
        `${API_BASE_URL}/api/v1/documents/vouchers/${voucher.id}/pdf/?download=1&fresh=1&brand=1&company_id=${encodeURIComponent(activeCo)}`,
        {
          headers: { 
            Authorization: `Bearer ${token}`,
            'X-Company-ID': activeCo,
          },
          responseType: 'blob',
        }
      );
      const blob = new Blob([res.data], { type: 'application/pdf' });
      const blobUrl = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = blobUrl;
      const cleanNum = (voucher.voucher_number || 'VOUCHER').replace(/[/\\:*?"<>|]/g, '-').trim();
      link.download = `${cleanNum}_Slip.pdf`;
      document.body.appendChild(link);
      link.click();
      if (link.parentNode) {
        link.parentNode.removeChild(link);
      }
      setTimeout(() => {

        try {

          window.URL.revokeObjectURL(blobUrl);

        } catch {}

      }, 60000);
      toast.success('Slip Downloaded', `${cleanNum}_Slip.pdf saved`);
    } catch (err: any) {
      console.error('Failed to download voucher slip:', err);
      toast.error('Download Failed', 'Could not generate voucher slip PDF.');
    } finally {
      setDownloadingSlipId(null);
    }
  };

  const handleStartEdit = (voucher: any) => {
    setEditingVoucher(voucher);
    setIsEditModalOpen(true);
  };

  const handleDeleteVoucher = (voucherId: string, voucherNumber: string, voucherType: string) => {
    setDeleteConfirmParams({ id: voucherId, number: voucherNumber, type: voucherType });
  };

  const executeDelete = async (voucherId: string) => {
    try {
      const token = getAccessToken();
      const headers = { Authorization: `Bearer ${token}` };
      const res = await axios.delete(`${API_BASE_URL}/api/vouchers/${voucherId}/`, { headers });

      if (res.data.success) {
        toast.success(res.data.message || 'Voucher deleted successfully!');
        setVouchers((prev) => prev.filter((v) => v.id !== voucherId));
        await vouchersRepository.deleteVoucher(voucherId);
        setDeleteConfirmParams(null);
      } else {
        toast.error('Failed to delete voucher', res.data.error);
      }
    } catch (err: any) {
      if (err.response?.status === 404) {
        setVouchers((prev) => prev.filter((v) => v.id !== voucherId));
        await vouchersRepository.deleteVoucher(voucherId);
        setDeleteConfirmParams(null);
        toast.success('Voucher cleaned up from local records.');
        return;
      }
      toast.error('Delete failed', err.response?.data?.error || err.message);
    }
  };

  return (
    <DashboardLayout>
      <div className="space-y-6">
        
        {/* Header */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-border pb-4">
          <div>
            <div className="flex items-center gap-2.5 flex-wrap">
              <h1 className="text-2xl sm:text-3xl font-bold text-foreground">Cash & Bank</h1>
              {isCustomPeriod ? (
                <span className="text-[11px] bg-blue-500/10 text-blue-400 border border-blue-500/20 px-2.5 py-0.5 rounded-full font-medium">
                  {displayPeriod}
                </span>
              ) : activeFY ? (
                <span className="text-[11px] bg-primary/10 text-primary border border-primary/20 px-2.5 py-0.5 rounded-full font-medium">
                  FY {activeFY.code}
                </span>
              ) : null}
            </div>
            <p className="text-xs sm:text-sm text-muted-foreground mt-1">Record money you sent and received</p>
          </div>
          <div className="flex flex-wrap items-center gap-2 w-full sm:w-auto">
            <Link
              href="/vouchers/grid"
              className="w-full sm:w-auto justify-center bg-primary/10 text-primary border border-primary/25 hover:bg-primary/20 px-4 py-2.5 rounded-lg transition-colors font-semibold flex items-center gap-1.5 text-xs sm:text-sm shadow-xs"
              title="Open AG Grid Journal Matrix (F7)"
            >
              <Scale className="w-4 h-4" />
              <span>Journal Matrix (F7)</span>
            </Link>
            <Link href="/vouchers/new" className="w-full sm:w-auto justify-center bg-blue-600 text-white px-5 py-2.5 rounded-lg shadow hover:bg-blue-700 transition-colors font-semibold flex items-center gap-2">
              <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d="M12 4v16m8-8H4"></path></svg>
              <span>New Entry</span>
            </Link>
          </div>
        </div>

        {/* Summary Cards */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 sm:gap-6">
          <div className="bg-card border border-border rounded-xl p-4 sm:p-6 shadow-sm text-center">
            <p className="text-muted-foreground text-xs sm:text-sm uppercase tracking-wider font-medium mb-1">Total Entries</p>
            <p className="text-2xl sm:text-3xl font-bold text-foreground">{pagination?.total_count ?? summaryTotals.totalCount ?? vouchers.length}</p>
          </div>
          <div className="bg-card border border-border rounded-xl p-4 sm:p-6 shadow-sm text-center">
            <p className="text-muted-foreground text-xs sm:text-sm uppercase tracking-wider font-medium mb-1">Money Paid Out</p>
            <p className="text-2xl sm:text-3xl font-bold text-rose-600 dark:text-rose-400">₹{summaryTotals.totalPayments.toLocaleString('en-IN', { minimumFractionDigits: 2 })}</p>
          </div>
          <div className="bg-card border border-border rounded-xl p-4 sm:p-6 shadow-sm text-center">
            <p className="text-muted-foreground text-xs sm:text-sm uppercase tracking-wider font-medium mb-1">Money Received</p>
            <p className="text-2xl sm:text-3xl font-bold text-emerald-600 dark:text-emerald-400">₹{summaryTotals.totalReceipts.toLocaleString('en-IN', { minimumFractionDigits: 2 })}</p>
          </div>
        </div>

        {/* Filter Tabs */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 overflow-x-auto pb-1">
          <div className="flex gap-2">
            {(['ALL', 'RECEIPT', 'PAYMENT'] as const).map(f => (
              <button key={f} onClick={() => handleFilter(f)}
                className={`px-4 py-2 text-sm rounded-lg font-medium transition-colors border whitespace-nowrap cursor-pointer ${
                  filter === f
                    ? 'bg-blue-600 text-white border-blue-600 shadow-xs'
                    : 'bg-muted/50 text-muted-foreground border-input hover:border-zinc-500'
                }`}
              >
                {f === 'ALL' ? 'All' : f === 'RECEIPT' ? '↓ Receipts' : '↑ Payments'}
              </button>
            ))}
          </div>

          <Link
            href="/vouchers/credit-note?tab=history"
            className="px-3.5 py-2 text-xs font-semibold rounded-lg bg-amber-50 text-amber-800 border border-amber-200 dark:bg-amber-950/40 dark:text-amber-300 dark:border-amber-800 hover:bg-amber-100 transition-colors whitespace-nowrap flex items-center gap-1.5 self-start sm:self-auto cursor-pointer"
          >
            <span>Credit & Debit Notes History</span>
            <span className="text-amber-600 dark:text-amber-400">→</span>
          </Link>
        </div>

        {/* Table & Mobile Cards Container */}
        <div className="bg-card border border-border rounded-xl shadow-sm overflow-hidden">
          {loading ? (
            <div className="flex flex-col items-center justify-center p-16 text-muted-foreground gap-3">
              <div className="w-8 h-8 border-2 border-primary border-t-transparent rounded-full animate-spin" />
              <span className="text-sm font-medium">Loading vouchers...</span>
            </div>
          ) : fetchError && vouchers.length === 0 ? (
            <div className="p-12 text-center text-muted-foreground flex flex-col items-center gap-3">
              <div className="w-12 h-12 rounded-xl bg-destructive/10 text-destructive flex items-center justify-center">
                <AlertCircle className="w-6 h-6" />
              </div>
              <p className="text-sm font-semibold text-foreground">{fetchError}</p>
              <button
                onClick={() => fetchVouchers(filter, page)}
                className="px-4 py-2 bg-primary text-primary-foreground rounded-lg text-xs font-semibold hover:bg-primary/90 transition-colors cursor-pointer"
              >
                Try Again
              </button>
            </div>
          ) : vouchers.length === 0 ? (
            <div className="p-16 text-center text-muted-foreground">
              <svg className="w-16 h-16 text-zinc-700 mx-auto mb-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth="1" d="M17 9V7a2 2 0 00-2-2H5a2 2 0 00-2 2v6a2 2 0 002 2h2m2 4h10a2 2 0 002-2v-6a2 2 0 00-2-2H9a2 2 0 00-2 2v6a2 2 0 002 2zm7-5a2 2 0 11-4 0 2 2 0 014 0z"></path></svg>
              <p className="text-lg font-medium mb-1">No vouchers yet</p>
              <p className="text-sm">Create your first Payment or Receipt to start tracking cash flow.</p>
            </div>
          ) : (
            <>
              {/* Mobile Card List (< md) */}
              <div className="block md:hidden divide-y divide-border">
                {vouchers.map((v: any) => (
                  <div key={v.id} className="p-4 space-y-3">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono font-bold text-blue-600 dark:text-blue-400 text-sm">{v.voucher_number}</span>
                      <div className="flex items-center gap-1.5">
                        <span className={`text-xs px-2.5 py-0.5 rounded-full font-semibold ${
                          v.type === 'RECEIPT'
                            ? 'bg-emerald-50 text-emerald-700 border border-emerald-200 dark:bg-emerald-500/10 dark:text-emerald-400 dark:border-emerald-500/20'
                            : 'bg-rose-50 text-rose-700 border border-rose-200 dark:bg-rose-500/10 dark:text-rose-400 dark:border-rose-500/20'
                        }`}>
                          {v.type === 'RECEIPT' ? '↓ Receipt' : '↑ Payment'}
                        </span>
                        <span className={`text-xs px-2 py-0.5 rounded font-mono font-medium ${
                          v.status === 'POSTED'
                            ? 'bg-emerald-50 text-emerald-700 border border-emerald-200 dark:bg-emerald-950/40 dark:text-emerald-300 dark:border-emerald-800'
                            : 'bg-amber-50 text-amber-700 border border-amber-200 dark:bg-yellow-900/30 dark:text-yellow-400'
                        }`}>{v.status}</span>
                      </div>
                    </div>

                    <div className="flex items-center justify-between text-sm">
                      <span className="font-semibold text-foreground truncate max-w-[200px]">{v.party_name}</span>
                      <span className="text-foreground/80 dark:text-muted-foreground font-mono font-medium">{formatIndianDate(v.voucher_date || v.date || v.voucherDate, '-')}</span>
                    </div>

                    {v.narration && (
                      <p className="text-xs text-muted-foreground truncate">{v.narration}</p>
                    )}

                    <div className="flex items-center justify-between pt-1">
                      <span className={`font-mono tabular-nums font-bold text-lg ${v.type === 'RECEIPT' ? 'text-emerald-600 dark:text-emerald-400' : 'text-rose-600 dark:text-rose-400'}`}>
                        ₹{parseFloat(v.total_amount).toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                      </span>
                      <div className="flex items-center gap-2">
                        <button
                          onClick={() => handleDownloadSlip(v)}
                          disabled={downloadingSlipId === v.id}
                          className="px-3 py-1.5 bg-muted hover:bg-muted/80 text-foreground border border-border rounded-lg text-xs font-semibold transition-colors flex items-center gap-1.5 cursor-pointer min-h-[36px] disabled:opacity-50"
                          title="Download Official Slip PDF"
                        >
                          {downloadingSlipId === v.id ? (
                            <Loader2 className="w-3.5 h-3.5 animate-spin" />
                          ) : (
                            <Download className="w-3.5 h-3.5" />
                          )}
                          <span>Slip</span>
                        </button>
                        <button
                          onClick={() => handleStartEdit(v)}
                          className="px-3 py-1.5 bg-blue-50 hover:bg-blue-100 text-blue-700 border border-blue-200 dark:bg-blue-600/15 dark:hover:bg-blue-600/25 dark:text-blue-400 dark:border-blue-500/30 rounded-lg text-xs font-semibold transition-colors flex items-center gap-1.5 cursor-pointer min-h-[36px]"
                          title="Edit Voucher"
                        >
                          <Edit2 className="w-3.5 h-3.5" />
                          <span>Edit</span>
                        </button>
                        <button
                          onClick={() => handleDeleteVoucher(v.id, v.voucher_number, v.type)}
                          className="px-3 py-1.5 bg-rose-50 hover:bg-rose-100 text-rose-700 border border-rose-200 dark:bg-rose-600/15 dark:hover:bg-rose-600/25 dark:text-rose-400 dark:border-rose-500/30 rounded-lg text-xs font-semibold transition-colors flex items-center gap-1.5 cursor-pointer min-h-[36px]"
                          title="Delete Voucher"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                          <span>Delete</span>
                        </button>
                      </div>
                    </div>
                  </div>
                ))}
              </div>

              {/* Desktop Table (>= md) */}
              <div className="hidden md:block overflow-x-auto">
                <table className="w-full text-left border-collapse">
                  <thead className="bg-muted/40 text-muted-foreground text-xs font-semibold uppercase tracking-wider">
                    <tr>
                      <th className="p-4 border-b border-border">Number</th>
                      <th className="p-4 border-b border-border">Type</th>
                      <th className="p-4 border-b border-border">Date</th>
                      <th className="p-4 border-b border-border">Party</th>
                      <th className="p-4 border-b border-border">Narration</th>
                      <th className="p-4 border-b border-border text-right">Amount (₹)</th>
                      <th className="p-4 border-b border-border text-center">Status</th>
                      <th className="p-4 border-b border-border text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {vouchers.map((v: any) => (
                      <tr key={v.id} className="hover:bg-muted/30 transition-colors">
                        <td className="p-4 whitespace-nowrap font-mono font-bold text-blue-600 dark:text-blue-400 text-sm">{v.voucher_number}</td>
                        <td className="p-4 whitespace-nowrap">
                          <span className={`text-xs px-2.5 py-1 rounded-full font-semibold ${
                            v.type === 'RECEIPT'
                              ? 'bg-emerald-50 text-emerald-700 border border-emerald-200 dark:bg-emerald-500/10 dark:text-emerald-400 dark:border-emerald-500/20'
                              : 'bg-rose-50 text-rose-700 border border-rose-200 dark:bg-rose-500/10 dark:text-rose-400 dark:border-rose-500/20'
                          }`}>
                            {v.type === 'RECEIPT' ? '↓ Receipt' : '↑ Payment'}
                          </span>
                        </td>
                        <td className="p-4 whitespace-nowrap text-foreground/80 dark:text-muted-foreground font-mono font-medium text-sm">
                          {formatIndianDate(v.voucher_date || v.date || v.voucherDate, '-')}
                        </td>
                        <td className="p-4 text-foreground font-semibold text-sm">{v.party_name}</td>
                        <td className="p-4 text-muted-foreground text-sm max-w-xs truncate" title={v.narration}>{v.narration || '-'}</td>
                        <td className={`p-4 text-right font-mono tabular-nums font-bold text-base ${v.type === 'RECEIPT' ? 'text-emerald-600 dark:text-emerald-400' : 'text-rose-600 dark:text-rose-400'}`}>
                          ₹{parseFloat(v.total_amount).toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                        </td>
                        <td className="p-4 text-center">
                          <span className={`text-xs px-2.5 py-1 rounded font-mono font-medium ${
                            v.status === 'POSTED'
                              ? 'bg-emerald-50 text-emerald-700 border border-emerald-200 dark:bg-emerald-950/40 dark:text-emerald-300 dark:border-emerald-800'
                              : 'bg-amber-50 text-amber-700 border border-amber-200 dark:bg-yellow-900/30 dark:text-yellow-400'
                          }`}>{v.status}</span>
                        </td>
                        <td className="p-4 text-right whitespace-nowrap">
                          <div className="flex items-center justify-end gap-2" onClick={(e) => e.stopPropagation()}>
                            <button
                              onClick={() => handleDownloadSlip(v)}
                              disabled={downloadingSlipId === v.id}
                              className="px-2.5 py-1.5 bg-muted/60 hover:bg-muted text-foreground border border-border/70 rounded-lg text-xs font-semibold transition-colors flex items-center gap-1.5 cursor-pointer min-h-[32px] disabled:opacity-50"
                              title="Download Official PDF Slip"
                            >
                              {downloadingSlipId === v.id ? (
                                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                              ) : (
                                <Download className="w-3.5 h-3.5" />
                              )}
                              <span>Slip</span>
                            </button>
                            <button
                              onClick={() => handleStartEdit(v)}
                              className="px-3 py-1.5 bg-blue-50 hover:bg-blue-100 text-blue-700 border border-blue-200 dark:bg-blue-600/15 dark:hover:bg-blue-600/25 dark:text-blue-400 dark:border-blue-500/30 rounded-lg text-xs font-semibold transition-colors flex items-center gap-1.5 cursor-pointer min-h-[36px]"
                              title="Edit Voucher"
                            >
                              <Edit2 className="w-3.5 h-3.5" />
                              <span>Edit</span>
                            </button>
                            <button
                              onClick={() => handleDeleteVoucher(v.id, v.voucher_number, v.type)}
                              className="px-3 py-1.5 bg-rose-50 hover:bg-rose-100 text-rose-700 border border-rose-200 dark:bg-rose-600/15 dark:hover:bg-rose-600/25 dark:text-rose-400 dark:border-rose-500/30 rounded-lg text-xs font-semibold transition-colors flex items-center gap-1.5 cursor-pointer min-h-[36px]"
                              title="Delete Voucher"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                              <span>Delete</span>
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
          
          {/* Pagination Controls */}
          {pagination && pagination.total_count > 0 && (
            <div className="flex flex-col sm:flex-row items-center justify-between gap-3 px-4 py-3 border-t border-border bg-muted/20 text-xs text-muted-foreground">
              <div className="font-mono">
                Showing <span className="font-semibold text-foreground">{pagination.total_count === 0 ? 0 : ((pagination.offset ?? (page - 1) * pageSize) + 1)}</span> to{' '}
                <span className="font-semibold text-foreground">
                  {Math.min((pagination.offset ?? (page - 1) * pageSize) + (pagination.limit ?? pageSize), pagination.total_count)}
                </span>{' '}
                of <span className="font-semibold text-foreground">{pagination.total_count}</span> vouchers
              </div>

              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => fetchVouchers(filter, page - 1)}
                  disabled={page <= 1 || loading}
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-input bg-muted/50 text-foreground hover:bg-muted disabled:opacity-40 disabled:cursor-not-allowed transition-all cursor-pointer font-medium min-h-[36px]"
                >
                  <ChevronLeft className="w-3.5 h-3.5" />
                  <span>Previous</span>
                </button>

                <div className="px-2.5 py-1 text-xs font-mono font-semibold text-foreground bg-muted rounded border border-input">
                  Page {page} of {pagination.total_pages || 1}
                </div>

                <button
                  type="button"
                  onClick={() => fetchVouchers(filter, page + 1)}
                  disabled={page >= (pagination.total_pages || 1) || loading}
                  className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-input bg-muted/50 text-foreground hover:bg-muted disabled:opacity-40 disabled:cursor-not-allowed transition-all cursor-pointer font-medium min-h-[36px]"
                >
                  <span>Next</span>
                  <ChevronRight className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          )}
        </div>

        {/* Edit Payment / Receipt Modal */}
        <EditPaymentReceiptModal
          isOpen={isEditModalOpen}
          onClose={() => {
            setIsEditModalOpen(false);
            setEditingVoucher(null);
          }}
          voucher={editingVoucher}
          onUpdateSuccess={() => fetchVouchers(filter, page)}
        />

        {/* Confirm Delete Modal */}
        <ConfirmModal
          isOpen={deleteConfirmParams !== null}
          onClose={() => setDeleteConfirmParams(null)}
          onConfirm={() => {
            if (deleteConfirmParams) {
              executeDelete(deleteConfirmParams.id);
            }
          }}
          title={`Delete ${deleteConfirmParams?.type === 'RECEIPT' ? 'Receipt' : 'Payment'} Voucher?`}
          description={
            <span>
              Are you sure you want to permanently delete Voucher{" "}
              <strong className="text-foreground font-mono">#{deleteConfirmParams?.number}</strong>?
              This will cancel the voucher, reverse the party ledger entry, reverse cash/bank ledger entries, and restore original balances.
            </span>
          }
          confirmText="Delete & Reverse"
          variant="danger"
        />
      </div>
    </DashboardLayout>
  );
}
