from django.core.exceptions import PermissionDenied, ValidationError
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.ca_practice.models import (
    CAActivityLog,
    CAPractice,
    CAPracticeMembership,
    CAProfile,
    CAVerificationRecord,
    CAWorkspacePreference,
)
from apps.ca_practice.permissions import (
    IsActivePracticeMember,
    IsPlatformCAReviewer,
    IsPracticeAdminOrOwner,
    IsVerifiedCA,
)
from apps.ca_practice.serializers import (
    CAActivityLogSerializer,
    CAPracticeMembershipSerializer,
    CAPracticeSerializer,
    CAProfileSerializer,
    CAVerificationRecordSerializer,
    CAWorkspacePreferenceSerializer,
)
from apps.ca_practice.services import (
    CAMembershipService,
    CAPracticeService,
    CAStatusService,
    CAVerificationService,
)


class CAWorkspaceContextAPIView(APIView):
    """Returns the authenticated user's CA identity, verification, and practice context."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        context = CAStatusService.get_ca_context(request.user)
        return Response(context, status=status.HTTP_200_OK)


class CAProfileAPIView(APIView):
    """Manage the authenticated user's own CAProfile (status is never self-editable)."""

    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request):
        profile = CAStatusService.get_profile(request.user)
        if not profile:
            return Response(
                {'detail': 'No CA profile found for this user.', 'has_ca_profile': False},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response(CAProfileSerializer(profile).data, status=status.HTTP_200_OK)

    def post(self, request):
        if not (getattr(request.user, 'is_staff', False) or getattr(request.user, 'is_superuser', False)):
            return Response(
                {'detail': 'CA profiles can only be created or assigned by a platform administrator.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        return self._upsert_profile(request, is_create=True)

    def patch(self, request):
        return self._upsert_profile(request, is_create=False)

    def _upsert_profile(self, request, is_create: bool):
        existing = CAStatusService.get_profile(request.user)
        if is_create and existing:
            return Response(
                {'detail': 'CA profile already exists. Use PATCH to update.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not is_create and not existing:
            return Response(
                {'detail': 'CA profile not found. Use POST to create.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        evidence_file = request.FILES.get('evidence_file')
        data = request.data.dict() if hasattr(request.data, 'dict') else dict(request.data)
        try:
            profile = CAVerificationService.submit_application(
                request.user,
                data,
                evidence_file=evidence_file,
            )
        except ValidationError as exc:
            detail = exc.message_dict if hasattr(exc, 'message_dict') else exc.messages
            return Response({'detail': detail}, status=status.HTTP_400_BAD_REQUEST)
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)

        return Response(
            CAProfileSerializer(profile).data,
            status=status.HTTP_201_CREATED if is_create else status.HTTP_200_OK,
        )


class CAProfileEvidenceDownloadAPIView(APIView):
    """Authenticated download of the user's own submitted verification evidence."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        profile = CAStatusService.get_profile(request.user)
        if not profile or not profile.evidence_file:
            raise Http404('No verification evidence file found.')
        return FileResponse(profile.evidence_file.open('rb'), as_attachment=False)


class AdminCAProvisionAPIView(APIView):
    """
    Platform Admin-only endpoint to create/assign a CA Profile to an email address
    and send a login + password-reset email to that account.
    """

    permission_classes = [IsAuthenticated, IsPlatformCAReviewer]

    def get(self, request):
        profiles = CAProfile.objects.select_related('user', 'verified_by').order_by('-created_at')[:100]
        return Response(CAProfileSerializer(profiles, many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        import hashlib
        from django.conf import settings
        from django.contrib.auth.tokens import default_token_generator
        from django.db import transaction
        from django.utils import timezone
        from django.utils.encoding import force_bytes
        from django.utils.http import urlsafe_base64_encode
        from apps.accounts.models import User
        from apps.notifications.email_service import EmailService

        email = str(request.data.get('email') or '').strip().lower()
        if not email or '@' not in email:
            return Response({'detail': 'A valid email address is required.'}, status=status.HTTP_400_BAD_REQUEST)

        icai_number = str(request.data.get('icai_membership_number') or '').strip()
        if not icai_number.isdigit() or len(icai_number) != 6:
            return Response(
                {'detail': 'ICAI Membership Number must be a valid 6-digit number.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        professional_name = str(request.data.get('professional_name') or '').strip()
        membership_category = str(request.data.get('membership_category') or 'ACA').strip().upper()
        if membership_category not in ('ACA', 'FCA'):
            membership_category = 'ACA'
        cop_status = str(request.data.get('cop_status') or 'ACTIVE').strip().upper()
        if cop_status not in ('NONE', 'ACTIVE', 'EXPIRED'):
            cop_status = 'ACTIVE'
        cop_number = str(request.data.get('cop_number') or '').strip()

        with transaction.atomic():
            user = User.objects.filter(email__iexact=email).first()
            user_created = False
            if not user:
                user_created = True
                display_name = professional_name or email.split('@')[0]
                name_parts = display_name.split(None, 1)
                first_name = name_parts[0][:150]
                last_name = name_parts[1][:150] if len(name_parts) > 1 else ''
                user = User(
                    email=email,
                    first_name=first_name,
                    last_name=last_name,
                    role='CA',
                    email_verified=True,
                    is_active=True,
                )
                user.set_unusable_password()
                user.save()

            if not professional_name:
                full = f"{user.first_name} {user.last_name}".strip()
                professional_name = full or email.split('@')[0]

            conflict = CAProfile.objects.filter(icai_membership_number=icai_number).exclude(user=user).exists()
            if conflict:
                return Response(
                    {'detail': f'ICAI Membership Number {icai_number} is already assigned to another CA profile.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            now = timezone.now()
            profile = CAProfile.objects.filter(user=user).first()
            prev_status = profile.verification_status if profile else ''
            if profile:
                profile.professional_name = professional_name
                profile.icai_membership_number = icai_number
                profile.membership_category = membership_category
                profile.cop_status = cop_status
                profile.cop_number = cop_number
                profile.contact_email = email
                profile.verification_status = 'VERIFIED'
                profile.verification_method = 'MANUAL_EVIDENCE_REVIEW'
                profile.verification_date = now
                profile.verified_by = request.user
                profile.last_verification_check = now
                profile.rejection_reason = ''
                profile.suspension_reason = ''
                profile.save()
            else:
                profile = CAProfile.objects.create(
                    user=user,
                    professional_name=professional_name,
                    icai_membership_number=icai_number,
                    membership_category=membership_category,
                    cop_status=cop_status,
                    cop_number=cop_number,
                    contact_email=email,
                    verification_status='VERIFIED',
                    verification_method='MANUAL_EVIDENCE_REVIEW',
                    verification_date=now,
                    verified_by=request.user,
                    last_verification_check=now,
                )

            CAVerificationRecord.objects.create(
                ca_profile=profile,
                ca_user=user,
                action='APPROVED',
                previous_status=prev_status,
                new_status='VERIFIED',
                verification_method='MANUAL_EVIDENCE_REVIEW',
                reviewer=request.user,
                reason='Provisioned and verified by platform administrator.',
            )
            CAActivityLog.objects.create(
                actor=request.user,
                target_ca_profile=profile,
                action='ADMIN_PROVISIONED',
                status_before=prev_status,
                status_after='VERIFIED',
                reason='Platform administrator created/assigned CA profile.',
                metadata={'email': email, 'user_created': user_created},
            )

        # Dispatch login & password-reset link to the provisioned CA's email
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        token = default_token_generator.make_token(user)
        frontend_url = getattr(settings, 'FRONTEND_URL', 'https://srilekh.com').rstrip('/')
        reset_url = f"{frontend_url}/reset-password?uid={uid}&token={token}"
        login_url = f"{frontend_url}/login"
        idem_key = hashlib.sha256(f"ca-provision:{user.pk}:{int(now.timestamp())}".encode('utf-8')).hexdigest()[:32]

        email_sent = False
        email_error = None
        try:
            email_sent, _, email_error = EmailService.send_ca_provisioned_email(
                to_email=user.email,
                reset_url=reset_url,
                login_url=login_url,
                professional_name=profile.professional_name,
                idempotency_key=idem_key,
            )
        except Exception as exc:
            email_error = str(exc)

        return Response(
            {
                'success': True,
                'user_created': user_created,
                'email_sent': bool(email_sent),
                'email_error': email_error,
                'email': user.email,
                'profile': CAProfileSerializer(profile).data,
            },
            status=status.HTTP_201_CREATED if user_created else status.HTTP_200_OK,
        )


class CAVerificationHistoryAPIView(APIView):
    """List the authenticated user's own immutable CA verification history."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        profile = CAStatusService.get_profile(request.user)
        if not profile:
            return Response([], status=status.HTTP_200_OK)
        records = CAVerificationRecord.objects.filter(ca_profile=profile).select_related('reviewer')
        return Response(CAVerificationRecordSerializer(records, many=True).data, status=status.HTTP_200_OK)


class AdminCAVerificationListAPIView(APIView):
    """Platform-reviewer-only list of CA verification applications."""

    permission_classes = [IsAuthenticated, IsPlatformCAReviewer]

    def get(self, request):
        status_filter = request.query_params.get('status')
        qs = CAProfile.objects.select_related('user').order_by('-updated_at')
        if status_filter:
            qs = qs.filter(verification_status=status_filter)
        return Response(CAProfileSerializer(qs, many=True).data, status=status.HTTP_200_OK)


class AdminCAVerificationReviewAPIView(APIView):
    """Platform-reviewer-only endpoint to approve, reject, suspend, reinstate, or request info."""

    permission_classes = [IsAuthenticated, IsPlatformCAReviewer]

    def post(self, request, profile_id):
        decision = request.data.get('decision')
        reason = request.data.get('reason', '')
        reverification_days = request.data.get('reverification_days', 365)
        try:
            reverification_days = int(reverification_days)
        except (TypeError, ValueError):
            return Response({'detail': 'reverification_days must be an integer.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            profile = CAVerificationService.review_application(
                reviewer=request.user,
                profile_id=profile_id,
                decision=decision,
                reason=reason,
                reverification_days=reverification_days,
            )
        except ValidationError as exc:
            detail = exc.message_dict if hasattr(exc, 'message_dict') else exc.messages
            return Response({'detail': detail}, status=status.HTTP_400_BAD_REQUEST)
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except CAProfile.DoesNotExist:
            return Response({'detail': 'CA profile not found.'}, status=status.HTTP_404_NOT_FOUND)

        return Response(CAProfileSerializer(profile).data, status=status.HTTP_200_OK)


class AdminCAVerificationEvidenceDownloadAPIView(APIView):
    """Platform-reviewer-only authenticated download of applicant evidence."""

    permission_classes = [IsAuthenticated, IsPlatformCAReviewer]

    def get(self, request, profile_id):
        profile = get_object_or_404(CAProfile, id=profile_id)
        if not profile.evidence_file:
            raise Http404('No verification evidence file found.')
        return FileResponse(profile.evidence_file.open('rb'), as_attachment=False)


class CAPracticeListCreateAPIView(APIView):
    """List practices where the verified CA is an active member, or create a new practice."""

    permission_classes = [IsAuthenticated, IsVerifiedCA]

    def get(self, request):
        memberships = CAStatusService.get_active_memberships(request.user).select_related('practice', 'practice__owner')
        practices = [m.practice for m in memberships]
        return Response(
            CAPracticeSerializer(practices, many=True, context={'request': request}).data,
            status=status.HTTP_200_OK,
        )

    def post(self, request):
        try:
            practice = CAPracticeService.create_practice(request.user, request.data)
        except ValidationError as exc:
            detail = exc.message_dict if hasattr(exc, 'message_dict') else exc.messages
            return Response({'detail': detail}, status=status.HTTP_400_BAD_REQUEST)
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        return Response(
            CAPracticeSerializer(practice, context={'request': request}).data,
            status=status.HTTP_201_CREATED,
        )


class CAPracticeDetailAPIView(APIView):
    """Retrieve or update a CA Practice (active members can read; owner/admin can update)."""

    permission_classes = [IsAuthenticated, IsVerifiedCA]

    def get(self, request, practice_id):
        practice = get_object_or_404(CAPractice, id=practice_id)
        if not IsActivePracticeMember().has_object_permission(request, self, practice):
            return Response({'detail': IsActivePracticeMember.message}, status=status.HTTP_403_FORBIDDEN)
        return Response(
            CAPracticeSerializer(practice, context={'request': request}).data,
            status=status.HTTP_200_OK,
        )

    def patch(self, request, practice_id):
        practice = get_object_or_404(CAPractice, id=practice_id)
        if not IsPracticeAdminOrOwner().has_object_permission(request, self, practice):
            return Response({'detail': IsPracticeAdminOrOwner.message}, status=status.HTTP_403_FORBIDDEN)

        allowed_fields = {
            'name',
            'firm_registration_number',
            'contact_email',
            'contact_phone',
            'address',
            'city',
            'state',
            'timezone',
            'default_settings',
        }
        updated_fields = []
        for field in allowed_fields:
            if field in request.data:
                setattr(practice, field, request.data[field])
                updated_fields.append(field)

        if updated_fields:
            practice.save()
            CAActivityLog.objects.create(
                actor=request.user,
                practice=practice,
                target_ca_profile=CAStatusService.get_profile(request.user),
                action='PRACTICE_UPDATED',
                metadata={'updated_fields': updated_fields},
            )
        return Response(
            CAPracticeSerializer(practice, context={'request': request}).data,
            status=status.HTTP_200_OK,
        )


class CAPracticeArchiveAPIView(APIView):
    """Archive a CA Practice (Practice Owner only)."""

    permission_classes = [IsAuthenticated, IsVerifiedCA]

    def post(self, request, practice_id):
        practice = get_object_or_404(CAPractice, id=practice_id)
        try:
            practice = CAPracticeService.archive_practice(request.user, practice)
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except ValidationError as exc:
            detail = exc.message_dict if hasattr(exc, 'message_dict') else exc.messages
            return Response({'detail': detail}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            CAPracticeSerializer(practice, context={'request': request}).data,
            status=status.HTTP_200_OK,
        )


class CAPracticeMembersAPIView(APIView):
    """List practice memberships or invite a verified CA member (Practice Owner/Admin only for POST)."""

    permission_classes = [IsAuthenticated, IsVerifiedCA]

    def get(self, request, practice_id):
        practice = get_object_or_404(CAPractice, id=practice_id)
        if not IsActivePracticeMember().has_object_permission(request, self, practice):
            return Response({'detail': IsActivePracticeMember.message}, status=status.HTTP_403_FORBIDDEN)
        memberships = (
            CAPracticeMembership.objects.filter(practice=practice)
            .select_related('user', 'ca_profile', 'practice', 'invited_by')
            .order_by('-invited_at')
        )
        return Response(CAPracticeMembershipSerializer(memberships, many=True).data, status=status.HTTP_200_OK)

    def post(self, request, practice_id):
        practice = get_object_or_404(CAPractice, id=practice_id)
        if not IsPracticeAdminOrOwner().has_object_permission(request, self, practice):
            return Response({'detail': IsPracticeAdminOrOwner.message}, status=status.HTTP_403_FORBIDDEN)
        email = request.data.get('email', '')
        role = request.data.get('role', 'CA_MEMBER')
        try:
            membership = CAMembershipService.invite_member(request.user, practice, email=email, role=role)
        except ValidationError as exc:
            detail = exc.message_dict if hasattr(exc, 'message_dict') else exc.messages
            return Response({'detail': detail}, status=status.HTTP_400_BAD_REQUEST)
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        return Response(CAPracticeMembershipSerializer(membership).data, status=status.HTTP_201_CREATED)


class CAPracticeMemberDetailAPIView(APIView):
    """Remove a member from a practice (Practice Owner/Admin only)."""

    permission_classes = [IsAuthenticated, IsVerifiedCA]

    def delete(self, request, practice_id, membership_id):
        practice = get_object_or_404(CAPractice, id=practice_id)
        if not IsPracticeAdminOrOwner().has_object_permission(request, self, practice):
            return Response({'detail': IsPracticeAdminOrOwner.message}, status=status.HTTP_403_FORBIDDEN)
        reason = request.data.get('reason', '') if isinstance(request.data, dict) else ''
        try:
            membership = CAMembershipService.remove_member(request.user, practice, membership_id, reason=reason)
        except CAPracticeMembership.DoesNotExist:
            return Response({'detail': 'Membership not found.'}, status=status.HTTP_404_NOT_FOUND)
        except ValidationError as exc:
            detail = exc.message_dict if hasattr(exc, 'message_dict') else exc.messages
            return Response({'detail': detail}, status=status.HTTP_400_BAD_REQUEST)
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        return Response(CAPracticeMembershipSerializer(membership).data, status=status.HTTP_200_OK)


class CAInvitationListAPIView(APIView):
    """List pending practice invitations for the authenticated user."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        invitations = (
            CAPracticeMembership.objects.filter(user=request.user, status='INVITED')
            .select_related('practice', 'ca_profile', 'invited_by', 'user')
            .order_by('-invited_at')
        )
        return Response(CAPracticeMembershipSerializer(invitations, many=True).data, status=status.HTTP_200_OK)


class CAInvitationRespondAPIView(APIView):
    """Accept or reject a pending practice invitation (replay-safe)."""

    permission_classes = [IsAuthenticated]

    def post(self, request, invitation_id):
        accept = request.data.get('accept')
        if not isinstance(accept, bool):
            return Response({'detail': 'Field "accept" (boolean) is required.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            membership = CAMembershipService.respond_to_invitation(request.user, invitation_id, accept=accept)
        except CAPracticeMembership.DoesNotExist:
            return Response({'detail': 'Invitation not found.'}, status=status.HTTP_404_NOT_FOUND)
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except ValidationError as exc:
            detail = exc.message_dict if hasattr(exc, 'message_dict') else exc.messages
            return Response({'detail': detail}, status=status.HTTP_400_BAD_REQUEST)
        return Response(CAPracticeMembershipSerializer(membership).data, status=status.HTTP_200_OK)


class CAWorkspacePreferenceAPIView(APIView):
    """Retrieve or update CA workspace preferences for the verified CA user."""

    permission_classes = [IsAuthenticated, IsVerifiedCA]

    def get(self, request):
        pref, _ = CAWorkspacePreference.objects.get_or_create(user=request.user)
        return Response(CAWorkspacePreferenceSerializer(pref).data, status=status.HTTP_200_OK)

    def patch(self, request):
        pref, _ = CAWorkspacePreference.objects.get_or_create(user=request.user)
        default_practice_id = request.data.get('default_practice')
        if default_practice_id:
            practice = get_object_or_404(CAPractice, id=default_practice_id)
            if not CAStatusService.is_active_practice_member(request.user, practice):
                return Response(
                    {'detail': 'Default practice must be an active practice you belong to.'},
                    status=status.HTTP_403_FORBIDDEN,
                )
        serializer = CAWorkspacePreferenceSerializer(pref, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)


class CAActivityLogListAPIView(APIView):
    """List immutable CA activity logs for the current user or a specified practice they belong to."""

    permission_classes = [IsAuthenticated, IsVerifiedCA]

    def get(self, request):
        practice_id = request.query_params.get('practice_id')
        if practice_id:
            practice = get_object_or_404(CAPractice, id=practice_id)
            if not IsActivePracticeMember().has_object_permission(request, self, practice):
                return Response({'detail': IsActivePracticeMember.message}, status=status.HTTP_403_FORBIDDEN)
            logs = CAActivityLog.objects.filter(practice=practice).select_related('actor')[:50]
        else:
            profile = CAStatusService.get_profile(request.user)
            logs = CAActivityLog.objects.filter(target_ca_profile=profile).select_related('actor')[:50]
        return Response(CAActivityLogSerializer(logs, many=True).data, status=status.HTTP_200_OK)
