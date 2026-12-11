from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import user_has_company_roles
from apps.ca_practice.engagement_models import (
    CAClientEngagement,
    CAEngagementAuditLog,
    CAEngagementMemberAssignment,
)
from apps.ca_practice.engagement_serializers import (
    CAClientEngagementSerializer,
    CAEngagementAuditLogSerializer,
    CAEngagementMemberAssignmentSerializer,
    CAEngagementScopeSerializer,
)
from apps.ca_practice.engagement_services import (
    CADelegatedAccessService,
    CAEngagementLifecycleService,
)
from apps.ca_practice.models import CAPractice
from apps.ca_practice.permissions import IsVerifiedCA
from apps.ca_practice.services import CAStatusService
from apps.companies.models import UserCompany


def _get_client_ip(request):
    xff = request.META.get('HTTP_X_FORWARDED_FOR')
    if xff:
        return xff.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR')


class CAClientPortfolioAPIView(APIView):
    """
    Paginated, searchable, filterable My Clients portfolio for the logged-in verified CA.
    Returns ONLY active, authorized engagements where the CA is individually assigned.
    """

    permission_classes = [IsAuthenticated, IsVerifiedCA]

    def get(self, request):
        qs = CADelegatedAccessService.get_authorized_engagements_queryset(request.user)

        search = (request.query_params.get('search') or '').strip()
        if search:
            qs = qs.filter(
                Q(company__name__icontains=search)
                | Q(prospective_client_name__icontains=search)
                | Q(engagement_code__icontains=search)
                | Q(company__gstin__icontains=search)
            )

        entity_type = (request.query_params.get('entity_type') or '').strip()
        if entity_type:
            qs = qs.filter(client_entity_type=entity_type)

        practice_id = (request.query_params.get('practice_id') or '').strip()
        if practice_id:
            qs = qs.filter(practice_id=practice_id)

        try:
            page = max(1, int(request.query_params.get('page', 1)))
            page_size = min(100, max(1, int(request.query_params.get('page_size', 20))))
        except (TypeError, ValueError):
            page, page_size = 1, 20

        total = qs.count()
        start = (page - 1) * page_size
        items = qs.order_by('company__name', '-updated_at')[start : start + page_size]

        return Response(
            {
                'count': total,
                'page': page,
                'page_size': page_size,
                'results': CAClientEngagementSerializer(items, many=True).data,
            },
            status=status.HTTP_200_OK,
        )


class CAEngagementListCreateAPIView(APIView):
    """List practice engagements for the verified CA or initiate a new engagement request."""

    permission_classes = [IsAuthenticated, IsVerifiedCA]

    def get(self, request):
        practice_ids = CAStatusService.get_active_memberships(request.user).values_list('practice_id', flat=True)
        qs = (
            CAClientEngagement.objects.filter(practice_id__in=practice_ids)
            .select_related('practice', 'company', 'scope')
            .order_by('-updated_at')
        )
        status_filter = request.query_params.get('status')
        if status_filter:
            qs = qs.filter(status=status_filter)
        return Response(CAClientEngagementSerializer(qs, many=True).data, status=status.HTTP_200_OK)

    def post(self, request):
        practice_id = request.data.get('practice_id')
        if not practice_id:
            return Response({'detail': 'practice_id is required.'}, status=status.HTTP_400_BAD_REQUEST)
        practice = get_object_or_404(CAPractice, id=practice_id)
        try:
            result = CAEngagementLifecycleService.request_engagement(
                request.user,
                practice,
                request.data,
                ip_address=_get_client_ip(request),
            )
        except ValidationError as exc:
            detail = exc.message_dict if hasattr(exc, 'message_dict') else exc.messages
            return Response({'detail': detail}, status=status.HTTP_400_BAD_REQUEST)
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)

        payload = CAClientEngagementSerializer(result['engagement']).data
        payload['invitation_token'] = result['raw_token']
        return Response(payload, status=status.HTTP_201_CREATED)


class CAEngagementDetailAPIView(APIView):
    """View engagement metadata, scope, assignments, and audit log (for active practice members)."""

    permission_classes = [IsAuthenticated, IsVerifiedCA]

    def get(self, request, engagement_id):
        engagement = get_object_or_404(
            CAClientEngagement.objects.select_related('practice', 'company', 'scope'),
            id=engagement_id,
        )
        if not CAStatusService.is_active_practice_member(request.user, engagement.practice):
            return Response({'detail': 'Not an active member of this practice.'}, status=status.HTTP_403_FORBIDDEN)

        data = CAClientEngagementSerializer(engagement).data
        data['audit_logs'] = CAEngagementAuditLogSerializer(
            CAEngagementAuditLog.objects.filter(engagement=engagement).select_related('actor')[:30],
            many=True,
        ).data
        return Response(data, status=status.HTTP_200_OK)


class CAEngagementAssignmentAPIView(APIView):
    """Practice Owner/Admin requests assignment of a verified practice CA to an engagement."""

    permission_classes = [IsAuthenticated, IsVerifiedCA]

    def post(self, request, engagement_id):
        target_user_id = request.data.get('user_id')
        if not target_user_id:
            return Response({'detail': 'user_id is required.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            assignment = CAEngagementLifecycleService.request_member_assignment(
                request.user,
                engagement_id,
                target_user_id,
                is_lead_ca=bool(request.data.get('is_lead_ca', False)),
                valid_to=request.data.get('valid_to'),
                ip_address=_get_client_ip(request),
            )
        except (ValidationError, ValueError) as exc:
            detail = exc.message_dict if hasattr(exc, 'message_dict') else getattr(exc, 'messages', str(exc))
            return Response({'detail': detail}, status=status.HTTP_400_BAD_REQUEST)
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except Exception:
            return Response({'detail': 'Target user or engagement not found.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(CAEngagementMemberAssignmentSerializer(assignment).data, status=status.HTTP_201_CREATED)


class CAEngagementAssignmentDeleteAPIView(APIView):
    """Revoke an individual CA assignment (Practice Owner/Admin or Company Owner/Admin)."""

    permission_classes = [IsAuthenticated]

    def delete(self, request, engagement_id, assignment_id):
        reason = request.data.get('reason', '') if isinstance(request.data, dict) else ''
        try:
            assignment = CAEngagementLifecycleService.revoke_member_assignment(
                request.user,
                engagement_id,
                assignment_id,
                reason=reason,
                ip_address=_get_client_ip(request),
            )
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except (CAClientEngagement.DoesNotExist, CAEngagementMemberAssignment.DoesNotExist):
            return Response({'detail': 'Assignment not found.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(CAEngagementMemberAssignmentSerializer(assignment).data, status=status.HTTP_200_OK)


# --- Business Owner / Admin Governance Endpoints ---


class OwnerCAEngagementListAPIView(APIView):
    """List incoming & active CA engagements for companies owned/administered by request.user."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        owned_company_ids = UserCompany.objects.filter(
            user=request.user,
            role__in=['OWNER', 'ADMIN'],
        ).values_list('company_id', flat=True)
        qs = (
            CAClientEngagement.objects.filter(company_id__in=owned_company_ids)
            .select_related('practice', 'company', 'scope')
            .order_by('-updated_at')
        )
        return Response(CAClientEngagementSerializer(qs, many=True).data, status=status.HTTP_200_OK)


class OwnerCAEngagementRespondAPIView(APIView):
    """Company Owner/Admin explicitly accepts or rejects a CA engagement request."""

    permission_classes = [IsAuthenticated]

    def post(self, request, engagement_id):
        accept = request.data.get('accept')
        if not isinstance(accept, bool):
            return Response({'detail': 'Field "accept" (boolean) is required.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            engagement = CAEngagementLifecycleService.respond_to_engagement(
                request.user,
                engagement_id,
                accept=accept,
                scope_overrides=request.data.get('scope_overrides'),
                reason=request.data.get('reason', ''),
                raw_token=request.data.get('token'),
                ip_address=_get_client_ip(request),
            )
        except CAClientEngagement.DoesNotExist:
            return Response({'detail': 'Engagement not found.'}, status=status.HTTP_404_NOT_FOUND)
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except ValidationError as exc:
            detail = exc.message_dict if hasattr(exc, 'message_dict') else exc.messages
            return Response({'detail': detail}, status=status.HTTP_400_BAD_REQUEST)
        return Response(CAClientEngagementSerializer(engagement).data, status=status.HTTP_200_OK)


class OwnerCAEngagementScopeAPIView(APIView):
    """Company Owner/Admin modifies the approved scope of an active CA engagement."""

    permission_classes = [IsAuthenticated]

    def patch(self, request, engagement_id):
        try:
            scope = CAEngagementLifecycleService.update_scope(
                request.user,
                engagement_id,
                request.data,
                ip_address=_get_client_ip(request),
            )
        except CAClientEngagement.DoesNotExist:
            return Response({'detail': 'Engagement not found.'}, status=status.HTTP_404_NOT_FOUND)
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except ValidationError as exc:
            detail = exc.message_dict if hasattr(exc, 'message_dict') else exc.messages
            return Response({'detail': detail}, status=status.HTTP_400_BAD_REQUEST)
        return Response(CAEngagementScopeSerializer(scope).data, status=status.HTTP_200_OK)


class OwnerCAEngagementStatusAPIView(APIView):
    """Company Owner/Admin suspends, reactivates, or revokes a CA engagement."""

    permission_classes = [IsAuthenticated]

    def post(self, request, engagement_id):
        new_status = request.data.get('status')
        reason = request.data.get('reason', '')
        try:
            engagement = CAEngagementLifecycleService.change_engagement_status(
                request.user,
                engagement_id,
                new_status=new_status,
                reason=reason,
                ip_address=_get_client_ip(request),
            )
        except CAClientEngagement.DoesNotExist:
            return Response({'detail': 'Engagement not found.'}, status=status.HTTP_404_NOT_FOUND)
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except ValidationError as exc:
            detail = exc.message_dict if hasattr(exc, 'message_dict') else exc.messages
            return Response({'detail': detail}, status=status.HTTP_400_BAD_REQUEST)
        return Response(CAClientEngagementSerializer(engagement).data, status=status.HTTP_200_OK)


class OwnerCAEngagementAssignmentRespondAPIView(APIView):
    """Company Owner/Admin approves or rejects an individual CA member assignment."""

    permission_classes = [IsAuthenticated]

    def post(self, request, engagement_id, assignment_id):
        approve = request.data.get('approve')
        if not isinstance(approve, bool):
            return Response({'detail': 'Field "approve" (boolean) is required.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            assignment = CAEngagementLifecycleService.approve_or_reject_member_assignment(
                request.user,
                engagement_id,
                assignment_id,
                approve=approve,
                ip_address=_get_client_ip(request),
            )
        except (CAClientEngagement.DoesNotExist, CAEngagementMemberAssignment.DoesNotExist):
            return Response({'detail': 'Assignment not found.'}, status=status.HTTP_404_NOT_FOUND)
        except PermissionDenied as exc:
            return Response({'detail': str(exc)}, status=status.HTTP_403_FORBIDDEN)
        except ValidationError as exc:
            detail = exc.message_dict if hasattr(exc, 'message_dict') else exc.messages
            return Response({'detail': detail}, status=status.HTTP_400_BAD_REQUEST)
        return Response(CAEngagementMemberAssignmentSerializer(assignment).data, status=status.HTTP_200_OK)
