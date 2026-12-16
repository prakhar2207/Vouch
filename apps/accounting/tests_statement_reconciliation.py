import datetime
import io
import time
from decimal import Decimal

import openpyxl
import pymupdf
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounting.models import FinancialYear, LedgerEntry, Voucher
from apps.accounting.services.statement_export_service import StatementExportService
from apps.accounting.services.statement_matching_service import CounterpartyStatementMatchingService
from apps.accounting.services.statement_parser_service import (
    StatementParserService,
    normalize_reference,
    parse_decimal_amount,
    parse_statement_date,
)
from apps.accounting.services.statement_perspective_service import StatementPerspectiveService
from apps.accounting.services.upload_security import UploadValidationError
from apps.accounting.statement_recon_models import (
    StatementDiscrepancy,
    StatementLine,
    StatementMatch,
    StatementReconciliation,
    StatementReconciliationAuditLog,
)
from apps.companies.models import Company, UserCompany
from apps.ledgers.models import Ledger, LedgerGroup


def _make_pdf_bytes(pages_lines):
    doc = pymupdf.open()
    for page_lines in pages_lines:
        page = doc.new_page()
        y = 50
        for line in page_lines:
            page.insert_text((40, y), line, fontsize=10)
            y += 16
    buf = doc.tobytes()
    doc.close()
    return buf


def _make_xlsx_bytes(sheets_dict):
    wb = openpyxl.Workbook()
    first = True
    for name, rows in sheets_dict.items():
        ws = wb.active if first else wb.create_sheet(name)
        ws.title = name
        first = False
        for r in rows:
            ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


class CounterpartyStatementParsingTests(TestCase):
    def test_amount_and_date_normalization(self):
        self.assertEqual(parse_decimal_amount("1,25,000.00"), (Decimal("125000.00"), ""))
        self.assertEqual(parse_decimal_amount("₹125,000.00"), (Decimal("125000.00"), ""))
        self.assertEqual(parse_decimal_amount("(5,000.00)"), (Decimal("-5000.00"), ""))
        self.assertEqual(parse_decimal_amount("12,500.50 Cr"), (Decimal("12500.50"), "CR"))
        self.assertEqual(normalize_reference("INV/2026/001"), "INV2026001")
        self.assertEqual(normalize_reference("INV-2026-001"), "INV2026001")

        d1, _ = parse_statement_date("15/04/2026")
        d2, _ = parse_statement_date("2026-04-15")
        d3, _ = parse_statement_date(46127)  # Excel serial
        self.assertEqual(d1, datetime.date(2026, 4, 15))
        self.assertEqual(d2, datetime.date(2026, 4, 15))
        self.assertEqual(d3, datetime.date(2026, 4, 15))

    def test_csv_xlsx_multipage_pdf_and_security_rejections(self):
        # CSV with BOM & semicolon
        csv_bytes = "\ufeffDate;Particulars;Vch No;Debit;Credit\n15-04-2026;Invoice;INV-100;0;50000\n".encode("utf-8")
        res_csv = StatementParserService.extract_tabular_data(csv_bytes, "CSV")
        self.assertEqual(len(res_csv["rows"]), 1)
        self.assertEqual(res_csv["parsing_status"], "PARSED")

        # Multi-sheet XLSX
        xlsx_bytes = _make_xlsx_bytes({
            "Summary": [["Info", "Test"]],
            "Ledger": [["Date", "Vch No", "Particulars", "Debit", "Credit"], ["16/04/2026", "INV-101", "Goods", 10000, 0]],
        })
        res_xlsx = StatementParserService.extract_tabular_data(xlsx_bytes, "XLSX", worksheet_name="Ledger")
        self.assertEqual(res_xlsx["available_worksheets"], ["Summary", "Ledger"])
        self.assertEqual(res_xlsx["worksheet_name"], "Ledger")
        self.assertEqual(len(res_xlsx["rows"]), 1)

        # Multi-page PDF
        pdf_bytes = _make_pdf_bytes([
            ["Date   Vch No   Particulars   Debit   Credit", "01/04/2026   INV-1   Sale   1000.00   0.00"],
            ["02/04/2026   PMT-1   Payment   0.00   1000.00"],
        ])
        res_pdf = StatementParserService.extract_tabular_data(pdf_bytes, "PDF")
        self.assertGreaterEqual(len(res_pdf["rows"]), 2)

        # Reject legacy .xls, corrupt xlsx, empty file
        with self.assertRaises(UploadValidationError):
            StatementParserService.validate_and_store_upload(SimpleUploadedFile("old.xls", b"dummy"), "c1", "b1")
        with self.assertRaises(UploadValidationError):
            StatementParserService.validate_and_store_upload(SimpleUploadedFile("bad.xlsx", b"not-a-zip"), "c1", "b1")
        with self.assertRaises(UploadValidationError):
            StatementParserService.validate_and_store_upload(SimpleUploadedFile("empty.csv", b""), "c1", "b1")


@override_settings(SECURE_SSL_REDIRECT=False)
class CounterpartyStatementEndToEndTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="owner@recon.test", password="Password123!", role="OWNER")
        self.viewer = User.objects.create_user(email="viewer@recon.test", password="Password123!", role="VIEWER")
        self.other_user = User.objects.create_user(email="other@recon.test", password="Password123!", role="OWNER")

        self.company = Company.objects.create(name="Recon Test Co", gstin="27AABCU9603R1ZM")
        self.other_company = Company.objects.create(name="Other Co")
        UserCompany.objects.create(user=self.owner, company=self.company, role="OWNER")
        UserCompany.objects.create(user=self.viewer, company=self.company, role="VIEWER")
        UserCompany.objects.create(user=self.other_user, company=self.other_company, role="OWNER")

        self.fy = FinancialYear.objects.create(
            company=self.company,
            name="FY 2026-27",
            start_date=datetime.date(2026, 4, 1),
            end_date=datetime.date(2027, 3, 31),
        )
        self.grp_cred = LedgerGroup.objects.create(company=self.company, name="Sundry Creditors", nature="LIABILITY")
        self.grp_debt = LedgerGroup.objects.create(company=self.company, name="Sundry Debtors", nature="ASSET")
        self.grp_exp = LedgerGroup.objects.create(company=self.company, name="Purchase Accounts", nature="EXPENSE")
        self.grp_inc = LedgerGroup.objects.create(company=self.company, name="Sales Accounts", nature="INCOME")
        self.grp_bank = LedgerGroup.objects.create(company=self.company, name="Bank Accounts", nature="ASSET")
        self.grp_tax = LedgerGroup.objects.create(company=self.company, name="Duties & Taxes", nature="LIABILITY")

        self.supplier = Ledger.objects.create(company=self.company, group=self.grp_cred, name="ABC Suppliers", ledger_type="SUPPLIER", gstin="27AAAAA0000A1Z5")
        self.customer = Ledger.objects.create(company=self.company, group=self.grp_debt, name="XYZ Buyers", ledger_type="CUSTOMER", gstin="27BBBBB0000B1Z5")
        self.purchase_ac = Ledger.objects.create(company=self.company, group=self.grp_exp, name="Purchases", ledger_type="GENERAL")
        self.sales_ac = Ledger.objects.create(company=self.company, group=self.grp_inc, name="Sales", ledger_type="GENERAL")
        self.bank_ac = Ledger.objects.create(company=self.company, group=self.grp_bank, name="HDFC Bank", ledger_type="BANK")
        self.tds_ac = Ledger.objects.create(company=self.company, group=self.grp_tax, name="TDS Payable", ledger_type="TAX")

        self.client = APIClient()
        self.client.force_authenticate(self.owner)

    def _post_voucher(self, vtype, vnum, vdate, party, total, dr_ledger, cr_ledger, ext_inv=None, status="POSTED", tds=Decimal("0.00")):
        v = Voucher.objects.create(
            company=self.company,
            financial_year=self.fy,
            voucher_type=vtype,
            voucher_number=vnum,
            external_invoice_number=ext_inv,
            voucher_date=vdate,
            party_ledger=party,
            total_amount=total,
            tds_amount=tds,
            status=status,
            created_by=self.owner,
        )
        LedgerEntry.objects.create(company=self.company, voucher=v, ledger=dr_ledger, debit_amount=total, credit_amount=Decimal("0.00"))
        LedgerEntry.objects.create(company=self.company, voucher=v, ledger=cr_ledger, debit_amount=Decimal("0.00"), credit_amount=total)
        return v

    def test_supplier_statement_workflow_and_exports(self):
        # Internal books: PUR-032 (ext INV-100) for 50,000; Payment PMT-010 for 20,000; Cancelled voucher ignored
        self._post_voucher("PURCHASE", "PUR-032", datetime.date(2026, 4, 5), self.supplier, Decimal("50000.00"), self.purchase_ac, self.supplier, ext_inv="INV-100")
        self._post_voucher("PAYMENT", "PMT-010", datetime.date(2026, 4, 10), self.supplier, Decimal("20000.00"), self.supplier, self.bank_ac, ext_inv="PMT-10")
        self._post_voucher("PURCHASE", "PUR-CAN", datetime.date(2026, 4, 12), self.supplier, Decimal("9999.00"), self.purchase_ac, self.supplier, status="CANCELLED")

        # Create reconciliation via API
        resp = self.client.post(
            "/api/v1/accounting/statement-reconciliations/",
            {
                "reconciliation_type": "SUPPLIER",
                "party_id": str(self.supplier.id),
                "period_start": "2026-04-01",
                "period_end": "2026-04-30",
                "external_opening_balance": "0.00",
                "external_closing_balance": "-28000.00",
            },
            format="json",
            HTTP_X_COMPANY_ID=str(self.company.id),
        )
        self.assertEqual(resp.status_code, 201)
        recon_id = resp.data["data"]["id"]

        # Supplier statement (from supplier perspective: Invoice is Debit, Payment & Credit Note are Credit)
        csv_content = (
            "Date,Vch No,Particulars,Debit,Credit\n"
            "05/04/2026,INV-100,Sales Invoice INV-100,50000.00,0.00\n"
            "10/04/2026,PMT-10,Payment Received,0.00,20000.00\n"
            "15/04/2026,CN-005,Credit Note for rebate,0.00,2000.00\n"
        ).encode("utf-8")
        up_resp = self.client.post(
            f"/api/v1/accounting/statement-reconciliations/{recon_id}/upload/",
            {"file": SimpleUploadedFile("supplier_stmt.csv", csv_content, content_type="text/csv")},
            HTTP_X_COMPANY_ID=str(self.company.id),
        )
        self.assertEqual(up_resp.status_code, 201)
        self.assertEqual(up_resp.data["data"]["line_count"], 3)

        # Duplicate upload detection
        up_dup = self.client.post(
            f"/api/v1/accounting/statement-reconciliations/{recon_id}/upload/",
            {"file": SimpleUploadedFile("supplier_stmt.csv", csv_content, content_type="text/csv")},
            HTTP_X_COMPANY_ID=str(self.company.id),
        )
        self.assertTrue(up_dup.data["data"]["duplicate_file_warning"])

        # Generate internal + run matching
        self.client.post(f"/api/v1/accounting/statement-reconciliations/{recon_id}/generate-internal/", {}, format="json", HTTP_X_COMPANY_ID=str(self.company.id))
        m_resp = self.client.post(f"/api/v1/accounting/statement-reconciliations/{recon_id}/run-matching/", {}, format="json", HTTP_X_COMPANY_ID=str(self.company.id))
        self.assertEqual(m_resp.status_code, 200)
        self.assertEqual(m_resp.data["data"]["matched_groups"], 2)
        self.assertEqual(Decimal(m_resp.data["data"]["closing_balance_difference"]), Decimal("2000.00"))

        recon = StatementReconciliation.objects.get(id=recon_id)
        self.assertTrue(StatementDiscrepancy.objects.filter(reconciliation=recon, discrepancy_type="CREDIT_NOTE_MISSING").exists())
        # Cancelled voucher must NOT be in internal snapshot
        self.assertFalse(recon.internal_lines.filter(voucher_number="PUR-CAN").exists())

        # Bulk confirm exact/high
        bulk = self.client.post(f"/api/v1/accounting/statement-reconciliations/{recon_id}/matches/bulk-confirm/", {"dry_run": False}, format="json", HTTP_X_COMPANY_ID=str(self.company.id))
        self.assertEqual(bulk.data["data"]["confirmed_count"], 2)

        # Finalize blocked while open discrepancy remains
        fin_block = self.client.post(f"/api/v1/accounting/statement-reconciliations/{recon_id}/finalize/", {"allow_partial": False}, format="json", HTTP_X_COMPANY_ID=str(self.company.id))
        self.assertEqual(fin_block.status_code, 400)

        # Create draft correction voucher for missing credit note (must stay DRAFT)
        disc = StatementDiscrepancy.objects.get(reconciliation=recon, discrepancy_type="CREDIT_NOTE_MISSING")
        res_disc = self.client.post(
            f"/api/v1/accounting/statement-reconciliations/{recon_id}/discrepancies/{disc.id}/resolve/",
            {"action": "CREATE_DRAFT_VOUCHER"},
            format="json",
            HTTP_X_COMPANY_ID=str(self.company.id),
        )
        self.assertEqual(res_disc.status_code, 200)
        disc.refresh_from_db()
        self.assertEqual(disc.draft_voucher.status, "DRAFT")

        # Finalize & Reopen creates v2 without overwriting v1
        fin_ok = self.client.post(f"/api/v1/accounting/statement-reconciliations/{recon_id}/finalize/", {"allow_partial": True}, format="json", HTTP_X_COMPANY_ID=str(self.company.id))
        self.assertEqual(fin_ok.status_code, 200)
        reopen = self.client.post(f"/api/v1/accounting/statement-reconciliations/{recon_id}/reopen/", {}, format="json", HTTP_X_COMPANY_ID=str(self.company.id))
        self.assertEqual(reopen.status_code, 201)
        self.assertEqual(reopen.data["data"]["version"], 2)

        # Excel (9 sheets), PDF, Clarification Report
        xlsx = StatementExportService.export_excel_bytes(recon)
        wb = openpyxl.load_workbook(io.BytesIO(xlsx))
        self.assertEqual(len(wb.sheetnames), 9)
        pdf = StatementExportService.export_pdf_bytes(recon)
        self.assertTrue(pdf.startswith(b"%PDF-"))
        clar = StatementExportService.build_clarification_report(recon)
        self.assertIn("subject", clar)
        self.assertGreater(StatementReconciliationAuditLog.objects.filter(reconciliation=recon).count(), 0)

    def test_customer_split_partial_tds_and_duplicates(self):
        # One invoice 75,000 + Two small invoices 20,000 & 30,000
        self._post_voucher("SALES", "INV-205", datetime.date(2026, 4, 5), self.customer, Decimal("75000.00"), self.customer, self.sales_ac)
        self._post_voucher("RECEIPT", "RCP-101", datetime.date(2026, 4, 10), self.customer, Decimal("30000.00"), self.bank_ac, self.customer)
        self._post_voucher("SALES", "INV-301", datetime.date(2026, 4, 12), self.customer, Decimal("20000.00"), self.customer, self.sales_ac)
        self._post_voucher("SALES", "INV-302", datetime.date(2026, 4, 13), self.customer, Decimal("30000.00"), self.customer, self.sales_ac)

        recon = StatementReconciliation.objects.create(
            company=self.company,
            party_ledger=self.customer,
            reconciliation_type="CUSTOMER",
            period_start=datetime.date(2026, 4, 1),
            period_end=datetime.date(2026, 4, 30),
            external_opening_balance=Decimal("0.00"),
            external_closing_balance=Decimal("94000.00"),
            created_by=self.owner,
        )
        # Customer statement (from customer perspective: Invoice is Credit, Payment is Debit)
        csv_bytes = (
            "Date,Vch No,Particulars,Debit,Credit\n"
            "05/04/2026,INV-205,Purchase Bill,0.00,75000.00\n"
            "10/04/2026,RCP-101,Paid,30000.00,0.00\n"
            "10/04/2026,DED-1,Deduction,1000.00,0.00\n"
            "13/04/2026,COMB-1,Combined Bills,0.00,50000.00\n"
        ).encode("utf-8")
        res = StatementParserService.extract_tabular_data(csv_bytes, "CSV")
        lines, _, _, _ = StatementParserService.build_normalized_lines(res["headers"], res["rows"], res["column_mapping"])
        from apps.accounting.statement_recon_models import StatementImportBatch
        batch = StatementImportBatch.objects.create(reconciliation=recon, company=self.company, original_filename="c.csv", file_type="CSV", file_hash="h1")
        StatementLine.objects.bulk_create([StatementLine(reconciliation=recon, import_batch=batch, company=self.company, **ld) for ld in lines])

        StatementPerspectiveService.apply_external_perspective(recon, StatementPerspectiveService.PERSPECTIVE_INVERTED)
        StatementPerspectiveService.generate_internal_snapshot(recon)
        summary = CounterpartyStatementMatchingService.run_matching(recon, actor=self.owner)

        self.assertGreaterEqual(summary["matched_groups"], 3)  # INV-205, RCP-101, and 1:N COMB-1 -> (INV-301 + INV-302)
        self.assertTrue(StatementMatch.objects.filter(reconciliation=recon, match_type="ONE_TO_MANY").exists())
        self.assertTrue(StatementDiscrepancy.objects.filter(reconciliation=recon, discrepancy_type="MISSING_IN_OUR_BOOKS").exists())

    def test_tenant_isolation_and_rbac_permissions(self):
        recon = StatementReconciliation.objects.create(
            company=self.company,
            party_ledger=self.supplier,
            reconciliation_type="SUPPLIER",
            period_start=datetime.date(2026, 4, 1),
            period_end=datetime.date(2026, 4, 30),
            created_by=self.owner,
        )
        # Cross-tenant rejected
        other_client = APIClient()
        other_client.force_authenticate(self.other_user)
        r1 = other_client.get(f"/api/v1/accounting/statement-reconciliations/{recon.id}/", HTTP_X_COMPANY_ID=str(self.other_company.id))
        self.assertEqual(r1.status_code, 404)
        r2 = other_client.get(f"/api/v1/accounting/statement-reconciliations/{recon.id}/", HTTP_X_COMPANY_ID=str(self.company.id))
        self.assertEqual(r2.status_code, 403)

        # Viewer can read, cannot mutate
        viewer_client = APIClient()
        viewer_client.force_authenticate(self.viewer)
        r_read = viewer_client.get(f"/api/v1/accounting/statement-reconciliations/{recon.id}/", HTTP_X_COMPANY_ID=str(self.company.id))
        self.assertEqual(r_read.status_code, 200)
        r_write = viewer_client.post(f"/api/v1/accounting/statement-reconciliations/{recon.id}/run-matching/", {}, format="json", HTTP_X_COMPANY_ID=str(self.company.id))
        self.assertEqual(r_write.status_code, 403)

    def test_matching_performance_100_1000_5000_rows(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        from apps.accounting.statement_recon_models import InternalStatementSnapshot, StatementImportBatch

        base_date = datetime.date(2026, 4, 1)
        for n in (100, 1000, 5000):
            recon = StatementReconciliation.objects.create(
                company=self.company,
                party_ledger=self.supplier,
                reconciliation_type="SUPPLIER",
                period_start=datetime.date(2026, 4, 1),
                period_end=datetime.date(2027, 3, 31),
                created_by=self.owner,
            )
            batch = StatementImportBatch.objects.create(
                reconciliation=recon, company=self.company, original_filename=f"perf_{n}.csv", file_type="CSV", file_hash=f"perf_{n}"
            )
            ext_objs = []
            int_objs = []
            for idx in range(n):
                dt = base_date + datetime.timedelta(days=idx % 300)
                amt = Decimal(f"{1000 + idx}.00")
                ref = f"INV-{idx:05d}"
                ext_objs.append(StatementLine(
                    reconciliation=recon, import_batch=batch, company=self.company, row_number=idx + 1,
                    transaction_date=dt, external_reference=ref, normalized_reference=f"INV{idx:05d}",
                    document_type="INVOICE", raw_debit=amt, canonical_signed_amount=-amt,
                ))
                int_objs.append(InternalStatementSnapshot(
                    reconciliation=recon, company=self.company, voucher_id_ref=recon.id,
                    voucher_number=f"PUR-{idx:05d}", external_invoice_number=ref, normalized_reference=f"INV{idx:05d}",
                    transaction_date=dt, voucher_type="PURCHASE", credit_amount=amt, canonical_signed_amount=-amt,
                ))
            StatementLine.objects.bulk_create(ext_objs, batch_size=500)
            InternalStatementSnapshot.objects.bulk_create(int_objs, batch_size=500)

            with CaptureQueriesContext(connection) as ctx:
                t0 = time.perf_counter()
                summary = CounterpartyStatementMatchingService.run_matching(recon, actor=self.owner)
                elapsed = time.perf_counter() - t0
            print(f"[PERF] rows={n} matched={summary['matched_groups']} elapsed={elapsed:.4f}s queries={len(ctx)}")
            self.assertEqual(summary["matched_groups"], n)
            self.assertLess(elapsed, 15.0)

    def test_adversarial_overallocation_finalized_immutability_and_export_security(self):
        # 1. Setup accounting truth snapshot
        v_pur = self._post_voucher("PURCHASE", "PUR-ADV-1", datetime.date(2026, 4, 5), self.supplier, Decimal("10000.00"), self.purchase_ac, self.supplier, ext_inv="EXT-ADV-1")
        v_pmt = self._post_voucher("PAYMENT", "PMT-ADV-1", datetime.date(2026, 4, 6), self.supplier, Decimal("10000.00"), self.supplier, self.bank_ac)
        before_vouchers = list(Voucher.objects.filter(company=self.company).order_by("id").values_list("id", "status", "total_amount"))
        before_entries = list(LedgerEntry.objects.filter(company=self.company).order_by("id").values_list("id", "debit_amount", "credit_amount"))

        # Company name with XML/formula chars to test injection neutralization
        self.company.name = "A & B <Test> Co"
        self.company.save(update_fields=["name"])

        recon = StatementReconciliation.objects.create(
            company=self.company,
            party_ledger=self.supplier,
            reconciliation_type="SUPPLIER",
            period_start=datetime.date(2026, 4, 1),
            period_end=datetime.date(2026, 4, 30),
            notes="=1+1 & <unsafe>",
            created_by=self.owner,
        )
        from apps.accounting.statement_recon_models import InternalStatementSnapshot, StatementImportBatch
        batch = StatementImportBatch.objects.create(reconciliation=recon, company=self.company, original_filename="adv.csv", file_type="CSV", file_hash="adv")
        ext1 = StatementLine.objects.create(
            reconciliation=recon, import_batch=batch, company=self.company, row_number=1,
            transaction_date=datetime.date(2026, 4, 5), external_reference="=CMD('calc')",
            description="=HYPERLINK(\"http://evil\",\"click\")", document_type="INVOICE",
            raw_debit=Decimal("10000.00"), canonical_signed_amount=Decimal("-10000.00"),
        )
        ext2 = StatementLine.objects.create(
            reconciliation=recon, import_batch=batch, company=self.company, row_number=2,
            transaction_date=datetime.date(2026, 4, 6), external_reference="PMT-ADV",
            document_type="PAYMENT", raw_credit=Decimal("10000.00"), canonical_signed_amount=Decimal("10000.00"),
        )
        ext_excl = StatementLine.objects.create(
            reconciliation=recon, import_batch=batch, company=self.company, row_number=3,
            transaction_date=datetime.date(2026, 4, 7), external_reference="EXCL-1",
            raw_debit=Decimal("500.00"), canonical_signed_amount=Decimal("-500.00"), is_excluded=True,
        )
        StatementPerspectiveService.generate_internal_snapshot(recon)
        int_pur = InternalStatementSnapshot.objects.get(reconciliation=recon, voucher=v_pur)
        int_pmt = InternalStatementSnapshot.objects.get(reconciliation=recon, voucher=v_pmt)

        # Direction mismatch rejected
        r_dir = self.client.post(
            f"/api/v1/accounting/statement-reconciliations/{recon.id}/matches/manual/",
            {"external_line_ids": [str(ext1.id)], "internal_line_ids": [str(int_pmt.id)]},
            format="json", HTTP_X_COMPANY_ID=str(self.company.id),
        )
        self.assertEqual(r_dir.status_code, 400)

        # Excluded line rejected
        r_excl = self.client.post(
            f"/api/v1/accounting/statement-reconciliations/{recon.id}/matches/manual/",
            {"external_line_ids": [str(ext_excl.id)], "internal_line_ids": [str(int_pur.id)]},
            format="json", HTTP_X_COMPANY_ID=str(self.company.id),
        )
        self.assertEqual(r_excl.status_code, 400)

        # Negative / over-allocation rejected
        r_neg = self.client.post(
            f"/api/v1/accounting/statement-reconciliations/{recon.id}/matches/manual/",
            {"external_line_ids": [str(ext1.id)], "internal_line_ids": [str(int_pur.id)], "allocated_amount": "-100.00"},
            format="json", HTTP_X_COMPANY_ID=str(self.company.id),
        )
        self.assertEqual(r_neg.status_code, 400)

        # Valid manual match succeeds
        r_ok = self.client.post(
            f"/api/v1/accounting/statement-reconciliations/{recon.id}/matches/manual/",
            {"external_line_ids": [str(ext1.id)], "internal_line_ids": [str(int_pur.id)]},
            format="json", HTTP_X_COMPANY_ID=str(self.company.id),
        )
        self.assertEqual(r_ok.status_code, 201)

        # Second manual match on already-allocated line blocked (no over-allocation)
        r_over = self.client.post(
            f"/api/v1/accounting/statement-reconciliations/{recon.id}/matches/manual/",
            {"external_line_ids": [str(ext1.id)], "internal_line_ids": [str(int_pur.id)]},
            format="json", HTTP_X_COMPANY_ID=str(self.company.id),
        )
        self.assertEqual(r_over.status_code, 400)

        # Excel formula injection neutralized + Cache-Control header present
        xlsx_resp = self.client.get(
            f"/api/v1/accounting/statement-reconciliations/{recon.id}/export/excel/",
            HTTP_X_COMPANY_ID=str(self.company.id),
        )
        self.assertEqual(xlsx_resp.status_code, 200)
        self.assertIn("no-store", xlsx_resp["Cache-Control"])
        wb = openpyxl.load_workbook(io.BytesIO(xlsx_resp.content))
        unmatched_ws = wb["Unmatched External"]
        # Check Matched Transactions sheet for neutralized formula
        matched_ws = wb["Matched Transactions"]
        ext_ref_cell = str(matched_ws.cell(row=2, column=6).value)
        self.assertTrue(ext_ref_cell.startswith("'="))

        # PDF export handles XML/markup characters safely
        pdf_resp = self.client.get(
            f"/api/v1/accounting/statement-reconciliations/{recon.id}/export/pdf/",
            HTTP_X_COMPANY_ID=str(self.company.id),
        )
        self.assertEqual(pdf_resp.status_code, 200)
        self.assertTrue(pdf_resp.content.startswith(b"%PDF-"))
        self.assertIn("no-store", pdf_resp["Cache-Control"])

        # Finalize & verify finalized immutability on map-columns and generate-internal
        self.client.post(
            f"/api/v1/accounting/statement-reconciliations/{recon.id}/finalize/",
            {"allow_partial": True}, format="json", HTTP_X_COMPANY_ID=str(self.company.id),
        )
        self.assertEqual(
            self.client.post(f"/api/v1/accounting/statement-reconciliations/{recon.id}/map-columns/", {}, format="json", HTTP_X_COMPANY_ID=str(self.company.id)).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(f"/api/v1/accounting/statement-reconciliations/{recon.id}/generate-internal/", {}, format="json", HTTP_X_COMPANY_ID=str(self.company.id)).status_code,
            400,
        )

        # Accounting truth invariant: original vouchers and ledger entries completely unchanged
        after_vouchers = list(Voucher.objects.filter(company=self.company).order_by("id").values_list("id", "status", "total_amount"))
        after_entries = list(LedgerEntry.objects.filter(company=self.company).order_by("id").values_list("id", "debit_amount", "credit_amount"))
        self.assertEqual(before_vouchers, after_vouchers)
        self.assertEqual(before_entries, after_entries)

    def test_file_privacy_removed_member_path_traversal_and_deleted_file(self):
        import os
        from django.conf import settings
        from apps.accounting.statement_recon_models import StatementImportBatch

        resp = self.client.post(
            "/api/v1/accounting/statement-reconciliations/",
            {
                "reconciliation_type": "SUPPLIER",
                "party_id": str(self.supplier.id),
                "period_start": "2026-04-01",
                "period_end": "2026-04-30",
            },
            format="json",
            HTTP_X_COMPANY_ID=str(self.company.id),
        )
        recon_id = resp.data["data"]["id"]
        payload = b"Date,Vch No,Particulars,Debit,Credit\n05/04/2026,INV-9,Goods,1000.00,0.00\n"
        up = self.client.post(
            f"/api/v1/accounting/statement-reconciliations/{recon_id}/upload/",
            {"file": SimpleUploadedFile("private_stmt.csv", payload, content_type="text/csv")},
            HTTP_X_COMPANY_ID=str(self.company.id),
        )
        batch_id = up.data["data"]["batch_id"]
        batch = StatementImportBatch.objects.get(id=batch_id)
        self.assertIn("statement_reconciliations", batch.storage_path)

        # 1. Authorized member downloads exact original bytes with private Cache-Control
        dl_ok = self.client.get(
            f"/api/v1/accounting/statement-reconciliations/{recon_id}/source-file/{batch_id}/",
            HTTP_X_COMPANY_ID=str(self.company.id),
        )
        self.assertEqual(dl_ok.status_code, 200)
        self.assertEqual(dl_ok.content, payload)
        self.assertIn("no-store", dl_ok["Cache-Control"])

        # 2. Unauthenticated rejected
        anon = APIClient()
        self.assertEqual(
            anon.get(f"/api/v1/accounting/statement-reconciliations/{recon_id}/source-file/{batch_id}/").status_code,
            401,
        )

        # 3. Cross-tenant rejected
        other_client = APIClient()
        other_client.force_authenticate(self.other_user)
        self.assertEqual(
            other_client.get(
                f"/api/v1/accounting/statement-reconciliations/{recon_id}/source-file/{batch_id}/",
                HTTP_X_COMPANY_ID=str(self.company.id),
            ).status_code,
            403,
        )
        self.assertEqual(
            other_client.get(
                f"/api/v1/accounting/statement-reconciliations/{recon_id}/source-file/{batch_id}/",
                HTTP_X_COMPANY_ID=str(self.other_company.id),
            ).status_code,
            404,
        )

        # 4. Removed company member immediately loses access
        UserCompany.objects.filter(user=self.viewer, company=self.company).delete()
        removed_client = APIClient()
        removed_client.force_authenticate(self.viewer)
        self.assertEqual(
            removed_client.get(
                f"/api/v1/accounting/statement-reconciliations/{recon_id}/source-file/{batch_id}/",
                HTTP_X_COMPANY_ID=str(self.company.id),
            ).status_code,
            403,
        )

        # 5. Path traversal attempt in storage_key/storage_path blocked
        orig_path = batch.storage_path
        orig_key = batch.storage_key
        batch.storage_key = "../../config/settings.py"
        batch.storage_path = "../../config/settings.py"
        batch.save(update_fields=["storage_key", "storage_path"])
        self.assertEqual(
            self.client.get(
                f"/api/v1/accounting/statement-reconciliations/{recon_id}/source-file/{batch_id}/",
                HTTP_X_COMPANY_ID=str(self.company.id),
            ).status_code,
            404,
        )

        # 6. Deleted/unavailable file on disk returns 404 gracefully
        batch.storage_key = orig_key
        batch.storage_path = orig_path
        batch.save(update_fields=["storage_key", "storage_path"])
        abs_file = os.path.join(settings.MEDIA_ROOT, orig_path)
        if os.path.exists(abs_file):
            os.remove(abs_file)
        self.assertEqual(
            self.client.get(
                f"/api/v1/accounting/statement-reconciliations/{recon_id}/source-file/{batch_id}/",
                HTTP_X_COMPANY_ID=str(self.company.id),
            ).status_code,
            404,
        )

    @override_settings(STATEMENT_RECON_REQUIRE_DURABLE_STORAGE=True, STATEMENT_RECON_STORAGE_BACKEND="local")
    def test_client_parsed_statement_ingestion_works_without_durable_storage(self):
        from apps.accounting.statement_recon_models import StatementImportBatch

        create_res = self.client.post(
            "/api/v1/accounting/statement-reconciliations/",
            {
                "reconciliation_type": "SUPPLIER",
                "party_id": str(self.supplier.id),
                "period_start": "2026-04-01",
                "period_end": "2026-04-30",
                "statement_date": "2026-04-30",
            },
            format="json",
            HTTP_X_COMPANY_ID=str(self.company.id),
        )
        self.assertEqual(create_res.status_code, 201)
        recon_id = create_res.json()["data"]["id"]

        up_res = self.client.post(
            f"/api/v1/accounting/statement-reconciliations/{recon_id}/upload/",
            {
                "client_parsed": True,
                "original_filename": "satyam_statement.pdf",
                "content_type": "application/pdf",
                "file_size": 12345,
                "file_hash": "a" * 64,
                "headers": ["Date", "Particulars", "Vch No", "Debit", "Credit"],
                "rows": [
                    ["10/04/2026", "Purchase Inv INV-100", "INV-100", "0.00", "50000.00"],
                    ["15/04/2026", "Payment NEFT", "UTR-991", "20000.00", "0.00"],
                ],
            },
            format="json",
            HTTP_X_COMPANY_ID=str(self.company.id),
        )
        self.assertEqual(up_res.status_code, 201)
        data = up_res.json()["data"]
        self.assertEqual(data["line_count"], 2)
        batch = StatementImportBatch.objects.get(id=data["batch_id"])
        self.assertEqual(batch.storage_backend, "CLIENT_PARSED")
        self.assertEqual(batch.file_availability, "CLIENT_PARSED")
        self.assertEqual(
            self.client.get(
                f"/api/v1/accounting/statement-reconciliations/{recon_id}/source-file/{batch.id}/",
                HTTP_X_COMPANY_ID=str(self.company.id),
            ).status_code,
            404,
        )

    def test_image_statement_ocr_requires_active_subscription(self):
        import base64
        from datetime import timedelta
        from unittest.mock import patch
        from django.utils import timezone
        from apps.billing.models import Subscription, SubscriptionPlan
        from apps.billing.services.entitlement_service import EntitlementService

        EntitlementService.sync_default_plans()
        png_1x1 = base64.b64encode(
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc`\x00\x00\x00\x02\x00\x01H\xaf\xa4q\x00\x00\x00\x00IEND\xaeB`\x82"
        ).decode("ascii")

        # 1. Unsubscribed account -> 403 subscription_required
        unsub_res = self.client.post(
            "/api/v1/accounting/statement-reconciliations/extract-image/",
            {"images": [{"base64": png_1x1, "mime_type": "image/png"}]},
            format="json",
            HTTP_X_COMPANY_ID=str(self.company.id),
        )
        self.assertEqual(unsub_res.status_code, 403)
        self.assertTrue(unsub_res.json().get("subscription_required"))

        # 2. Subscribed account -> 200 extracted rows
        plan = SubscriptionPlan.objects.get(id="starter_monthly")
        Subscription.objects.create(
            company=self.company,
            user=self.owner,
            plan=plan,
            billing_interval="monthly",
            status="active",
            current_period_start=timezone.now(),
            current_period_end=timezone.now() + timedelta(days=30),
        )
        with patch(
            "apps.accounting.services.statement_parser_service.StatementParserService.extract_statement_table_from_images",
            return_value={
                "headers": ["Date", "Particulars", "Vch No", "Debit", "Credit"],
                "rows": [["12/04/2026", "Supplier Bill", "BILL-1", "0.00", "15000.00"]],
                "warnings": [],
            },
        ):
            sub_res = self.client.post(
                "/api/v1/accounting/statement-reconciliations/extract-image/",
                {"images": [{"base64": png_1x1, "mime_type": "image/png"}]},
                format="json",
                HTTP_X_COMPANY_ID=str(self.company.id),
            )
        self.assertEqual(sub_res.status_code, 200)
        self.assertEqual(len(sub_res.json()["data"]["rows"]), 1)
