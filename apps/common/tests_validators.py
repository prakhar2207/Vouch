from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.companies.models import Company, UserCompany
from apps.ledgers.models import Ledger, LedgerGroup


class FormValidationAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user = User.objects.create_user(
            email="validator-owner@srilekh-sandbox.local",
            password="StrongPassword123!",
        )
        self.company = Company.objects.create(
            name="Apex Belting & Industrial Store (Demo)",
            gstin="09AADCB2230M1Z7",
            state_code="09",
            phone="9876543210",
            email="apex@srilekh-sandbox.local",
        )
        UserCompany.objects.create(user=self.user, company=self.company, role="OWNER")
        self.debtors = LedgerGroup.objects.create(
            company=self.company,
            name="Sundry Debtors",
            nature="ASSET",
        )
        self.client.force_authenticate(user=self.user)

    def test_create_party_rejects_oversized_phone_and_invalid_email(self):
        res = self.client.post(
            f"/api/v1/ledgers/{self.company.id}/",
            {
                "name": "Bad Contact Customer",
                "ledger_type": "CUSTOMER",
                "group_name": "Sundry Debtors",
                "phone": "11121313121321231132132",
                "email": "mmmmmmmmm",
                "gstin": "09AADCB2230M1Z7",
                "state_code": "09",
            },
            format="json",
        )
        self.assertEqual(res.status_code, 400)
        self.assertFalse(res.data["success"])
        self.assertIn("phone", res.data["errors"])
        self.assertIn("email", res.data["errors"])
        self.assertFalse(Ledger.objects.filter(company=self.company, name="Bad Contact Customer").exists())

    def test_create_party_rejects_invalid_gstin_state_and_negative_limits(self):
        res = self.client.post(
            f"/api/v1/ledgers/{self.company.id}/",
            {
                "name": "Bad Credit Customer",
                "ledger_type": "CUSTOMER",
                "gstin": "27AADCB2230M1ZT",
                "state_code": "09",
                "discount_percent": "120",
                "credit_limit": "-500",
                "opening_balance": "-10",
            },
            format="json",
        )
        self.assertEqual(res.status_code, 400)
        errors = res.data["errors"]
        self.assertIn("gstin", errors)
        self.assertIn("discount_percent", errors)
        self.assertIn("credit_limit", errors)
        self.assertIn("opening_balance", errors)

    def test_create_and_patch_party_accepts_valid_inputs(self):
        create_res = self.client.post(
            f"/api/v1/ledgers/{self.company.id}/",
            {
                "name": "Valid Industrial Buyer",
                "ledger_type": "CUSTOMER",
                "group_name": "Sundry Debtors",
                "gstin": "09aadcb2230m1z7",
                "state_code": "09",
                "phone": "+91 98765 43210",
                "email": "buyer@example.com",
                "discount_percent": "5.5",
                "credit_limit": "50000",
                "credit_period_days": "30",
            },
            format="json",
        )
        self.assertEqual(create_res.status_code, 201, create_res.data)
        ledger_id = create_res.data["data"]["id"]

        bad_patch = self.client.patch(
            f"/api/v1/ledgers/{self.company.id}/{ledger_id}/",
            {"phone": "123", "email": "not-an-email"},
            format="json",
        )
        self.assertEqual(bad_patch.status_code, 400)
        self.assertIn("phone", bad_patch.data["errors"])
        self.assertIn("email", bad_patch.data["errors"])

        good_patch = self.client.patch(
            f"/api/v1/ledgers/{self.company.id}/{ledger_id}/",
            {"phone": "0522-2234567", "email": "accounts@buyer.co.in"},
            format="json",
        )
        self.assertEqual(good_patch.status_code, 200, good_patch.data)

    def test_company_update_validates_contact_gst_and_bank_fields(self):
        bad_res = self.client.patch(
            f"/api/v1/companies/{self.company.id}/",
            {
                "phone": "abcde",
                "bank_ifsc": "BADIFSC",
                "upi_id": "invalid_upi",
                "gstin": "27AADCB2230M1ZT",
                "state_code": "09",
            },
            format="json",
        )
        self.assertEqual(bad_res.status_code, 400)

        good_res = self.client.patch(
            f"/api/v1/companies/{self.company.id}/",
            {
                "phone": "9876543210",
                "bank_ifsc": "hdfc0001234",
                "upi_id": "apex@okhdfcbank",
                "gstin": "09AADCB2230M1Z7",
                "state_code": "09",
            },
            format="json",
        )
        self.assertEqual(good_res.status_code, 200, good_res.data)
        self.company.refresh_from_db()
        self.assertEqual(self.company.bank_ifsc, "HDFC0001234")
