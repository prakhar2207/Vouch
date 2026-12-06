import os
import threading
import uuid
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import connection, connections
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from apps.companies.models import Company, UserCompany
from apps.gst.models import GSTAuditLog, GSTFilingOperation, GSTFilingRecord, GSTRegistration
from apps.gst.services.filing_lifecycle_service import GSTReturnFilingService

User = get_user_model()

SANDBOX_COMPANY_ID = "4e62863a-08f9-4e99-b0bd-64873acfdd33"
PROTECTED_PROD_TENANT_ID = "5d2e5dea-ff86-4871-b2af-fe1c5a05c03c"


class _MockEVCProviderAdapter:
    def __init__(self, arn="AA0908261234567", fail_otp=False, timeout_on_verify=False, invalid_arn=False):
        self.arn = arn
        self.fail_otp = fail_otp
        self.timeout_on_verify = timeout_on_verify
        self.invalid_arn = invalid_arn

    def initiate_evc_challenge(self, **kwargs):
        return {
            "success": True,
            "provider_operation_ref": f"PROV-{uuid.uuid4().hex[:10]}",
            "challenge_reference": f"CHL-{uuid.uuid4().hex[:10]}",
            "expires_in_seconds": 600,
        }

    def submit_evc_filing(self, **kwargs):
        if self.timeout_on_verify:
            raise TimeoutError("Simulated gateway timeout")
        if self.fail_otp:
            return {"success": False, "code": "INVALID_EVC", "error": "Invalid EVC OTP."}
        if self.invalid_arn:
            return {"success": True, "arn": "REF-FAKE-1234"}
        return {"success": True, "arn": self.arn}

    def get_filing_status(self, **kwargs):
        return {"status": "FILED", "arn": self.arn}


@override_settings(SECURE_SSL_REDIRECT=False)
class GSTRound26FilingLifecycleTests(APITestCase):
    """
    Round 2.6 Filing Lifecycle, Feature Flag Gating, EVC Security, Reconciliation & Tenant Isolation Tests.
    Note: Tests using _MockEVCProviderAdapter verify mocked contract behavior only and do not claim live GSP entitlement.
    """

    def setUp(self):
        self.assertNotEqual(SANDBOX_COMPANY_ID, PROTECTED_PROD_TENANT_ID)
        self.owner = User.objects.create_user(email="r26owner@apexbelting.demo", password="Password123!")
        self.viewer = User.objects.create_user(email="r26viewer@apexbelting.demo", password="Password123!")
        self.other_user = User.objects.create_user(email="r26other@external.demo", password="Password123!")

        self.company, _ = Company.objects.get_or_create(
            id=uuid.UUID(SANDBOX_COMPANY_ID),
            defaults={
                "name": "Apex Belting & Industrial Store (Demo)",
                "legal_name": "Apex Belting & Industrial Store (Demo)",
                "gstin": "09AAACA1234A1Z5",
                "state_code": "09",
            },
        )
        assert str(self.company.id) == SANDBOX_COMPANY_ID
        UserCompany.objects.get_or_create(user=self.owner, company=self.company, defaults={"role": "OWNER"})
        UserCompany.objects.get_or_create(user=self.viewer, company=self.company, defaults={"role": "VIEWER"})

        self.other_company = Company.objects.create(
            name="R26 Other Co",
            legal_name="R26 Other Co Pvt Ltd",
            gstin="27AAACZ9999Z1Z1",
            state_code="27",
        )
        UserCompany.objects.create(user=self.other_user, company=self.other_company, role="OWNER")

        self.reg = GSTRegistration.objects.create(
            company=self.company,
            gstin="09AAACA1234A1Z5",
            legal_name="Apex UP",
            state_code="09",
            state_name="Uttar Pradesh",
            taxpayer_type="REGULAR",
            status="ACTIVE",
            is_primary=True,
        )
        self.client.force_authenticate(user=self.owner)

    def test_capabilities_default_disabled_and_dsc_unavailable(self):
        res = self.client.get(f"/api/v1/gst/filing/capabilities/{self.company.id}/?registration_id={self.reg.id}")
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.data["evc_filing_enabled"])
        self.assertFalse(res.data["dsc_supported"])
        self.assertTrue(res.data["onboarding_required"])

    def test_initiate_blocked_when_feature_flag_disabled_and_dsc_blocked(self):
        url = f"/api/v1/gst/filing/initiate/{self.company.id}/"
        r1 = self.client.post(url, {"return_type": "GSTR3B", "period": "082026", "registration_id": str(self.reg.id)}, format="json")
        self.assertEqual(r1.status_code, 403)
        self.assertEqual(r1.data["code"], "PROVIDER_ENTITLEMENT_REQUIRED")
        self.assertEqual(GSTFilingOperation.objects.filter(company=self.company).count(), 0)

        r_dsc = self.client.post(url, {"return_type": "GSTR3B", "period": "082026", "filing_method": "DSC"}, format="json")
        self.assertEqual(r_dsc.status_code, 400)
        self.assertEqual(r_dsc.data["code"], "DSC_UNAVAILABLE")

    def test_viewer_rbac_and_cross_company_isolation(self):
        viewer_client = APIClient()
        viewer_client.force_authenticate(user=self.viewer)
        r_v = viewer_client.post(
            f"/api/v1/gst/filing/initiate/{self.company.id}/",
            {"return_type": "GSTR1", "period": "082026"},
            format="json",
        )
        self.assertEqual(r_v.status_code, 403)

        adapter = _MockEVCProviderAdapter()
        init = GSTReturnFilingService.initiate_filing(
            self.company, self.reg, "GSTR3B", "082026", self.owner, signatory_pan="ABCDE1234F", provider_adapter=adapter
        )
        op_id = init["operation"]["id"]

        other_client = APIClient()
        other_client.force_authenticate(user=self.other_user)
        self.assertIn(other_client.get(f"/api/v1/gst/filing/operations/{self.company.id}/").status_code, [403, 404])
        self.assertIn(
            other_client.post(f"/api/v1/gst/filing/verify-evc/{self.company.id}/", {"operation_id": op_id, "otp": "123456"}, format="json").status_code,
            [403, 404],
        )
        # Cross-company verify via service also returns 404
        res_cross = GSTReturnFilingService.verify_evc_and_file(self.other_company, op_id, "123456", "ABCDE1234F", self.other_user, provider_adapter=adapter)
        self.assertEqual(res_cross["status_code"], 404)

    @override_settings(GST_ENABLE_LIVE_EVC_FILING=True)
    def test_evc_lifecycle_otp_never_logged_genuine_arn_and_reconciliation(self):
        adapter = _MockEVCProviderAdapter(arn="AA0908269999999")
        secret_otp = "847291"
        init = GSTReturnFilingService.initiate_filing(
            self.company, self.reg, "GSTR3B", "082026", self.owner, idempotency_key="IDEM-R26-1", signatory_pan="ABCDE1234F", provider_adapter=adapter
        )
        self.assertTrue(init["success"])
        op_id = init["operation"]["id"]

        # Idempotent replay returns same operation
        replay = GSTReturnFilingService.initiate_filing(
            self.company, self.reg, "GSTR3B", "082026", self.owner, idempotency_key="IDEM-R26-1", signatory_pan="ABCDE1234F", provider_adapter=adapter
        )
        self.assertTrue(replay.get("idempotent_replay"))
        self.assertEqual(replay["operation"]["id"], op_id)

        # Bad OTP increments attempt_count and keeps AWAITING_EVC_OR_DSC
        bad = GSTReturnFilingService.verify_evc_and_file(
            self.company, op_id, "000000", "ABCDE1234F", self.owner, provider_adapter=_MockEVCProviderAdapter(fail_otp=True)
        )
        self.assertFalse(bad["success"])
        self.assertEqual(bad["operation"]["attempt_count"], 1)

        # Valid OTP + genuine ARN marks FILED
        ok = GSTReturnFilingService.verify_evc_and_file(
            self.company, op_id, secret_otp, "ABCDE1234F", self.owner, provider_adapter=adapter
        )
        self.assertTrue(ok["success"])
        self.assertEqual(ok["operation"]["lifecycle_state"], "FILED")
        self.assertEqual(ok["operation"]["arn"], "AA0908269999999")
        self.assertTrue(GSTFilingRecord.objects.filter(company=self.company, return_type="GSTR3B", return_period="082026", status="FILED", arn="AA0908269999999").exists())

        # Duplicate filing attempt blocked
        dup = GSTReturnFilingService.initiate_filing(
            self.company, self.reg, "GSTR3B", "082026", self.owner, idempotency_key="IDEM-R26-2", signatory_pan="ABCDE1234F", provider_adapter=adapter
        )
        self.assertFalse(dup["success"])
        self.assertEqual(dup["code"], "ALREADY_FILED")

        # Secret OTP must NEVER appear in audit logs or operation record
        for log in GSTAuditLog.objects.filter(company=self.company):
            self.assertNotIn(secret_otp, str(log.request_summary))
            self.assertNotIn(secret_otp, str(log.response_summary))

    @override_settings(GST_ENABLE_LIVE_EVC_FILING=True)
    def test_evc_timeout_synthetic_arn_and_expiry_paths(self):
        # Synthetic ARN -> RECONCILIATION_REQUIRED
        init1 = GSTReturnFilingService.initiate_filing(
            self.company, self.reg, "GSTR1", "082026", self.owner, signatory_pan="ABCDE1234F", provider_adapter=_MockEVCProviderAdapter()
        )
        op1_id = init1["operation"]["id"]
        syn = GSTReturnFilingService.verify_evc_and_file(
            self.company, op1_id, "123456", "ABCDE1234F", self.owner, provider_adapter=_MockEVCProviderAdapter(invalid_arn=True)
        )
        self.assertEqual(syn["code"], "RECONCILIATION_REQUIRED")

        # Blind retry blocked while RECONCILIATION_REQUIRED
        retry_blk = GSTReturnFilingService.initiate_filing(
            self.company, self.reg, "GSTR1", "082026", self.owner, signatory_pan="ABCDE1234F", provider_adapter=_MockEVCProviderAdapter()
        )
        self.assertEqual(retry_blk["code"], "RECONCILIATION_REQUIRED")

        # Reconcile with genuine ARN resolves to FILED
        rec = GSTReturnFilingService.reconcile_operation_status(
            self.company, op1_id, self.owner, provider_adapter=_MockEVCProviderAdapter(arn="AA0908261111111")
        )
        self.assertEqual(rec["operation"]["lifecycle_state"], "FILED")
        self.assertEqual(rec["operation"]["arn"], "AA0908261111111")

        # Expired challenge rejected
        init2 = GSTReturnFilingService.initiate_filing(
            self.company, self.reg, "GSTR1", "092026", self.owner, signatory_pan="ABCDE1234F", provider_adapter=_MockEVCProviderAdapter()
        )
        op2_id = init2["operation"]["id"]
        GSTFilingOperation.objects.filter(id=op2_id).update(challenge_expires_at=timezone.now() - timedelta(minutes=1))
        exp = GSTReturnFilingService.verify_evc_and_file(
            self.company, op2_id, "123456", "ABCDE1234F", self.owner, provider_adapter=_MockEVCProviderAdapter()
        )
        self.assertEqual(exp["code"], "OTP_EXPIRED")


class GSTRound26PostgresConcurrencyTests(TransactionTestCase):
    """
    PostgreSQL-enforced concurrency test for Round 2.6 filing initiation & EVC verification.
    """

    def setUp(self):
        if os.environ.get("REQUIRE_POSTGRES_CONCURRENCY_TESTS") == "1":
            self.assertEqual(connection.vendor, "postgresql")
        elif connection.vendor != "postgresql":
            self.skipTest("PostgreSQL required for Round 2.6 filing concurrency tests")

        self.user = User.objects.create_user(email="r26pg@apexbelting.demo", password="Password123!")
        self.company, _ = Company.objects.get_or_create(
            id=uuid.UUID(SANDBOX_COMPANY_ID),
            defaults={
                "name": "Apex Belting & Industrial Store (Demo)",
                "legal_name": "Apex Belting & Industrial Store (Demo)",
                "gstin": "09AAACA1234A1Z5",
                "state_code": "09",
            },
        )
        UserCompany.objects.get_or_create(user=self.user, company=self.company, defaults={"role": "OWNER"})
        self.reg = GSTRegistration.objects.create(
            company=self.company, gstin="09AAACA1234A1Z5", legal_name="Apex UP",
            state_code="09", state_name="Uttar Pradesh", taxpayer_type="REGULAR", status="ACTIVE", is_primary=True,
        )

    def tearDown(self):
        connections.close_all()

    @override_settings(GST_ENABLE_LIVE_EVC_FILING=True)
    def test_concurrent_evc_verification_only_one_files(self):
        adapter = _MockEVCProviderAdapter(arn="AA0908267777777")
        init = GSTReturnFilingService.initiate_filing(
            self.company, self.reg, "GSTR3B", "082026", self.user, signatory_pan="ABCDE1234F", provider_adapter=adapter
        )
        op_id = init["operation"]["id"]
        barrier = threading.Barrier(2, timeout=15)
        results = [None, None]

        def worker(idx):
            connections.close_all()
            barrier.wait()
            results[idx] = GSTReturnFilingService.verify_evc_and_file(
                self.company, op_id, "123456", "ABCDE1234F", self.user, provider_adapter=adapter
            )
            connections.close_all()

        t1 = threading.Thread(target=worker, args=(0,))
        t2 = threading.Thread(target=worker, args=(1,))
        t1.start()
        t2.start()
        t1.join(timeout=20)
        t2.join(timeout=20)

        statuses = sorted([results[0]["status_code"], results[1]["status_code"]])
        self.assertEqual(statuses, [200, 409])
        self.assertEqual(GSTFilingOperation.objects.filter(company=self.company, lifecycle_state="FILED").count(), 1)


class GSTRound26SandboxAdapterRESTTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="r26rest@apexbelting.demo", password="Password123!")
        self.company, _ = Company.objects.get_or_create(
            id=uuid.UUID(SANDBOX_COMPANY_ID),
            defaults={
                "name": "Apex Belting & Industrial Store (Demo)",
                "legal_name": "Apex Belting & Industrial Store (Demo)",
                "gstin": "09AAACA1234A1Z5",
                "state_code": "09",
            },
        )
        UserCompany.objects.get_or_create(user=self.user, company=self.company, defaults={"role": "OWNER"})
        self.reg = GSTRegistration.objects.create(
            company=self.company, gstin="09AAACA1234A1Z5", legal_name="Apex UP",
            state_code="09", state_name="Uttar Pradesh", taxpayer_type="REGULAR", status="ACTIVE", is_primary=True,
        )
        self.client.force_authenticate(user=self.user)

    @override_settings(SECURE_SSL_REDIRECT=False, GST_ENABLE_LIVE_EVC_FILING=True)
    def test_rest_initiate_and_verify_evc_via_sandbox_adapter(self):
        from unittest.mock import patch

        mock_sess = {"gstin": "09AAACA1234A1Z5", "registration": self.reg, "auth_token": "tok-live-123", "is_expired": False, "error_code": None}

        def fake_execute_request(self_client, method, path, **kwargs):
            if path.endswith("/evc/otp"):
                return {"success": True, "data": {"reference_id": "REF-EVC-1", "txn": "TXN-1", "expires_in": 600}}
            if path.endswith("/file"):
                return {"success": True, "data": {"arn": "AA0908265555555"}}
            return {"success": False, "error": "unexpected path"}

        with patch("apps.gst.services.gst_sandbox_service.GSTPortalService.get_session_info", return_value=mock_sess), \
             patch("apps.gst.services.sandbox_client.SandboxGSTClient.is_configured", return_value=True), \
             patch("apps.gst.services.sandbox_client.SandboxGSTClient.execute_request", autospec=True, side_effect=fake_execute_request):
            r_init = self.client.post(
                f"/api/v1/gst/filing/initiate/{self.company.id}/",
                {"return_type": "GSTR3B", "period": "082026", "registration_id": str(self.reg.id), "signatory_pan": "ABCDE1234F"},
                format="json",
            )
            self.assertEqual(r_init.status_code, 200)
            self.assertEqual(r_init.data["operation"]["lifecycle_state"], "AWAITING_EVC_OR_DSC")
            op_id = r_init.data["operation"]["id"]

            r_verify = self.client.post(
                f"/api/v1/gst/filing/verify-evc/{self.company.id}/",
                {"operation_id": op_id, "otp": "654321", "signatory_pan": "ABCDE1234F"},
                format="json",
            )
            self.assertEqual(r_verify.status_code, 200)
            self.assertEqual(r_verify.data["operation"]["lifecycle_state"], "FILED")
            self.assertEqual(r_verify.data["operation"]["arn"], "AA0908265555555")

    @override_settings(SECURE_SSL_REDIRECT=False, GST_ENABLE_LIVE_EVC_FILING=True)
    def test_sandbox_adapter_invalid_pan_504_timeout_malformed_and_reconcile_updates_filing_record(self):
        from unittest.mock import patch

        # 1. Invalid PAN rejected before hitting gateway
        r_pan = self.client.post(
            f"/api/v1/gst/filing/initiate/{self.company.id}/",
            {"return_type": "GSTR1", "period": "082026", "registration_id": str(self.reg.id), "signatory_pan": "BADPAN"},
            format="json",
        )
        self.assertEqual(r_pan.status_code, 400)
        self.assertEqual(r_pan.data["code"], "INVALID_PAN")

        # 2. Missing portal session rejected cleanly
        with patch("apps.gst.services.gst_sandbox_service.GSTPortalService.get_session_info", return_value={"gstin": "09AAACA1234A1Z5", "registration": self.reg, "auth_token": None, "is_expired": True, "error_code": None}):
            r_no_sess = self.client.post(
                f"/api/v1/gst/filing/initiate/{self.company.id}/",
                {"return_type": "GSTR1", "period": "082026", "registration_id": str(self.reg.id), "signatory_pan": "ABCDE1234F"},
                format="json",
            )
            self.assertEqual(r_no_sess.status_code, 400)
            self.assertEqual(r_no_sess.data["code"], "AUTHENTICATION_REQUIRED")

        mock_sess = {"gstin": "09AAACA1234A1Z5", "registration": self.reg, "auth_token": "tok-live-123", "is_expired": False, "error_code": None}

        # 3. 504 Timeout on /file transitions to RECONCILIATION_REQUIRED (never INVALID_EVC), then reconcile transitions to FILED
        def fake_exec_timeout_then_status(self_client, method, path, **kwargs):
            if path.endswith("/evc/otp"):
                return {"success": True, "data": {"reference_id": "REF-TO-1", "txn": "TXN-TO-1", "expires_in": 600}}
            if path.endswith("/file"):
                return {"success": False, "status_code": 504, "error": "Connection to Sandbox failed after 1 attempt(s): ReadTimeout"}
            if path.endswith("/status"):
                return {"success": True, "data": {"status_cd": "FILED", "arn": "AA0908268888888"}}
            return {"success": False, "error": "unexpected"}

        with patch("apps.gst.services.gst_sandbox_service.GSTPortalService.get_session_info", return_value=mock_sess), \
             patch("apps.gst.services.sandbox_client.SandboxGSTClient.is_configured", return_value=True), \
             patch("apps.gst.services.sandbox_client.SandboxGSTClient.execute_request", autospec=True, side_effect=fake_exec_timeout_then_status):
            r_init = self.client.post(
                f"/api/v1/gst/filing/initiate/{self.company.id}/",
                {"return_type": "GSTR1", "period": "082026", "registration_id": str(self.reg.id), "signatory_pan": "ABCDE1234F"},
                format="json",
            )
            self.assertEqual(r_init.status_code, 200)
            op_id = r_init.data["operation"]["id"]

            r_verify = self.client.post(
                f"/api/v1/gst/filing/verify-evc/{self.company.id}/",
                {"operation_id": op_id, "otp": "123456", "signatory_pan": "ABCDE1234F"},
                format="json",
            )
            self.assertEqual(r_verify.status_code, 504)
            self.assertEqual(r_verify.data["code"], "RECONCILIATION_REQUIRED")
            self.assertEqual(r_verify.data["operation"]["lifecycle_state"], "RECONCILIATION_REQUIRED")

            r_rec = self.client.post(
                f"/api/v1/gst/filing/reconcile/{self.company.id}/",
                {"operation_id": op_id},
                format="json",
            )
            self.assertEqual(r_rec.status_code, 200)
            self.assertEqual(r_rec.data["operation"]["lifecycle_state"], "FILED")
            self.assertEqual(r_rec.data["operation"]["arn"], "AA0908268888888")
            self.assertTrue(GSTFilingRecord.objects.filter(company=self.company, return_type="GSTR1", return_period="082026", status="FILED", arn="AA0908268888888").exists())

    @override_settings(SECURE_SSL_REDIRECT=False, GST_ENABLE_LIVE_EVC_FILING=True)
    def test_reconcile_idempotent_and_stale_failed_cannot_overwrite_confirmed_arn(self):
        class _StaleFailedAdapter:
            def get_filing_status(self, **kwargs):
                return {"status": "FAILED", "code": "STALE_ERR", "error": "Late failure"}

        class _ExplodingStatusAdapter:
            def get_filing_status(self, **kwargs):
                raise ConnectionError("Temporary network glitch")

        init = GSTReturnFilingService.initiate_filing(
            self.company, self.reg, "GSTR3B", "082026", self.user, signatory_pan="ABCDE1234F", provider_adapter=_MockEVCProviderAdapter()
        )
        op_id = init["operation"]["id"]

        # Timeout on verify -> RECONCILIATION_REQUIRED
        to_res = GSTReturnFilingService.verify_evc_and_file(
            self.company, op_id, "123456", "ABCDE1234F", self.user, provider_adapter=_MockEVCProviderAdapter(timeout_on_verify=True)
        )
        self.assertEqual(to_res["code"], "RECONCILIATION_REQUIRED")

        # Network glitch during reconcile leaves RECONCILIATION_REQUIRED intact
        err_rec = GSTReturnFilingService.reconcile_operation_status(
            self.company, op_id, self.user, provider_adapter=_ExplodingStatusAdapter()
        )
        self.assertFalse(err_rec["success"])
        self.assertEqual(err_rec["operation"]["lifecycle_state"], "RECONCILIATION_REQUIRED")

        # Authoritative reconcile -> FILED with genuine ARN
        ok_rec = GSTReturnFilingService.reconcile_operation_status(
            self.company, op_id, self.user, provider_adapter=_MockEVCProviderAdapter(arn="AA0908264444444")
        )
        self.assertTrue(ok_rec["success"])
        self.assertEqual(ok_rec["operation"]["lifecycle_state"], "FILED")
        self.assertEqual(ok_rec["operation"]["arn"], "AA0908264444444")

        # Late/stale FAILED response MUST NOT overwrite FILED or erase confirmed ARN
        stale_rec = GSTReturnFilingService.reconcile_operation_status(
            self.company, op_id, self.user, provider_adapter=_StaleFailedAdapter()
        )
        self.assertTrue(stale_rec["success"])
        self.assertEqual(stale_rec["operation"]["lifecycle_state"], "FILED")
        self.assertEqual(stale_rec["operation"]["arn"], "AA0908264444444")
