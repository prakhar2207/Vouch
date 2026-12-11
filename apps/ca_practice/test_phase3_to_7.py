import time
from datetime import date
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.db import connection
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounting.models import Voucher
from apps.ca_practice.compliance_models import ComplianceObligation
from apps.ca_practice.engagement_models import (
    CAClientEngagement,
    CAEngagementMemberAssignment,
    CAEngagementScope,
)
from apps.ca_practice.models import CAPractice, CAPracticeMembership, CAProfile
from apps.ca_practice.workflow_services import CANotificationService
from apps.companies.models import Company, UserCompany
from apps.notifications.models import Notification

User = get_user_model()


class CAPhase3To7CertificationTestSuite(TestCase):
    """Comprehensive tests for Phases 3, 4, 5, 6, 6B, and 7 (Security & Performance)."""

    def setUp(self):
        self.client = APIClient()
        self.reviewer = User.objects.create_user(email='rev3@srilekh.com', password='StrongPassword123!', is_staff=True)
        self.superuser = User.objects.create_user(email='super3@srilekh.com', password='StrongPassword123!', is_superuser=True, is_staff=True)
        self.ca_user = User.objects.create_user(email='ca.cert@firm.in', password='StrongPassword123!')
        self.ca_no_cop = User.objects.create_user(email='ca.nocop@firm.in', password='StrongPassword123!')
        self.owner = User.objects.create_user(email='owner3@client.in', password='StrongPassword123!')
        self.accountant = User.objects.create_user(email='acct3@client.in', password='StrongPassword123!')
        self.legacy_ca_role_user = User.objects.create_user(email='legacy.ca@client.in', password='StrongPassword123!')

        self.profile_ca = self._verify_ca(self.ca_user, '112233', 'CA Certified', cop_status='ACTIVE')
        self.profile_no_cop = self._verify_ca(self.ca_no_cop, '445566', 'CA NoCoP', cop_status='NOT_HELD')

        self.practice = CAPractice.objects.create(
            name='Cert CA & Co', practice_code='PRAC-CERT', practice_type='CA_FIRM', owner=self.ca_user, status='ACTIVE'
        )
        self.m_ca = CAPracticeMembership.objects.create(
            practice=self.practice, user=self.ca_user, ca_profile=self.profile_ca, role='PRACTICE_OWNER', status='ACTIVE'
        )
        self.m_no_cop = CAPracticeMembership.objects.create(
            practice=self.practice, user=self.ca_no_cop, ca_profile=self.profile_no_cop, role='CA_MEMBER', status='ACTIVE'
        )

        self.company = Company.objects.create(
            name='Cert Client Pvt Ltd',
            gstin='09ABCDE1234F1Z5',
            pan='ABCDE1234F',
            state_code='09',
        )
        UserCompany.objects.create(company=self.company, user=self.owner, role='OWNER')
        UserCompany.objects.create(company=self.company, user=self.accountant, role='ACCOUNTANT')
        UserCompany.objects.create(company=self.company, user=self.legacy_ca_role_user, role='CA')

        self.voucher = Voucher.objects.create(
            company=self.company,
            voucher_number='SAL-CERT-001',
            voucher_type='SALES',
            voucher_date='2026-06-15',
            total_amount=Decimal('15000000.00'),
            status='POSTED',
            created_by=self.owner,
        )

        self.engagement = CAClientEngagement.objects.create(
            practice=self.practice,
            initiating_ca=self.ca_user,
            company=self.company,
            status='ACTIVE',
        )
        CAEngagementScope.objects.create(
            engagement=self.engagement,
            can_view_accounting=True,
            can_view_gst=True,
            can_view_documents=True,
        )
        CAEngagementMemberAssignment.objects.create(
            engagement=self.engagement,
            practice_membership=self.m_ca,
            user=self.ca_user,
            ca_profile=self.profile_ca,
            status='ACTIVE',
            is_lead_ca=True,
        )

    def _verify_ca(self, user, icai_num, name, cop_status='ACTIVE'):
        profile = CAProfile.objects.create(
            user=user, professional_name=name, icai_membership_number=icai_num, cop_status=cop_status
        )
        self.client.force_authenticate(user=self.reviewer)
        self.client.post(
            f'/api/v1/ca/admin/verifications/{profile.id}/review/',
            {'decision': 'APPROVED', 'reason': 'Verified'},
            format='json',
        )
        profile.refresh_from_db()
        return profile

    def test_1_restricted_tax_workspace_blocks_owner_accountant_legacy_ca_and_superuser(self):
        for blocked_user in (self.owner, self.accountant, self.legacy_ca_role_user, self.superuser):
            self.client.force_authenticate(user=blocked_user)
            resp = self.client.post(
                '/api/v1/ca/tax/workspaces/',
                {'engagement_id': str(self.engagement.id), 'tax_year': '2026-27'},
                format='json',
            )
            self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN, f"User {blocked_user.email} must be blocked!")

    def test_2_form26_vs_legacy_3cd_versioning_adjustments_and_taxpayer_acceptance(self):
        self.client.force_authenticate(user=self.ca_user)
        # 2026-27 -> Form 26 (ITA 2025)
        ws_26 = self.client.post(
            '/api/v1/ca/tax/workspaces/',
            {'engagement_id': str(self.engagement.id), 'financial_year': '2026-27', 'tax_year': '2026-27'},
            format='json',
        )
        self.assertEqual(ws_26.status_code, status.HTTP_201_CREATED)
        self.assertEqual(ws_26.data['form_code'], 'FORM_26')
        self.assertEqual(ws_26.data['legal_regime'], 'ITA_2025')
        ws_id = ws_26.data['id']

        # 2025-26 -> Legacy 3CB/3CD (ITA 1961)
        ws_3cd = self.client.post(
            '/api/v1/ca/tax/workspaces/',
            {'engagement_id': str(self.engagement.id), 'financial_year': '2025-26', 'tax_year': '2025-26'},
            format='json',
        )
        self.assertEqual(ws_3cd.data['form_code'], 'FORM_3CB_3CD')
        self.assertEqual(ws_3cd.data['legal_regime'], 'ITA_1961')

        # Add tax adjustment -> original voucher untouched
        adj = self.client.post(
            f'/api/v1/ca/tax/workspaces/{ws_id}/adjustments/',
            {
                'clause_code': '43B',
                'description': 'Unpaid MSME payable',
                'original_value': '0.00',
                'adjustment_amount': '50000.00',
                'legal_basis': 'Section 43B(h)',
                'reason': 'Beyond 45 days',
            },
            format='json',
        )
        self.assertEqual(adj.status_code, status.HTTP_201_CREATED)
        self.voucher.refresh_from_db()
        self.assertEqual(self.voucher.total_amount, Decimal('15000000.00'))

        # Invalid UDIN format rejected
        bad_fin = self.client.post(
            f'/api/v1/ca/tax/workspaces/{ws_id}/finalize/',
            {'udin': 'INVALID'},
            format='json',
        )
        self.assertEqual(bad_fin.status_code, status.HTTP_400_BAD_REQUEST)

        # Valid finalize -> AWAITING_TAXPAYER_ACTION
        ok_fin = self.client.post(
            f'/api/v1/ca/tax/workspaces/{ws_id}/finalize/',
            {'udin': '26112233ABCDEF1234'.replace('ABCDEF', '123456')},
            format='json',
        )
        self.assertEqual(ok_fin.status_code, status.HTTP_200_OK)
        self.assertEqual(ok_fin.data['status'], 'AWAITING_TAXPAYER_ACTION')

        # Owner cannot edit CA workpaper, but can record separate taxpayer acceptance
        self.client.force_authenticate(user=self.owner)
        self.assertEqual(
            self.client.patch(f'/api/v1/ca/tax/workspaces/{ws_id}/', {'schedule_data': {}}, format='json').status_code,
            status.HTTP_403_FORBIDDEN,
        )
        acc = self.client.post(
            f'/api/v1/ca/owner/tax-workspaces/{ws_id}/action/',
            {'decision': 'ACCEPTED', 'comment': 'Reviewed and accepted'},
            format='json',
        )
        self.assertEqual(acc.status_code, status.HTTP_200_OK)
        self.assertEqual(acc.data['status'], 'TAXPAYER_ACCEPTED')

    def test_3_compliance_engine_extensions_and_multi_condition_audit_applicability(self):
        self.client.force_authenticate(user=self.ca_user)
        gen = self.client.post(
            '/api/v1/ca/compliance/obligations/',
            {'engagement_id': str(self.engagement.id), 'financial_year': '2026-27', 'tax_year': '2026-27', 'period_month': '2026-04'},
            format='json',
        )
        self.assertEqual(gen.status_code, status.HTTP_201_CREATED)
        self.assertGreaterEqual(gen.data['generated_count'], 4)

        ob = ComplianceObligation.objects.filter(engagement=self.engagement, compliance_code='FORM_26_TAX_AUDIT').first()
        self.assertIsNotNone(ob)
        orig_due = ob.original_due_date

        # Extend deadline -> original_due_date preserved!
        ext = self.client.post(
            f'/api/v1/ca/compliance/obligations/{ob.id}/extend/',
            {
                'new_effective_due_date': '2027-10-31',
                'notification_reference': 'CBDT-CIRCULAR-2027-01',
                'official_source': 'https://www.incometax.gov.in/',
            },
            format='json',
        )
        self.assertEqual(ext.status_code, status.HTTP_201_CREATED)
        ob.refresh_from_db()
        self.assertEqual(ob.original_due_date, orig_due)
        self.assertEqual(ob.current_effective_due_date, date(2027, 10, 31))

        # Internal target date does not alter statutory dates
        self.client.patch(
            f'/api/v1/ca/compliance/obligations/{ob.id}/',
            {'internal_target_date': '2027-09-15'},
            format='json',
        )
        ob.refresh_from_db()
        self.assertEqual(ob.original_due_date, orig_due)
        self.assertEqual(ob.internal_target_date, date(2027, 9, 15))

    def test_4_document_requests_owner_upload_and_notification_deduplication(self):
        self.client.force_authenticate(user=self.ca_user)
        req = self.client.post(
            '/api/v1/ca/document-requests/',
            {'engagement_id': str(self.engagement.id), 'title': 'Bank Statement', 'category': 'BANK_STATEMENT'},
            format='json',
        )
        self.assertEqual(req.status_code, status.HTTP_201_CREATED)
        req_id = req.data['id']

        # Idempotent notification check
        CANotificationService.send_idempotent(
            user=self.owner,
            company=self.company,
            event_type='CA_DOCUMENT_REQUESTED',
            event_key=f'ca_doc_req:{req_id}',
            title='Duplicate',
            message='Duplicate',
        )
        self.assertEqual(Notification.objects.filter(user=self.owner, event_key=f'ca_doc_req:{req_id}').count(), 1)

        # Accountant can upload requested document without accessing tax workspace
        self.client.force_authenticate(user=self.accountant)
        up = self.client.post(
            f'/api/v1/ca/owner/document-requests/{req_id}/upload/',
            {'file': SimpleUploadedFile('bank.pdf', b'%PDF-1.4', content_type='application/pdf')},
            format='multipart',
        )
        self.assertEqual(up.status_code, status.HTTP_200_OK)
        self.assertEqual(up.data['status'], 'UPLOADED')

    def test_5_portfolio_and_dashboard_performance_100_clients(self):
        # Create 100 active client engagements
        for idx in range(100):
            comp = Company.objects.create(name=f'Perf Client {idx:03d}')
            eng = CAClientEngagement.objects.create(
                practice=self.practice,
                initiating_ca=self.ca_user,
                company=comp,
                status='ACTIVE',
            )
            CAEngagementScope.objects.create(engagement=eng)
            CAEngagementMemberAssignment.objects.create(
                engagement=eng,
                practice_membership=self.m_ca,
                user=self.ca_user,
                ca_profile=self.profile_ca,
                status='ACTIVE',
                is_lead_ca=True,
            )

        self.client.force_authenticate(user=self.ca_user)
        t0 = time.perf_counter()
        with CaptureQueriesContext(connection) as ctx:
            port = self.client.get('/api/v1/ca/clients/?page_size=20')
            dash = self.client.get('/api/v1/ca/dashboard/')
        elapsed_ms = (time.perf_counter() - t0) * 1000.0

        self.assertEqual(port.status_code, status.HTTP_200_OK)
        self.assertEqual(port.data['count'], 101)
        self.assertEqual(len(port.data['results']), 20)
        self.assertEqual(dash.status_code, status.HTTP_200_OK)
        self.assertEqual(dash.data['active_clients_count'], 101)
        # Ensure bounded query count (no 100+ N+1 queries)
        self.assertLess(len(ctx.captured_queries), 40)
        print(f"[PERF] 101 clients paginated portfolio + dashboard: {len(ctx.captured_queries)} queries in {elapsed_ms:.1f}ms")
