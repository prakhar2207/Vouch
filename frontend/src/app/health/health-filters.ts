/** Canonical Books Health classification and filtering. */
export interface AccountingFindingItem {
  id: string;
  code?: string;
  category: string;
  severity: "CRITICAL" | "WARNING" | "INFO";
  title: string;
  description: string;
  suggested_fix?: string;
  evidence?: Record<string, any>;
  is_actionable?: boolean;
  fix_type?: string;
  status?: "UNRESOLVED" | "RESOLVED" | "IGNORED";
  created_at?: string;
}

export type PrimaryFindingCategory = "BANK_CASH" | "INVENTORY" | "GST" | "DUPLICATE" | "LEDGER_INTEGRITY" | "PARTY_BALANCE" | "TRIAL_BALANCE" | "OTHER";
export type HealthTab = "ALL" | "BANK" | "INVENTORY" | "GST" | "DUPLICATES" | "CRITICAL" | "ACTIONABLE";

/** Map backend's existing category taxonomy to exactly one primary category. */
export function getPrimaryFindingCategory(f: AccountingFindingItem | null | undefined): PrimaryFindingCategory {
  const category = String(f?.category || "").trim().toUpperCase();
  if (["BANK", "BANK_RECONCILIATION", "LIQUIDITY"].includes(category)) return "BANK_CASH";
  if (["INVENTORY", "DUPLICATE_INVENTORY"].includes(category)) return "INVENTORY";
  if (["GST", "TDS", "TAX"].includes(category)) return "GST";
  if (category === "DUPLICATE_BANK") return "BANK_CASH";
  if (category === "DUPLICATE_LEDGER") return "LEDGER_INTEGRITY";
  if (category === "DUPLICATE") return "DUPLICATE";
  if (["TRIAL_BALANCE"].includes(category)) return "TRIAL_BALANCE";
  if (["PARTY_BALANCE", "WRONG_PARTY"].includes(category)) return "PARTY_BALANCE";
  if (["PAYMENT", "NUMBERING", "OPENING_BALANCE"].includes(category)) return "LEDGER_INTEGRITY";
  return "OTHER";
}

export const isBankFinding = (f: AccountingFindingItem | null | undefined): boolean => getPrimaryFindingCategory(f) === "BANK_CASH";
export const isInventoryFinding = (f: AccountingFindingItem | null | undefined): boolean => getPrimaryFindingCategory(f) === "INVENTORY";
export const isGstFinding = (f: AccountingFindingItem | null | undefined): boolean => getPrimaryFindingCategory(f) === "GST";
export const isDuplicateFinding = (f: AccountingFindingItem | null | undefined): boolean => {
  const category = String(f?.category || "").trim().toUpperCase();
  return ["DUPLICATE", "DUPLICATE_BANK", "DUPLICATE_INVENTORY", "DUPLICATE_LEDGER"].includes(category);
};
export const isCriticalFinding = (f: AccountingFindingItem | null | undefined): boolean => f?.severity === "CRITICAL";
export const isActionableFinding = (f: AccountingFindingItem | null | undefined): boolean => Boolean(f?.is_actionable || f?.fix_type);

export function normalizeFindings(findings: AccountingFindingItem[] | null | undefined): AccountingFindingItem[] {
  return Array.isArray(findings) ? findings.filter((f): f is AccountingFindingItem => Boolean(f && typeof f === "object" && typeof f.category === "string")) : [];
}

export function filterFindings(findings: AccountingFindingItem[] | null | undefined, activeTab: HealthTab, searchQuery: string): AccountingFindingItem[] {
  let list = normalizeFindings(findings);
  if (activeTab === "DUPLICATES") list = list.filter(isDuplicateFinding);
  else if (activeTab === "BANK") list = list.filter(isBankFinding);
  else if (activeTab === "INVENTORY") list = list.filter(isInventoryFinding);
  else if (activeTab === "GST") list = list.filter(isGstFinding);
  else if (activeTab === "CRITICAL") list = list.filter(isCriticalFinding);
  else if (activeTab === "ACTIONABLE") list = list.filter(isActionableFinding);
  const q = searchQuery.trim().toLowerCase();
  if (!q) return list;
  return list.filter((f) => {
    const evidence = f.evidence || {};
    return [f.title, f.description, f.category, evidence.party_name, evidence.primary_voucher_number]
      .some((value) => String(value || "").toLowerCase().includes(q));
  });
}

export function getFindingsCounts(findings: AccountingFindingItem[] | null | undefined) {
  const valid = normalizeFindings(findings);
  return {
    allCount: valid.length,
    bankCount: valid.filter(isBankFinding).length,
    inventoryCount: valid.filter(isInventoryFinding).length,
    gstCount: valid.filter(isGstFinding).length,
    duplicateCount: valid.filter(isDuplicateFinding).length,
    criticalCount: valid.filter(isCriticalFinding).length,
    actionableCount: valid.filter(isActionableFinding).length,
  };
}
