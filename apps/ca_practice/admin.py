from django.contrib import admin
from apps.ca_practice.models import (
    CAActivityLog,
    CAPractice,
    CAPracticeMembership,
    CAProfile,
    CAVerificationRecord,
    CAWorkspacePreference,
)


@admin.register(CAProfile)
class CAProfileAdmin(admin.ModelAdmin):
    list_display = ('professional_name', 'icai_membership_number', 'user', 'verification_status', 'cop_status')
    list_filter = ('verification_status', 'membership_category', 'cop_status')
    search_fields = ('professional_name', 'icai_membership_number', 'user__email')
    readonly_fields = ('id', 'created_at', 'updated_at')


@admin.register(CAVerificationRecord)
class CAVerificationRecordAdmin(admin.ModelAdmin):
    list_display = ('ca_profile', 'action', 'previous_status', 'new_status', 'reviewer', 'created_at')
    list_filter = ('action', 'new_status')
    readonly_fields = ('id', 'ca_profile', 'action', 'previous_status', 'new_status', 'reviewer', 'created_at')


@admin.register(CAPractice)
class CAPracticeAdmin(admin.ModelAdmin):
    list_display = ('name', 'practice_code', 'practice_type', 'owner', 'status', 'frn_verification_status')
    list_filter = ('practice_type', 'status', 'frn_verification_status')
    search_fields = ('name', 'practice_code', 'firm_registration_number', 'owner__email')


@admin.register(CAPracticeMembership)
class CAPracticeMembershipAdmin(admin.ModelAdmin):
    list_display = ('practice', 'user', 'role', 'status', 'invited_at', 'accepted_at')
    list_filter = ('role', 'status')


@admin.register(CAWorkspacePreference)
class CAWorkspacePreferenceAdmin(admin.ModelAdmin):
    list_display = ('user', 'default_practice', 'landing_page', 'preferred_timezone', 'updated_at')


@admin.register(CAActivityLog)
class CAActivityLogAdmin(admin.ModelAdmin):
    list_display = ('action', 'practice', 'actor', 'created_at', 'current_hash')
    list_filter = ('action',)
    readonly_fields = ('id', 'previous_hash', 'current_hash', 'created_at')
