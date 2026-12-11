from django.urls import path

from apps.ca_practice.views import (
    AdminCAVerificationEvidenceDownloadAPIView,
    AdminCAVerificationListAPIView,
    AdminCAVerificationReviewAPIView,
    CAActivityLogListAPIView,
    CAInvitationListAPIView,
    CAInvitationRespondAPIView,
    CAPracticeArchiveAPIView,
    CAPracticeDetailAPIView,
    CAPracticeListCreateAPIView,
    CAPracticeMemberDetailAPIView,
    CAPracticeMembersAPIView,
    CAProfileAPIView,
    CAProfileEvidenceDownloadAPIView,
    CAVerificationHistoryAPIView,
    CAWorkspaceContextAPIView,
    CAWorkspacePreferenceAPIView,
)

urlpatterns = [
    path('context/', CAWorkspaceContextAPIView.as_view(), name='ca_context'),
    path('profile/', CAProfileAPIView.as_view(), name='ca_profile'),
    path('profile/evidence/', CAProfileEvidenceDownloadAPIView.as_view(), name='ca_profile_evidence'),
    path('verification-history/', CAVerificationHistoryAPIView.as_view(), name='ca_verification_history'),
    path('admin/verifications/', AdminCAVerificationListAPIView.as_view(), name='ca_admin_verifications'),
    path('admin/verifications/<uuid:profile_id>/review/', AdminCAVerificationReviewAPIView.as_view(), name='ca_admin_verification_review'),
    path('admin/verifications/<uuid:profile_id>/evidence/', AdminCAVerificationEvidenceDownloadAPIView.as_view(), name='ca_admin_verification_evidence'),
    path('practices/', CAPracticeListCreateAPIView.as_view(), name='ca_practices'),
    path('practices/<uuid:practice_id>/', CAPracticeDetailAPIView.as_view(), name='ca_practice_detail'),
    path('practices/<uuid:practice_id>/archive/', CAPracticeArchiveAPIView.as_view(), name='ca_practice_archive'),
    path('practices/<uuid:practice_id>/members/', CAPracticeMembersAPIView.as_view(), name='ca_practice_members'),
    path('practices/<uuid:practice_id>/members/<uuid:membership_id>/', CAPracticeMemberDetailAPIView.as_view(), name='ca_practice_member_detail'),
    path('invitations/', CAInvitationListAPIView.as_view(), name='ca_invitations'),
    path('invitations/<uuid:invitation_id>/respond/', CAInvitationRespondAPIView.as_view(), name='ca_invitation_respond'),
    path('preferences/', CAWorkspacePreferenceAPIView.as_view(), name='ca_preferences'),
    path('activity-logs/', CAActivityLogListAPIView.as_view(), name='ca_activity_logs'),
]
