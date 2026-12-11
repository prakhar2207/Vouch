from rest_framework import serializers
from apps.ca_practice.models import (
    CAProfile,
    CAVerificationRecord,
    CAPractice,
    CAPracticeMembership,
    CAWorkspacePreference,
    CAActivityLog,
)


class CAProfileSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(source='user.email', read_only=True)
    has_evidence_file = serializers.SerializerMethodField()

    class Meta:
        model = CAProfile
        fields = [
            'id',
            'email',
            'professional_name',
            'icai_membership_number',
            'membership_category',
            'cop_number',
            'cop_status',
            'contact_email',
            'contact_phone',
            'city',
            'state',
            'bio',
            'verification_status',
            'verification_method',
            'verification_date',
            'reverification_due_at',
            'rejection_reason',
            'suspension_reason',
            'has_evidence_file',
            'evidence_reference',
            'created_at',
            'updated_at',
        ]
        read_only_fields = [
            'id',
            'email',
            'verification_status',
            'verification_method',
            'verification_date',
            'reverification_due_at',
            'rejection_reason',
            'suspension_reason',
            'created_at',
            'updated_at',
        ]

    def get_has_evidence_file(self, obj):
        return bool(obj.evidence_file)


class CAVerificationRecordSerializer(serializers.ModelSerializer):
    reviewer_email = serializers.SerializerMethodField()

    class Meta:
        model = CAVerificationRecord
        fields = [
            'id',
            'action',
            'previous_status',
            'new_status',
            'reviewer_email',
            'verification_method',
            'evidence_reference',
            'reason',
            'reverification_due_at',
            'created_at',
        ]

    def get_reviewer_email(self, obj):
        return obj.reviewer.email if obj.reviewer else None


class CAPracticeSerializer(serializers.ModelSerializer):
    owner_email = serializers.EmailField(source='owner.email', read_only=True)
    active_members_count = serializers.SerializerMethodField()
    pending_invitations_count = serializers.SerializerMethodField()
    my_role = serializers.SerializerMethodField()

    class Meta:
        model = CAPractice
        fields = [
            'id',
            'name',
            'practice_code',
            'practice_type',
            'owner_email',
            'status',
            'firm_registration_number',
            'frn_verification_status',
            'contact_email',
            'contact_phone',
            'address',
            'city',
            'state',
            'timezone',
            'default_settings',
            'active_members_count',
            'pending_invitations_count',
            'my_role',
            'created_at',
            'updated_at',
        ]
        read_only_fields = [
            'id',
            'practice_code',
            'owner_email',
            'status',
            'frn_verification_status',
            'created_at',
            'updated_at',
        ]

    def get_active_members_count(self, obj):
        return obj.memberships.filter(status='ACTIVE').count()

    def get_pending_invitations_count(self, obj):
        return obj.memberships.filter(status='INVITED').count()

    def get_my_role(self, obj):
        request = self.context.get('request')
        if not request or not request.user.is_authenticated:
            return None
        m = obj.memberships.filter(user=request.user, status='ACTIVE').first()
        return m.role if m else None


class CAPracticeMembershipSerializer(serializers.ModelSerializer):
    member_email = serializers.EmailField(source='user.email', read_only=True)
    professional_name = serializers.CharField(source='ca_profile.professional_name', read_only=True)
    icai_membership_number = serializers.CharField(source='ca_profile.icai_membership_number', read_only=True)
    practice_name = serializers.CharField(source='practice.name', read_only=True)
    practice_type = serializers.CharField(source='practice.practice_type', read_only=True)
    invited_by_email = serializers.SerializerMethodField()

    class Meta:
        model = CAPracticeMembership
        fields = [
            'id',
            'practice',
            'practice_name',
            'practice_type',
            'member_email',
            'professional_name',
            'icai_membership_number',
            'role',
            'status',
            'invited_by_email',
            'invited_at',
            'accepted_at',
            'rejected_at',
            'removed_at',
            'removal_reason',
        ]

    def get_invited_by_email(self, obj):
        return obj.invited_by.email if obj.invited_by else None


class CAWorkspacePreferenceSerializer(serializers.ModelSerializer):
    class Meta:
        model = CAWorkspacePreference
        fields = [
            'id',
            'default_practice',
            'landing_page',
            'preferred_timezone',
            'notification_preferences',
            'display_preferences',
            'updated_at',
        ]
        read_only_fields = ['id', 'updated_at']


class CAActivityLogSerializer(serializers.ModelSerializer):
    actor_email = serializers.SerializerMethodField()

    class Meta:
        model = CAActivityLog
        fields = [
            'id',
            'actor_email',
            'action',
            'status_before',
            'status_after',
            'reason',
            'evidence_reference',
            'metadata',
            'created_at',
        ]

    def get_actor_email(self, obj):
        return obj.actor.email if obj.actor else 'System'
