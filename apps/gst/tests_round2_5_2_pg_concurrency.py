import os
import threading
import unittest
import uuid
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection, connections
from django.test import TransactionTestCase
from rest_framework.test import APIClient

from apps.companies.models import Company, UserCompany
from apps.gst.models import GSTAuditLog, GSTRegistration, GSTReturnWorkspace

User = get_user_model()

SANDBOX_COMPANY_ID = "4e62863a-08f9-4e99-b0bd-64873acfdd33"
PROTECTED_PROD_TENANT_ID = "5d2e5dea-ff86-4871-b2af-fe1c5a05c03c"


def _require_postgres() -> bool:
    return connection.vendor == "postgresql"


class GSTRound252PostgresConcurrencyTests(TransactionTestCase):
    """
    Round 2.5.2 PostgreSQL Concurrency, Transaction Rollback, Persistence & Tenant Isolation Tests.
    Uses TransactionTestCase + threading.Barrier + independent thread DB connections.
    """

    def setUp(self):
        if os.environ.get("REQUIRE_POSTGRES_CONCURRENCY_TESTS") == "1":
            self.assertEqual(
                connection.vendor,
                "postgresql",
                f"PostgreSQL required in CI; got {connection.vendor}",
            )
        elif not _require_postgres():
            self.skipTest("PostgreSQL backend required for Round 2.5.2 concurrency tests")

        self.assertNotEqual(SANDBOX_COMPANY_ID, PROTECTED_PROD_TENANT_ID)
        self.user = User.objects.create_user(
            email="pg.audit@apexbelting.demo",
            password="AuditPassword123!",
        )
        self.other_user = User.objects.create_user(
            email="pg.other@external.demo",
            password="OtherPassword123!",
        )
        self.company, _ = Company.objects.get_or_create(
            id=uuid.UUID(SANDBOX_COMPANY_ID),
            defaults={
                "name": "Apex Belting & Industrial Store (Demo)",
                "legal_name": "Apex Belting & Industrial Store (Demo)",
                "gstin": "09AAACA1234A1Z5",
                "state_code": "09",
            },
        )
        assert str(self.company.id) == SANDBOX_COMPANY_ID, "ABORT: Tests may ONLY run against Apex Belting Store sandbox!"
        UserCompany.objects.get_or_create(user=self.user, company=self.company, defaults={"role": "OWNER"})

        self.other_company = Company.objects.create(
            name="Isolated Test Company B",
            legal_name="Isolated Test Company B Pvt Ltd",
            gstin="27AAACB9999B1Z1",
            state_code="27",
        )
        UserCompany.objects.create(user=self.other_user, company=self.other_company, role="OWNER")

        self.reg1 = GSTRegistration.objects.create(
            company=self.company,
            gstin="09AAACA1234A1Z5",
            legal_name="Apex UP",
            state_code="09",
            state_name="Uttar Pradesh",
            taxpayer_type="REGULAR",
            status="ACTIVE",
            is_primary=True,
        )
        self.reg2 = GSTRegistration.objects.create(
            company=self.company,
            gstin="27AAACA1234A1Z8",
            legal_name="Apex MH",
            state_code="27",
            state_name="Maharashtra",
            taxpayer_type="REGULAR",
            status="ACTIVE",
            is_primary=False,
        )
        self.other_reg = GSTRegistration.objects.create(
            company=self.other_company,
            gstin="27AAACB9999B1Z1",
            legal_name="Company B MH",
            state_code="27",
            state_name="Maharashtra",
            taxpayer_type="REGULAR",
            status="ACTIVE",
            is_primary=True,
        )

    def tearDown(self):
        connections.close_all()

    def _run_concurrent(self, fns):
        barrier = threading.Barrier(len(fns), timeout=15)
        results = [None] * len(fns)
        errors = [None] * len(fns)

        def _worker(idx, fn):
            try:
                connections.close_all()
                results[idx] = fn(barrier)
            except Exception as exc:
                errors[idx] = exc
            finally:
                connections.close_all()

        threads = [threading.Thread(target=_worker, args=(i, fn)) for i, fn in enumerate(fns)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=20)
        for idx, err in enumerate(errors):
            if err is not None:
                raise AssertionError(f"Worker {idx} raised unexpected exception: {err}") from err
        return results

    def test_scenario_a_simultaneous_saves_one_succeeds_one_409(self):
        client = APIClient()
        client.force_authenticate(user=self.user)
        save_url = f"/api/v1/gst/returns/gstr3b/{self.company.id}/save-draft/"
        init_res = client.post(
            save_url,
            {
                "period": "082026",
                "registration_id": str(self.reg1.id),
                "overrides": {"table_5_1": {"interest": {"igst": 10}}},
            },
            format="json",
        )
        self.assertEqual(init_res.status_code, 200)
        shared_ts = init_res.data["workspace"]["updated_at"]

        def save_with_interest(val):
            def _fn(barrier):
                c = APIClient()
                c.force_authenticate(user=self.user)
                barrier.wait()
                return c.post(
                    save_url,
                    {
                        "period": "082026",
                        "registration_id": str(self.reg1.id),
                        "expected_updated_at": shared_ts,
                        "overrides": {"table_5_1": {"interest": {"igst": val}}},
                    },
                    format="json",
                )
            return _fn

        r1, r2 = self._run_concurrent([save_with_interest(100), save_with_interest(200)])
        statuses = sorted([r1.status_code, r2.status_code])
        self.assertEqual(statuses, [200, 409])

        winner_val = 100.0 if r1.status_code == 200 else 200.0
        connections.close_all()
        ws = GSTReturnWorkspace.objects.get(
            company=self.company,
            gst_registration=self.reg1,
            return_type="GSTR3B",
            return_period="082026",
        )
        self.assertEqual(ws.draft_payload["effective_data"]["table_5_1"]["interest"]["igst"], winner_val)

    def test_scenario_b_concurrent_first_time_draft_creation_no_duplicates(self):
        save_url = f"/api/v1/gst/returns/gstr3b/{self.company.id}/save-draft/"

        def create_draft(val):
            def _fn(barrier):
                c = APIClient()
                c.force_authenticate(user=self.user)
                barrier.wait()
                return c.post(
                    save_url,
                    {
                        "period": "092026",
                        "registration_id": str(self.reg1.id),
                        "overrides": {"table_5_1": {"interest": {"cgst": val}}},
                    },
                    format="json",
                )
            return _fn

        r1, r2 = self._run_concurrent([create_draft(50), create_draft(60)])
        self.assertIn(200, [r1.status_code, r2.status_code])
        count = GSTReturnWorkspace.objects.filter(
            company=self.company,
            gst_registration=self.reg1,
            return_type="GSTR3B",
            return_period="092026",
        ).count()
        self.assertEqual(count, 1)

    def test_scenario_c_concurrent_saves_different_registrations_isolated(self):
        save_url = f"/api/v1/gst/returns/gstr3b/{self.company.id}/save-draft/"

        def save_reg(reg, val):
            def _fn(barrier):
                c = APIClient()
                c.force_authenticate(user=self.user)
                barrier.wait()
                return c.post(
                    save_url,
                    {
                        "period": "082026",
                        "registration_id": str(reg.id),
                        "overrides": {"table_5_1": {"interest": {"igst": val}}},
                    },
                    format="json",
                )
            return _fn

        r1, r2 = self._run_concurrent([save_reg(self.reg1, 111), save_reg(self.reg2, 222)])
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r2.status_code, 200)
        ws1 = GSTReturnWorkspace.objects.get(company=self.company, gst_registration=self.reg1, return_type="GSTR3B", return_period="082026")
        ws2 = GSTReturnWorkspace.objects.get(company=self.company, gst_registration=self.reg2, return_type="GSTR3B", return_period="082026")
        self.assertEqual(ws1.draft_payload["effective_data"]["table_5_1"]["interest"]["igst"], 111.0)
        self.assertEqual(ws2.draft_payload["effective_data"]["table_5_1"]["interest"]["igst"], 222.0)

    def test_scenario_d_concurrent_saves_different_companies_isolated(self):
        def save_company(user, comp, reg, val):
            def _fn(barrier):
                c = APIClient()
                c.force_authenticate(user=user)
                barrier.wait()
                return c.post(
                    f"/api/v1/gst/returns/gstr3b/{comp.id}/save-draft/",
                    {
                        "period": "082026",
                        "registration_id": str(reg.id),
                        "overrides": {"table_5_1": {"interest": {"igst": val}}},
                    },
                    format="json",
                )
            return _fn

        r1, r2 = self._run_concurrent([
            save_company(self.user, self.company, self.reg1, 333),
            save_company(self.other_user, self.other_company, self.other_reg, 444),
        ])
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r2.status_code, 200)
        ws_a = GSTReturnWorkspace.objects.get(company=self.company, gst_registration=self.reg1, return_type="GSTR3B", return_period="082026")
        ws_b = GSTReturnWorkspace.objects.get(company=self.other_company, gst_registration=self.other_reg, return_type="GSTR3B", return_period="082026")
        self.assertEqual(ws_a.draft_payload["effective_data"]["table_5_1"]["interest"]["igst"], 333.0)
        self.assertEqual(ws_b.draft_payload["effective_data"]["table_5_1"]["interest"]["igst"], 444.0)

    def test_scenario_e_and_f_rollback_leaves_no_mutation_and_no_audit_log(self):
        client = APIClient()
        client.force_authenticate(user=self.user)
        save_url = f"/api/v1/gst/returns/gstr3b/{self.company.id}/save-draft/"
        base_res = client.post(
            save_url,
            {
                "period": "102026",
                "registration_id": str(self.reg1.id),
                "overrides": {"table_5_1": {"interest": {"igst": 25}}},
            },
            format="json",
        )
        self.assertEqual(base_res.status_code, 200)
        audit_before = GSTAuditLog.objects.filter(company=self.company).count()

        orig_save = GSTReturnWorkspace.save

        def fail_on_draft_save(instance, *args, **kwargs):
            # Let get_or_create_workspace's update_fields=['sales_data_available', ...] succeed,
            # then fail when GSTR3BDraftSaveAPIView calls ws.save() after mutating draft_payload.
            if kwargs.get("update_fields") is None and instance.draft_payload:
                raise RuntimeError("Simulated PostgreSQL failure after draft mutation")
            return orig_save(instance, *args, **kwargs)

        with patch.object(GSTReturnWorkspace, "save", autospec=True, side_effect=fail_on_draft_save):
            err_res = client.post(
                save_url,
                {
                    "period": "102026",
                    "registration_id": str(self.reg1.id),
                    "overrides": {"table_5_1": {"interest": {"igst": 999}}},
                },
                format="json",
            )
            self.assertEqual(err_res.status_code, 500)

        ws = GSTReturnWorkspace.objects.get(company=self.company, gst_registration=self.reg1, return_type="GSTR3B", return_period="102026")
        self.assertEqual(ws.draft_payload["effective_data"]["table_5_1"]["interest"]["igst"], 25.0)
        self.assertEqual(GSTAuditLog.objects.filter(company=self.company).count(), audit_before)

    def test_phase5_persistence_reset_isolation_and_authz_on_postgres(self):
        client = APIClient()
        client.force_authenticate(user=self.user)
        save_url = f"/api/v1/gst/returns/gstr3b/{self.company.id}/save-draft/"
        get_url = f"/api/v1/gst/returns/gstr3b/{self.company.id}/?period=082026&registration_id={self.reg1.id}"

        r_save = client.post(
            save_url,
            {
                "period": "082026",
                "registration_id": str(self.reg1.id),
                "overrides": {"table_5_1": {"late_fee": {"cgst": 150, "sgst": 150}}},
            },
            format="json",
        )
        self.assertEqual(r_save.status_code, 200)

        # Fresh DB connection retrieval
        connections.close_all()
        r_get = client.get(get_url)
        self.assertEqual(r_get.status_code, 200)
        self.assertEqual(r_get.data["data"]["table_5_1"]["late_fee"]["cgst"], 150.0)

        # Period isolation
        r_other_period = client.get(f"/api/v1/gst/returns/gstr3b/{self.company.id}/?period=112026&registration_id={self.reg1.id}")
        self.assertEqual(r_other_period.status_code, 200)
        self.assertEqual(r_other_period.data["data"]["table_5_1"]["late_fee"]["cgst"], 0.0)

        # Invalid override rejected without partial modification
        r_bad_ovr = client.post(
            save_url,
            {
                "period": "082026",
                "registration_id": str(self.reg1.id),
                "overrides": {"table_99": {"x": 1}},
            },
            format="json",
        )
        self.assertEqual(r_bad_ovr.status_code, 400)
        self.assertEqual(client.get(get_url).data["data"]["table_5_1"]["late_fee"]["cgst"], 150.0)

        # Invalid registration rejected
        self.assertEqual(
            client.get(f"/api/v1/gst/returns/gstr3b/{self.company.id}/?period=082026&registration_id={uuid.uuid4()}").status_code,
            404,
        )

        # Cross-company access rejected
        other_client = APIClient()
        other_client.force_authenticate(user=self.other_user)
        self.assertIn(other_client.get(get_url).status_code, [403, 404])
        self.assertIn(other_client.post(save_url, {"period": "082026", "overrides": {}}, format="json").status_code, [403, 404])

        # Reset to Books
        r_reset = client.post(save_url, {"period": "082026", "registration_id": str(self.reg1.id), "reset": True}, format="json")
        self.assertEqual(r_reset.status_code, 200)
        self.assertEqual(r_reset.data["data"]["table_5_1"]["late_fee"]["cgst"], 0.0)

        # Audit records linked to actor & company
        logs = GSTAuditLog.objects.filter(company=self.company, performed_by=self.user)
        actions = set(logs.values_list("action", flat=True))
        self.assertIn("GSTR3B_DRAFT_SAVED", actions)
        self.assertIn("GSTR3B_DRAFT_RESET", actions)
