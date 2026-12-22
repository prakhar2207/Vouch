from datetime import timedelta
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from django.test import TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.ca_practice.models import (
    CAActivityLog,
    CAPractice,
    CAPracticeMembership,
    CAProfile,
    CAVerificationRecord,
    CAWorkspacePreference,
)
from apps.companies.models import Company, UserCompany

User = get_user_model()


class CAPhase1TestSuite(TestCase):
    """Comprehensive Phase 1 test suite covering CA Identity, Verification, Practice, Membership, and Isolation."""

    def setUp(self):
        self.client = APIClient()
        self.reviewer = User.objects.create_user(
            email='reviewer@srilekh.com',
            password='StrongPassword123!',
            first_name='Platform',
            last_name='Reviewer',
            is_staff=True,
        )
        self.ca_user = User.objects.create_user(
            email='ca1@icai-practice.in',
            password='StrongPassword123!',
            first_name='Rajesh',
            last_name='Sharma',
        )
        self.ca_user_2 = User.objects.create_user(
            email='ca2@icai-practice.in',
            password='StrongPassword123!',
            first_name='Anita',
            last_name='Verma',
        )
        self.business_owner = User.objects.create_user(
            email='owner@business.in',
            password='StrongPassword123!',
            first_name='Vikram',
            last_name='Seth',
        )
        self.accountant = User.objects.create_user(
            email='accountant@business.in',
            password='StrongPassword123!',
            first_name='Ramesh',
            last_name='Gupta',
        )
        self.company = Company.objects.create(
            name='Apex Test Trading Pvt Ltd',
        )
        UserCompany.objects.create(
            company=self.company,
            user=self.business_owner,
            role='OWNER',
        )
        UserCompany.objects.create(
            company=self.company,
            user=self.accountant,
            role='ACCOUNTANT',
        )

    def _create_verified_ca(self, user, icai_num='123456', name='CA Verified'):
        profile = CAProfile.objects.create(
            user=user,
            professional_name=name,
            icai_membership_number=icai_num,
            membership_category='FELLOW',
            cop_status='ACTIVE',
            verification_status='PENDING_VERIFICATION',
        )
        self.client.force_authenticate(user=self.reviewer)
        resp = self.client.post(
            f'/api/v1/ca/admin/verifications/{profile.id}/review/',
            {'decision': 'APPROVED', 'reason': 'ICAI roll verified'},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        profile.refresh_from_db()
        return profile

    # --- Group A: CA Profile & Application ---

    def test_a1_unauthenticated_cannot_access_ca_endpoints(self):
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get('/api/v1/ca/context/').status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self.client.get('/api/v1/ca/profile/').status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(self.client.get('/api/v1/ca/practices/').status_code, status.HTTP_401_UNAUTHORIZED)

    def test_a2_non_admin_cannot_self_create_ca_profile(self):
        self.client.force_authenticate(user=self.ca_user)
        resp = self.client.post(
            '/api/v1/ca/profile/',
            {
                'professional_name': 'CA Self Signup Blocked',
                'icai_membership_number': '654321',
            },
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(CAProfile.objects.filter(user=self.ca_user).exists())

    def test_a3_admin_provision_creates_verified_ca_profile_and_sends_reset_email(self):
        from django.core import mail

        mail.outbox.clear()
        # Non-admin cannot provision
        self.client.force_authenticate(user=self.ca_user)
        denied = self.client.post(
            '/api/v1/ca/admin/provision/',
            {'email': 'new.ca@firm.com', 'icai_membership_number': '654321'},
            format='json',
        )
        self.assertEqual(denied.status_code, status.HTTP_403_FORBIDDEN)

        # Platform admin provisions CA profile for new email
        self.client.force_authenticate(user=self.reviewer)
        resp = self.client.post(
            '/api/v1/ca/admin/provision/',
            {
                'email': 'new.ca@firm.com',
                'professional_name': 'CA Rajesh Sharma',
                'icai_membership_number': '654321',
                'membership_category': 'FCA',
                'cop_status': 'ACTIVE',
            },
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertTrue(resp.data['user_created'])
        self.assertTrue(resp.data['email_sent'])
        self.assertEqual(resp.data['profile']['verification_status'], 'VERIFIED')

        provisioned_user = User.objects.get(email='new.ca@firm.com')
        self.assertFalse(provisioned_user.has_usable_password())
        self.assertTrue(CAProfile.objects.filter(user=provisioned_user, verification_status='VERIFIED').exists())
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('new.ca@firm.com', mail.outbox[0].to)
        self.assertIn('/reset-password?', mail.outbox[0].body)

    def test_a4_invalid_and_duplicate_icai_number_rejected_on_admin_provision(self):
        self._create_verified_ca(self.ca_user, icai_num='111222')
        self.client.force_authenticate(user=self.reviewer)
        bad = self.client.post(
            '/api/v1/ca/admin/provision/',
            {'email': 'bad.icai@firm.com', 'icai_membership_number': '12AB'},
            format='json',
        )
        self.assertEqual(bad.status_code, status.HTTP_400_BAD_REQUEST)

        dup = self.client.post(
            '/api/v1/ca/admin/provision/',
            {'email': 'dup.icai@firm.com', 'icai_membership_number': '111222'},
            format='json',
        )
        self.assertEqual(dup.status_code, status.HTTP_400_BAD_REQUEST)

    def test_a5_evidence_upload_and_authenticated_download_on_assigned_profile(self):
        CAProfile.objects.create(
            user=self.ca_user,
            professional_name='CA Evidence',
            icai_membership_number='333444',
            verification_status='PENDING_VERIFICATION',
        )
        self.client.force_authenticate(user=self.ca_user)
        fake_pdf = SimpleUploadedFile('icai_cert.pdf', b'%PDF-1.4 test content', content_type='application/pdf')
        resp = self.client.patch(
            '/api/v1/ca/profile/',
            {
                'professional_name': 'CA Evidence',
                'icai_membership_number': '333444',
                'evidence_file': fake_pdf,
            },
            format='multipart',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)
        self.assertTrue(resp.data['has_evidence_file'])
        dl = self.client.get('/api/v1/ca/profile/evidence/')
        self.assertEqual(dl.status_code, status.HTTP_200_OK)

    # --- Group B: Verification Governance & Reviewer Controls ---

    def test_b1_ordinary_user_and_applicant_cannot_review_or_self_approve(self):
        profile = CAProfile.objects.create(
            user=self.ca_user,
            professional_name='CA Self Approver',
            icai_membership_number='555666',
        )
        self.client.force_authenticate(user=self.ca_user)
        resp = self.client.post(
            f'/api/v1/ca/admin/verifications/{profile.id}/review/',
            {'decision': 'APPROVED'},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

        # Even if applicant were somehow staff, self-approval is blocked
        self.ca_user.is_staff = True
        self.ca_user.save()
        resp_self = self.client.post(
            f'/api/v1/ca/admin/verifications/{profile.id}/review/',
            {'decision': 'APPROVED'},
            format='json',
        )
        self.assertEqual(resp_self.status_code, status.HTTP_403_FORBIDDEN)

    def test_b2_reviewer_reject_requires_reason_and_creates_audit_record(self):
        profile = CAProfile.objects.create(
            user=self.ca_user,
            professional_name='CA Reject Test',
            icai_membership_number='777888',
        )
        self.client.force_authenticate(user=self.reviewer)
        resp_no_reason = self.client.post(
            f'/api/v1/ca/admin/verifications/{profile.id}/review/',
            {'decision': 'REJECTED', 'reason': ''},
            format='json',
        )
        self.assertEqual(resp_no_reason.status_code, status.HTTP_400_BAD_REQUEST)

        resp_ok = self.client.post(
            f'/api/v1/ca/admin/verifications/{profile.id}/review/',
            {'decision': 'REJECTED', 'reason': 'Blurred certificate'},
            format='json',
        )
        self.assertEqual(resp_ok.status_code, status.HTTP_200_OK)
        self.assertEqual(resp_ok.data['verification_status'], 'VERIFICATION_REJECTED')
        self.assertTrue(
            CAVerificationRecord.objects.filter(ca_profile=profile, action='REJECTED', new_status='VERIFICATION_REJECTED').exists()
        )

    def test_b3_suspended_and_expired_ca_lose_verified_access(self):
        profile = self._create_verified_ca(self.ca_user, icai_num='888999')
        self.client.force_authenticate(user=self.ca_user)
        self.assertEqual(self.client.get('/api/v1/ca/practices/').status_code, status.HTTP_200_OK)

        # Suspend
        self.client.force_authenticate(user=self.reviewer)
        resp = self.client.post(
            f'/api/v1/ca/admin/verifications/{profile.id}/review/',
            {'decision': 'SUSPENDED', 'reason': 'Compliance review'},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_200_OK)

        self.client.force_authenticate(user=self.ca_user)
        self.assertEqual(self.client.get('/api/v1/ca/practices/').status_code, status.HTTP_403_FORBIDDEN)

        # Reinstate, then expire reverification_due_at
        self.client.force_authenticate(user=self.reviewer)
        self.client.post(
            f'/api/v1/ca/admin/verifications/{profile.id}/review/',
            {'decision': 'REINSTATED', 'reason': 'Cleared'},
            format='json',
        )
        profile.reverification_due_at = timezone.now() - timedelta(days=1)
        profile.save()
        self.client.force_authenticate(user=self.ca_user)
        self.assertEqual(self.client.get('/api/v1/ca/practices/').status_code, status.HTTP_403_FORBIDDEN)

    # --- Group C: CA Practice Lifecycle ---

    def test_c1_pending_ca_cannot_create_practice(self):
        CAProfile.objects.create(
            user=self.ca_user,
            professional_name='CA Pending',
            icai_membership_number='101010',
        )
        self.client.force_authenticate(user=self.ca_user)
        resp = self.client.post(
            '/api/v1/ca/practices/',
            {'name': 'Pending Practice', 'practice_type': 'INDIVIDUAL'},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_403_FORBIDDEN)

    def test_c2_verified_ca_can_create_individual_and_firm_practice_and_frn_remains_unverified(self):
        self._create_verified_ca(self.ca_user, icai_num='202020')
        self.client.force_authenticate(user=self.ca_user)

        resp_ind = self.client.post(
            '/api/v1/ca/practices/',
            {'name': 'Rajesh Sharma CA', 'practice_type': 'INDIVIDUAL'},
            format='json',
        )
        self.assertEqual(resp_ind.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp_ind.data['my_role'], 'PRACTICE_OWNER')

        resp_firm = self.client.post(
            '/api/v1/ca/practices/',
            {
                'name': 'Sharma & Co',
                'practice_type': 'CA_FIRM',
                'firm_registration_number': '012345N',
            },
            format='json',
        )
        self.assertEqual(resp_firm.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp_firm.data['frn_verification_status'], 'UNVERIFIED')

    def test_c3_only_practice_owner_can_archive_practice(self):
        self._create_verified_ca(self.ca_user, icai_num='303030')
        self._create_verified_ca(self.ca_user_2, icai_num='404040')
        self.client.force_authenticate(user=self.ca_user)
        firm = self.client.post(
            '/api/v1/ca/practices/',
            {'name': 'Sharma Associates', 'practice_type': 'CA_FIRM'},
            format='json',
        ).data

        # Invite ca_user_2 as PRACTICE_ADMIN and accept
        inv = self.client.post(
            f"/api/v1/ca/practices/{firm['id']}/members/",
            {'email': self.ca_user_2.email, 'role': 'PRACTICE_ADMIN'},
            format='json',
        ).data
        self.client.force_authenticate(user=self.ca_user_2)
        self.client.post(f"/api/v1/ca/invitations/{inv['id']}/respond/", {'accept': True}, format='json')

        # Practice Admin cannot archive
        resp_admin_archive = self.client.post(f"/api/v1/ca/practices/{firm['id']}/archive/")
        self.assertEqual(resp_admin_archive.status_code, status.HTTP_403_FORBIDDEN)

        # Owner can archive
        self.client.force_authenticate(user=self.ca_user)
        resp_owner_archive = self.client.post(f"/api/v1/ca/practices/{firm['id']}/archive/")
        self.assertEqual(resp_owner_archive.status_code, status.HTTP_200_OK)
        self.assertEqual(resp_owner_archive.data['status'], 'ARCHIVED')

    # --- Group D: Membership & Replay-Safe Invitations ---

    def test_d1_cannot_invite_unverified_or_non_ca_user(self):
        self._create_verified_ca(self.ca_user, icai_num='505050')
        self.client.force_authenticate(user=self.ca_user)
        firm = self.client.post(
            '/api/v1/ca/practices/',
            {'name': 'Firm D1', 'practice_type': 'CA_FIRM'},
            format='json',
        ).data
        resp = self.client.post(
            f"/api/v1/ca/practices/{firm['id']}/members/",
            {'email': self.accountant.email, 'role': 'CA_MEMBER'},
            format='json',
        )
        self.assertEqual(resp.status_code, status.HTTP_400_BAD_REQUEST)

    def test_d2_invitation_accept_is_replay_safe_and_cross_user_blocked(self):
        self._create_verified_ca(self.ca_user, icai_num='606060')
        self._create_verified_ca(self.ca_user_2, icai_num='707070')
        self.client.force_authenticate(user=self.ca_user)
        firm = self.client.post(
            '/api/v1/ca/practices/',
            {'name': 'Firm D2', 'practice_type': 'CA_FIRM'},
            format='json',
        ).data
        inv = self.client.post(
            f"/api/v1/ca/practices/{firm['id']}/members/",
            {'email': self.ca_user_2.email, 'role': 'CA_MEMBER'},
            format='json',
        ).data

        # Another user cannot accept ca_user_2's invitation
        self.client.force_authenticate(user=self.business_owner)
        resp_other = self.client.post(f"/api/v1/ca/invitations/{inv['id']}/respond/", {'accept': True}, format='json')
        self.assertEqual(resp_other.status_code, status.HTTP_403_FORBIDDEN)

        # ca_user_2 accepts once
        self.client.force_authenticate(user=self.ca_user_2)
        resp_ok = self.client.post(f"/api/v1/ca/invitations/{inv['id']}/respond/", {'accept': True}, format='json')
        self.assertEqual(resp_ok.status_code, status.HTTP_200_OK)

        # Replay fails
        resp_replay = self.client.post(f"/api/v1/ca/invitations/{inv['id']}/respond/", {'accept': True}, format='json')
        self.assertEqual(resp_replay.status_code, status.HTTP_400_BAD_REQUEST)

    # --- Group E: Workspace Context, Preferences & Audit Immutability ---

    def test_e1_context_and_preferences_and_immutable_logs(self):
        self._create_verified_ca(self.ca_user, icai_num='808080')
        self.client.force_authenticate(user=self.ca_user)
        ctx = self.client.get('/api/v1/ca/context/').data
        self.assertTrue(ctx['is_verified_ca'])
        self.assertEqual(ctx['recommended_route'], '/ca/practice/new')

        firm = self.client.post(
            '/api/v1/ca/practices/',
            {'name': 'Firm E1', 'practice_type': 'CA_FIRM'},
            format='json',
        ).data
        ctx_after = self.client.get('/api/v1/ca/context/').data
        self.assertEqual(ctx_after['recommended_route'], '/ca')
        pref = self.client.patch(
            '/api/v1/ca/preferences/',
            {'default_practice': firm['id'], 'preferred_timezone': 'Asia/Kolkata'},
            format='json',
        )
        self.assertEqual(pref.status_code, status.HTTP_200_OK)

        # Verify CAActivityLog immutability
        from rest_framework.exceptions import PermissionDenied as DRFPermissionDenied
        log = CAActivityLog.objects.first()
        self.assertIsNotNone(log)
        with self.assertRaises(DRFPermissionDenied):
            log.reason = 'Tampered'
            log.save()
        with self.assertRaises(DRFPermissionDenied):
            log.delete()

    # --- Group F: Regression on Existing Business Owner & Accountant Workflows ---

    def test_f1_business_owner_and_accountant_unaffected_and_blocked_from_ca_practice(self):
        self.client.force_authenticate(user=self.business_owner)
        ctx_owner = self.client.get('/api/v1/ca/context/').data
        self.assertFalse(ctx_owner['is_verified_ca'])
        self.assertTrue(ctx_owner['has_business_access'])
        self.assertEqual(self.client.get('/api/v1/ca/practices/').status_code, status.HTTP_403_FORBIDDEN)

        # Existing business company endpoint still works for owner
        comp_resp = self.client.get('/api/v1/companies/')
        self.assertEqual(comp_resp.status_code, status.HTTP_200_OK)

        # Verified CA has NO access to unrelated company
        self._create_verified_ca(self.ca_user, icai_num='909090')
        self.client.force_authenticate(user=self.ca_user)
        ca_comp_resp = self.client.get(f'/api/v1/companies/{self.company.id}/')
        self.assertIn(ca_comp_resp.status_code, (status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND))
