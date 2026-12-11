import re
import xml.etree.ElementTree as ET
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional, Tuple

from django.db import transaction
from apps.accounts.models import User
from apps.accounting.models import FinancialYear, LedgerEntry, Voucher, VoucherItem
from apps.accounting.services.upload_security import validate_xml_no_xxe
from apps.companies.models import Company
from apps.inventory.models import InventoryEntry, Product, ProductCategory, Warehouse
from apps.ledgers.models import Ledger, LedgerGroup

TALLY_GROUP_MAPPINGS = {
    # Tally Group -> (Vouch Nature, Vouch Default Group Name, Ledger Type)
    "sundry debtors": ("ASSET", "Sundry Debtors", "CUSTOMER"),
    "sundry creditors": ("LIABILITY", "Sundry Creditors", "SUPPLIER"),
    "bank accounts": ("ASSET", "Bank Accounts", "BANK"),
    "bank od a/c": ("LIABILITY", "Bank OD Accounts", "BANK"),
    "bank occ a/c": ("LIABILITY", "Bank OD Accounts", "BANK"),
    "cash-in-hand": ("ASSET", "Cash-in-Hand", "CASH"),
    "sales accounts": ("INCOME", "Sales Accounts", "SALES"),
    "purchase accounts": ("EXPENSE", "Purchase Accounts", "PURCHASE"),
    "revenue from operations": ("INCOME", "Revenue From Operations", "SALES"),
    "duties & taxes": ("LIABILITY", "Duties & Taxes", "TAX"),
    "direct expenses": ("EXPENSE", "Direct Expenses", "EXPENSE"),
    "indirect expenses": ("EXPENSE", "Indirect Expenses", "EXPENSE"),
    "finance cost": ("EXPENSE", "Finance Cost", "EXPENSE"),
    "interest paid": ("EXPENSE", "Interest Paid", "EXPENSE"),
    "direct incomes": ("INCOME", "Direct Incomes", "INCOME"),
    "indirect incomes": ("INCOME", "Indirect Incomes", "INCOME"),
    "capital account": ("EQUITY", "Capital Account", "EQUITY"),
    "reserves & surplus": ("EQUITY", "Reserves & Surplus", "EQUITY"),
    "current assets": ("ASSET", "Current Assets", "ASSET"),
    "other current assets": ("ASSET", "Other Current Assets", "ASSET"),
    "deposits (asset)": ("ASSET", "Deposits (Asset)", "ASSET"),
    "loans & advances (asset)": ("ASSET", "Loans & Advances (Asset)", "ASSET"),
    "advance to supplier": ("ASSET", "Advance to Supplier", "ASSET"),
    "current liabilities": ("LIABILITY", "Current Liabilities", "LIABILITY"),
    "provisions": ("LIABILITY", "Provisions", "LIABILITY"),
    "creditors for capital goods": ("LIABILITY", "Creditors for Capital Goods", "SUPPLIER"),
    "other creditors": ("LIABILITY", "Other Creditors", "SUPPLIER"),
    "trade creditors": ("LIABILITY", "Trade Creditors", "SUPPLIER"),
    "fixed assets": ("ASSET", "Fixed Assets", "ASSET"),
    "investments": ("ASSET", "Investments", "ASSET"),
    "loans (liability)": ("LIABILITY", "Loans (Liability)", "LIABILITY"),
    "secured loans": ("LIABILITY", "Secured Loans", "LIABILITY"),
    "unsecured loans": ("LIABILITY", "Unsecured Loans", "LIABILITY"),
    "stock-in-hand": ("ASSET", "Stock-in-Hand", "ASSET"),
}

TALLY_VOUCHER_TYPE_MAP = {
    "sales": "SALES",
    "purchase": "PURCHASE",
    "receipt": "RECEIPT",
    "payment": "PAYMENT",
    "contra": "CONTRA",
    "journal": "JOURNAL",
    "credit note": "CREDIT_NOTE",
    "debit note": "DEBIT_NOTE",
}

VOUCHER_TYPE_PREFIX = {
    "SALES": "SAL",
    "PURCHASE": "PUR",
    "RECEIPT": "RCP",
    "PAYMENT": "PMT",
    "CONTRA": "CNT",
    "JOURNAL": "JRN",
    "CREDIT_NOTE": "CN",
    "DEBIT_NOTE": "DN",
}

_INVALID_XML_CHAR_RE = re.compile(r"&#(0?[0-8]|1[12]|1[4-9]|2[0-9]|3[01]);")
_RAW_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_QTY_RE = re.compile(r"^\s*([-+]?\d+(?:\.\d+)?)\s*([A-Za-z0-9._/-]*)\s*$")


def _decode_and_sanitize_xml(xml_content: str | bytes) -> str:
    """Decodes UTF-16LE/BE or UTF-8 Tally XML bytes and strips Tally control chars."""
    if isinstance(xml_content, bytes):
        if xml_content.startswith(b"\xff\xfe"):
            text = xml_content.decode("utf-16-le", errors="replace")
        elif xml_content.startswith(b"\xfe\xff"):
            text = xml_content.decode("utf-16-be", errors="replace")
        elif xml_content.startswith(b"\xef\xbb\xbf"):
            text = xml_content.decode("utf-8-sig", errors="replace")
        elif b"\x00" in xml_content[:200]:
            text = xml_content.decode("utf-16-le", errors="replace")
        else:
            text = xml_content.decode("utf-8", errors="replace")
    else:
        text = xml_content

    text = text.lstrip("\ufeff")
    validate_xml_no_xxe(text)
    text = _INVALID_XML_CHAR_RE.sub("", text)
    text = _RAW_CTRL_RE.sub("", text)
    return text


def _map_tally_voucher_type(v_type_raw: str) -> Tuple[str, bool]:
    """Maps Tally voucher type names (including custom sub-types like Sales-Malwan)."""
    norm = (v_type_raw or "").strip().lower()
    if norm in TALLY_VOUCHER_TYPE_MAP:
        return TALLY_VOUCHER_TYPE_MAP[norm], False
    if "stock journal" in norm:
        return "JOURNAL", True
    if "credit note" in norm:
        return "CREDIT_NOTE", False
    if "debit note" in norm:
        return "DEBIT_NOTE", False
    if "sales" in norm:
        return "SALES", False
    if "purchase" in norm:
        return "PURCHASE", False
    if "receipt" in norm:
        return "RECEIPT", False
    if "payment" in norm:
        return "PAYMENT", False
    if "contra" in norm:
        return "CONTRA", False
    return "JOURNAL", False


def _parse_tally_qty(raw: str) -> Tuple[Decimal, str]:
    """Parses Tally quantity strings like ' 2.000 MT' into (Decimal('2.000'), 'MT')."""
    if not raw:
        return Decimal("0.00"), ""
    m = _QTY_RE.match(raw)
    if not m:
        return Decimal("0.00"), ""
    try:
        return abs(Decimal(m.group(1))), m.group(2).strip()[:50]
    except InvalidOperation:
        return Decimal("0.00"), ""


def _parse_tally_rate(raw: str) -> Tuple[Decimal, str]:
    """Parses Tally rate strings like '26391.00/MT' into (Decimal('26391.00'), 'MT')."""
    if not raw:
        return Decimal("0.00"), ""
    parts = raw.strip().split("/", 1)
    try:
        rate_val = abs(Decimal(parts[0].strip()))
    except InvalidOperation:
        rate_val = Decimal("0.00")
    unit = parts[1].strip()[:50] if len(parts) > 1 else ""
    return rate_val, unit


def _parse_decimal(raw: str) -> Decimal:
    try:
        return Decimal((raw or "0").strip())
    except InvalidOperation:
        return Decimal("0.00")


def _parse_ledger_entry_el(entry_el: ET.Element) -> Optional[Dict[str, Any]]:
    """Parses a Tally LEDGERENTRIES.LIST / ALLLEDGERENTRIES.LIST / ACCOUNTINGALLOCATIONS.LIST element."""
    ldr_name = (entry_el.findtext("LEDGERNAME") or "").strip()
    if not ldr_name:
        return None
    amt_raw = (entry_el.findtext("AMOUNT") or "0").strip()
    is_pos = (entry_el.findtext("ISDEEMEDPOSITIVE") or "").strip().lower() == "yes"
    try:
        amt_dec = Decimal(amt_raw)
        if amt_dec < 0:
            dr = abs(amt_dec)
            cr = Decimal("0.00")
        elif amt_dec > 0:
            dr = Decimal("0.00")
            cr = abs(amt_dec)
        else:
            dr = Decimal("0.00")
            cr = Decimal("0.00")
    except InvalidOperation:
        dr = Decimal("0.00")
        cr = Decimal("0.00")

    if dr > 0 or cr > 0:
        return {"ledger_name": ldr_name, "debit": dr, "credit": cr}
    return None


def _parse_inventory_item(inv_el: ET.Element, movement_type: str) -> Optional[Dict[str, Any]]:
    """Extracts normalized stock movement & invoice line details from a Tally inventory element."""
    item_name = (inv_el.findtext("STOCKITEMNAME") or "").strip()
    if not item_name:
        return None

    qty, qty_unit = _parse_tally_qty(inv_el.findtext("BILLEDQTY") or inv_el.findtext("ACTUALQTY") or "")
    if qty == Decimal("0.00"):
        qty, qty_unit = _parse_tally_qty(inv_el.findtext("ACTUALQTY") or "")

    rate, rate_unit = _parse_tally_rate(inv_el.findtext("RATE") or "")
    unit = qty_unit or rate_unit or "PCS"

    amt = abs(_parse_decimal(inv_el.findtext("AMOUNT") or "0"))
    if amt == Decimal("0.00") and qty > Decimal("0.00") and rate > Decimal("0.00"):
        amt = (qty * rate).quantize(Decimal("0.01"))

    hsn_code = (inv_el.findtext("GSTHSNNAME") or inv_el.findtext("HSNCODE") or "").strip()[:50]

    godown_name = ""
    batch_number = ""
    for batch_el in inv_el.findall(".//BATCHALLOCATIONS.LIST"):
        gd = (batch_el.findtext("GODOWNNAME") or "").strip()
        if gd and gd.lower() not in ("not applicable", "primary"):
            godown_name = gd
        bn = (batch_el.findtext("BATCHNAME") or "").strip()
        if bn and bn.lower() not in ("not applicable", "primary batch"):
            batch_number = bn
        if godown_name or batch_number:
            break

    return {
        "stock_item_name": item_name,
        "quantity": qty,
        "unit": unit,
        "rate": rate,
        "amount": amt,
        "hsn_code": hsn_code,
        "godown_name": godown_name,
        "batch_number": batch_number,
        "movement_type": movement_type,
    }


def _get_indian_fy_for_date(company: Company, v_date: date, fy_cache: Dict[Tuple[date, date], FinancialYear]) -> FinancialYear:
    """Returns or creates the FinancialYear covering v_date (Indian Apr-Mar convention)."""
    if v_date.month >= 4:
        start_y = v_date.year
    else:
        start_y = v_date.year - 1
    fy_start = date(start_y, 4, 1)
    fy_end = date(start_y + 1, 3, 31)
    key = (fy_start, fy_end)
    if key in fy_cache:
        return fy_cache[key]

    fy = FinancialYear.objects.filter(
        company=company, start_date__lte=v_date, end_date__gte=v_date
    ).first()
    if not fy:
        code = f"{start_y}-{(start_y + 1) % 100:02d}"
        fy, _ = FinancialYear.objects.get_or_create(
            company=company,
            code=code,
            defaults={"name": f"FY {code}", "start_date": fy_start, "end_date": fy_end},
        )
    fy_cache[key] = fy
    return fy


class TallyMigrationService:
    """
    Enterprise TallyPrime / Tally.ERP 9 Migration Pipeline.
    Supports:
    1. XML Export parsing (UTF-16LE/UTF-8, Masters, Stock Items, Opening Balances, Vouchers, Inventory Lines).
    2. Intelligent Group, Nature & Custom Voucher Type mapping (e.g. Sales-Malwan, Stock Journal).
    3. Mathematical equilibrium check (Opening Debits == Opening Credits, Voucher Debits == Credits).
    4. Validation & Migration Preview.
    5. Atomic Execution & Migration Audit Report generation.
    """

    @classmethod
    def parse_tally_xml(cls, xml_content: str | bytes) -> Dict[str, Any]:
        """Parses Tally XML envelope into normalized Python dictionaries."""
        clean_xml = _decode_and_sanitize_xml(xml_content)
        root = ET.fromstring(clean_xml)
        groups = []
        ledgers = []
        stock_items = []
        vouchers = []

        for msg in root.findall(".//TALLYMESSAGE"):
            # 1. Groups
            group_el = msg.find("GROUP")
            if group_el is not None:
                name = (group_el.get("NAME") or group_el.findtext("NAME") or "").strip()
                parent = (group_el.findtext("PARENT") or "").strip()
                if name:
                    groups.append({"name": name, "parent": parent})

            # 2. Ledgers
            ledger_el = msg.find("LEDGER")
            if ledger_el is not None:
                name = (ledger_el.get("NAME") or ledger_el.findtext("NAME") or "").strip()
                parent = (ledger_el.findtext("PARENT") or "").strip()
                op_bal_raw = (ledger_el.findtext("OPENINGBALANCE") or "0").strip()
                is_deemed_pos = (ledger_el.findtext("ISDEEMEDPOSITIVE") or "").strip().lower() == "yes"
                gstin = (ledger_el.findtext("PARTYGSTIN") or "").strip()
                pan = (ledger_el.findtext("INCOMETAXNUMBER") or "").strip()
                phone = (ledger_el.findtext("LEDGERPHONE") or ledger_el.findtext("LEDGERMOBILE") or "").strip()
                email = (ledger_el.findtext("EMAIL") or "").strip()
                addr_parts = [
                    a.text.strip()
                    for a in ledger_el.findall(".//ADDRESS.LIST/ADDRESS")
                    if a.text and a.text.strip()
                ]
                address = ", ".join(addr_parts) if addr_parts else (ledger_el.findtext("ADDRESS") or "").strip()

                try:
                    op_val = Decimal(op_bal_raw)
                    if op_val < 0:
                        op_balance = abs(op_val)
                        balance_type = "DEBIT"
                    elif op_val > 0:
                        op_balance = op_val
                        balance_type = "DEBIT" if is_deemed_pos else "CREDIT"
                    else:
                        op_balance = Decimal("0.00")
                        balance_type = "DEBIT"
                except InvalidOperation:
                    op_balance = Decimal("0.00")
                    balance_type = "DEBIT"

                if name:
                    ledgers.append({
                        "name": name,
                        "parent_group": parent,
                        "opening_balance": op_balance,
                        "balance_type": balance_type,
                        "gstin": gstin,
                        "pan": pan,
                        "phone": phone,
                        "email": email,
                        "address": address,
                    })

            # 3. Stock Items
            stock_el = msg.find("STOCKITEM")
            if stock_el is not None:
                s_name = (stock_el.get("NAME") or stock_el.findtext("NAME") or "").strip()
                s_unit = (stock_el.findtext("BASEUNITS") or "PCS").strip()
                s_op_qty, _ = _parse_tally_qty(stock_el.findtext("OPENINGBALANCE") or "0")
                s_op_val = abs(_parse_decimal(stock_el.findtext("OPENINGVALUE") or "0"))
                s_rate = (s_op_val / s_op_qty) if s_op_qty > 0 else Decimal("0.00")
                s_hsn = (stock_el.findtext("HSNCODE") or stock_el.findtext("GSTHSNNAME") or "").strip()[:50]
                if s_name:
                    stock_items.append({
                        "name": s_name,
                        "unit": s_unit,
                        "opening_quantity": abs(s_op_qty),
                        "opening_value": abs(s_op_val),
                        "rate": abs(s_rate),
                        "hsn_code": s_hsn,
                    })

            # 4. Vouchers
            vch_el = msg.find("VOUCHER")
            if vch_el is not None:
                v_type_raw = (vch_el.get("VCHTYPE") or vch_el.findtext("VOUCHERTYPENAME") or "").strip()
                v_type, is_stock_journal = _map_tally_voucher_type(v_type_raw)
                v_num = (vch_el.findtext("VOUCHERNUMBER") or "").strip()
                v_date_str = (vch_el.findtext("DATE") or "").strip()
                party_name = (vch_el.findtext("PARTYLEDGERNAME") or "").strip()
                party_gstin = (vch_el.findtext("PARTYGSTIN") or "").strip()
                narration = (vch_el.findtext("NARRATION") or "").strip()
                reference = (vch_el.findtext("REFERENCE") or "").strip()

                if v_date_str:
                    try:
                        if len(v_date_str) == 8 and v_date_str.isdigit():
                            v_date = datetime.strptime(v_date_str, "%Y%m%d").date()
                        else:
                            v_date = datetime.strptime(v_date_str[:10], "%Y-%m-%d").date()
                    except ValueError:
                        v_date = datetime.now().date()
                else:
                    v_date = datetime.now().date()

                entries = []
                for entry_el in vch_el.findall("./ALLLEDGERENTRIES.LIST") + vch_el.findall("./LEDGERENTRIES.LIST"):
                    parsed_entry = _parse_ledger_entry_el(entry_el)
                    if parsed_entry:
                        entries.append(parsed_entry)

                inventory_items = []
                for inv_el in vch_el.findall("./ALLINVENTORYENTRIES.LIST") + vch_el.findall("./INVENTORYENTRIES.LIST"):
                    if v_type in ("SALES", "DEBIT_NOTE"):
                        mv = "OUT"
                    elif v_type in ("PURCHASE", "CREDIT_NOTE"):
                        mv = "IN"
                    else:
                        mv = "IN" if (inv_el.findtext("ISDEEMEDPOSITIVE") or "").strip().lower() == "yes" else "OUT"
                    parsed_item = _parse_inventory_item(inv_el, mv)
                    if parsed_item:
                        inventory_items.append(parsed_item)
                    for alloc_el in inv_el.findall(".//ACCOUNTINGALLOCATIONS.LIST"):
                        parsed_alloc = _parse_ledger_entry_el(alloc_el)
                        if parsed_alloc:
                            entries.append(parsed_alloc)

                for inv_el in vch_el.findall(".//INVENTORYENTRIESIN.LIST"):
                    parsed_item = _parse_inventory_item(inv_el, "IN")
                    if parsed_item:
                        inventory_items.append(parsed_item)

                for inv_el in vch_el.findall(".//INVENTORYENTRIESOUT.LIST"):
                    parsed_item = _parse_inventory_item(inv_el, "OUT")
                    if parsed_item:
                        inventory_items.append(parsed_item)

                if entries or inventory_items:
                    vouchers.append({
                        "voucher_type": v_type,
                        "source_voucher_type": v_type_raw,
                        "is_stock_journal": is_stock_journal,
                        "voucher_number": v_num,
                        "voucher_date": v_date,
                        "party_name": party_name,
                        "party_gstin": party_gstin,
                        "narration": narration,
                        "reference": reference,
                        "entries": entries,
                        "inventory_items": inventory_items,
                    })

        return {
            "groups": groups,
            "ledgers": ledgers,
            "stock_items": stock_items,
            "vouchers": vouchers,
        }

    @classmethod
    def merge_parsed_data(cls, *parsed_parts: Dict[str, Any]) -> Dict[str, Any]:
        """Merges multiple parsed Tally XML payloads (e.g. Master.xml + Transactions.xml)."""
        merged = {"groups": [], "ledgers": [], "stock_items": [], "vouchers": []}
        for part in parsed_parts:
            if not part:
                continue
            merged["groups"].extend(part.get("groups", []))
            merged["ledgers"].extend(part.get("ledgers", []))
            merged["stock_items"].extend(part.get("stock_items", []))
            merged["vouchers"].extend(part.get("vouchers", []))
        return merged

    @classmethod
    def validate_and_preview(cls, parsed_data: Dict[str, Any], company: Company) -> Dict[str, Any]:
        """Validates parsed data and generates a migration preview and equilibrium audit."""
        ledgers = parsed_data.get("ledgers", [])
        stock_items = parsed_data.get("stock_items", [])
        vouchers = parsed_data.get("vouchers", [])

        # 1. Opening Balance Equilibrium Audit
        total_op_dr = Decimal("0.00")
        total_op_cr = Decimal("0.00")
        for l in ledgers:
            if l["balance_type"] == "DEBIT":
                total_op_dr += l["opening_balance"]
            else:
                total_op_cr += l["opening_balance"]

        op_diff = total_op_dr - total_op_cr
        op_balanced = op_diff == Decimal("0.00")

        # 2. Vouchers Double-Entry Equilibrium Audit
        valid_vouchers = 0
        imbalanced_vouchers = []
        voucher_stock_names = set()
        inventory_lines_count = 0
        voucher_type_breakdown: Dict[str, int] = {}
        total_tx_dr = Decimal("0.00")
        total_tx_cr = Decimal("0.00")
        for v in vouchers:
            vt = v.get("voucher_type", "JOURNAL")
            voucher_type_breakdown[vt] = voucher_type_breakdown.get(vt, 0) + 1
            inv_items = v.get("inventory_items", [])
            inventory_lines_count += len(inv_items)
            for item in inv_items:
                voucher_stock_names.add(item["stock_item_name"].lower())

            v_dr = sum((e["debit"] for e in v["entries"]), Decimal("0.00"))
            v_cr = sum((e["credit"] for e in v["entries"]), Decimal("0.00"))
            total_tx_dr += v_dr
            total_tx_cr += v_cr
            if (v_dr == v_cr and v_dr > Decimal("0.00")) or (v_dr == Decimal("0.00") and v_cr == Decimal("0.00") and inv_items):
                valid_vouchers += 1
            else:
                imbalanced_vouchers.append({
                    "voucher_number": v["voucher_number"] or "(auto)",
                    "type": vt,
                    "dr": float(v_dr),
                    "cr": float(v_cr),
                    "diff": float(v_dr - v_cr),
                })

        # 3. Party GSTIN Check
        invalid_gstins = []
        for l in ledgers:
            g = l.get("gstin")
            if g and (len(g) != 15 or not g[:2].isdigit()):
                invalid_gstins.append({"ledger": l["name"], "gstin": g})

        master_stock_names = {s["name"].lower() for s in stock_items}
        total_stock_items = len(master_stock_names | voucher_stock_names)

        existing_ledger_names = (
            set(n.lower() for n in Ledger.objects.filter(company=company).values_list("name", flat=True))
            if company is not None
            else set()
        )
        duplicate_ledgers = sum(1 for l in ledgers if l["name"].lower() in existing_ledger_names)

        # Build UI-friendly preview_samples (prioritize non-zero opening balances if ledgers exist)
        if ledgers:
            entity_type = "PARTIES"
            non_zero = [l for l in ledgers if l["opening_balance"] > Decimal("0.00")]
            zero_bal = [l for l in ledgers if l["opening_balance"] == Decimal("0.00")]
            sample_source = (non_zero + zero_bal)[:10]
            preview_samples = [
                {
                    "row_num": idx + 1,
                    "name": l["name"],
                    "phone": l.get("phone") or "",
                    "gstin": l.get("gstin") or "",
                    "opening_balance": float(l["opening_balance"]),
                    "balance_type": l["balance_type"],
                    "is_duplicate": l["name"].lower() in existing_ledger_names,
                }
                for idx, l in enumerate(sample_source)
            ]
            eq_dr = float(total_op_dr)
            eq_cr = float(total_op_cr)
            eq_diff = float(op_diff)
            eq_balanced = op_balanced
            total_detected = len(ledgers) + len(vouchers)
            valid_records = (len(ledgers) - duplicate_ledgers) + valid_vouchers
            duplicate_records = duplicate_ledgers
        else:
            entity_type = "VOUCHERS"
            preview_samples = [
                {
                    "row_num": idx + 1,
                    "name": f"{v.get('source_voucher_type') or v['voucher_type']} #{v['voucher_number'] or 'AUTO'}",
                    "party": v.get("party_name") or "—",
                    "voucher_date": v["voucher_date"].isoformat() if v.get("voucher_date") else "",
                    "voucher_type": v["voucher_type"],
                    "items_count": len(v.get("inventory_items", [])),
                    "amount": float(
                        sum((e["debit"] for e in v["entries"]), Decimal("0.00"))
                        or sum((i["amount"] for i in v.get("inventory_items", [])), Decimal("0.00"))
                    ),
                    "is_duplicate": False,
                }
                for idx, v in enumerate(vouchers[:10])
            ]
            eq_dr = float(total_tx_dr)
            eq_cr = float(total_tx_cr)
            eq_diff = float(total_tx_dr - total_tx_cr)
            eq_balanced = len(imbalanced_vouchers) == 0
            total_detected = len(vouchers)
            valid_records = valid_vouchers
            duplicate_records = 0

        return {
            "platform": "TALLY",
            "entity_type": entity_type,
            "total_detected": total_detected,
            "valid_records": valid_records,
            "duplicate_records": duplicate_records,
            "preview_samples": preview_samples,
            "equilibrium": {
                "total_debits": eq_dr,
                "total_credits": eq_cr,
                "difference": eq_diff,
                "is_balanced": eq_balanced,
            },
            "summary": {
                "total_groups": len(parsed_data.get("groups", [])),
                "total_ledgers": len(ledgers),
                "total_stock_items": total_stock_items,
                "total_vouchers": len(vouchers),
                "valid_vouchers": valid_vouchers,
                "imbalanced_vouchers_count": len(imbalanced_vouchers),
                "inventory_lines_count": inventory_lines_count,
                "voucher_type_breakdown": voucher_type_breakdown,
            },
            "opening_balances": {
                "total_debits": float(total_op_dr),
                "total_credits": float(total_op_cr),
                "imbalance": float(op_diff),
                "is_balanced": op_balanced,
            },
            "validation_issues": {
                "opening_balance_imbalance": float(op_diff) if not op_balanced else 0.0,
                "imbalanced_vouchers": imbalanced_vouchers[:10],
                "invalid_gstins": invalid_gstins[:10],
            },
            "status": "READY" if op_balanced and len(imbalanced_vouchers) == 0 else "WARNINGS_DETECTED",
        }

    @classmethod
    @transaction.atomic
    def execute_migration(
        cls,
        parsed_data: Dict[str, Any],
        company: Company,
        user: User,
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        """
        Executes atomic migration of all Tally masters, inventory, and vouchers.
        Generates an immutable Migration Audit Report.
        """
        preview = cls.validate_and_preview(parsed_data, company)
        if dry_run:
            return {"success": True, "dry_run": True, "preview": preview}

        created_groups = 0
        created_ledgers = 0
        created_products = 0
        created_warehouses = 0
        created_vouchers = 0
        created_entries = 0
        created_voucher_items = 0
        created_inventory_entries = 0

        group_cache: Dict[str, LedgerGroup] = {
            g.name.lower(): g for g in LedgerGroup.objects.filter(company=company)
        }

        def get_or_create_group(name: str, fallback_nature: str = "ASSET") -> LedgerGroup:
            nonlocal created_groups
            norm_name = name.strip()
            lookup_key = norm_name.lower()
            if lookup_key in group_cache:
                return group_cache[lookup_key]

            mapping = TALLY_GROUP_MAPPINGS.get(lookup_key)
            nature = mapping[0] if mapping else fallback_nature
            grp = LedgerGroup.objects.create(company=company, name=norm_name, nature=nature)
            group_cache[lookup_key] = grp
            created_groups += 1
            return grp

        # 0. Migrate Explicit Tally Groups (including empty groups)
        for g_data in parsed_data.get("groups", []):
            g_name = (g_data.get("name") or "").strip()
            if not g_name:
                continue
            parent_name = (g_data.get("parent") or "").strip().lower()
            parent_mapping = TALLY_GROUP_MAPPINGS.get(parent_name)
            fallback_nature = parent_mapping[0] if parent_mapping else "ASSET"
            get_or_create_group(g_name, fallback_nature=fallback_nature)

        # 1. Migrate Ledgers (preload existing company ledgers so separate Transactions.xml imports link properly)
        ledger_cache: Dict[str, Ledger] = {
            l.name.lower(): l for l in Ledger.objects.filter(company=company)
        }
        for l_data in parsed_data.get("ledgers", []):
            parent_name = l_data.get("parent_group") or "Current Assets"
            mapping = TALLY_GROUP_MAPPINGS.get(parent_name.lower())
            nature = mapping[0] if mapping else "ASSET"
            l_type = mapping[2] if mapping else "GENERAL"
            group = get_or_create_group(parent_name, fallback_nature=nature)

            existing = ledger_cache.get(l_data["name"].lower())
            if existing:
                updated_fields = []
                if not existing.address and l_data.get("address"):
                    existing.address = l_data["address"]
                    updated_fields.append("address")
                if not existing.gstin and l_data.get("gstin"):
                    existing.gstin = l_data["gstin"]
                    updated_fields.append("gstin")
                if not existing.phone and l_data.get("phone"):
                    existing.phone = l_data["phone"]
                    updated_fields.append("phone")
                if not existing.email and l_data.get("email"):
                    existing.email = l_data["email"]
                    updated_fields.append("email")
                if updated_fields:
                    existing.save(update_fields=updated_fields)
                continue

            ldr, created = Ledger.objects.get_or_create(
                company=company,
                name=l_data["name"],
                defaults={
                    "group": group,
                    "ledger_type": l_type,
                    "opening_balance": l_data["opening_balance"],
                    "opening_balance_type": l_data["balance_type"],
                    "current_balance": l_data["opening_balance"],
                    "gstin": l_data.get("gstin") or None,
                    "email": l_data.get("email") or None,
                    "phone": l_data.get("phone") or None,
                    "address": l_data.get("address") or None,
                },
            )
            if not created:
                update_fields = []
                for field in ("gstin", "email", "phone", "address"):
                    val = l_data.get(field)
                    if val and not getattr(ldr, field, None):
                        setattr(ldr, field, val)
                        update_fields.append(field)
                if update_fields:
                    ldr.save(update_fields=update_fields)
            ledger_cache[ldr.name.lower()] = ldr
            if created:
                created_ledgers += 1

        # 2. Migrate Stock Items & Warehouses
        cat, _ = ProductCategory.objects.get_or_create(company=company, name="General Imported Inventory")
        product_cache: Dict[str, Product] = {}
        used_skus = set()
        for existing_p in Product.objects.filter(company=company):
            product_cache[existing_p.name.lower()] = existing_p
            used_skus.add(existing_p.sku)

        warehouse_cache: Dict[str, Warehouse] = {
            w.name.lower(): w for w in Warehouse.objects.filter(company=company)
        }

        def get_or_create_warehouse(name: str) -> Warehouse:
            nonlocal created_warehouses
            norm = (name or "").strip() or "Main Warehouse"
            key = norm.lower()
            if key in warehouse_cache:
                return warehouse_cache[key]
            wh = Warehouse.objects.create(company=company, name=norm)
            warehouse_cache[key] = wh
            created_warehouses += 1
            return wh

        def get_or_create_product(
            name: str,
            unit: str = "PCS",
            hsn_code: str = "",
            purchase_price: Decimal = Decimal("0.00"),
            selling_price: Decimal = Decimal("0.00"),
            opening_qty: Decimal = Decimal("0.00"),
        ) -> Product:
            nonlocal created_products
            key = name.strip().lower()
            if key in product_cache:
                prod = product_cache[key]
                upd = []
                if not prod.hsn_code and hsn_code:
                    prod.hsn_code = hsn_code
                    upd.append("hsn_code")
                if prod.purchase_price == Decimal("0.00") and purchase_price > Decimal("0.00"):
                    prod.purchase_price = purchase_price
                    upd.append("purchase_price")
                if prod.selling_price == Decimal("0.00") and selling_price > Decimal("0.00"):
                    prod.selling_price = selling_price
                    upd.append("selling_price")
                if upd:
                    prod.save(update_fields=upd)
                return prod

            base_sku = f"SKU-{re.sub(r'[^A-Z0-9]+', '-', name.upper()).strip('-')[:24]}"
            if base_sku == "SKU-":
                base_sku = "SKU-ITEM"
            sku = base_sku
            suffix = 1
            while sku in used_skus:
                sku = f"{base_sku[:20]}-{suffix}"
                suffix += 1
            used_skus.add(sku)

            prod = Product.objects.create(
                company=company,
                name=name.strip(),
                sku=sku,
                category=cat,
                unit=(unit or "PCS")[:50],
                hsn_code=hsn_code or None,
                stock_quantity=opening_qty,
                purchase_price=purchase_price,
                selling_price=selling_price,
            )
            product_cache[key] = prod
            created_products += 1
            return prod

        for s_data in parsed_data.get("stock_items", []):
            rate = s_data.get("rate", Decimal("0.00"))
            get_or_create_product(
                name=s_data["name"],
                unit=s_data.get("unit", "PCS"),
                hsn_code=s_data.get("hsn_code", ""),
                purchase_price=rate,
                selling_price=rate * Decimal("1.25"),
                opening_qty=s_data.get("opening_quantity", Decimal("0.00")),
            )

        # 3. Migrate Vouchers (accounting + inventory)
        fy_cache: Dict[Tuple[date, date], FinancialYear] = {}
        used_vnums_by_fy: Dict[Any, set] = {}
        auto_seq_by_type: Dict[str, int] = {}
        modified_products: Dict[Any, Product] = {}
        affected_party_ids = set()

        def resolve_unique_voucher_number(fy: FinancialYear, v_type: str, raw_v_num: str) -> str:
            if fy.id not in used_vnums_by_fy:
                used_vnums_by_fy[fy.id] = set(
                    Voucher.objects.filter(company=company, financial_year=fy).values_list("voucher_number", flat=True)
                )
            used = used_vnums_by_fy[fy.id]
            prefix = VOUCHER_TYPE_PREFIX.get(v_type, "VCH")

            if not raw_v_num:
                idx = auto_seq_by_type.get(prefix, 0) + 1
                candidate = f"{prefix}-AUTO-{idx:04d}"
                while candidate in used:
                    idx += 1
                    candidate = f"{prefix}-AUTO-{idx:04d}"
                auto_seq_by_type[prefix] = idx
                used.add(candidate)
                return candidate

            if raw_v_num not in used:
                used.add(raw_v_num)
                return raw_v_num

            prefixed = f"{prefix}-{raw_v_num}"
            if prefixed not in used:
                used.add(prefixed)
                return prefixed

            dup_idx = 2
            candidate = f"{prefixed}-{dup_idx}"
            while candidate in used:
                dup_idx += 1
                candidate = f"{prefixed}-{dup_idx}"
            used.add(candidate)
            return candidate

        # 3. Migrate Vouchers
        for v_data in parsed_data.get("vouchers", []):
            inv_items = v_data.get("inventory_items", [])
            v_dr = sum((e["debit"] for e in v_data["entries"]), Decimal("0.00"))
            v_cr = sum((e["credit"] for e in v_data["entries"]), Decimal("0.00"))
            is_inv_only = v_dr == Decimal("0.00") and v_cr == Decimal("0.00") and bool(inv_items)

            if not is_inv_only and (v_dr != v_cr or v_dr == Decimal("0.00")):
                continue  # Skip imbalanced accounting vouchers

            v_type = v_data["voucher_type"]
            v_date = v_data["voucher_date"]
            fy = _get_indian_fy_for_date(company, v_date, fy_cache)
            raw_v_num = v_data.get("voucher_number") or ""
            final_v_num = resolve_unique_voucher_number(fy, v_type, raw_v_num)

            total_amt = v_dr
            if is_inv_only:
                in_total = sum((i["amount"] for i in inv_items if i["movement_type"] == "IN"), Decimal("0.00"))
                out_total = sum((i["amount"] for i in inv_items if i["movement_type"] == "OUT"), Decimal("0.00"))
                total_amt = in_total if in_total > 0 else out_total

            narration = (v_data.get("narration") or "").strip()
            if v_data.get("is_stock_journal"):
                narration = f"Stock Journal{': ' + narration if narration else ''}"
            elif v_data.get("source_voucher_type") and v_data["source_voucher_type"].lower() not in TALLY_VOUCHER_TYPE_MAP:
                tag = f"[{v_data['source_voucher_type']}]"
                narration = f"{tag} {narration}".strip()

            party_name = (v_data.get("party_name") or "").strip()
            party_gstin = (v_data.get("party_gstin") or "").strip()
            party_ldr = ledger_cache.get(party_name.lower()) if party_name else None
            if party_name and not party_ldr:
                if v_type in ("PURCHASE", "DEBIT_NOTE"):
                    p_grp = get_or_create_group("Sundry Creditors", fallback_nature="LIABILITY")
                    p_type = "SUPPLIER"
                elif v_type in ("SALES", "CREDIT_NOTE"):
                    p_grp = get_or_create_group("Sundry Debtors", fallback_nature="ASSET")
                    p_type = "CUSTOMER"
                else:
                    p_grp = get_or_create_group("Suspense / General", fallback_nature="ASSET")
                    p_type = "GENERAL"
                party_ldr = Ledger.objects.create(
                    company=company,
                    group=p_grp,
                    name=party_name,
                    ledger_type=p_type,
                    gstin=party_gstin or None,
                )
                ledger_cache[party_name.lower()] = party_ldr
                created_ledgers += 1
            elif party_ldr and party_gstin and not party_ldr.gstin:
                party_ldr.gstin = party_gstin
                party_ldr.save(update_fields=["gstin"])

            vch = Voucher.objects.create(
                company=company,
                financial_year=fy,
                voucher_type=v_type,
                voucher_number=final_v_num,
                external_invoice_number=raw_v_num or None,
                reference_number=v_data.get("reference") or None,
                voucher_date=v_date,
                party_ledger=party_ldr,
                narration=narration or None,
                created_by=user,
                total_amount=total_amt,
                status="POSTED",
            )
            created_vouchers += 1
            if party_ldr and v_type in ("PAYMENT", "RECEIPT", "PURCHASE", "SALES"):
                affected_party_ids.add(party_ldr.id)

            for e_data in v_data["entries"]:
                ldr = ledger_cache.get(e_data["ledger_name"].lower())
                if not ldr:
                    grp = get_or_create_group("Suspense / General", fallback_nature="ASSET")
                    ldr = Ledger.objects.create(
                        company=company, group=grp, name=e_data["ledger_name"], ledger_type="GENERAL"
                    )
                    ledger_cache[ldr.name.lower()] = ldr
                    created_ledgers += 1

                LedgerEntry.objects.create(
                    company=company,
                    voucher=vch,
                    ledger=ldr,
                    debit_amount=e_data["debit"],
                    credit_amount=e_data["credit"],
                )
                created_entries += 1

            for item in inv_items:
                rate = item["rate"]
                prod = get_or_create_product(
                    name=item["stock_item_name"],
                    unit=item["unit"],
                    hsn_code=item["hsn_code"],
                    purchase_price=rate if item["movement_type"] == "IN" else Decimal("0.00"),
                    selling_price=rate if item["movement_type"] == "OUT" else Decimal("0.00"),
                )
                wh = get_or_create_warehouse(item.get("godown_name") or "Main Warehouse")

                qty = item["quantity"]
                amt = item["amount"]
                eff_rate = rate if rate > 0 else ((amt / qty).quantize(Decimal("0.01")) if qty > 0 else Decimal("0.00"))

                VoucherItem.objects.create(
                    voucher=vch,
                    product=prod,
                    warehouse=wh,
                    quantity=qty,
                    rate=eff_rate,
                    taxable_amount=amt,
                    hsn_code=item["hsn_code"] or prod.hsn_code,
                    total_amount=amt,
                )
                created_voucher_items += 1

                InventoryEntry.objects.create(
                    company=company,
                    product=prod,
                    warehouse=wh,
                    voucher_id=vch.id,
                    movement_type=item["movement_type"],
                    quantity=qty,
                    rate=eff_rate,
                    total_value=amt,
                    batch_number=item["batch_number"] or None,
                )
                created_inventory_entries += 1

                if item["movement_type"] == "IN":
                    prod.stock_quantity += qty
                else:
                    prod.stock_quantity -= qty
                modified_products[prod.id] = prod

        for prod in modified_products.values():
            prod.save(update_fields=["stock_quantity"])

        # Auto-allocate unallocated Payment/Receipt vouchers against open Bills/Invoices (FIFO per party)
        created_allocations = 0
        if affected_party_ids:
            from apps.accounting.models import PaymentAllocation
            from apps.accounting.services.allocation_service import PaymentAllocationService

            parties_with_bills = set(
                Voucher.objects.filter(
                    company=company,
                    party_ledger_id__in=affected_party_ids,
                    voucher_type__in=["PURCHASE", "OPENING_BILL", "SALES", "OPENING_INVOICE"],
                    status="POSTED",
                ).values_list("party_ledger_id", flat=True).distinct()
            )
            if parties_with_bills:
                already_allocated_pmt_ids = set(
                    PaymentAllocation.objects.filter(
                        company=company,
                        payment_voucher__party_ledger_id__in=parties_with_bills,
                    ).values_list("payment_voucher_id", flat=True).distinct()
                )
                unallocated_pmts = (
                    Voucher.objects.filter(
                        company=company,
                        party_ledger_id__in=parties_with_bills,
                        voucher_type__in=["PAYMENT", "RECEIPT"],
                        status="POSTED",
                    )
                    .exclude(id__in=already_allocated_pmt_ids)
                    .defer("attachment_data", "attachment_mime")
                    .order_by("voucher_date", "created_at")
                )
                for pmt in unallocated_pmts:
                    allocs = PaymentAllocationService.auto_allocate_voucher(pmt)
                    created_allocations += len(allocs)

        audit_report = {
            "company_name": company.name,
            "migrated_by": user.email,
            "timestamp": datetime.now().isoformat(),
            "records_created": {
                "groups": created_groups,
                "ledgers": created_ledgers,
                "products": created_products,
                "warehouses": created_warehouses,
                "vouchers": created_vouchers,
                "ledger_entries": created_entries,
                "voucher_items": created_voucher_items,
                "inventory_entries": created_inventory_entries,
                "allocations_created": created_allocations,
            },
            "opening_balance_equilibrium": preview["opening_balances"],
            "reconciliation_status": (
                "VERIFIED_EQUILIBRIUM" if preview["opening_balances"]["is_balanced"] else "UNBALANCED_OPENING"
            ),
        }

        return {"success": True, "report": audit_report}
