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
};
