from datetime import date
from decimal import Decimal
from django.db.models import Sum
from django.test import TestCase
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounting.models import FinancialYear, LedgerEntry, Voucher
from apps.companies.models import Company, CompanySettings, UserCompany
from apps.inventory.models import BillOfMaterials, InventoryEntry, ManufacturingJournal, Product, Warehouse
from apps.ledgers.models import Ledger, LedgerGroup


class ManufacturingBOMTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="mfg_owner@example.com", password="StrongPassword@123")
        self.viewer = User.objects.create_user(email="mfg_viewer@example.com", password="StrongPassword@123")
        self.other_user = User.objects.create_user(email="mfg_other@example.com", password="StrongPassword@123")

        self.company = Company.objects.create(name="Belting Plant Pvt Ltd", gstin="09MFGPL1234F1Z1")
        CompanySettings.objects.create(company=self.company, allow_negative_stock=False)
        UserCompany.objects.create(user=self.owner, company=self.company, role="OWNER")
        UserCompany.objects.create(user=self.viewer, company=self.company, role="VIEWER")

        self.other_company = Company.objects.create(name="Other Plant", gstin="09OTHER1234F1Z2")
        UserCompany.objects.create(user=self.other_user, company=self.other_company, role="OWNER")

        FinancialYear.objects.create(
            company=self.company,
            code="FY26-27",
            start_date=date(2026, 4, 1),
            end_date=date(2027, 3, 31),
        )

        self.wh = Warehouse.objects.create(company=self.company, name="Plant Godown", is_active=True)

        self.rubber = Product.objects.create(
            company=self.company,
            name="Natural Rubber Sheet",
            sku="RAW-RUB-01",
            unit="KG",
            purchase_price=Decimal("200.00"),
            selling_price=Decimal("250.00"),
            stock_quantity=Decimal("100.00"),
        )
        InventoryEntry.objects.create(
            company=self.company,
            product=self.rubber,
            warehouse=self.wh,
            movement_type="IN",
            quantity=Decimal("100.00"),
            rate=Decimal("200.00"),
            total_value=Decimal("20000.00"),
        )

        self.cord = Product.objects.create(
            company=self.company,
            name="Polyester Cord",
            sku="RAW-CRD-01",
            unit="MTR",
            purchase_price=Decimal("50.00"),
            selling_price=Decimal("70.00"),
            stock_quantity=Decimal("200.00"),
        )
        InventoryEntry.objects.create(
            company=self.company,
            product=self.cord,
            warehouse=self.wh,
            movement_type="IN",
            quantity=Decimal("200.00"),
            rate=Decimal("50.00"),
            total_value=Decimal("10000.00"),
        )

        self.belt = Product.objects.create(
            company=self.company,
            name="Finished V-Belt B52",
            sku="FIN-BELT-B52",
            unit="PCS",
            purchase_price=Decimal("0.00"),
            selling_price=Decimal("900.00"),
            stock_quantity=Decimal("0.00"),
        )
        self.scrap = Product.objects.create(
            company=self.company,
            name="Rubber Trim Scrap",
            sku="SCRAP-01",
            unit="KG",
            purchase_price=Decimal("0.00"),
            selling_price=Decimal("20.00"),
            stock_quantity=Decimal("0.00"),
        )

        exp_grp = LedgerGroup.objects.create(company=self.company, name="Direct Expenses", nature="EXPENSE")
        self.wages_ledger = Ledger.objects.create(
            company=self.company, group=exp_grp, name="Factory Wages", ledger_type="GENERAL"
        )

        self.client = APIClient()
        self.client.force_authenticate(user=self.owner)

    def test_bom_creation_manufacturing_posting_double_entry_and_reversal(self):
        # 1. Create BOM: 10 Belts need 20 KG Rubber + 40 MTR Cord
        bom_res = self.client.post(
            f"/api/v1/inventory/boms/{self.company.id}/",
            {
                "finished_product_id": str(self.belt.id),
                "name": "Standard B52 Mix",
                "output_quantity": "10",
                "items": [
                    {"raw_material_id": str(self.rubber.id), "quantity": "20", "scrap_percent": "0"},
                    {"raw_material_id": str(self.cord.id), "quantity": "40", "scrap_percent": "0"},
                ],
            },
            format="json",
        )
        self.assertEqual(bom_res.status_code, status.HTTP_201_CREATED)
        bom_id = bom_res.data["data"]["id"]

        # 2. Post Manufacturing Journal for 10 Belts with ₹500 Factory Wages & 5% Scrap By-Product
        # Raw Cost = (20 * 200) + (40 * 50) = 4000 + 2000 = 6000
        # Overheads = 500 -> Total Input = 6500
        # By-product (5% of 6500) = 325 -> Effective Finished Cost = 6175 -> Unit Cost = 617.50
        mfg_res = self.client.post(
            f"/api/v1/inventory/manufacturing/{self.company.id}/",
            {
                "finished_product_id": str(self.belt.id),
                "bom_id": bom_id,
                "destination_warehouse_id": str(self.wh.id),
                "quantity_produced": "10",
                "date": "2026-04-15",
                "consumptions": [
                    {"raw_material_id": str(self.rubber.id), "quantity": "20"},
                    {"raw_material_id": str(self.cord.id), "quantity": "40"},
                ],
                "additional_costs": [
                    {"expense_ledger_id": str(self.wages_ledger.id), "description": "Moulding Labour", "amount": "500.00"},
                ],
                "byproducts": [
                    {"product_id": str(self.scrap.id), "quantity": "2", "cost_allocation_percent": "5.00"},
                ],
                "batch_number": "LOT-2026-01",
            },
            format="json",
        )
        self.assertEqual(mfg_res.status_code, status.HTTP_201_CREATED)
        j_data = mfg_res.data["data"]
        self.assertEqual(Decimal(j_data["raw_material_cost"]), Decimal("6000.00"))
        self.assertEqual(Decimal(j_data["additional_cost"]), Decimal("500.00"))
        self.assertEqual(Decimal(j_data["byproduct_credit"]), Decimal("325.00"))
        self.assertEqual(Decimal(j_data["total_effective_cost"]), Decimal("6175.00"))
        self.assertEqual(Decimal(j_data["effective_unit_cost"]), Decimal("617.5000"))

        # Verify stock quantities updated atomically
        self.rubber.refresh_from_db()
        self.cord.refresh_from_db()
        self.belt.refresh_from_db()
        self.scrap.refresh_from_db()
        self.assertEqual(self.rubber.stock_quantity, Decimal("80.00"))
        self.assertEqual(self.cord.stock_quantity, Decimal("160.00"))
        self.assertEqual(self.belt.stock_quantity, Decimal("10.00"))
        self.assertEqual(self.belt.purchase_price, Decimal("617.50"))
        self.assertEqual(self.scrap.stock_quantity, Decimal("2.00"))

        # Verify Double-Entry Equilibrium on linked overhead Voucher (Total Debits == Total Credits)
        vch = Voucher.objects.get(id=j_data["voucher_id"])
        dr = LedgerEntry.objects.filter(voucher=vch).aggregate(s=Sum("debit_amount"))["s"]
        cr = LedgerEntry.objects.filter(voucher=vch).aggregate(s=Sum("credit_amount"))["s"]
        self.assertEqual(dr, Decimal("500.00"))
        self.assertEqual(cr, Decimal("500.00"))

        # 3. Negative stock policy blocks consuming more than available (zero partial mutations)
        fail_res = self.client.post(
            f"/api/v1/inventory/manufacturing/{self.company.id}/",
            {
                "finished_product_id": str(self.belt.id),
                "quantity_produced": "100",
                "date": "2026-04-16",
                "consumptions": [
                    {"raw_material_id": str(self.rubber.id), "quantity": "500"},
                ],
            },
            format="json",
        )
        self.assertEqual(fail_res.status_code, status.HTTP_400_BAD_REQUEST)
        self.rubber.refresh_from_db()
        self.assertEqual(self.rubber.stock_quantity, Decimal("80.00"))

        # 4. Tenant isolation & Viewer role guard
        self.client.force_authenticate(user=self.viewer)
        self.assertEqual(
            self.client.post(
                f"/api/v1/inventory/manufacturing/{self.company.id}/{j_data['id']}/cancel/",
                {},
                format="json",
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.client.force_authenticate(user=self.other_user)
        self.assertEqual(
            self.client.get(f"/api/v1/inventory/manufacturing/{self.company.id}/").status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # 5. Atomic Cancel / Reversal restores raw materials and reverses finished goods + voucher
        self.client.force_authenticate(user=self.owner)
        can_res = self.client.post(
            f"/api/v1/inventory/manufacturing/{self.company.id}/{j_data['id']}/cancel/",
            {},
            format="json",
        )
        self.assertEqual(can_res.status_code, status.HTTP_200_OK)
        self.assertEqual(can_res.data["data"]["status"], "CANCELLED")
        self.rubber.refresh_from_db()
        self.cord.refresh_from_db()
        self.belt.refresh_from_db()
        self.scrap.refresh_from_db()
        vch.refresh_from_db()
        self.assertEqual(self.rubber.stock_quantity, Decimal("100.00"))
        self.assertEqual(self.cord.stock_quantity, Decimal("200.00"))
        self.assertEqual(self.belt.stock_quantity, Decimal("0.00"))
        self.assertEqual(self.scrap.stock_quantity, Decimal("0.00"))
        self.assertEqual(vch.status, "CANCELLED")
