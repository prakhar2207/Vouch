import datetime
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from django.db import close_old_connections, connection
from django.test import TransactionTestCase, override_settings
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounting.models import FinancialYear, LedgerEntry, Voucher
from apps.accounting.services.statement_matching_service import CounterpartyStatementMatchingService
from apps.accounting.services.statement_perspective_service import StatementPerspectiveService
from apps.accounting.statement_recon_models import (
    InternalStatementSnapshot,
    StatementDiscrepancy,
    StatementImportBatch,
    StatementLine,
    StatementMatch,
    StatementMatchLine,
    StatementReconciliation,
)
from apps.companies.models import Company, UserCompany
from apps.ledgers.models import Ledger, LedgerGroup


def _is_postgres():
    return connection.vendor == "postgresql"


@override_settings(SECURE_SSL_REDIRECT=False)
class CounterpartyStatementPostgresConcurrencyTests(TransactionTestCase):
    """
    Real multi-threaded PostgreSQL concurrency certification for Counterparty Statement Reconciliation.
    Uses separate DB connections per thread (`close_old_connections()`) to verify `select_for_update()`
    row locking and zero over-allocation under concurrent contention.
    """

    def setUp(self):
        if os.environ.get("REQUIRE_POSTGRES_CONCURRENCY_TESTS") == "1":
            self.assertEqual(connection.vendor, "postgresql", "PostgreSQL is required for concurrency certification.")
        self.user1 = User.objects.create_user(email="pg1@recon.test", password="Password123!", role="OWNER")
        self.user2 = User.objects.create_user(email="pg2@recon.test", password="Password123!", role="ACCOUNTANT")
        self.company = Company.objects.create(name="PG Concurrency Co")
        UserCompany.objects.create(user=self.user1, company=self.company, role="OWNER")
        UserCompany.objects.create(user=self.user2, company=self.company, role="ACCOUNTANT")
        self.fy = FinancialYear.objects.create(
            company=self.company,
            name="FY 2026-27",
            start_date=datetime.date(2026, 4, 1),
            end_date=datetime.date(2027, 3, 31),
        )
        self.grp_cred = LedgerGroup.objects.create(company=self.company, name="Sundry Creditors", nature="LIABILITY")
        self.grp_exp = LedgerGroup.objects.create(company=self.company, name="Purchase Accounts", nature="EXPENSE")
        self.supplier = Ledger.objects.create(
            company=self.company, group=self.grp_cred, name="PG Supplier", ledger_type="SUPPLIER", opening_balance=Decimal("0.00")
        )
        self.purchase_ac = Ledger.objects.create(
            company=self.company, group=self.grp_exp, name="Purchases", ledger_type="GENERAL", opening_balance=Decimal("0.00")
        )

    def _create_base_recon(self):
        v1 = Voucher.objects.create(
            company=self.company, financial_year=self.fy, voucher_type="PURCHASE", voucher_number="PUR-PG-1",
            voucher_date=datetime.date(2026, 4, 5), party_ledger=self.supplier,
            total_amount=Decimal("10000.00"), status="POSTED", created_by=self.user1,
        )
        LedgerEntry.objects.create(company=self.company, voucher=v1, ledger=self.purchase_ac, debit_amount=Decimal("10000.00"), credit_amount=Decimal("0.00"))
        LedgerEntry.objects.create(company=self.company, voucher=v1, ledger=self.supplier, debit_amount=Decimal("0.00"), credit_amount=Decimal("10000.00"))

        v2 = Voucher.objects.create(
            company=self.company, financial_year=self.fy, voucher_type="PURCHASE", voucher_number="PUR-PG-2",
            voucher_date=datetime.date(2026, 4, 6), party_ledger=self.supplier,
            total_amount=Decimal("10000.00"), status="POSTED", created_by=self.user1,
        )
        LedgerEntry.objects.create(company=self.company, voucher=v2, ledger=self.purchase_ac, debit_amount=Decimal("10000.00"), credit_amount=Decimal("0.00"))
        LedgerEntry.objects.create(company=self.company, voucher=v2, ledger=self.supplier, debit_amount=Decimal("0.00"), credit_amount=Decimal("10000.00"))

        recon = StatementReconciliation.objects.create(
            company=self.company, party_ledger=self.supplier, reconciliation_type="SUPPLIER",
            period_start=datetime.date(2026, 4, 1), period_end=datetime.date(2026, 4, 30), created_by=self.user1,
        )
        batch = StatementImportBatch.objects.create(
            reconciliation=recon, company=self.company, original_filename="pg.csv", file_type="CSV", file_hash="pg1"
        )
        ext1 = StatementLine.objects.create(
            reconciliation=recon, import_batch=batch, company=self.company, row_number=1,
            transaction_date=datetime.date(2026, 4, 5), external_reference="EXT-PG-1",
            raw_debit=Decimal("10000.00"), canonical_signed_amount=Decimal("-10000.00"),
        )
        ext2 = StatementLine.objects.create(
            reconciliation=recon, import_batch=batch, company=self.company, row_number=2,
            transaction_date=datetime.date(2026, 4, 6), external_reference="EXT-PG-2",
            raw_debit=Decimal("10000.00"), canonical_signed_amount=Decimal("-10000.00"),
        )
        StatementPerspectiveService.generate_internal_snapshot(recon)
        int1 = InternalStatementSnapshot.objects.get(reconciliation=recon, voucher=v1)
        int2 = InternalStatementSnapshot.objects.get(reconciliation=recon, voucher=v2)
        return recon, ext1, ext2, int1, int2

    def _run_concurrent(self, fn1, fn2):
        def wrap(fn):
            close_old_connections()
            try:
                return fn()
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(wrap, fn1)
            f2 = pool.submit(wrap, fn2)
            return f1.result(), f2.result()

    @unittest.skipUnless(_is_postgres() or os.environ.get("REQUIRE_POSTGRES_CONCURRENCY_TESTS") == "1", "Requires PostgreSQL")
    def test_pg_concurrent_same_external_and_internal_manual_allocation(self):
        recon, ext1, ext2, int1, int2 = self._create_base_recon()

        def act(user, int_line):
            c = APIClient()
            c.force_authenticate(user)
            return c.post(
                f"/api/v1/accounting/statement-reconciliations/{recon.id}/matches/manual/",
                {"external_line_ids": [str(ext1.id)], "internal_line_ids": [str(int_line.id)]},
                format="json", HTTP_X_COMPANY_ID=str(self.company.id),
            ).status_code

        # Two users allocate the SAME external line concurrently
        s1, s2 = self._run_concurrent(lambda: act(self.user1, int1), lambda: act(self.user2, int2))
        self.assertEqual(sorted([s1, s2]), [201, 400])
        self.assertEqual(StatementMatchLine.objects.filter(external_line=ext1, match__confirmation_status="CONFIRMED").count(), 1)

    @unittest.skipUnless(_is_postgres() or os.environ.get("REQUIRE_POSTGRES_CONCURRENCY_TESTS") == "1", "Requires PostgreSQL")
    def test_pg_concurrent_partial_allocations_exceeding_balance(self):
        recon, ext1, _, int1, _ = self._create_base_recon()

        def partial(user):
            c = APIClient()
            c.force_authenticate(user)
            return c.post(
                f"/api/v1/accounting/statement-reconciliations/{recon.id}/matches/manual/",
                {"external_line_ids": [str(ext1.id)], "internal_line_ids": [str(int1.id)], "allocated_amount": "6000.00"},
                format="json", HTTP_X_COMPANY_ID=str(self.company.id),
            ).status_code

        s1, s2 = self._run_concurrent(lambda: partial(self.user1), lambda: partial(self.user2))
        self.assertEqual(sorted([s1, s2]), [201, 400])

    @unittest.skipUnless(_is_postgres() or os.environ.get("REQUIRE_POSTGRES_CONCURRENCY_TESTS") == "1", "Requires PostgreSQL")
    def test_pg_concurrent_overlapping_suggestion_confirmation_and_rerun(self):
        recon, ext1, _, int1, int2 = self._create_base_recon()
        m1 = StatementMatch.objects.create(
            reconciliation=recon, company=self.company, match_type="ONE_TO_ONE", matching_method="AMOUNT_DATE",
            confidence_category="AMBIGUOUS", match_score=Decimal("74.00"), external_total=Decimal("10000.00"),
            internal_total=Decimal("10000.00"), confirmation_status="SUGGESTED",
        )
        StatementMatchLine.objects.create(match=m1, company=self.company, side="EXTERNAL", external_line=ext1, allocated_amount=Decimal("10000.00"))
        StatementMatchLine.objects.create(match=m1, company=self.company, side="INTERNAL", internal_line=int1, allocated_amount=Decimal("10000.00"))

        m2 = StatementMatch.objects.create(
            reconciliation=recon, company=self.company, match_type="ONE_TO_ONE", matching_method="AMOUNT_DATE",
            confidence_category="AMBIGUOUS", match_score=Decimal("74.00"), external_total=Decimal("10000.00"),
            internal_total=Decimal("10000.00"), confirmation_status="SUGGESTED",
        )
        StatementMatchLine.objects.create(match=m2, company=self.company, side="EXTERNAL", external_line=ext1, allocated_amount=Decimal("10000.00"))
        StatementMatchLine.objects.create(match=m2, company=self.company, side="INTERNAL", internal_line=int2, allocated_amount=Decimal("10000.00"))

        def confirm(user, mid):
            c = APIClient()
            c.force_authenticate(user)
            return c.post(
                f"/api/v1/accounting/statement-reconciliations/{recon.id}/matches/{mid}/decision/",
                {"action": "CONFIRM"}, format="json", HTTP_X_COMPANY_ID=str(self.company.id),
            ).status_code

        s1, s2 = self._run_concurrent(lambda: confirm(self.user1, m1.id), lambda: confirm(self.user2, m2.id))
        self.assertEqual(sorted([s1, s2]), [200, 400])

        # Re-running matching preserves the confirmed allocation and does not duplicate
        CounterpartyStatementMatchingService.run_matching(recon, actor=self.user1)
        self.assertEqual(StatementMatch.objects.filter(reconciliation=recon, confirmation_status="CONFIRMED").count(), 1)

    @unittest.skipUnless(_is_postgres() or os.environ.get("REQUIRE_POSTGRES_CONCURRENCY_TESTS") == "1", "Requires PostgreSQL")
    def test_pg_concurrent_finalization_and_duplicate_draft_voucher(self):
        recon, ext1, _, _, _ = self._create_base_recon()
        disc = StatementDiscrepancy.objects.create(
            reconciliation=recon, company=self.company, discrepancy_type="MISSING_IN_OUR_BOOKS",
            external_line=ext1, difference_amount=Decimal("-10000.00"), explanation="Missing bill",
        )

        def create_draft(user):
            c = APIClient()
            c.force_authenticate(user)
            return c.post(
                f"/api/v1/accounting/statement-reconciliations/{recon.id}/discrepancies/{disc.id}/resolve/",
                {"action": "CREATE_DRAFT_VOUCHER"}, format="json", HTTP_X_COMPANY_ID=str(self.company.id),
            ).status_code

        d1, d2 = self._run_concurrent(lambda: create_draft(self.user1), lambda: create_draft(self.user2))
        self.assertEqual(sorted([d1, d2]), [200, 400])

        def finalize(user):
            c = APIClient()
            c.force_authenticate(user)
            return c.post(
                f"/api/v1/accounting/statement-reconciliations/{recon.id}/finalize/",
                {"allow_partial": True}, format="json", HTTP_X_COMPANY_ID=str(self.company.id),
            ).status_code

        f1, f2 = self._run_concurrent(lambda: finalize(self.user1), lambda: finalize(self.user2))
        self.assertEqual(sorted([f1, f2]), [200, 400])
