from rest_framework.permissions import BasePermission
from apps.ca_practice.services import CAStatusService


class IsVerifiedCA(BasePermission):
    message = 'A verified, active CA profile is required to access this workspace.'

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and CAStatusService.is_verified_ca(request.user))


class IsPlatformCAReviewer(BasePermission):
    message = 'Only authorized platform CA verification reviewers may perform this action.'

    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and (getattr(request.user, 'is_staff', False) or getattr(request.user, 'is_superuser', False))
        )


class IsActivePracticeMember(BasePermission):
    message = 'You must be an active, verified CA member of this practice.'

    def has_object_permission(self, request, view, obj):
        return CAStatusService.is_active_practice_member(request.user, obj)


class IsPracticeAdminOrOwner(BasePermission):
    message = 'Only Practice Owners or Practice Admins may modify this practice.'

    def has_object_permission(self, request, view, obj):
        role = CAStatusService.get_practice_role(request.user, obj)
        return role in ('PRACTICE_OWNER', 'PRACTICE_ADMIN')
