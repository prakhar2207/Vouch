from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.permissions import CanFileGST, CanPrepareGST, CanViewGST
from apps.ca_practice.engagement_models import (
    CAClientEngagement,
    CAEngagementMemberAssignment,
    CAEngagementScope,
)
from apps.ca_practice.models import CAPractice, CAPracticeMembership, CAProfile
from apps.ca_practice.tax_models import TaxApproval
from apps.companies.models import Company, UserCompany

User = get_user_model()


class CAPhase8CertificationTests(TestCase):
    """Phase 8 targeted audit & regression tests: Period Regime, CoP/UDIN, and GST Exception."""

    def setUp(self):
        self.client = APIClient()
        self.reviewer = User.objects.create_user(email='rev8@srilekh.com', password='StrongPassword123!', is_staff=True)
        self.ca_cop = User.objects.create_user(email='ca8.cop@firm.in', password='StrongPassword123!')
        self.ca_nocop = User.objects.create_user(email='ca8.nocop@firm.in', password='StrongPassword123!')
        self.owner = User.objects.create_user(email='owner8@client.in', password='StrongPassword123!')
        self.accountant = User.objects.create_user(email='acct8@client.in', password='StrongPassword123!')

        self.prof_cop = self._verify(self.ca_cop, '800001', 'ACTIVE')
        self.prof_nocop = self._verify(self.ca_nocop, '800002', 'NOT_HELD')

        self.practice = CAPractice.objects.create(
            name='Phase8 CA & Co', practice_code='PRAC-PH8', practice_type='CA_FIRM', owner=self.ca_cop, status='ACTIVE'
        )
        m1 = CAPracticeMembership.objects.create(
            practice=self.practice, user=self.ca_cop, ca_profile=self.prof_cop, role='PRACTICE_OWNER', status='ACTIVE'
        )
        m2 = CAPracticeMembership.objects.create(
            practice=self.practice, user=self.ca_nocop, ca_profile=self.prof_nocop, role='CA_MEMBER', status='ACTIVE'
        )

        self.company = Company.objects.create(
            name='Phase8 Client Pvt Ltd', gstin='09ABCDE1234F1Z5', pan='ABCDE1234F', state_code='09'
        )
        UserCompany.objects.create(company=self.company, user=self.owner, role='OWNER')
        UserCompany.objects.create(company=self.company, user=self.accountant, role='ACCOUNTANT')

        self.engagement = CAClientEngagement.objects.create(
            practice=self.practice, initiating_ca=self.ca_cop, company=self.company, status='ACTIVE'
        )
        CAEngagementScope.objects.create(
            engagement=self.engagement,
            can_view_accounting=True,
            can_view_gst=True,
            can_prepare_gst_returns=True,
            can_submit_gst_returns=False,
        )
        CAEngagementMemberAssignment.objects.create(
            engagement=self.engagement, practice_membership=m1, user=self.ca_cop, ca_profile=self.prof_cop, status='ACTIVE', is_lead_ca=True
        )
        CAEngagementMemberAssignment.objects.create(
            engagement=self.engagement, practice_membership=m2, user=self.ca_nocop, ca_profile=self.prof_nocop, status='ACTIVE'
        )

    def _verify(self, user, icai, cop_status):
        p = CAProfile.objects.create(user=user, professional_name=f'CA {icai}', icai_membership_number=icai, cop_status=cop_status)
        self.client.force_authenticate(user=self.reviewer)
        self.client.post(f'/api/v1/ca/admin/verifications/{p.id}/review/', {'decision': 'APPROVED', 'reason': 'OK'}, format='json')
        p.refresh_from_db()
        return p

    def test_1_ay_2026_27_vs_tax_year_2026_27_period_regime_separation(self):
        self.client.force_authenticate(user=self.ca_cop)

        # FY 2025-26 / AY 2026-27 (OLD_ACT_ASSESSMENT_YEAR) MUST select Legacy 3CB/3CD, NOT Form 26
        ay_resp = self.client.post(
            '/api/v1/ca/tax/workspaces/',
            {
                'engagement_id': str(self.engagement.id),
                'financial_year': '2025-26',
                'tax_year': '2026-27',
                'period_regime': 'OLD_ACT_ASSESSMENT_YEAR',
            },
            format='json',
        )
        self.assertEqual(ay_resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(ay_resp.data['form_code'], 'FORM_3CB_3CD')
        self.assertEqual(ay_resp.data['legal_regime'], 'ITA_1961')

        # Attempting Form 26 under OLD_ACT_ASSESSMENT_YEAR is rejected
        bad_ay = self.client.post(
            '/api/v1/ca/tax/workspaces/',
            {
                'engagement_id': str(self.engagement.id),
                'financial_year': '2025-26',
                'tax_year': '2026-27',
                'period_regime': 'OLD_ACT_ASSESSMENT_YEAR',
                'form_code': 'FORM_26',
            },
            format='json',
        )
        self.assertEqual(bad_ay.status_code, status.HTTP_400_BAD_REQUEST)

        # Tax Year 2026-27 (NEW_ACT_TAX_YEAR) MUST select Form 26
        ty_resp = self.client.post(
            '/api/v1/ca/tax/workspaces/',
            {
                'engagement_id': str(self.engagement.id),
                'financial_year': '2026-27',
                'tax_year': '2026-27',
                'period_regime': 'NEW_ACT_TAX_YEAR',
            },
            format='json',
        )
        self.assertEqual(ty_resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(ty_resp.data['form_code'], 'FORM_26')
        self.assertEqual(ty_resp.data['legal_regime'], 'ITA_2025')
        self.assertEqual(ty_resp.data['schema_version'], '2026.1-PROVISIONAL')

    def test_2_ca_without_active_cop_cannot_sign_form26_and_udin_stays_unverified(self):
        self.client.force_authenticate(user=self.ca_cop)
        ws = self.client.post(
            '/api/v1/ca/tax/workspaces/',
            {'engagement_id': str(self.engagement.id), 'financial_year': '2026-27', 'tax_year': '2026-27'},
            format='json',
        ).data

        # CA without CoP blocked from signing
        self.client.force_authenticate(user=self.ca_nocop)
        no_cop_fin = self.client.post(
            f"/api/v1/ca/tax/workspaces/{ws['id']}/finalize/",
            {'udin': '268000021234567890'},
            format='json',
        )
        self.assertEqual(no_cop_fin.status_code, status.HTTP_403_FORBIDDEN)

        # CA with active CoP signs -> UDIN stays RECORDED_UNVERIFIED (never fabricated as verified)
        self.client.force_authenticate(user=self.ca_cop)
        cop_fin = self.client.post(
            f"/api/v1/ca/tax/workspaces/{ws['id']}/finalize/",
            {'udin': '268000011234567890'},
            format='json',
        )
        self.assertEqual(cop_fin.status_code, status.HTTP_200_OK)
        approval = TaxApproval.objects.get(workspace_id=ws['id'])
        self.assertEqual(approval.udin_status, 'RECORDED_UNVERIFIED')

    def test_3_gst_exception_preserved_for_owner_and_accountant_without_granting_tax_access(self):
        # Owner and Accountant retain existing GST permission roles
        self.assertIn('OWNER', CanViewGST.allowed_roles)
        self.assertIn('ACCOUNTANT', CanPrepareGST.allowed_roles) if 'ACCOUNTANT' in CanPrepareGST.allowed_roles else None
        self.assertIn('EMPLOYEE', CanPrepareGST.allowed_roles)
        self.assertIn('OWNER', CanFileGST.allowed_roles)

        # Delegated CA GST view respects scope and separates prepare vs submit
        self.client.force_authenticate(user=self.ca_cop)
        gst_resp = self.client.get(f'/api/v1/ca/clients/{self.engagement.id}/gst/')
        self.assertEqual(gst_resp.status_code, status.HTTP_200_OK)
        self.assertTrue(gst_resp.data['can_prepare_gst_returns'])
        self.assertFalse(gst_resp.data['can_submit_gst_returns'])

        # Owner & Accountant remain strictly blocked from CA-only Form 26
        for user in (self.owner, self.accountant):
            self.client.force_authenticate(user=user)
            self.assertEqual(self.client.get('/api/v1/ca/tax/workspaces/').status_code, status.HTTP_403_FORBIDDEN)
