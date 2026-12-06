from datetime import date
from decimal import Decimal
from django.test import TestCase
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from apps.companies.models import Company, UserCompany
from apps.ledgers.models import LedgerGroup, Ledger
from apps.inventory.models import Product
from apps.accounting.models import Voucher, VoucherItem
from apps.gst.models import GSTRegistration, GSTFilingRecord, GSTReturnWorkspace

User = get_user_model()


class UnifiedGSTWorkspaceAndGSTR3BTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="gst_owner@example.com",
            password="StrongPassword123!",
        )
        self.viewer = User.objects.create_user(
            email="gst_viewer@example.com",
            password="StrongPassword123!",
        )
        self.other_user = User.objects.create_user(
            email="other_owner@example.com",
            password="StrongPassword123!",
        )

        self.company = Company.objects.create(
            name="Unified GST Test Co",
            gstin="09AAACA1234A1Z5",
            state_code="09",
            state_name="Uttar Pradesh",
        )
        UserCompany.objects.create(user=self.user, company=self.company, role="OWNER")
        UserCompany.objects.create(user=self.viewer, company=self.company, role="VIEWER")

        self.other_company = Company.objects.create(
            name="Other Tenant Co",
            gstin="07AAACB5678B1Z2",
            state_code="07",
            state_name="Delhi",
        )
        UserCompany.objects.create(user=self.other_user, company=self.other_company, role="OWNER")

        self.reg = GSTRegistration.objects.create(
            company=self.company,
            gstin="09AAACA1234A1Z5",
            legal_name="Unified GST Test Co",
            trade_name="Unified GST Test Co",
            state_code="09",
            taxpayer_type="REGULAR",
            filing_frequency="MONTHLY",
            is_primary=True,
            status="ACTIVE",
        )

        # Accounting setup
        self.grp_debtors = LedgerGroup.objects.create(company=self.company, name="Sundry Debtors", nature="ASSET")
        self.grp_creditors = LedgerGroup.objects.create(company=self.company, name="Sundry Creditors", nature="LIABILITY")
        self.grp_sales = LedgerGroup.objects.create(company=self.company, name="Sales Accounts", nature="INCOME")
        self.grp_purchase = LedgerGroup.objects.create(company=self.company, name="Purchase Accounts", nature="EXPENSE")

        self.customer = Ledger.objects.create(
            company=self.company, name="Local Buyer", group=self.grp_debtors,
            gstin="09AABCU9603R1ZM", state_code="09", ledger_type="CUSTOMER"
        )
        self.vendor = Ledger.objects.create(
            company=self.company, name="Interstate Supplier", group=self.grp_creditors,
            gstin="27AABCS1429B1Z1", state_code="27", ledger_type="SUPPLIER"
        )
        self.sales_ledger = Ledger.objects.create(company=self.company, name="Sales", group=self.grp_sales, ledger_type="SALES")
        self.purchase_ledger = Ledger.objects.create(company=self.company, name="Purchases", group=self.grp_purchase, ledger_type="PURCHASE")
        self.product = Product.objects.create(
            company=self.company,
            name="Widget A",
            sku="WDG-A",
            hsn_code="8483",
            unit="PCS",
            gst_rate=Decimal("18.00"),
        )

        # Posted sales invoice: 10000 + 900 CGST + 900 SGST
        self.sales_v = Voucher.objects.create(
            company=self.company,
            voucher_type="SALES",
            voucher_number="INV-001",
            voucher_date=date(2026, 8, 10),
            party_ledger=self.customer,
            buyer_gstin="09AABCU9603R1ZM",
            buyer_state_code="09",
            total_amount=Decimal("11800.00"),
            status="POSTED",
            created_by=self.user,
        )
        VoucherItem.objects.create(
            voucher=self.sales_v,
            product=self.product,
            hsn_code="8483",
            quantity=Decimal("10"),
            rate=Decimal("1000.00"),
            taxable_amount=Decimal("10000.00"),
            gst_rate=Decimal("18.00"),
            cgst_amount=Decimal("900.00"),
            sgst_amount=Decimal("900.00"),
            igst_amount=Decimal("0.00"),
            total_amount=Decimal("11800.00"),
        )

        # Draft sales invoice (must NOT be included in GSTR-1/3B)
        self.draft_v = Voucher.objects.create(
            company=self.company,
            voucher_type="SALES",
            voucher_number="INV-DRAFT-1",
            voucher_date=date(2026, 8, 12),
            party_ledger=self.customer,
            buyer_gstin="09AABCU9603R1ZM",
            buyer_state_code="09",
            total_amount=Decimal("5900.00"),
            status="DRAFT",
            created_by=self.user,
        )
        VoucherItem.objects.create(
            voucher=self.draft_v,
            product=self.product,
            hsn_code="8483",
            quantity=Decimal("5"),
            rate=Decimal("1000.00"),
            taxable_amount=Decimal("5000.00"),
            gst_rate=Decimal("18.00"),
            cgst_amount=Decimal("450.00"),
            sgst_amount=Decimal("450.00"),
            igst_amount=Decimal("0.00"),
            total_amount=Decimal("5900.00"),
        )

        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def test_01_overview_returns_applicable_returns_and_deadlines_by_scheme(self):
        res = self.client.get(f"/api/v1/gst/overview/{self.company.id}/?period=082026")
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.data["success"])
        returns_map = {r["return_type"]: r for r in res.data["applicable_returns"]}
        self.assertIn("GSTR1", returns_map)
        self.assertIn("GSTR3B", returns_map)
        self.assertIn("GSTR2B", returns_map)
        self.assertIn("GSTR9", returns_map)

        self.assertTrue(returns_map["GSTR3B"]["capabilities"]["editable"])
        self.assertFalse(returns_map["GSTR3B"]["capabilities"]["submit_api"])
        self.assertFalse(returns_map["GSTR9"]["capabilities"]["mark_filed"])
        self.assertFalse(returns_map["GSTR9"]["capabilities"]["submit_api"])

        # Switch registration to QRMP & verify deadlines adapt
        self.reg.set_filing_frequency("QRMP", source="PORTAL_API")
        res_qrmp = self.client.get(f"/api/v1/gst/overview/{self.company.id}/?period=082026")
        self.assertEqual(res_qrmp.status_code, 200)
        q_returns = {r["return_type"]: r for r in res_qrmp.data["applicable_returns"]}
        self.assertIn("QRMP", q_returns["GSTR1"]["frequency_label"])

        # Switch to COMPOSITION & verify CMP-08 Not supported replaces GSTR1/3B
        self.reg.taxpayer_type = "COMPOSITION"
        self.reg.save(update_fields=["taxpayer_type"])
        res_comp = self.client.get(f"/api/v1/gst/overview/{self.company.id}/?period=082026")
        self.assertEqual(res_comp.status_code, 200)
        comp_types = [r["return_type"] for r in res_comp.data["applicable_returns"]]
        self.assertEqual(comp_types, ["CMP08"])
        self.assertEqual(res_comp.data["applicable_returns"][0]["status"], "Not supported")

    def test_02_gstr3b_prefill_excludes_draft_vouchers_and_saves_overrides(self):
        # 1. Baseline excludes DRAFT voucher (5000) and includes POSTED voucher (10000)
        res = self.client.get(f"/api/v1/gst/returns/gstr3b/{self.company.id}/?period=082026")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["data"]["table_3_1"]["outward_taxable_supplies"]["taxable_value"], 10000.0)
        self.assertEqual(res.data["data"]["table_3_1"]["outward_taxable_supplies"]["cgst"], 900.0)
        self.assertEqual(res.data["data"]["tax_payable"]["total"], 1800.0)

        # 2. Save manual overrides (add Table 4 ITC + Table 5.1 late fee + Table 3.1.1 ECO 9(5))
        save_res = self.client.post(
            f"/api/v1/gst/returns/gstr3b/{self.company.id}/save-draft/",
            {
                "period": "082026",
                "registration_id": str(self.reg.id),
                "overrides": {
                    "table_4_itc": {
                        "itc_available": {
                            "all_other_itc": {"igst": 500.0, "cgst": 200.0, "sgst": 200.0, "cess": 0.0}
                        }
                    },
                    "table_5_1": {
                        "late_fee": {"cgst": 100.0, "sgst": 100.0}
                    },
                },
            },
            format="json",
        )
        self.assertEqual(save_res.status_code, 200)
        self.assertEqual(save_res.data["workspace"]["status"], "READY_FOR_REVIEW")
        # Baseline remains untouched at 10000 / 0 ITC
        self.assertEqual(save_res.data["calculated_baseline"]["table_4_itc"]["net_itc_available"]["total"], 0.0)
        # Effective Net ITC = 900; Outward tax = 1800 -> Outward cash = 900 + Late fee 200 = 1100
        self.assertEqual(save_res.data["data"]["table_4_itc"]["net_itc_available"]["total"], 900.0)
        self.assertEqual(save_res.data["data"]["tax_payable"]["total"], 1100.0)

        # 3. Persisted on subsequent GET
        get_after = self.client.get(f"/api/v1/gst/returns/gstr3b/{self.company.id}/?period=082026")
        self.assertEqual(get_after.status_code, 200)
        self.assertEqual(get_after.data["data"]["tax_payable"]["total"], 1100.0)
        self.assertEqual(get_after.data["workspace"]["status"], "READY_FOR_REVIEW")

        # 4. Reset restores baseline
        reset_res = self.client.post(
            f"/api/v1/gst/returns/gstr3b/{self.company.id}/save-draft/",
            {"period": "082026", "registration_id": str(self.reg.id), "reset": True},
            format="json",
        )
        self.assertEqual(reset_res.status_code, 200)
        self.assertEqual(reset_res.data["data"]["tax_payable"]["total"], 1800.0)

    def test_03_gstr3b_rejects_negative_values_filed_lock_and_unauthorized_users(self):
        # Negative value rejected
        neg_res = self.client.post(
            f"/api/v1/gst/returns/gstr3b/{self.company.id}/save-draft/",
            {
                "period": "082026",
                "overrides": {"table_5_1": {"late_fee": {"cgst": -50}}},
            },
            format="json",
        )
        self.assertEqual(neg_res.status_code, 400)

        # Viewer forbidden
        viewer_client = APIClient()
        viewer_client.force_authenticate(user=self.viewer)
        v_res = viewer_client.post(
            f"/api/v1/gst/returns/gstr3b/{self.company.id}/save-draft/",
            {"period": "082026", "overrides": {}},
            format="json",
        )
        self.assertEqual(v_res.status_code, 403)

        # Cross-tenant isolation
        other_client = APIClient()
        other_client.force_authenticate(user=self.other_user)
        o_res = other_client.get(f"/api/v1/gst/overview/{self.company.id}/")
        self.assertIn(o_res.status_code, (403, 404))

        # Filed lock blocks editing
        GSTFilingRecord.objects.create(
            company=self.company,
            gst_registration=self.reg,
            return_type="GSTR3B",
            return_period="082026",
            status="FILED",
            arn="AA090826123456Z",
        )
        locked_res = self.client.post(
            f"/api/v1/gst/returns/gstr3b/{self.company.id}/save-draft/",
            {"period": "082026", "overrides": {"table_5_1": {"late_fee": {"cgst": 10}}}},
            format="json",
        )
        self.assertEqual(locked_res.status_code, 400)


from rest_framework.test import APITestCase
from decimal import Decimal


class GSTUnifiedWorkspaceAuditRegressionTests(APITestCase):
    """
    Round 2.5 Independent Functional, Accounting & Compliance Audit Regression Tests.
    """

    def setUp(self):
        from apps.companies.models import Company, UserCompany
        from apps.gst.models import GSTRegistration
        from apps.ledgers.models import LedgerGroup, Ledger
        from apps.inventory.models import Product
        from django.contrib.auth import get_user_model
        import uuid

        User = get_user_model()
        self.sandbox_id = "4e62863a-08f9-4e99-b0bd-64873acfdd33"
        self.user = User.objects.create_user(email="r25audit@apexbelting.demo", password="AuditPassword123!")
        self.company, _ = Company.objects.get_or_create(
            id=uuid.UUID(self.sandbox_id),
            defaults={
                "name": "Apex Belting & Industrial Store (Demo)",
                "legal_name": "Apex Belting & Industrial Store (Demo)",
                "gstin": "09AAACA1234A1Z5",
                "state_code": "09",
            },
        )
        assert str(self.company.id) == self.sandbox_id, "ABORT: Tests may ONLY run against Apex Belting Store sandbox!"
        UserCompany.objects.get_or_create(user=self.user, company=self.company, defaults={"role": "OWNER"})
        self.reg1 = GSTRegistration.objects.create(
            company=self.company,
            gstin="09AAACA1234A1Z5",
            legal_name="Apex Belting UP",
            state_code="09",
            state_name="Uttar Pradesh",
            taxpayer_type="REGULAR",
            status="ACTIVE",
            is_primary=True,
        )
        self.reg2 = GSTRegistration.objects.create(
            company=self.company,
            gstin="27AAACA1234A1Z8",
            legal_name="Apex Belting MH",
            state_code="27",
            state_name="Maharashtra",
            taxpayer_type="REGULAR",
            status="ACTIVE",
            is_primary=False,
        )
        self.debtors = LedgerGroup.objects.create(company=self.company, name="Audit Debtors", nature="ASSET")
        self.creditors = LedgerGroup.objects.create(company=self.company, name="Audit Creditors", nature="LIABILITY")
        self.cust_intra = Ledger.objects.create(company=self.company, group=self.debtors, name="UP Buyer", gstin="09AAACB1111B1Z2", state_code="09", ledger_type="CUSTOMER")
        self.cust_inter = Ledger.objects.create(company=self.company, group=self.debtors, name="MH Buyer", gstin="27AAACC2222C1Z3", state_code="27", ledger_type="CUSTOMER")
        self.supplier = Ledger.objects.create(company=self.company, group=self.creditors, name="UP Vendor", gstin="09AAACD3333D1Z4", state_code="09", ledger_type="SUPPLIER")
        self.prod_18 = Product.objects.create(company=self.company, name="Industrial Belt 18", sku="AUDIT-BELT-18", hsn_code="4010", gst_rate=Decimal("18.00"))
        self.prod_0 = Product.objects.create(company=self.company, name="Exempt Item 0", sku="AUDIT-EXEMPT-0", hsn_code="1001", gst_rate=Decimal("0.00"))
        self.client.force_authenticate(user=self.user)

    def test_table4b_reversal_syncs_official_json(self):
        url = f"/api/v1/gst/returns/gstr3b/{self.company.id}/save-draft/"
        res = self.client.post(url, {
            "period": "082026",
            "registration_id": str(self.reg1.id),
            "overrides": {
                "table_4_itc": {
                    "itc_available": {
                        "all_other_itc": {"taxable_value": 10000, "igst": 500, "cgst": 400, "sgst": 400, "cess": 0}
                    },
                    "itc_reversed": {
                        "as_per_rules_38_42_43_sec_17_5": {"igst": 200, "cgst": 100, "sgst": 100, "cess": 0}
                    },
                }
            },
        }, format="json")
        self.assertEqual(res.status_code, 200)
        rule42 = res.data["data"]["official_gstr3b_json"]["itc_elg"]["itc_rev"]["rule42_43"]
        self.assertEqual(rule42["iamt"], 200.0)
        self.assertEqual(rule42["camt"], 100.0)
        self.assertEqual(rule42["samt"], 100.0)
        self.assertEqual(res.data["data"]["table_4_itc"]["net_itc_available"]["igst"], 300.0)
        self.assertEqual(res.data["data"]["table_4_itc"]["net_itc_available"]["cgst"], 300.0)

    def test_table311_eco_and_table32_comp_uin_official_json(self):
        url = f"/api/v1/gst/returns/gstr3b/{self.company.id}/save-draft/"
        res = self.client.post(url, {
            "period": "082026",
            "registration_id": str(self.reg1.id),
            "overrides": {
                "table_3_1_1": {
                    "eco_supplies_9_5": {"taxable_value": 5000, "igst": 900, "cgst": 0, "sgst": 0, "cess": 0},
                    "supplies_through_eco": {"taxable_value": 3000},
                },
                "table_3_2": {
                    "supplies_to_composition": {"details": [{"pos": "29", "txval": 2000, "iamt": 360}]},
                    "supplies_to_uin": {"details": [{"pos": "07", "txval": 1000, "iamt": 180}]},
                },
            },
        }, format="json")
        self.assertEqual(res.status_code, 200)
        official = res.data["data"]["official_gstr3b_json"]
        self.assertEqual(official["eco_dtls"]["eco_sup"]["txval"], 5000.0)
        self.assertEqual(official["eco_dtls"]["eco_sup"]["iamt"], 900.0)
        self.assertEqual(official["eco_dtls"]["eco_reg_sup"]["txval"], 3000.0)
        self.assertEqual(official["inter_sup"]["comp_details"], [{"pos": "29", "txval": 2000.0, "iamt": 360.0}])
        self.assertEqual(official["inter_sup"]["uin_details"], [{"pos": "07", "txval": 1000.0, "iamt": 180.0}])

    def test_unknown_override_table_and_field_rejected_400(self):
        url = f"/api/v1/gst/returns/gstr3b/{self.company.id}/save-draft/"
        r1 = self.client.post(url, {"period": "082026", "overrides": {"table_99_fake": {"x": 1}}}, format="json")
        self.assertEqual(r1.status_code, 400)
        r2 = self.client.post(url, {"period": "082026", "overrides": {"table_3_1": {"unknown_row": {"taxable_value": 100}}}}, format="json")
        self.assertEqual(r2.status_code, 400)
        r3 = self.client.post(url, {"period": "082026", "overrides": {"table_3_1": {"outward_taxable_supplies": {"bad_field": 10}}}}, format="json")
        self.assertEqual(r3.status_code, 400)

    def test_optimistic_concurrency_conflict_409(self):
        get_url = f"/api/v1/gst/returns/gstr3b/{self.company.id}/?period=082026&registration_id={self.reg1.id}"
        save_url = f"/api/v1/gst/returns/gstr3b/{self.company.id}/save-draft/"
        r_save1 = self.client.post(save_url, {
            "period": "082026",
            "registration_id": str(self.reg1.id),
            "overrides": {"table_5_1": {"interest": {"igst": 50}}},
        }, format="json")
        self.assertEqual(r_save1.status_code, 200)
        stale_ts = r_save1.data["workspace"]["updated_at"]

        r_save2 = self.client.post(save_url, {
            "period": "082026",
            "registration_id": str(self.reg1.id),
            "expected_updated_at": stale_ts,
            "overrides": {"table_5_1": {"interest": {"igst": 75}}},
        }, format="json")
        self.assertEqual(r_save2.status_code, 200)
        self.assertNotEqual(r_save2.data["workspace"]["updated_at"], stale_ts)

        # Concurrent stale session attempt with stale_ts must fail with 409 Conflict
        r_conflict = self.client.post(save_url, {
            "period": "082026",
            "registration_id": str(self.reg1.id),
            "expected_updated_at": stale_ts,
            "overrides": {"table_5_1": {"interest": {"igst": 99}}},
        }, format="json")
        self.assertEqual(r_conflict.status_code, 409)
        self.assertEqual(r_conflict.data["code"], "CONFLICT")
        r_get = self.client.get(get_url)
        self.assertEqual(r_get.data["data"]["table_5_1"]["interest"]["igst"], 75.0)

    def test_audit_log_recorded_on_save_and_reset(self):
        from apps.gst.models import GSTAuditLog
        save_url = f"/api/v1/gst/returns/gstr3b/{self.company.id}/save-draft/"
        r1 = self.client.post(save_url, {
            "period": "082026",
            "registration_id": str(self.reg1.id),
            "overrides": {"table_5_1": {"late_fee": {"cgst": 100, "sgst": 100}}},
        }, format="json")
        self.assertEqual(r1.status_code, 200)
        r2 = self.client.post(save_url, {
            "period": "082026",
            "registration_id": str(self.reg1.id),
            "reset": True,
        }, format="json")
        self.assertEqual(r2.status_code, 200)
        actions = list(GSTAuditLog.objects.filter(company=self.company).values_list("action", flat=True))
        self.assertIn("GSTR3B_DRAFT_SAVED", actions)
        self.assertIn("GSTR3B_DRAFT_RESET", actions)

    def test_accounting_scenarios_interstate_rcm_credit_note_exempt_cancelled_and_period_isolation(self):
        from datetime import date
        from apps.accounting.models import Voucher, VoucherItem
        from apps.gst.services.returns_service import GSTReturnsService

        # 1. Intra-state sale in 082026 (10,000 + 900 CGST + 900 SGST)
        v_intra = Voucher.objects.create(
            company=self.company, voucher_type="SALES", voucher_number="S-INTRA-1",
            voucher_date=date(2026, 8, 5), party_ledger=self.cust_intra,
            total_amount=Decimal("11800.00"), created_by=self.user, status="POSTED",
        )
        VoucherItem.objects.create(
            voucher=v_intra, product=self.prod_18, quantity=Decimal("1.00"), rate=Decimal("10000.00"),
            taxable_amount=Decimal("10000.00"), gst_rate=Decimal("18.00"),
            cgst_rate=Decimal("9.00"), cgst_amount=Decimal("900.00"),
            sgst_rate=Decimal("9.00"), sgst_amount=Decimal("900.00"),
            total_amount=Decimal("11800.00"), hsn_code="4010",
        )

        # 2. Inter-state sale in 082026 (5,000 + 900 IGST)
        v_inter = Voucher.objects.create(
            company=self.company, voucher_type="SALES", voucher_number="S-INTER-1",
            voucher_date=date(2026, 8, 10), party_ledger=self.cust_inter,
            total_amount=Decimal("5900.00"), created_by=self.user, status="POSTED",
        )
        VoucherItem.objects.create(
            voucher=v_inter, product=self.prod_18, quantity=Decimal("1.00"), rate=Decimal("5000.00"),
            taxable_amount=Decimal("5000.00"), gst_rate=Decimal("18.00"),
            igst_rate=Decimal("18.00"), igst_amount=Decimal("900.00"),
            total_amount=Decimal("5900.00"), hsn_code="4010",
        )

        # 3. Credit note in 082026 against intra-state sale (-1,000 - 90 CGST - 90 SGST)
        v_cn = Voucher.objects.create(
            company=self.company, voucher_type="CREDIT_NOTE", voucher_number="CN-1",
            original_invoice=v_intra, voucher_date=date(2026, 8, 12), party_ledger=self.cust_intra,
            total_amount=Decimal("1180.00"), created_by=self.user, status="POSTED",
        )
        VoucherItem.objects.create(
            voucher=v_cn, product=self.prod_18, quantity=Decimal("1.00"), rate=Decimal("1000.00"),
            taxable_amount=Decimal("1000.00"), gst_rate=Decimal("18.00"),
            cgst_rate=Decimal("9.00"), cgst_amount=Decimal("90.00"),
            sgst_rate=Decimal("9.00"), sgst_amount=Decimal("90.00"),
            total_amount=Decimal("1180.00"), hsn_code="4010",
        )

        # 4. Exempt/Nil sale in 082026 (2,000)
        v_nil = Voucher.objects.create(
            company=self.company, voucher_type="SALES", voucher_number="S-NIL-1",
            voucher_date=date(2026, 8, 15), party_ledger=self.cust_intra,
            total_amount=Decimal("2000.00"), created_by=self.user, status="POSTED",
        )
        VoucherItem.objects.create(
            voucher=v_nil, product=self.prod_0, quantity=Decimal("1.00"), rate=Decimal("2000.00"),
            taxable_amount=Decimal("2000.00"), gst_rate=Decimal("0.00"),
            total_amount=Decimal("2000.00"), hsn_code="1001",
        )

        # 5. Purchase with RCM in 082026 (4,000 + 360 CGST + 360 SGST)
        v_rcm = Voucher.objects.create(
            company=self.company, voucher_type="PURCHASE", voucher_number="P-RCM-1",
            voucher_date=date(2026, 8, 18), party_ledger=self.supplier,
            total_amount=Decimal("4000.00"), is_reverse_charge=True,
            created_by=self.user, status="POSTED",
        )
        VoucherItem.objects.create(
            voucher=v_rcm, product=self.prod_18, quantity=Decimal("1.00"), rate=Decimal("4000.00"),
            taxable_amount=Decimal("4000.00"), gst_rate=Decimal("18.00"),
            cgst_rate=Decimal("9.00"), cgst_amount=Decimal("360.00"),
            sgst_rate=Decimal("9.00"), sgst_amount=Decimal("360.00"),
            total_amount=Decimal("4000.00"), hsn_code="4010",
        )

        # 6. Cancelled sale in 082026 (must be ignored)
        v_cancel = Voucher.objects.create(
            company=self.company, voucher_type="SALES", voucher_number="S-CANCEL-1",
            voucher_date=date(2026, 8, 20), party_ledger=self.cust_intra,
            total_amount=Decimal("59000.00"), created_by=self.user, status="CANCELLED",
        )
        VoucherItem.objects.create(
            voucher=v_cancel, product=self.prod_18, quantity=Decimal("1.00"), rate=Decimal("50000.00"),
            taxable_amount=Decimal("50000.00"), gst_rate=Decimal("18.00"),
            cgst_amount=Decimal("4500.00"), sgst_amount=Decimal("4500.00"),
            total_amount=Decimal("59000.00"), hsn_code="4010",
        )

        # 7. Sale in different period 092026 (must be excluded from 082026)
        v_sep = Voucher.objects.create(
            company=self.company, voucher_type="SALES", voucher_number="S-SEP-1",
            voucher_date=date(2026, 9, 2), party_ledger=self.cust_intra,
            total_amount=Decimal("11800.00"), created_by=self.user, status="POSTED",
        )
        VoucherItem.objects.create(
            voucher=v_sep, product=self.prod_18, quantity=Decimal("1.00"), rate=Decimal("10000.00"),
            taxable_amount=Decimal("10000.00"), gst_rate=Decimal("18.00"),
            cgst_amount=Decimal("900.00"), sgst_amount=Decimal("900.00"),
            total_amount=Decimal("11800.00"), hsn_code="4010",
        )

        b = GSTReturnsService.prepare_gstr3b(self.company, self.reg1, "082026")
        out = b["table_3_1"]["outward_taxable_supplies"]
        self.assertEqual(out["taxable_value"], 14000.0)  # 10000 + 5000 - 1000
        self.assertEqual(out["igst"], 900.0)
        self.assertEqual(out["cgst"], 810.0)  # 900 - 90
        self.assertEqual(out["sgst"], 810.0)
        self.assertEqual(b["table_3_1"]["nil_exempt_supplies"]["taxable_value"], 2000.0)
        self.assertEqual(b["table_3_1"]["inward_rcm_supplies"]["taxable_value"], 4000.0)
        self.assertEqual(b["table_3_1"]["inward_rcm_supplies"]["cgst"], 360.0)

    def test_registration_isolation_within_same_company(self):
        import uuid
        save_url = f"/api/v1/gst/returns/gstr3b/{self.company.id}/save-draft/"
        r1 = self.client.post(save_url, {
            "period": "082026",
            "registration_id": str(self.reg1.id),
            "overrides": {"table_5_1": {"interest": {"igst": 123}}},
        }, format="json")
        self.assertEqual(r1.status_code, 200)

        r2_get = self.client.get(f"/api/v1/gst/returns/gstr3b/{self.company.id}/?period=082026&registration_id={self.reg2.id}")
        self.assertEqual(r2_get.status_code, 200)
        self.assertEqual(r2_get.data["manual_overrides"], {})
        self.assertEqual(r2_get.data["data"]["table_5_1"]["interest"]["igst"], 0.0)

        r_bad = self.client.get(f"/api/v1/gst/returns/gstr3b/{self.company.id}/?period=082026&registration_id={uuid.uuid4()}")
        self.assertEqual(r_bad.status_code, 404)
