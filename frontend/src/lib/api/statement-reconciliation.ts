import { api, API_BASE_URL } from "@/utils/api";

export type ReconciliationType = "SUPPLIER" | "CUSTOMER";

export interface StatementReconciliationSummary {
  id: string;
  company_id: string;
  party_id: string;
  party_name: string;
  party_gstin: string;
  party_pan: string;
  party_role: string;
  reconciliation_type: ReconciliationType;
  version: number;
  parent_reconciliation_id: string | null;
  period_start: string;
  period_end: string;
  statement_date: string | null;
  currency: string;
  status: string;
  external_opening_balance: string;
  internal_opening_balance: string;
  external_closing_balance: string;
  internal_closing_balance: string;
  unresolved_difference: string;
  external_balance_valid: boolean;
  internal_balance_valid: boolean;
  balance_warnings: string[];
  normalization_config: Record<string, any>;
  summary_metrics: Record<string, any>;
  notes: string;
  created_by_email: string | null;
  finalized_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface DashboardResponse {
  kpis: {
    total_runs: number;
    completed_runs: number;
    in_progress_runs: number;
    matched_transactions: number;
    unmatched_external: number;
    unmatched_internal: number;
    amount_mismatches: number;
    unresolved_differences: number;
    total_unresolved_amount: string;
  };
  runs: StatementReconciliationSummary[];
}

const BASE = "/api/v1/accounting/statement-reconciliations";

const headersFor = (companyId: string) => ({ "X-Company-ID": companyId });

export async function fetchStatementReconDashboard(
  companyId: string,
  params: Record<string, string | boolean | undefined> = {}
): Promise<DashboardResponse> {
  const qs = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== "" && v !== false) qs.set(k, String(v));
  });
  const res = await api.get(`${BASE}/dashboard/?${qs.toString()}`, { headers: headersFor(companyId) });
  return res.data.data;
}

export async function createStatementReconciliation(companyId: string, payload: Record<string, any>) {
  const res = await api.post(`${BASE}/`, payload, { headers: headersFor(companyId) });
  return res.data.data as StatementReconciliationSummary;
}

export async function fetchStatementReconciliationDetail(companyId: string, reconId: string) {
  const res = await api.get(`${BASE}/${reconId}/`, { headers: headersFor(companyId) });
  return res.data.data;
}

export async function uploadStatementFile(
  companyId: string,
  reconId: string,
  file: File,
  extra: { worksheet_name?: string; date_format_hint?: string } = {}
) {
  const fd = new FormData();
  fd.append("file", file);
  if (extra.worksheet_name) fd.append("worksheet_name", extra.worksheet_name);
  if (extra.date_format_hint) fd.append("date_format_hint", extra.date_format_hint);
  const res = await api.post(`${BASE}/${reconId}/upload/`, fd, {
    headers: { ...headersFor(companyId), "Content-Type": "multipart/form-data" },
  });
  return res.data.data;
}

export async function uploadClientParsedStatement(
  companyId: string,
  reconId: string,
  payload: Record<string, any>
) {
  const res = await api.post(`${BASE}/${reconId}/upload/`, payload, {
    headers: headersFor(companyId),
  });
  return res.data.data;
}

export async function extractStatementImagesOcr(
  companyId: string,
  images: Array<{ base64: string; mime_type: string }>
) {
  const res = await api.post(
    `${BASE}/extract-image/`,
    { images },
    { headers: headersFor(companyId) }
  );
  return res.data.data as { headers: string[]; rows: string[][]; warnings: string[] };
}

export async function confirmStatementMapping(companyId: string, reconId: string, payload: Record<string, any>) {
  const res = await api.post(`${BASE}/${reconId}/map-columns/`, payload, { headers: headersFor(companyId) });
  return res.data.data;
}

export async function generateInternalStatement(companyId: string, reconId: string) {
  const res = await api.post(`${BASE}/${reconId}/generate-internal/`, {}, { headers: headersFor(companyId) });
  return res.data.data;
}

export async function runStatementMatching(companyId: string, reconId: string, payload: Record<string, any> = {}) {
  const res = await api.post(`${BASE}/${reconId}/run-matching/`, payload, { headers: headersFor(companyId) });
  return res.data.data;
}

export async function decideStatementMatch(
  companyId: string,
  reconId: string,
  matchId: string,
  action: "CONFIRM" | "REJECT" | "DISPUTE" | "ADD_NOTE",
  notes = ""
) {
  const res = await api.post(`${BASE}/${reconId}/matches/${matchId}/decision/`, { action, notes }, { headers: headersFor(companyId) });
  return res.data.data;
}

export async function bulkConfirmMatches(companyId: string, reconId: string, dryRun = false) {
  const res = await api.post(`${BASE}/${reconId}/matches/bulk-confirm/`, { dry_run: dryRun }, { headers: headersFor(companyId) });
  return res.data.data;
}

export async function createManualMatch(
  companyId: string,
  reconId: string,
  externalLineIds: string[],
  internalLineIds: string[],
  notes = ""
) {
  const res = await api.post(
    `${BASE}/${reconId}/matches/manual/`,
    { external_line_ids: externalLineIds, internal_line_ids: internalLineIds, notes },
    { headers: headersFor(companyId) }
  );
  return res.data.data;
}

export async function resolveDiscrepancy(
  companyId: string,
  reconId: string,
  discId: string,
  action: string,
  notes = ""
) {
  const res = await api.post(
    `${BASE}/${reconId}/discrepancies/${discId}/resolve/`,
    { action, notes },
    { headers: headersFor(companyId) }
  );
  return res.data.data;
}

export async function finalizeReconciliation(companyId: string, reconId: string, allowPartial = false) {
  const res = await api.post(
    `${BASE}/${reconId}/finalize/`,
    { allow_partial: allowPartial },
    { headers: headersFor(companyId) }
  );
  return res.data.data;
}

export async function reopenReconciliation(companyId: string, reconId: string) {
  const res = await api.post(`${BASE}/${reconId}/reopen/`, {}, { headers: headersFor(companyId) });
  return res.data.data as StatementReconciliationSummary;
}

export async function fetchClarificationReport(companyId: string, reconId: string) {
  const res = await api.get(`${BASE}/${reconId}/clarification-report/`, { headers: headersFor(companyId) });
  return res.data.data;
}

export async function downloadReconExport(companyId: string, reconId: string, format: "excel" | "pdf") {
  const res = await api.get(`${API_BASE_URL}${BASE}/${reconId}/export/${format}/`, {
    headers: headersFor(companyId),
    responseType: "blob",
  });
  const url = window.URL.createObjectURL(new Blob([res.data]));
  const link = document.createElement("a");
  link.href = url;
  link.setAttribute("download", `statement_reconciliation_${reconId}.${format === "excel" ? "xlsx" : "pdf"}`);
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.URL.revokeObjectURL(url);
}
