import uuid
from decimal import Decimal
from django.test import TestCase
from apps.companies.models import Company
from apps.accounts.models import User
from apps.accounting.models import Voucher, LedgerEntry
from apps.ledgers.models import Ledger
from apps.inventory.models import Product
from apps.accounting.services.tally_migration_service import TallyMigrationService

SAMPLE_TALLY_XML = """<ENVELOPE>
  <HEADER>
    <TALLYREQUEST>Export Data</TALLYREQUEST>
  </HEADER>
  <BODY>
    <IMPORTDATA>
      <REQUESTDATA>
        <TALLYMESSAGE>
          <GROUP NAME="Sundry Debtors">
            <PARENT>Current Assets</PARENT>
          </GROUP>
        </TALLYMESSAGE>
        <TALLYMESSAGE>
          <LEDGER NAME="Bharat Steel Mills">
            <PARENT>Sundry Debtors</PARENT>
            <OPENINGBALANCE>-15000.00</OPENINGBALANCE>
            <ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>
            <PARTYGSTIN>27AABCB1234F1Z1</PARTYGSTIN>
            <INCOMETAXNUMBER>AABCB1234F</INCOMETAXNUMBER>
            <EMAIL>accounts@bharatsteel.in</EMAIL>
          </LEDGER>
        </TALLYMESSAGE>
        <TALLYMESSAGE>
          <LEDGER NAME="National Machinery Corp">
            <PARENT>Sundry Creditors</PARENT>
            <OPENINGBALANCE>15000.00</OPENINGBALANCE>
            <ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>
            <PARTYGSTIN>27AACCN9876G1Z2</PARTYGSTIN>
          </LEDGER>
        </TALLYMESSAGE>
        <TALLYMESSAGE>
          <STOCKITEM NAME="Cast Iron Piston 150mm">
            <BASEUNITS>PCS</BASEUNITS>
            <OPENINGBALANCE>50.00</OPENINGBALANCE>
            <OPENINGVALUE>25000.00</OPENINGVALUE>
          </STOCKITEM>
        </TALLYMESSAGE>
        <TALLYMESSAGE>
          <VOUCHER VCHTYPE="Sales">
            <VOUCHERNUMBER>TALLY-INV-101</VOUCHERNUMBER>
            <DATE>20260401</DATE>
            <PARTYLEDGERNAME>Bharat Steel Mills</PARTYLEDGERNAME>
            <ALLLEDGERENTRIES.LIST>
              <LEDGERNAME>Bharat Steel Mills</LEDGERNAME>
              <ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>
              <AMOUNT>-5900.00</AMOUNT>
            </ALLLEDGERENTRIES.LIST>
            <ALLLEDGERENTRIES.LIST>
              <LEDGERNAME>Domestic Sales</LEDGERNAME>
              <ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>
              <AMOUNT>5000.00</AMOUNT>
            </ALLLEDGERENTRIES.LIST>
            <ALLLEDGERENTRIES.LIST>
              <LEDGERNAME>Output CGST</LEDGERNAME>
              <ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>
              <AMOUNT>450.00</AMOUNT>
            </ALLLEDGERENTRIES.LIST>
            <ALLLEDGERENTRIES.LIST>
              <LEDGERNAME>Output SGST</LEDGERNAME>
              <ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>
              <AMOUNT>450.00</AMOUNT>
            </ALLLEDGERENTRIES.LIST>
          </VOUCHER>
        </TALLYMESSAGE>
      </REQUESTDATA>
    </IMPORTDATA>
  </BODY>
</ENVELOPE>"""

class TallyMigrationServiceTests(TestCase):
    def setUp(self):
        self.uid = uuid.uuid4().hex[:8].upper()
        self.company = Company.objects.create(name=f"Migrate Corp {self.uid}")
        self.user = User.objects.create(
            email=f"migrator_{self.uid.lower()}@vouch.test",
            role="ADMIN"
        )

    def test_parse_and_preview_tally_xml(self):
        parsed = TallyMigrationService.parse_tally_xml(SAMPLE_TALLY_XML)
        self.assertEqual(len(parsed["ledgers"]), 2)
        self.assertEqual(len(parsed["stock_items"]), 1)
        self.assertEqual(len(parsed["vouchers"]), 1)

        preview = TallyMigrationService.validate_and_preview(parsed, self.company)
        self.assertTrue(preview["opening_balances"]["is_balanced"])
        self.assertEqual(preview["opening_balances"]["total_debits"], 15000.0)
        self.assertEqual(preview["opening_balances"]["total_credits"], 15000.0)
        self.assertEqual(preview["summary"]["valid_vouchers"], 1)

    def test_execute_migration_and_audit_report(self):
        parsed = TallyMigrationService.parse_tally_xml(SAMPLE_TALLY_XML)
        res = TallyMigrationService.execute_migration(parsed, self.company, self.user)
        self.assertTrue(res["success"])
        report = res["report"]
        self.assertEqual(report["records_created"]["ledgers"], 5)  # 2 parsed + 3 dynamically created for voucher
        self.assertEqual(report["records_created"]["products"], 1)
        self.assertEqual(report["records_created"]["vouchers"], 1)
        self.assertEqual(report["records_created"]["ledger_entries"], 4)
        self.assertEqual(report["reconciliation_status"], "VERIFIED_EQUILIBRIUM")

        # Verify created DB records
        vch = Voucher.objects.get(company=self.company, voucher_number="TALLY-INV-101")
        self.assertEqual(vch.total_amount, Decimal('5900.00'))
        entries = LedgerEntry.objects.filter(voucher=vch)
        dr_sum = sum(e.debit_amount for e in entries)
        cr_sum = sum(e.credit_amount for e in entries)
        self.assertEqual(dr_sum, cr_sum)
        self.assertEqual(dr_sum, Decimal('5900.00'))

        genhu = Product.objects.get(company=self.company, name="Genhu")
        self.assertEqual(genhu.stock_quantity, Decimal("-10.00"))

    def test_utf16_empty_vnum_custom_sales_and_stock_journal_import(self):
  <BODY>
    <IMPORTDATA>
      <REQUESTDATA>
        <TALLYMESSAGE>
          <GROUP NAME="Empty Branch Group"><PARENT>Branch / Divisions</PARENT></GROUP>
        </TALLYMESSAGE>
        <TALLYMESSAGE>
          <LEDGER NAME="Ashok Tea">
            <PARENT>Sundry Debtors</PARENT>
            <ADDRESS.LIST><ADDRESS>Plot 12</ADDRESS><ADDRESS>Kanpur</ADDRESS></ADDRESS.LIST>
          </LEDGER>
        </TALLYMESSAGE>
        <TALLYMESSAGE>
          <VOUCHER VCHTYPE="Sales-Malwan">
            <VOUCHERNUMBER></VOUCHERNUMBER>
            <DATE>20260401</DATE>
            <PARTYLEDGERNAME>Ashok Tea</PARTYLEDGERNAME>
            <ALLLEDGERENTRIES.LIST>
              <LEDGERNAME>Ashok Tea</LEDGERNAME>
              <ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>
              <AMOUNT>-52782.00</AMOUNT>
            </ALLLEDGERENTRIES.LIST>
            <ALLLEDGERENTRIES.LIST>
              <LEDGERNAME>Sales Account</LEDGERNAME>
              <ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>
              <AMOUNT>52782.00</AMOUNT>
            </ALLLEDGERENTRIES.LIST>
            <ALLINVENTORYENTRIES.LIST>
              <STOCKITEMNAME>Aata-49 Kg.</STOCKITEMNAME>
              <ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>
              <RATE>26391.00/MT</RATE>
              <ACTUALQTY> 2.000 MT</ACTUALQTY>
              <BILLEDQTY> 2.000 MT</BILLEDQTY>
              <AMOUNT>52782.00</AMOUNT>
              <GSTHSNNAME>11010000</GSTHSNNAME>
              <BATCHALLOCATIONS.LIST>
                <GODOWNNAME>Malwan</GODOWNNAME>
                <BATCHNAME>Primary Batch</BATCHNAME>
              </BATCHALLOCATIONS.LIST>
            </ALLINVENTORYENTRIES.LIST>
          </VOUCHER>
        </TALLYMESSAGE>
        <TALLYMESSAGE>
          <VOUCHER VCHTYPE="Stock Journal">
            <VOUCHERNUMBER>1</VOUCHERNUMBER>
            <DATE>20260401</DATE>
            <GSTREGISTRATION>&#4; Not Applicable</GSTREGISTRATION>
            <INVENTORYENTRIESIN.LIST>
              <STOCKITEMNAME>Aata-49 Kg.</STOCKITEMNAME>
              <RATE>24000.00/MT</RATE>
              <ACTUALQTY> 8.000 MT</ACTUALQTY>
              <BILLEDQTY> 8.000 MT</BILLEDQTY>
              <AMOUNT>-192000.00</AMOUNT>
              <BATCHALLOCATIONS.LIST>
                <GODOWNNAME>Jainpur</GODOWNNAME>
              </BATCHALLOCATIONS.LIST>
            </INVENTORYENTRIESIN.LIST>
            <INVENTORYENTRIESOUT.LIST>
              <STOCKITEMNAME>Genhu</STOCKITEMNAME>
              <RATE>23400.00/MT</RATE>
              <ACTUALQTY> 10.000 MT</ACTUALQTY>
              <BILLEDQTY> 10.000 MT</BILLEDQTY>
              <AMOUNT>234000.00</AMOUNT>
              <BATCHALLOCATIONS.LIST>
                <GODOWNNAME>Jainpur</GODOWNNAME>
              </BATCHALLOCATIONS.LIST>
            </INVENTORYENTRIESOUT.LIST>
          </VOUCHER>
        </TALLYMESSAGE>
      </REQUESTDATA>
    </IMPORTDATA>
  </BODY>
</ENVELOPE>"""
        utf16_bytes = b"\xff\xfe" + xml_text.encode("utf-16-le")
        parsed = TallyMigrationService.parse_tally_xml(utf16_bytes)
        self.assertEqual(len(parsed["groups"]), 1)
        self.assertEqual(parsed["ledgers"][0]["address"], "Plot 12, Kanpur")
        self.assertEqual(len(parsed["vouchers"]), 2)
        self.assertEqual(parsed["vouchers"][0]["voucher_type"], "SALES")
        self.assertEqual(parsed["vouchers"][1]["voucher_type"], "JOURNAL")
        self.assertTrue(parsed["vouchers"][1]["is_stock_journal"])

        res = TallyMigrationService.execute_migration(parsed, self.company, self.user)
        self.assertTrue(res["success"])
        rep = res["report"]["records_created"]
        self.assertEqual(rep["vouchers"], 2)
        self.assertEqual(rep["products"], 2)
        self.assertEqual(rep["warehouses"], 2)
        self.assertEqual(rep["voucher_items"], 3)
        self.assertEqual(rep["inventory_entries"], 3)

        aata = Product.objects.get(company=self.company, name="Aata-49 Kg.")
        self.assertEqual(aata.stock_quantity, Decimal("6.00"))  # +8 IN - 2 OUT
        self.assertEqual(aata.hsn_code, "11010000")
        self.assertEqual(aata.unit, "MT")
        genhu = Product.objects.get(company=self.company, name="Genhu")
        self.assertEqual(genhu.stock_quantity, Decimal("-10.00"))

    def test_invoice_mode_purchase_with_inventory_allocation_and_discount(self):
        xml = """<ENVELOPE>
          <BODY><IMPORTDATA><REQUESTDATA>
            <TALLYMESSAGE>
              <VOUCHER VCHTYPE="Purchase">
                <VOUCHERNUMBER>277</VOUCHERNUMBER>
                <DATE>20260325</DATE>
                <PARTYLEDGERNAME>Mittal Brothers</PARTYLEDGERNAME>
                <ALLLEDGERENTRIES.LIST>
                  <LEDGERNAME>Mittal Brothers</LEDGERNAME>
                  <ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>
                  <AMOUNT>44880.00</AMOUNT>
                </ALLLEDGERENTRIES.LIST>
                <ALLLEDGERENTRIES.LIST>
                  <LEDGERNAME>S-Gst</LEDGERNAME>
                  <ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>
                  <AMOUNT>-3456.00</AMOUNT>
                </ALLLEDGERENTRIES.LIST>
                <ALLLEDGERENTRIES.LIST>
                  <LEDGERNAME>C-Gst</LEDGERNAME>
                  <ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>
                  <AMOUNT>-3456.00</AMOUNT>
                </ALLLEDGERENTRIES.LIST>
                <ALLLEDGERENTRIES.LIST>
                  <LEDGERNAME>Discount</LEDGERNAME>
                  <ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>
                  <AMOUNT>432.00</AMOUNT>
                </ALLLEDGERENTRIES.LIST>
                <ALLINVENTORYENTRIES.LIST>
                  <STOCKITEMNAME>Cement</STOCKITEMNAME>
                  <ACCOUNTINGALLOCATIONS.LIST>
                    <LEDGERNAME>Purchase Cement</LEDGERNAME>
                    <ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>
                    <AMOUNT>-38400.00</AMOUNT>
                  </ACCOUNTINGALLOCATIONS.LIST>
                </ALLINVENTORYENTRIES.LIST>
              </VOUCHER>
            </TALLYMESSAGE>
          </REQUESTDATA></IMPORTDATA></BODY>
        </ENVELOPE>"""
        parsed = TallyMigrationService.parse_tally_xml(xml)
        self.assertEqual(len(parsed["vouchers"]), 1)
        res = TallyMigrationService.execute_migration(parsed, self.company, self.user)
        self.assertTrue(res["success"])
        self.assertEqual(res["report"]["records_created"]["vouchers"], 1)
        vch = Voucher.objects.get(company=self.company, voucher_number="277")
        self.assertEqual(vch.voucher_type, "PURCHASE")
        self.assertEqual(vch.total_amount, Decimal("45312.00"))
        entries = LedgerEntry.objects.filter(voucher=vch)
        self.assertEqual(sum(e.debit_amount for e in entries), Decimal("45312.00"))
        self.assertEqual(sum(e.credit_amount for e in entries), Decimal("45312.00"))

    def test_separate_transactions_import_links_existing_party_and_gstin(self):
        masters_xml = """<ENVELOPE>
          <BODY><IMPORTDATA><REQUESTDATA>
            <TALLYMESSAGE>
              <LEDGER NAME="Mittal Brothers">
                <PARENT>Sundry Creditors</PARENT>
                <PARTYGSTIN>09AICPM3565E1ZA</PARTYGSTIN>
              </LEDGER>
            </TALLYMESSAGE>
          </REQUESTDATA></IMPORTDATA></BODY>
        </ENVELOPE>"""
        tx_xml = """<ENVELOPE>
          <BODY><IMPORTDATA><REQUESTDATA>
            <TALLYMESSAGE>
              <VOUCHER VCHTYPE="Purchase">
                <VOUCHERNUMBER>275</VOUCHERNUMBER>
                <DATE>20260306</DATE>
                <PARTYLEDGERNAME>Mittal Brothers</PARTYLEDGERNAME>
                <PARTYGSTIN>09AICPM3565E1ZA</PARTYGSTIN>
                <ALLLEDGERENTRIES.LIST>
                  <LEDGERNAME>Mittal Brothers</LEDGERNAME>
                  <ISDEEMEDPOSITIVE>No</ISDEEMEDPOSITIVE>
                  <AMOUNT>42480.00</AMOUNT>
                </ALLLEDGERENTRIES.LIST>
                <ALLLEDGERENTRIES.LIST>
                  <LEDGERNAME>S-Gst</LEDGERNAME>
                  <ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>
                  <AMOUNT>-3240.00</AMOUNT>
                </ALLLEDGERENTRIES.LIST>
                <ALLLEDGERENTRIES.LIST>
                  <LEDGERNAME>C-Gst</LEDGERNAME>
                  <ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>
                  <AMOUNT>-3240.00</AMOUNT>
                </ALLLEDGERENTRIES.LIST>
                <ALLINVENTORYENTRIES.LIST>
                  <STOCKITEMNAME>Cement</STOCKITEMNAME>
                  <ACCOUNTINGALLOCATIONS.LIST>
                    <LEDGERNAME>Purchase Cement</LEDGERNAME>
                    <ISDEEMEDPOSITIVE>Yes</ISDEEMEDPOSITIVE>
                    <AMOUNT>-36000.00</AMOUNT>
                  </ACCOUNTINGALLOCATIONS.LIST>
                </ALLINVENTORYENTRIES.LIST>
              </VOUCHER>
            </TALLYMESSAGE>
          </REQUESTDATA></IMPORTDATA></BODY>
        </ENVELOPE>"""
        TallyMigrationService.execute_migration(
            TallyMigrationService.parse_tally_xml(masters_xml), self.company, self.user
        )
        TallyMigrationService.execute_migration(
            TallyMigrationService.parse_tally_xml(tx_xml), self.company, self.user
        )
        vch = Voucher.objects.get(company=self.company, voucher_number="275")
        self.assertIsNotNone(vch.party_ledger)
        self.assertEqual(vch.party_ledger.name, "Mittal Brothers")
        self.assertEqual(vch.party_ledger.gstin, "09AICPM3565E1ZA")

    def test_utf16_tally_xml_with_control_char_refs(self):
        from apps.accounting.services.universal_import_service import UniversalImportService
        tally_xml = (
            "<ENVELOPE><BODY><IMPORTDATA><REQUESTDATA>"
            "<TALLYMESSAGE><GROUP NAME='Primary'><PARENT>&#4; Primary</PARENT></GROUP></TALLYMESSAGE>"
            "<TALLYMESSAGE><LEDGER NAME='Acme Traders'><PARENT>Sundry Debtors</PARENT>"
            "<OPENINGBALANCE>-1500.00</OPENINGBALANCE></LEDGER></TALLYMESSAGE>"
            "</REQUESTDATA></IMPORTDATA></BODY></ENVELOPE>"
        )
        utf16_bytes = tally_xml.encode("utf-16")
        parsed = UniversalImportService.detect_and_parse_file(utf16_bytes, "Master.xml")
        self.assertNotIn("error", parsed)
        self.assertEqual(parsed["platform"], "TALLY")
        self.assertEqual(len(parsed["data"]["groups"]), 1)
        self.assertEqual(len(parsed["data"]["ledgers"]), 1)
        self.assertEqual(parsed["data"]["ledgers"][0]["name"], "Acme Traders")

        preview = UniversalImportService.generate_preview(parsed, self.company)
        self.assertEqual(preview["total_detected"], 1)
        self.assertEqual(preview["valid_records"], 1)
        self.assertEqual(len(preview["preview_samples"]), 1)
        self.assertEqual(preview["preview_samples"][0]["name"], "Acme Traders")

        exec_res = UniversalImportService.execute_import(parsed, self.company, self.user)
        self.assertTrue(exec_res["success"])
        self.assertGreaterEqual(exec_res["created_count"], 1)
        self.assertEqual(exec_res["skipped_count"], 0)
        self.assertGreaterEqual(exec_res["total_processed"], 1)
