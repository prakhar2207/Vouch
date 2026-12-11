import threading
import unittest
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TransactionTestCase

from apps.ca_practice.engagement_models import (
    CAClientEngagement,
    CAEngagementInvitation,
    CAEngagementScope,
)
from apps.ca_practice.engagement_services import CAEngagementLifecycleService
from apps.ca_practice.models import CAPractice, CAPracticeMembership, CAProfile
from apps.companies.models import Company, UserCompany

User = get_user_model()


@unittest.skipUnless(
    connection.vendor == 'postgresql',
    'PostgreSQL required for real parallel TransactionTestCase row-level locking certification.',
)
class CAPhase9PostgreSQLConcurrencyTests(TransactionTestCase):
    """
    Parallel transaction concurrency tests for PostgreSQL (SELECT FOR UPDATE,
    partial UniqueConstraints, and immediate revocation visibility).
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
        CAPracticeMembership.objects.create(
            practice=self.practice,
            user=self.ca_user,
            ca_profile=self.profile,
            role='PRACTICE_OWNER',
            status='ACTIVE',
        )
        self.company = Company.objects.create(name='PG Client Pvt Ltd', state_code='09')
        UserCompany.objects.create(company=self.company, user=self.owner, role='OWNER')

    def test_concurrent_invitation_acceptance_exactly_one_succeeds(self):
        res = CAEngagementLifecycleService.request_engagement(
            self.ca_user,
            self.practice,
            {'company_id': str(self.company.id)},
        )
        eng_id = res['engagement'].id
        raw_token = res['raw_token']

        results = []
        lock = threading.Lock()
        barrier = threading.Barrier(2)

        def _worker():
            connection.close()
            barrier.wait()
            try:
                CAEngagementLifecycleService.respond_to_engagement(
                    self.owner, eng_id, accept=True, raw_token=raw_token
                )
                with lock:
                    results.append('OK')
            except Exception as exc:
                with lock:
                    results.append(type(exc).__name__)

        t1 = threading.Thread(target=_worker)
        t2 = threading.Thread(target=_worker)
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        self.assertEqual(results.count('OK'), 1)
        self.assertEqual(results.count('ValidationError'), 1)
        self.assertEqual(CAClientEngagement.objects.filter(practice=self.practice, company=self.company, status='ACTIVE').count(), 1)
        self.assertEqual(CAEngagementInvitation.objects.get(engagement_id=eng_id).status, 'ACCEPTED')
