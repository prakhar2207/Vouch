"use client";

import React from "react";
import { Search, Sparkles, X, ArrowDownLeft, ArrowUpRight, Calendar } from "lucide-react";
import { ReconciliationSummary, BankingActiveTab } from "./types";

export type DirectionFilter = "ALL" | "IN" | "OUT";

interface ReconciliationStatsBarProps {
  summary: ReconciliationSummary | null;
  activeTab: BankingActiveTab;
  onTabChange: (tab: BankingActiveTab) => void;
  searchQuery: string;
  onSearchChange: (q: string) => void;
  directionFilter?: DirectionFilter;
  onDirectionChange?: (d: DirectionFilter) => void;
  filterStartDate?: string;
  filterEndDate?: string;
  onStartDateChange?: (d: string) => void;
  onEndDateChange?: (d: string) => void;
  totalCount?: number;
  filteredCount?: number;
  onBulkResolve?: () => void;
  isBulkResolving?: boolean;
}

export default function ReconciliationStatsBar({
  summary,
  activeTab,
  onTabChange,
  searchQuery,
  onSearchChange,
  directionFilter = "ALL",
  onDirectionChange,
  filterStartDate = "",
  filterEndDate = "",
  onStartDateChange,
  onEndDateChange,
  totalCount,
  filteredCount,
  onBulkResolve,
  isBulkResolving = false,
}: ReconciliationStatsBarProps) {
  const hasActiveFilters =
    Boolean(searchQuery.trim()) ||
    directionFilter !== "ALL" ||
    Boolean(filterStartDate) ||
    Boolean(filterEndDate);

  return (
    <div className="sticky top-14 z-20 bg-background/95 backdrop-blur-md py-2.5 -mx-2 px-2 rounded-2xl border border-border/30 shadow-sm space-y-2.5">
      <div className="flex flex-col sm:flex-row justify-between items-stretch sm:items-center gap-3">
        <div className="flex items-center gap-1.5 p-1 bg-muted/30 border border-border/40 rounded-xl flex-wrap">
        <button
          onClick={() => onTabChange("UNRESOLVED")}
          className={`px-3.5 py-2 rounded-lg text-xs font-bold transition-all cursor-pointer flex items-center gap-2 ${
            activeTab === "UNRESOLVED"
              ? "bg-card text-foreground shadow-sm border border-border/60"
              : "text-muted-foreground hover:text-foreground"
          }`}
        >
          <div className="w-2 h-2 rounded-full bg-rose-500 shrink-0" />
          <span>Attention</span>
          {(summary?.unresolved_count || 0) > 0 && (
            <span className="px-1.5 py-0.5 rounded-full text-[11px] font-mono font-bold bg-rose-500/15 text-rose-500 leading-none">
              {summary?.unresolved_count}
            </span>
          )}
        </button>

        <button
          onClick={() => onTabChange("NEEDS_REVIEW")}
          className={`px-3.5 py-2 rounded-lg text-xs font-bold transition-all cursor-pointer flex items-center gap-2 ${
            activeTab === "NEEDS_REVIEW"
              ? "bg-card text-foreground shadow-sm border border-border/60"
              : "text-muted-foreground hover:text-foreground"
          }`}
        >
          <div className="w-2 h-2 rounded-full bg-amber-500 shrink-0" />
          <span>Review</span>
          {(summary?.needs_review_count || 0) > 0 && (
            <span className="px-1.5 py-0.5 rounded-full text-[11px] font-mono font-bold bg-amber-500/15 text-amber-500 leading-none">
              {summary?.needs_review_count}
            </span>
          )}
        </button>

        <button
          onClick={() => onTabChange("MATCHED")}
          className={`px-3.5 py-2 rounded-lg text-xs font-bold transition-all cursor-pointer flex items-center gap-2 ${
            activeTab === "MATCHED"
              ? "bg-card text-foreground shadow-sm border border-border/60"
              : "text-muted-foreground hover:text-foreground"
          }`}
        >
          <div className="w-2 h-2 rounded-full bg-emerald-500 shrink-0" />
          <span>Done</span>
          {(summary?.completed_count ?? summary?.matched_count ?? 0) > 0 && (
            <span className="px-1.5 py-0.5 rounded-full text-[11px] font-mono font-bold bg-emerald-500/15 text-emerald-500 leading-none">
              {summary?.completed_count ?? summary?.matched_count ?? 0}
            </span>
          )}
        </button>

        <button
          onClick={() => onTabChange("EXCLUDED")}
          className={`px-3.5 py-2 rounded-lg text-xs font-bold transition-all cursor-pointer flex items-center gap-2 ${
            activeTab === "EXCLUDED"
              ? "bg-card text-foreground shadow-sm border border-border/60"
              : "text-muted-foreground hover:text-foreground"
          }`}
        >
          <span>Excluded</span>
          {(summary?.excluded_count || 0) > 0 && (
            <span className="px-1.5 py-0.5 rounded-full text-[11px] font-mono font-bold bg-muted text-muted-foreground leading-none">
              {summary?.excluded_count}
            </span>
          )}
        </button>

        <button
          onClick={() => onTabChange("ALL")}
          className={`px-3.5 py-2 rounded-lg text-xs font-bold transition-all cursor-pointer ${
            activeTab === "ALL"
              ? "bg-card text-foreground shadow-sm border border-border/60"
              : "text-muted-foreground hover:text-foreground"
          }`}
        >
          All
        </button>
      </div>

      <div className="flex items-center gap-2 flex-wrap">
        {onBulkResolve && (summary?.needs_review_count || 0) > 0 && (
          <button
            onClick={onBulkResolve}
            disabled={isBulkResolving}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-amber-500 hover:bg-amber-600 text-slate-950 text-xs font-bold shadow-sm transition-all cursor-pointer disabled:opacity-50"
            title="Auto-confirm all high-confidence suggested matches in 1-click"
          >
            <Sparkles className={`w-3.5 h-3.5 ${isBulkResolving ? "animate-spin" : ""}`} />
            <span>{isBulkResolving ? "Resolving..." : `Auto-Confirm All (${summary?.needs_review_count})`}</span>
          </button>
        )}

        <div className="relative min-w-[260px] flex-1 sm:flex-initial">
          <Search className="w-4 h-4 text-muted-foreground absolute left-3.5 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder="Search narration, ref #, voucher, party, date, or ₹ amount..."
            className="w-full bg-card border border-border/60 rounded-xl pl-10 pr-8 py-2 text-xs text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-primary/40"
          />
          {searchQuery && (
            <button
              type="button"
              onClick={() => onSearchChange("")}
              aria-label="Clear search"
              className="absolute right-2.5 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground cursor-pointer"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          )}
        </div>
      </div>
      </div>

      {/* Direction, Date Range & Live Count Row */}
      <div className="flex flex-wrap items-center justify-between gap-2 px-0.5">
        <div className="flex items-center gap-1.5 flex-wrap">
          {onDirectionChange && (
            <div className="flex items-center gap-1 p-0.5 bg-muted/30 border border-border/40 rounded-lg">
              <button
                type="button"
                onClick={() => onDirectionChange("ALL")}
                className={`px-2.5 py-1 rounded-md text-[11px] font-semibold transition-all cursor-pointer ${
                  directionFilter === "ALL"
                    ? "bg-card text-foreground shadow-sm"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                All Flow
              </button>
              <button
                type="button"
                onClick={() => onDirectionChange("IN")}
                className={`px-2.5 py-1 rounded-md text-[11px] font-semibold transition-all cursor-pointer inline-flex items-center gap-1 ${
                  directionFilter === "IN"
                    ? "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 shadow-sm"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                <ArrowDownLeft className="w-3 h-3" />
                Money In (+)
              </button>
              <button
                type="button"
                onClick={() => onDirectionChange("OUT")}
                className={`px-2.5 py-1 rounded-md text-[11px] font-semibold transition-all cursor-pointer inline-flex items-center gap-1 ${
                  directionFilter === "OUT"
                    ? "bg-rose-500/15 text-rose-600 dark:text-rose-400 shadow-sm"
                    : "text-muted-foreground hover:text-foreground"
                }`}
              >
                <ArrowUpRight className="w-3 h-3" />
                Money Out (-)
              </button>
            </div>
          )}

          {onStartDateChange && onEndDateChange && (
            <div className="flex items-center gap-1.5 text-[11px] text-muted-foreground bg-card border border-border/50 rounded-lg px-2 py-1">
              <Calendar className="w-3.5 h-3.5 shrink-0" />
              <input
                type="date"
                value={filterStartDate}
                onChange={(e) => onStartDateChange(e.target.value)}
                aria-label="Filter from date"
                className="bg-transparent text-[11px] text-foreground focus:outline-none"
              />
              <span>to</span>
              <input
                type="date"
                value={filterEndDate}
                onChange={(e) => onEndDateChange(e.target.value)}
                aria-label="Filter to date"
                className="bg-transparent text-[11px] text-foreground focus:outline-none"
              />
            </div>
          )}

          {hasActiveFilters && (
            <button
              type="button"
              onClick={() => {
                onSearchChange("");
                onDirectionChange?.("ALL");
                onStartDateChange?.("");
                onEndDateChange?.("");
              }}
              className="px-2 py-1 rounded-lg text-[11px] font-semibold text-primary hover:bg-primary/10 transition-colors cursor-pointer"
            >
              Reset Filters
            </button>
          )}
        </div>

        {typeof filteredCount === "number" && typeof totalCount === "number" && (
          <div className="text-[11px] font-mono text-muted-foreground">
            Showing <span className="font-bold text-foreground">{filteredCount}</span> of {totalCount}
          </div>
        )}
      </div>
    </div>
  );
}
