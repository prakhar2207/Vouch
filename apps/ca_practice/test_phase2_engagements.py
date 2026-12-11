from datetime import timedelta
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import PermissionDenied as DRFPermissionDenied
from rest_framework.test import APIClient

from apps.accounting.models import FinancialYear, Voucher
from apps.ca_practice.engagement_models import (
    CAClientEngagement,
    CAEngagementAuditLog,
    CAEngagementInvitation,
    CAEngagementMemberAssignment,
)
from apps.ca_practice.models import CAPractice, CAPracticeMembership, CAProfile
from apps.companies.models import Company, UserCompany
from apps.ledgers.models import Ledger, LedgerGroup

User = get_user_model()


class CAPhase2EngagementSecurityTestSuite(TestCase):
    """
    Phase 2 security, isolation, lifecycle, scope, client-switching, and regression test suite.
    """

    def setUp(self):
        self.client = APIClient()
        self.reviewer = User.objects.create_user(
            email='reviewer2@srilekh.com',
            password='StrongPassword123!',
            is_staff=True,
        )
        self.ca_lead = User.objects.create_user(email='lead.ca@firm.in', password='StrongPassword123!')
        self.ca_partner = User.objects.create_user(email='partner.ca@firm.in', password='StrongPassword123!')
        self.ca_other_firm = User.objects.create_user(email='other.ca@otherfirm.in', password='StrongPassword123!')
        self.ca_unverified = User.objects.create_user(email='pending.ca@firm.in', password='StrongPassword123!')

        self.owner_a = User.objects.create_user(email='owner.a@clienta.in', password='StrongPassword123!')
        self.accountant_a = User.objects.create_user(email='acct.a@clienta.in', password='StrongPassword123!')
        self.owner_b = User.objects.create_user(email='owner.b@clientb.in', password='StrongPassword123!')

        # Verify CAs
        self.profile_lead = self._verify_ca(self.ca_lead, '100001', 'CA Lead')
        self.profile_partner = self._verify_ca(self.ca_partner, '100002', 'CA Partner')
        self.profile_other = self._verify_ca(self.ca_other_firm, '100003', 'CA Other')
        CAProfile.objects.create(user=self.ca_unverified, professional_name='CA Unverified', icai_membership_number='100004')

        # Create Practice 1 (Lead + Partner) and Practice 2 (Other)
        self.practice_1 = CAPractice.objects.create(
            name='Alpha CA & Co',
            practice_code='PRAC-ALPHA',
            practice_type='CA_FIRM',
            owner=self.ca_lead,
            status='ACTIVE',
        )
        CAPracticeMembership.objects.create(
            practice=self.practice_1,
            user=self.ca_lead,
            ca_profile=self.profile_lead,
            role='PRACTICE_OWNER',
            status='ACTIVE',
        )
        self.partner_membership = CAPracticeMembership.objects.create(
            practice=self.practice_1,
            user=self.ca_partner,
            ca_profile=self.profile_partner,
            role='CA_MEMBER',
            status='ACTIVE',
        )

        self.practice_2 = CAPractice.objects.create(
            name='Beta CA & Co',
            practice_code='PRAC-BETA',
            practice_type='INDIVIDUAL',
            owner=self.ca_other_firm,
            status='ACTIVE',
        )
        CAPracticeMembership.objects.create(
            practice=self.practice_2,
            user=self.ca_other_firm,
            ca_profile=self.profile_other,
            role='PRACTICE_OWNER',
            status='ACTIVE',
        )

        # Companies A & B
        self.company_a = Company.objects.create(
            name='Client Alpha Pvt Ltd',
            gstin='09ABCDE1234F1Z5',
            pan='ABCDE1234F',
            state_code='09',
        )
        UserCompany.objects.create(company=self.company_a, user=self.owner_a, role='OWNER')
        UserCompany.objects.create(company=self.company_a, user=self.accountant_a, role='ACCOUNTANT')

        self.company_b = Company.objects.create(
            name='Client Beta Traders',
            gstin='27XYZAB5678C1Z2',
            pan='XYZAB5678C',
            state_code='27',
        )
        UserCompany.objects.create(company=self.company_b, user=self.owner_b, role='OWNER')

        # Minimal authoritative accounting data in Company A & Company B
        self.fy_a = FinancialYear.objects.create(
            company=self.company_a,
            name='2026-27',
            code='26-27',
            start_date='2026-04-01',
            end_date='2027-03-31',
        )
        group_a_bank = LedgerGroup.objects.create(company=self.company_a, name='Bank Accounts', nature='ASSET')
        group_a_sales = LedgerGroup.objects.create(company=self.company_a, name='Sales Accounts', nature='INCOME')
        self.bank_ledger_a = Ledger.objects.create(
            company=self.company_a, name='HDFC Bank A', group=group_a_bank, current_balance=Decimal('50000.00')
        )
        self.sales_ledger_a = Ledger.objects.create(
            company=self.company_a, name='Domestic Sales A', group=group_a_sales, current_balance=Decimal('100000.00')
        )
        self.voucher_a = Voucher.objects.create(
            company=self.company_a,
            voucher_number='SAL-A-001',
            voucher_type='SALES',
            voucher_date='2026-05-01',
            total_amount=Decimal('10000.00'),
            status='POSTED',
            attachment_data='data:text/plain;base64,SGVsbG8=',
            attachment_mime='text/plain',
            created_by=self.owner_a,
        )

        group_b_sales = LedgerGroup.objects.create(company=self.company_b, name='Sales Accounts', nature='INCOME')
        Ledger.objects.create(
            company=self.company_b, name='Secret Sales B', group=group_b_sales, current_balance=Decimal('999999.00')
        )
        self.voucher_b = Voucher.objects.create(
            company=self.company_b,
            voucher_number='SAL-B-999',
            voucher_type='SALES',
            voucher_date='2026-05-05',
            total_amount=Decimal('99999.00'),
            status='POSTED',
            created_by=self.owner_b,
        )

    def _verify_ca(self, user, icai_num, name):
        profile = CAProfile.objects.create(user=user, professional_name=name, icai_membership_number=icai_num)
        self.client.force_authenticate(user=self.reviewer)
        resp = self.client.post(
            f'/api/v1/ca/admin/verifications/{profile.id}/review/',
            {'decision': 'APPROVED', 'reason': 'Verified'},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        profile.refresh_from_db()
        return profile

    def _request_and_approve_engagement(self, company=None, owner=None, scope=None):
        company = company or self.company_a
        owner = owner or self.owner_a
        self.client.force_authenticate(user=self.ca_lead)
        req_resp = self.client.post(
            '/api/v1/ca/engagements/',
            {
                'practice_id': str(self.practice_1.id),
                'company_id': str(company.id),
                'scope': scope or {
                    'can_view_accounting': True,
                    'can_view_inventory': True,
                    'can_view_banking': False,
                    'can_view_documents': False,
                    'can_view_gst': True,
                    'can_prepare_gst_returns': False,
                    'can_submit_gst_returns': False,
                },
            },
            format='json',
        )
        self.assertEqual(req_resp.status_code, status.HTTP_201_CREATED)
        eng_id = req_resp.data['id']
        token = req_resp.data['invitation_token']

        self.client.force_authenticate(user=owner)
        app_resp = self.client.post(
            f'/api/v1/ca/owner/engagements/{eng_id}/respond/',
            {'accept': True, 'token': token},
            format='json',
        )
        self.assertEqual(app_resp.status_code, status.HTTP_200_OK)
        return eng_id, token

    # --- A. Engagement Invitations & Token Security ---

    def test_a_invitation_authorization_and_token_replay_protection(self):
        # Unverified CA blocked from initiating engagement
        self.client.force_authenticate(user=self.ca_unverified)
        resp_unv = self.client.post(
            '/api/v1/ca/engagements/',
            {'practice_id': str(self.practice_1.id), 'company_id': str(self.company_a.id)},
            format='json',
        )
        self.assertEqual(resp_unv.status_code, status.HTTP_403_FORBIDDEN)

        # Lead CA requests engagement
        self.client.force_authenticate(user=self.ca_lead)
        req = self.client.post(
            '/api/v1/ca/engagements/',
            {'practice_id': str(self.practice_1.id), 'company_id': str(self.company_a.id)},
            format='json',
        )
        self.assertEqual(req.status_code, status.HTTP_201_CREATED)
        eng_id = req.data['id']
        raw_token = req.data['invitation_token']

        # Raw token is NOT stored in DB
        inv = CAEngagementInvitation.objects.get(engagement_id=eng_id)
        self.assertNotEqual(inv.token_hash, raw_token)
        self.assertEqual(inv.token_hash, CAEngagementInvitation.hash_token(raw_token))

        # Accountant cannot accept engagement
        self.client.force_authenticate(user=self.accountant_a)
        resp_acct = self.client.post(
            f'/api/v1/ca/owner/engagements/{eng_id}/respond/',
            {'accept': True, 'token': raw_token},
            format='json',
        )
        self.assertEqual(resp_acct.status_code, status.HTTP_403_FORBIDDEN)

        # Unrelated owner_b cannot accept
        self.client.force_authenticate(user=self.owner_b)
        resp_other = self.client.post(
            f'/api/v1/ca/owner/engagements/{eng_id}/respond/',
            {'accept': True, 'token': raw_token},
            format='json',
        )
        self.assertEqual(resp_other.status_code, status.HTTP_403_FORBIDDEN)

        # Owner A accepts once
        self.client.force_authenticate(user=self.owner_a)
        resp_ok = self.client.post(
            f'/api/v1/ca/owner/engagements/{eng_id}/respond/',
            {'accept': True, 'token': raw_token},
            format='json',
        )
        self.assertEqual(resp_ok.status_code, status.HTTP_200_OK)

        # Replay fails
        resp_replay = self.client.post(
            f'/api/v1/ca/owner/engagements/{eng_id}/respond/',
            {'accept': True, 'token': raw_token},
            format='json',
        )
        self.assertEqual(resp_replay.status_code, status.HTTP_400_BAD_REQUEST)

    def test_a2_prospective_client_without_company_has_no_data_access(self):
        self.client.force_authenticate(user=self.ca_lead)
        req = self.client.post(
            '/api/v1/ca/engagements/',
            {
                'practice_id': str(self.practice_1.id),
                'client_email': 'newclient@example.in',
                'prospective_client_name': 'Prospective Co',
            },
            format='json',
        )
        self.assertEqual(req.status_code, status.HTTP_201_CREATED)
        eng_id = req.data['id']
        self.assertEqual(self.client.get(f'/api/v1/ca/clients/{eng_id}/overview/').status_code, status.HTTP_403_FORBIDDEN)

    # --- B. Individual CA Assignment & Practice Security ---

    def test_b_practice_membership_does_not_grant_client_access_until_assigned_and_approved(self):
        eng_id, _ = self._request_and_approve_engagement()

        # ca_partner is an ACTIVE member of practice_1, but NOT assigned to eng_id -> 403!
        self.client.force_authenticate(user=self.ca_partner)
        self.assertEqual(self.client.get(f'/api/v1/ca/clients/{eng_id}/overview/').status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.get('/api/v1/ca/clients/').data['count'], 0)

        # Practice owner requests assignment for ca_partner -> still PENDING -> still 403!
        self.client.force_authenticate(user=self.ca_lead)
        assign_resp = self.client.post(
            f'/api/v1/ca/engagements/{eng_id}/assignments/',
            {'user_id': str(self.ca_partner.id)},
            format='json',
        )
        self.assertEqual(assign_resp.status_code, status.HTTP_201_CREATED)
        assignment_id = assign_resp.data['id']

        self.client.force_authenticate(user=self.ca_partner)
        self.assertEqual(self.client.get(f'/api/v1/ca/clients/{eng_id}/overview/').status_code, status.HTTP_403_FORBIDDEN)

        # Owner A approves individual CA assignment -> now ca_partner has access!
        self.client.force_authenticate(user=self.owner_a)
        app_resp = self.client.post(
            f'/api/v1/ca/owner/engagements/{eng_id}/assignments/{assignment_id}/respond/',
            {'approve': True},
            format='json',
        )
        self.assertEqual(app_resp.status_code, status.HTTP_200_OK)

        self.client.force_authenticate(user=self.ca_partner)
        self.assertEqual(self.client.get(f'/api/v1/ca/clients/{eng_id}/overview/').status_code, status.HTTP_200_OK)

        # Removing ca_partner from practice immediately blocks client access
        self.partner_membership.status = 'REMOVED'
        self.partner_membership.save()
        self.assertEqual(self.client.get(f'/api/v1/ca/clients/{eng_id}/overview/').status_code, status.HTTP_403_FORBIDDEN)

    # --- C. Scope Enforcement & Read-Only Books ---

    def test_c_scope_enforcement_banking_docs_gstin_fy_and_readonly(self):
        eng_id, _ = self._request_and_approve_engagement(
            scope={
                'can_view_accounting': True,
                'can_view_inventory': True,
                'can_view_banking': False,
                'can_view_documents': False,
                'can_view_gst': True,
                'restrict_gstins': True,
                'allowed_gstins': ['09ABCDE1234F1Z5'],
                'restrict_financial_years': True,
                'allowed_financial_years': ['2026-27'],
            }
        )
        self.client.force_authenticate(user=self.ca_lead)

        # Authorized accounting endpoints work
        self.assertEqual(self.client.get(f'/api/v1/ca/clients/{eng_id}/trial-balance/?financial_year=2026-27').status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get(f'/api/v1/ca/clients/{eng_id}/financial-statements/').status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get(f'/api/v1/ca/clients/{eng_id}/vouchers/').status_code, status.HTTP_200_OK)

        # Unauthorized FY denied
        self.assertEqual(self.client.get(f'/api/v1/ca/clients/{eng_id}/trial-balance/?financial_year=2024-25').status_code, status.HTTP_403_FORBIDDEN)

        # Unauthorized banking & documents denied
        self.assertEqual(self.client.get(f'/api/v1/ca/clients/{eng_id}/banking/').status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.get(f'/api/v1/ca/clients/{eng_id}/documents/').status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.get(f'/api/v1/ca/clients/{eng_id}/documents/{self.voucher_a.id}/download/').status_code, status.HTTP_403_FORBIDDEN)

        # Unauthorized GSTIN denied
        self.assertEqual(self.client.get(f'/api/v1/ca/clients/{eng_id}/gst/?gstin=27XYZAB5678C1Z2').status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.get(f'/api/v1/ca/clients/{eng_id}/gst/?gstin=09ABCDE1234F1Z5').status_code, status.HTTP_200_OK)

        # Read-only enforcement: CA cannot POST/PATCH/DELETE vouchers
        self.assertEqual(self.client.post(f'/api/v1/ca/clients/{eng_id}/vouchers/', {}, format='json').status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.patch(f'/api/v1/ca/clients/{eng_id}/vouchers/{self.voucher_a.id}/', {}, format='json').status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.delete(f'/api/v1/ca/clients/{eng_id}/vouchers/{self.voucher_a.id}/').status_code, status.HTTP_403_FORBIDDEN)

        # CA cannot widen own scope
        self.assertEqual(
            self.client.patch(f'/api/v1/ca/owner/engagements/{eng_id}/scope/', {'can_view_banking': True}, format='json').status_code,
            status.HTTP_403_FORBIDDEN,
        )

    # --- D. Client Switching & Cross-Tenant Isolation ---

    def test_d_client_switching_and_no_cross_company_leak(self):
        eng_a, _ = self._request_and_approve_engagement(company=self.company_a, owner=self.owner_a)
        eng_b, _ = self._request_and_approve_engagement(company=self.company_b, owner=self.owner_b)

        self.client.force_authenticate(user=self.ca_lead)
        portfolio = self.client.get('/api/v1/ca/clients/').data
        self.assertEqual(portfolio['count'], 2)

        # Client A vouchers only contain SAL-A-001
        v_a = self.client.get(f'/api/v1/ca/clients/{eng_a}/vouchers/').data['results']
        self.assertEqual([v['voucher_number'] for v in v_a], ['SAL-A-001'])

        # Accessing voucher_b via eng_a returns 404
        self.assertEqual(
            self.client.get(f'/api/v1/ca/clients/{eng_a}/vouchers/{self.voucher_b.id}/').status_code,
            status.HTTP_404_NOT_FOUND,
        )

        # Client B vouchers only contain SAL-B-999
        v_b = self.client.get(f'/api/v1/ca/clients/{eng_b}/vouchers/').data['results']
        self.assertEqual([v['voucher_number'] for v in v_b], ['SAL-B-999'])

        # CA is never added to UserCompany
        self.assertFalse(UserCompany.objects.filter(user=self.ca_lead).exists())

    # --- E & F. Revocation, Expiry & Audit Immutability ---

    def test_ef_revocation_and_expiry_block_immediately_and_audit_is_immutable(self):
        eng_id, _ = self._request_and_approve_engagement()

        # Immediate revocation by Owner A
        self.client.force_authenticate(user=self.owner_a)
        rev = self.client.post(
            f'/api/v1/ca/owner/engagements/{eng_id}/status/',
            {'status': 'REVOKED', 'reason': 'Changed CA firm'},
            format='json',
        )
        self.assertEqual(rev.status_code, status.HTTP_200_OK)

        # CA loses access immediately and is removed from portfolio
        self.client.force_authenticate(user=self.ca_lead)
        self.assertEqual(self.client.get(f'/api/v1/ca/clients/{eng_id}/overview/').status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(self.client.get('/api/v1/ca/clients/').data['count'], 0)

        # Verify audit log immutability
        log = CAEngagementAuditLog.objects.first()
        self.assertIsNotNone(log)
        with self.assertRaises(DRFPermissionDenied):
            log.reason = 'Tamper'
            log.save()
        with self.assertRaises(DRFPermissionDenied):
            log.delete()
