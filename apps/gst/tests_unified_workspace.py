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
