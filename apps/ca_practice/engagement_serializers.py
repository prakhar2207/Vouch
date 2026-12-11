from rest_framework import serializers

from apps.ca_practice.engagement_models import (
    CAClientEngagement,
    CAEngagementAuditLog,
    CAEngagementMemberAssignment,
    CAEngagementScope,
)


class CAEngagementScopeSerializer(serializers.ModelSerializer):
    human_summary = serializers.SerializerMethodField()

    class Meta:
        model = CAEngagementScope
        fields = [
            'id',
            'version',
            'can_view_accounting',
            'can_view_inventory',
            'can_view_banking',
            'can_view_documents',
            'can_download_documents',
            'allowed_document_categories',
            'can_view_gst',
            'can_prepare_gst_returns',
            'can_submit_gst_returns',
            'restrict_gstins',
            'allowed_gstins',
            'restrict_financial_years',
            'allowed_financial_years',
            'can_edit_vouchers',
            'can_delete_records',
            'human_summary',
            'updated_at',
        ]
        read_only_fields = ['id', 'version', 'can_edit_vouchers', 'can_delete_records', 'updated_at']

    def get_human_summary(self, obj):
        parts = []
        if obj.can_view_accounting:
            parts.append('View accounting records & financial reports (read-only)')
        if obj.can_view_inventory:
            parts.append('View inventory & stock ledger')
        if obj.can_view_banking:
            parts.append('View bank accounts & statements')
        if obj.can_view_documents:
            parts.append('Download source documents' if obj.can_download_documents else 'View source documents')
        if obj.can_view_gst:
            parts.append('View GST data')
        if obj.can_prepare_gst_returns:
            parts.append('Prepare GST returns')
        if obj.can_submit_gst_returns:
            parts.append('Initiate GST return submission')
        return parts


class CAEngagementMemberAssignmentSerializer(serializers.ModelSerializer):
    ca_email = serializers.EmailField(source='user.email', read_only=True)
    professional_name = serializers.CharField(source='ca_profile.professional_name', read_only=True)
    icai_membership_number = serializers.CharField(source='ca_profile.icai_membership_number', read_only=True)

    class Meta:
        model = CAEngagementMemberAssignment
        fields = [
            'id',
            'engagement',
            'user',
            'ca_email',
            'professional_name',
            'icai_membership_number',
            'status',
            'is_lead_ca',
            'valid_to',
            'client_approved_at',
            'revoked_at',
            'revocation_reason',
            'created_at',
        ]


class CAClientEngagementSerializer(serializers.ModelSerializer):
    practice_name = serializers.CharField(source='practice.name', read_only=True)
    practice_type = serializers.CharField(source='practice.practice_type', read_only=True)
    company_name = serializers.SerializerMethodField()
    company_gstin = serializers.SerializerMethodField()
    gstin_count = serializers.SerializerMethodField()
    scope = CAEngagementScopeSerializer(read_only=True)
    assigned_cas = serializers.SerializerMethodField()

    class Meta:
        model = CAClientEngagement
        fields = [
            'id',
            'engagement_code',
            'practice',
            'practice_name',
            'practice_type',
            'company',
            'company_name',
            'company_gstin',
            'gstin_count',
            'prospective_client_name',
            'prospective_client_email',
            'client_entity_type',
            'client_pan_masked',
            'status',
            'requested_at',
            'accepted_at',
            'rejected_at',
            'rejection_reason',
            'suspended_at',
            'suspension_reason',
            'revoked_at',
            'revocation_reason',
            'valid_from',
            'valid_to',
            'last_accessed_at',
            'notes',
            'scope',
            'assigned_cas',
        ]

    def get_company_name(self, obj):
        return obj.company.name if obj.company else obj.prospective_client_name

    def get_company_gstin(self, obj):
        if not obj.company or not obj.company.gstin:
            return ''
        if hasattr(obj, 'scope') and obj.scope and obj.scope.restrict_gstins:
            allowed = obj.scope.allowed_gstins or []
            return allowed[0] if allowed else ''
        return obj.company.gstin

    def get_gstin_count(self, obj):
        if hasattr(obj, 'scope') and obj.scope and obj.scope.restrict_gstins:
            return len(obj.scope.allowed_gstins or [])
        return 1 if (obj.company and obj.company.gstin) else 0

    def get_assigned_cas(self, obj):
        assignments = obj.member_assignments.filter(status__in=['ACTIVE', 'PENDING']).select_related('user', 'ca_profile')
        return CAEngagementMemberAssignmentSerializer(assignments, many=True).data


class CAEngagementAuditLogSerializer(serializers.ModelSerializer):
    actor_email = serializers.SerializerMethodField()

    class Meta:
        model = CAEngagementAuditLog
        fields = [
            'id',
            'actor_email',
            'actor_type',
            'action',
            'scope_summary',
            'reason',
            'created_at',
        ]

    def get_actor_email(self, obj):
        return obj.actor.email if obj.actor else 'System'
