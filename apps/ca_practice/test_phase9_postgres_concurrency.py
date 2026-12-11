import threading
import unittest
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TransactionTestCase

from apps.ca_practice.compliance_models import ComplianceObligation
from apps.ca_practice.compliance_services import ComplianceEngineService
from apps.ca_practice.engagement_models import (
    CAClientEngagement,
    CAEngagementInvitation,
    CAEngagementScope,
)
from apps.ca_practice.engagement_services import (
    CADelegatedAccessService,
    CAEngagementLifecycleService,
)
from apps.ca_practice.models import CAPractice, CAPracticeMembership, CAProfile
from apps.ca_practice.tax_models import TaxWorkpaper
from apps.ca_practice.tax_services import TaxWorkspaceService
from apps.companies.models import Company, UserCompany

User = get_user_model()


@unittest.skipUnless(
    connection.vendor == 'postgresql',
    'PostgreSQL required for real parallel TransactionTestCase row-level locking certification.',
)
class CAPhase9PostgreSQLConcurrencyTests(TransactionTestCase):
    """
    Parallel transaction concurrency tests for PostgreSQL (SELECT FOR UPDATE,
    partial UniqueConstraints, idempotency, and immediate revocation visibility).
    """

    def setUp(self):
        self.ca_user = User.objects.create_user(email='pg.ca@firm.in', password='StrongPassword123!')
        self.owner = User.objects.create_user(email='pg.owner@client.in', password='StrongPassword123!')
        self.profile = CAProfile.objects.create(
            user=self.ca_user,
            professional_name='PG CA',
            icai_membership_number='919191',
            verification_status='VERIFIED',
            cop_status='ACTIVE',
        )
        self.practice = CAPractice.objects.create(
            name='PG CA Practice',
            practice_code='PRAC-PG9',
            practice_type='CA_FIRM',
            owner=self.ca_user,
            status='ACTIVE',
        )
        self.membership = CAPracticeMembership.objects.create(
            practice=self.practice,
            user=self.ca_user,
            ca_profile=self.profile,
            role='PRACTICE_OWNER',
            status='ACTIVE',
        )
        self.company = Company.objects.create(name='PG Client Pvt Ltd', gstin='09ABCDE1234F1Z5', state_code='09')
        UserCompany.objects.create(company=self.company, user=self.owner, role='OWNER')

    def _run_parallel(self, fn_list):
        results = []
        lock = threading.Lock()
        barrier = threading.Barrier(len(fn_list))

        def _wrap(fn):
            connection.close()
            barrier.wait()
            try:
                res = fn()
                with lock:
                    results.append(('OK', res))
            except Exception as exc:
                with lock:
                    results.append(('ERR', type(exc).__name__))

        threads = [threading.Thread(target=_wrap, args=(fn,)) for fn in fn_list]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        return results

    def test_1_concurrent_invitation_acceptance_exactly_one_succeeds(self):
        res = CAEngagementLifecycleService.request_engagement(
            self.ca_user, self.practice, {'company_id': str(self.company.id)}
        )
        eng_id = res['engagement'].id
        raw_token = res['raw_token']

        results = self._run_parallel([
            lambda: CAEngagementLifecycleService.respond_to_engagement(
                self.owner, eng_id, accept=True, raw_token=raw_token
            ),
            lambda: CAEngagementLifecycleService.respond_to_engagement(
                self.owner, eng_id, accept=True, raw_token=raw_token
            ),
        ])
        self.assertEqual([r[0] for r in results].count('OK'), 1)
        self.assertEqual([r[0] for r in results].count('ERR'), 1)
        self.assertEqual(CAClientEngagement.objects.filter(practice=self.practice, company=self.company, status='ACTIVE').count(), 1)
        self.assertEqual(CAEngagementInvitation.objects.get(engagement_id=eng_id).status, 'ACCEPTED')

    def test_2_concurrent_duplicate_engagement_requests_prevented(self):
        results = self._run_parallel([
            lambda: CAEngagementLifecycleService.request_engagement(
                self.ca_user, self.practice, {'company_id': str(self.company.id)}
            ),
            lambda: CAEngagementLifecycleService.request_engagement(
                self.ca_user, self.practice, {'company_id': str(self.company.id)}
            ),
        ])
        self.assertEqual([r[0] for r in results].count('OK'), 1)
        self.assertEqual(CAClientEngagement.objects.filter(practice=self.practice, company=self.company).count(), 1)

    def test_3_concurrent_scope_updates_serialized_cleanly(self):
        res = CAEngagementLifecycleService.request_engagement(
            self.ca_user, self.practice, {'company_id': str(self.company.id)}
        )
        eng = CAEngagementLifecycleService.respond_to_engagement(
            self.owner, res['engagement'].id, accept=True, raw_token=res['raw_token']
        )
        results = self._run_parallel([
            lambda: CAEngagementLifecycleService.update_scope(self.owner, eng.id, {'can_view_banking': True}),
            lambda: CAEngagementLifecycleService.update_scope(self.owner, eng.id, {'can_view_documents': True}),
        ])
        self.assertEqual([r[0] for r in results].count('OK'), 2)
        scope = CAEngagementScope.objects.get(engagement=eng)
        self.assertEqual(scope.version, 3)

    def test_4_concurrent_revocation_and_access_respects_final_state(self):
        res = CAEngagementLifecycleService.request_engagement(
            self.ca_user, self.practice, {'company_id': str(self.company.id)}
        )
        eng = CAEngagementLifecycleService.respond_to_engagement(
            self.owner, res['engagement'].id, accept=True, raw_token=res['raw_token']
        )
        self._run_parallel([
            lambda: CAEngagementLifecycleService.change_engagement_status(self.owner, eng.id, new_status='REVOKED'),
            lambda: CADelegatedAccessService.resolve_context(self.ca_user, eng.id),
        ])
        eng.refresh_from_db()
        self.assertEqual(eng.status, 'REVOKED')
        with self.assertRaises(Exception):
            CADelegatedAccessService.resolve_context(self.ca_user, eng.id)

    def test_5_concurrent_tax_workpaper_saves_preserve_unique_versions(self):
        res = CAEngagementLifecycleService.request_engagement(
            self.ca_user, self.practice, {'company_id': str(self.company.id)}
        )
        eng = CAEngagementLifecycleService.respond_to_engagement(
            self.owner, res['engagement'].id, accept=True, raw_token=res['raw_token']
        )
        ctx = CADelegatedAccessService.resolve_context(self.ca_user, eng.id)
        ws = TaxWorkspaceService.get_or_create_workspace(ctx, financial_year='2026-27', tax_year='2026-27')
        results = self._run_parallel([
            lambda: TaxWorkspaceService.save_workpaper_version(ctx, ws, schedule_data={'part_a': {'rev': 1}}),
            lambda: TaxWorkspaceService.save_workpaper_version(ctx, ws, schedule_data={'part_a': {'rev': 2}}),
        ])
        self.assertGreaterEqual([r[0] for r in results].count('OK'), 1)
        versions = list(TaxWorkpaper.objects.filter(workspace=ws).values_list('version_number', flat=True))
        self.assertEqual(len(versions), len(set(versions)))

    def test_6_concurrent_compliance_obligation_generation_no_duplicates(self):
        res = CAEngagementLifecycleService.request_engagement(
            self.ca_user, self.practice, {'company_id': str(self.company.id)}
        )
        eng = CAEngagementLifecycleService.respond_to_engagement(
            self.owner, res['engagement'].id, accept=True, raw_token=res['raw_token']
        )
        self._run_parallel([
            lambda: ComplianceEngineService.generate_obligations_for_engagement(
                eng, financial_year='2026-27', tax_year='2026-27', period_month='2026-04'
            ),
            lambda: ComplianceEngineService.generate_obligations_for_engagement(
                eng, financial_year='2026-27', tax_year='2026-27', period_month='2026-04'
            ),
        ])
        self.assertEqual(
            ComplianceObligation.objects.filter(
                engagement=eng, compliance_code='FORM_26_TAX_AUDIT', reporting_period='FY-2026-27'
            ).count(),
            1,
        )
