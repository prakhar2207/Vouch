import { api } from '@/utils/api';

export type CAVerificationStatus =
  | 'PENDING_VERIFICATION'
  | 'VERIFIED'
  | 'VERIFICATION_REJECTED'
  | 'VERIFICATION_EXPIRED'
  | 'SUSPENDED';

export type CAPracticeType = 'INDIVIDUAL' | 'CA_FIRM';
export type CAPracticeRole = 'PRACTICE_OWNER' | 'PRACTICE_ADMIN' | 'CA_MEMBER';

export interface CAWorkspaceContext {
  has_ca_profile: boolean;
  is_verified_ca: boolean;
  verification_status: CAVerificationStatus | null;
  active_practices_count: number;
  pending_invitations_count: number;
  has_business_access: boolean;
  recommended_route: string;
}

export interface CAProfile {
  id: string;
  email: string;
  professional_name: string;
  icai_membership_number: string;
  membership_category: 'ASSOCIATE' | 'FELLOW';
  cop_number: string;
  cop_status: 'ACTIVE' | 'NOT_HELD' | 'EXPIRED' | 'SURRENDERED';
  contact_email: string;
  contact_phone: string;
  city: string;
  state: string;
  bio: string;
  verification_status: CAVerificationStatus;
  verification_method: string;
  verification_date: string | null;
  reverification_due_at: string | null;
  rejection_reason: string;
  suspension_reason: string;
  has_evidence_file: boolean;
  evidence_reference: string;
  created_at: string;
  updated_at: string;
}

export interface CAVerificationRecord {
  id: string;
  action: string;
  previous_status: string;
  new_status: string;
  reviewer_email: string | null;
  verification_method: string;
  evidence_reference: string;
  reason: string;
  reverification_due_at: string | null;
  created_at: string;
}

export interface CAPractice {
  id: string;
  name: string;
  practice_code: string;
  practice_type: CAPracticeType;
  owner_email: string;
  status: 'DRAFT' | 'ACTIVE' | 'SUSPENDED' | 'ARCHIVED';
  firm_registration_number: string;
  frn_verification_status: string;
  contact_email: string;
  contact_phone: string;
  address: string;
  city: string;
  state: string;
  timezone: string;
  default_settings: Record<string, unknown>;
  active_members_count: number;
  pending_invitations_count: number;
  my_role: CAPracticeRole | null;
  created_at: string;
  updated_at: string;
}

export interface CAPracticeMembership {
  id: string;
  practice: string;
  practice_name: string;
  practice_type: CAPracticeType;
  member_email: string;
  professional_name: string;
  icai_membership_number: string;
  role: CAPracticeRole;
  status: 'INVITED' | 'ACTIVE' | 'REJECTED' | 'REMOVED' | 'SUSPENDED';
  invited_by_email: string | null;
  invited_at: string;
  accepted_at: string | null;
  rejected_at: string | null;
  removed_at: string | null;
  removal_reason: string;
}

export interface CAWorkspacePreference {
  id: string;
  default_practice: string | null;
  landing_page: string;
  preferred_timezone: string;
  notification_preferences: Record<string, unknown>;
  display_preferences: Record<string, unknown>;
  updated_at: string;
}

export interface CAActivityLog {
  id: string;
  actor_email: string;
  action: string;
  status_before: string;
  status_after: string;
  reason: string;
  evidence_reference: string;
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface CAEngagementScope {
  id: string;
  version: number;
  can_view_accounting: boolean;
  can_view_inventory: boolean;
  can_view_banking: boolean;
  can_view_documents: boolean;
  can_download_documents: boolean;
  allowed_document_categories: string[];
  can_view_gst: boolean;
  can_prepare_gst_returns: boolean;
  can_submit_gst_returns: boolean;
  restrict_gstins: boolean;
  allowed_gstins: string[];
  restrict_financial_years: boolean;
  allowed_financial_years: string[];
  can_edit_vouchers: boolean;
  can_delete_records: boolean;
  human_summary: string[];
  updated_at: string;
}

export interface CAEngagementAssignment {
  id: string;
  engagement: string;
  user: string;
  ca_email: string;
  professional_name: string;
  icai_membership_number: string;
  status: 'PENDING' | 'ACTIVE' | 'SUSPENDED' | 'EXPIRED' | 'REVOKED' | 'REJECTED';
  is_lead_ca: boolean;
  valid_to: string | null;
  client_approved_at: string | null;
}

export interface CAClientEngagement {
  id: string;
  engagement_code: string;
  practice: string;
  practice_name: string;
  practice_type: CAPracticeType;
  company: string | null;
  company_name: string;
  company_gstin: string;
  gstin_count: number;
  prospective_client_name: string;
  prospective_client_email: string;
  client_entity_type: string;
  client_pan_masked: string;
  status: 'DRAFT' | 'INVITED' | 'PENDING_CLIENT_ACCEPTANCE' | 'ACTIVE' | 'SUSPENDED' | 'EXPIRED' | 'REVOKED' | 'REJECTED';
  requested_at: string;
  accepted_at: string | null;
  valid_from: string | null;
  valid_to: string | null;
  last_accessed_at: string | null;
  notes: string;
  scope: CAEngagementScope;
  assigned_cas: CAEngagementAssignment[];
}

export interface CAClientPortfolioResponse {
  count: number;
  page: number;
  page_size: number;
  results: CAClientEngagement[];
}

export const caApi = {
  getContext: () => api.get<CAWorkspaceContext>('/api/v1/ca/context/').then((r) => r.data),
  getProfile: () => api.get<CAProfile>('/api/v1/ca/profile/').then((r) => r.data),
  submitProfile: (formData: FormData, isUpdate = false) =>
    (isUpdate
      ? api.patch<CAProfile>('/api/v1/ca/profile/', formData)
      : api.post<CAProfile>('/api/v1/ca/profile/', formData)
    ).then((r) => r.data),
  getVerificationHistory: () =>
    api.get<CAVerificationRecord[]>('/api/v1/ca/verification-history/').then((r) => r.data),

  adminListVerifications: (statusFilter?: string) =>
    api
      .get<CAProfile[]>('/api/v1/ca/admin/verifications/', {
        params: statusFilter ? { status: statusFilter } : undefined,
      })
      .then((r) => r.data),
  adminReviewVerification: (
    profileId: string,
    payload: { decision: string; reason?: string; reverification_days?: number }
  ) => api.post<CAProfile>(`/api/v1/ca/admin/verifications/${profileId}/review/`, payload).then((r) => r.data),
  adminListProvisionedCAs: () =>
    api.get<CAProfile[]>('/api/v1/ca/admin/provision/').then((r) => r.data),
  adminProvisionCAProfile: (payload: {
    email: string;
    professional_name?: string;
    icai_membership_number: string;
    membership_category?: 'ACA' | 'FCA';
    cop_status?: 'ACTIVE' | 'NONE' | 'EXPIRED';
    cop_number?: string;
  }) =>
    api
      .post<{
        success: boolean;
        user_created: boolean;
        email_sent: boolean;
        email_error?: string | null;
        email: string;
        profile: CAProfile;
      }>('/api/v1/ca/admin/provision/', payload)
      .then((r) => r.data),

  listPractices: () => api.get<CAPractice[]>('/api/v1/ca/practices/').then((r) => r.data),
  createPractice: (payload: Partial<CAPractice>) =>
    api.post<CAPractice>('/api/v1/ca/practices/', payload).then((r) => r.data),
  updatePractice: (practiceId: string, payload: Partial<CAPractice>) =>
    api.patch<CAPractice>(`/api/v1/ca/practices/${practiceId}/`, payload).then((r) => r.data),
  archivePractice: (practiceId: string) =>
    api.post<CAPractice>(`/api/v1/ca/practices/${practiceId}/archive/`).then((r) => r.data),

  listMembers: (practiceId: string) =>
    api.get<CAPracticeMembership[]>(`/api/v1/ca/practices/${practiceId}/members/`).then((r) => r.data),
  inviteMember: (practiceId: string, payload: { email: string; role: CAPracticeRole }) =>
    api.post<CAPracticeMembership>(`/api/v1/ca/practices/${practiceId}/members/`, payload).then((r) => r.data),
  removeMember: (practiceId: string, membershipId: string, reason = '') =>
    api
      .delete<CAPracticeMembership>(`/api/v1/ca/practices/${practiceId}/members/${membershipId}/`, {
        data: { reason },
      })
      .then((r) => r.data),

  listInvitations: () => api.get<CAPracticeMembership[]>('/api/v1/ca/invitations/').then((r) => r.data),
  respondInvitation: (invitationId: string, accept: boolean) =>
    api.post<CAPracticeMembership>(`/api/v1/ca/invitations/${invitationId}/respond/`, { accept }).then((r) => r.data),

  getPreferences: () => api.get<CAWorkspacePreference>('/api/v1/ca/preferences/').then((r) => r.data),
  updatePreferences: (payload: Partial<CAWorkspacePreference>) =>
    api.patch<CAWorkspacePreference>('/api/v1/ca/preferences/', payload).then((r) => r.data),

  listActivityLogs: (practiceId?: string) =>
    api
      .get<CAActivityLog[]>('/api/v1/ca/activity-logs/', {
        params: practiceId ? { practice_id: practiceId } : undefined,
      })
      .then((r) => r.data),

  // Phase 2: Portfolio, Engagements & Owner Governance
  listClientPortfolio: (params?: { search?: string; entity_type?: string; practice_id?: string; page?: number; page_size?: number }) =>
    api.get<CAClientPortfolioResponse>('/api/v1/ca/clients/', { params }).then((r) => r.data),
  listEngagements: (statusFilter?: string) =>
    api
      .get<CAClientEngagement[]>('/api/v1/ca/engagements/', {
        params: statusFilter ? { status: statusFilter } : undefined,
      })
      .then((r) => r.data),
  requestEngagement: (payload: Record<string, unknown>) =>
    api.post<CAClientEngagement & { invitation_token?: string }>('/api/v1/ca/engagements/', payload).then((r) => r.data),
  getEngagementDetail: (engagementId: string) =>
    api.get<CAClientEngagement & { audit_logs?: any[] }>(`/api/v1/ca/engagements/${engagementId}/`).then((r) => r.data),

  ownerListEngagements: () => api.get<CAClientEngagement[]>('/api/v1/ca/owner/engagements/').then((r) => r.data),
  ownerRespondEngagement: (
    engagementId: string,
    payload: { accept: boolean; scope_overrides?: Partial<CAEngagementScope>; reason?: string }
  ) => api.post<CAClientEngagement>(`/api/v1/ca/owner/engagements/${engagementId}/respond/`, payload).then((r) => r.data),
  ownerUpdateScope: (engagementId: string, payload: Partial<CAEngagementScope>) =>
    api.patch<CAEngagementScope>(`/api/v1/ca/owner/engagements/${engagementId}/scope/`, payload).then((r) => r.data),
  ownerChangeStatus: (engagementId: string, payload: { status: 'SUSPENDED' | 'ACTIVE' | 'REVOKED'; reason?: string }) =>
    api.post<CAClientEngagement>(`/api/v1/ca/owner/engagements/${engagementId}/status/`, payload).then((r) => r.data),
  ownerRespondAssignment: (engagementId: string, assignmentId: string, approve: boolean) =>
    api
      .post<CAEngagementAssignment>(`/api/v1/ca/owner/engagements/${engagementId}/assignments/${assignmentId}/respond/`, { approve })
      .then((r) => r.data),

  // Phase 2: Delegated Read-Only Client Workspace Data
  getClientOverview: (engagementId: string) =>
    api.get<any>(`/api/v1/ca/clients/${engagementId}/overview/`).then((r) => r.data),
  getClientLedgers: (engagementId: string, search?: string) =>
    api.get<any>(`/api/v1/ca/clients/${engagementId}/ledgers/`, { params: search ? { search } : undefined }).then((r) => r.data),
  getClientTrialBalance: (engagementId: string, financialYear?: string) =>
    api
      .get<any>(`/api/v1/ca/clients/${engagementId}/trial-balance/`, {
        params: financialYear ? { financial_year: financialYear } : undefined,
      })
      .then((r) => r.data),
  getClientFinancialStatements: (engagementId: string, financialYear?: string) =>
    api
      .get<any>(`/api/v1/ca/clients/${engagementId}/financial-statements/`, {
        params: financialYear ? { financial_year: financialYear } : undefined,
      })
      .then((r) => r.data),
  getClientVouchers: (engagementId: string, params?: { search?: string; voucher_type?: string; page?: number }) =>
    api.get<any>(`/api/v1/ca/clients/${engagementId}/vouchers/`, { params }).then((r) => r.data),
  getClientInventory: (engagementId: string) =>
    api.get<any>(`/api/v1/ca/clients/${engagementId}/inventory/`).then((r) => r.data),
  getClientBanking: (engagementId: string) =>
    api.get<any>(`/api/v1/ca/clients/${engagementId}/banking/`).then((r) => r.data),
  getClientGST: (engagementId: string) =>
    api.get<any>(`/api/v1/ca/clients/${engagementId}/gst/`).then((r) => r.data),
  getClientDocuments: (engagementId: string) =>
    api.get<any>(`/api/v1/ca/clients/${engagementId}/documents/`).then((r) => r.data),

  // Phase 3-6: Dashboard, Compliance, Restricted Tax & Practice Workflows
  getDashboardSummary: () => api.get<any>('/api/v1/ca/dashboard/').then((r) => r.data),
  listComplianceRules: () => api.get<any[]>('/api/v1/ca/compliance/rules/').then((r) => r.data),
  listComplianceObligations: (engagementId?: string) =>
    api
      .get<any[]>('/api/v1/ca/compliance/obligations/', {
        params: engagementId ? { engagement_id: engagementId } : undefined,
      })
      .then((r) => r.data),
  generateComplianceObligations: (payload: Record<string, unknown>) =>
    api.post<any>('/api/v1/ca/compliance/obligations/', payload).then((r) => r.data),
  updateComplianceObligation: (obligationId: string, payload: Record<string, unknown>) =>
    api.patch<any>(`/api/v1/ca/compliance/obligations/${obligationId}/`, payload).then((r) => r.data),
  extendComplianceObligation: (obligationId: string, payload: Record<string, unknown>) =>
    api.post<any>(`/api/v1/ca/compliance/obligations/${obligationId}/extend/`, payload).then((r) => r.data),
  evaluateTaxAuditApplicability: (engagementId: string, financialYear = '2026-27') =>
    api
      .get<any>(`/api/v1/ca/compliance/tax-audit-applicability/${engagementId}/`, {
        params: { financial_year: financialYear },
      })
      .then((r) => r.data),

  listTaxWorkspaces: () => api.get<any[]>('/api/v1/ca/tax/workspaces/').then((r) => r.data),
  createTaxWorkspace: (payload: Record<string, unknown>) =>
    api.post<any>('/api/v1/ca/tax/workspaces/', payload).then((r) => r.data),
  getTaxWorkspace: (workspaceId: string) => api.get<any>(`/api/v1/ca/tax/workspaces/${workspaceId}/`).then((r) => r.data),
  saveTaxWorkpaper: (workspaceId: string, payload: Record<string, unknown>) =>
    api.patch<any>(`/api/v1/ca/tax/workspaces/${workspaceId}/`, payload).then((r) => r.data),
  addTaxAdjustment: (workspaceId: string, payload: Record<string, unknown>) =>
    api.post<any>(`/api/v1/ca/tax/workspaces/${workspaceId}/adjustments/`, payload).then((r) => r.data),
  finalizeTaxWorkspace: (workspaceId: string, payload: { udin?: string; notes?: string }) =>
    api.post<any>(`/api/v1/ca/tax/workspaces/${workspaceId}/finalize/`, payload).then((r) => r.data),

  ownerListTaxWorkspaces: () => api.get<any[]>('/api/v1/ca/owner/tax-workspaces/').then((r) => r.data),
  ownerTaxpayerAction: (workspaceId: string, payload: { decision: 'ACCEPTED' | 'REJECTED'; comment?: string }) =>
    api.post<any>(`/api/v1/ca/owner/tax-workspaces/${workspaceId}/action/`, payload).then((r) => r.data),

  listWorkItems: () => api.get<any[]>('/api/v1/ca/work-items/').then((r) => r.data),
  createWorkItem: (payload: Record<string, unknown>) => api.post<any>('/api/v1/ca/work-items/', payload).then((r) => r.data),
  listDocumentRequests: () => api.get<any[]>('/api/v1/ca/document-requests/').then((r) => r.data),
  createDocumentRequest: (payload: Record<string, unknown>) =>
    api.post<any>('/api/v1/ca/document-requests/', payload).then((r) => r.data),
  reviewDocumentRequest: (requestId: string, payload: { decision: string; note?: string }) =>
    api.post<any>(`/api/v1/ca/document-requests/${requestId}/review/`, payload).then((r) => r.data),
  ownerListDocumentRequests: () => api.get<any[]>('/api/v1/ca/owner/document-requests/').then((r) => r.data),
  ownerUploadDocumentRequest: (requestId: string, formData: FormData) =>
    api.post<any>(`/api/v1/ca/owner/document-requests/${requestId}/upload/`, formData).then((r) => r.data),
  listClientGroups: () => api.get<any[]>('/api/v1/ca/client-groups/').then((r) => r.data),
  createClientGroup: (payload: Record<string, unknown>) =>
    api.post<any>('/api/v1/ca/client-groups/', payload).then((r) => r.data),
  getReminderPreferences: () => api.get<any>('/api/v1/ca/reminder-preferences/').then((r) => r.data),
  updateReminderPreferences: (payload: Record<string, unknown>) =>
    api.patch<any>('/api/v1/ca/reminder-preferences/', payload).then((r) => r.data),
};
