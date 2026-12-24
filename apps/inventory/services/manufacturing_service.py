from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.accounting.models import FinancialYear, LedgerEntry, Voucher, VoucherSequence
from apps.inventory.models import (
    BillOfMaterials,
    BillOfMaterialsItem,
    InventoryEntry,
    ManufacturingAdditionalCostLine,
    ManufacturingByProductLine,
    ManufacturingConsumptionLine,
    ManufacturingJournal,
    Product,
    Warehouse,
)
from apps.inventory.services.stock_service import StockService
from apps.ledgers.models import Ledger, LedgerGroup


class ManufacturingService:
    """
    Tally-equivalent Manufacturing & Bill of Materials (BOM) execution engine.
    Atomically converts raw materials + factory overheads into finished goods (and optional by-products)
    using row-level locking, FIFO/Weighted-Average costing, and double-entry accounting equilibrium.
    """

    @staticmethod
    def _resolve_warehouse(company, warehouse_id: Optional[str] = None) -> Warehouse:
        if warehouse_id:
            wh = Warehouse.objects.filter(company=company, id=warehouse_id, is_active=True).first()
            if not wh:
                raise ValidationError("Selected warehouse does not exist or is inactive.")
            return wh
        wh = Warehouse.objects.filter(company=company, is_active=True).first()
        if not wh:
            wh = Warehouse.objects.create(company=company, name="Main Godown", is_active=True)
        return wh

    @staticmethod
    def _check_books_lock(company, txn_date) -> None:
        settings_obj = getattr(company, "settings", None)
        lock_date = getattr(settings_obj, "books_lock_date", None)
        if lock_date and txn_date <= lock_date:
            raise ValidationError(f"Books are locked up to {lock_date}. Cannot modify manufacturing on {txn_date}.")

    @staticmethod
    def _next_journal_number(company) -> str:
        last_count = ManufacturingJournal.objects.filter(company=company).count() + 1
        while True:
            candidate = f"MFG-{last_count:04d}"
            if not ManufacturingJournal.objects.filter(company=company, journal_number=candidate).exists():
                return candidate
            last_count += 1

    @staticmethod
    def _get_or_create_stock_in_hand_ledger(company) -> Ledger:
        existing = Ledger.objects.filter(
            company=company,
            name__iexact="Stock-in-Hand",
        ).first()
        if existing:
            return existing
        group = LedgerGroup.objects.filter(company=company, nature="ASSET").first()
        if not group:
            group = LedgerGroup.objects.create(company=company, name="Current Assets", nature="ASSET")
        return Ledger.objects.create(
            company=company,
            group=group,
            name="Stock-in-Hand",
            ledger_type="GENERAL",
        )

    @classmethod
    @transaction.atomic
    def create_or_update_bom(
        cls,
        *,
        company,
        finished_product_id: str,
        name: str,
        output_quantity: Decimal,
        items: List[Dict[str, Any]],
        is_default: bool = True,
        notes: str = "",
        bom_id: Optional[str] = None,
    ) -> BillOfMaterials:
        finished = Product.objects.filter(company=company, id=finished_product_id).first()
        if not finished:
            raise ValidationError("Finished product not found in this company.")

        out_qty = Decimal(str(output_quantity or "1"))
        if out_qty <= Decimal("0"):
            raise ValidationError("BOM output quantity must be greater than zero.")
        if not items:
            raise ValidationError("BOM must contain at least one raw material component.")

        clean_name = (name or "").strip()[:150]
        if not clean_name:
            raise ValidationError("BOM name is required.")

        if is_default:
            BillOfMaterials.objects.filter(company=company, finished_product=finished, is_default=True).update(
                is_default=False
            )

        if bom_id:
            bom = BillOfMaterials.objects.select_for_update().filter(company=company, id=bom_id).first()
            if not bom:
                raise ValidationError("BOM not found.")
            bom.finished_product = finished
            bom.name = clean_name
            bom.output_quantity = out_qty
            bom.is_default = bool(is_default)
            bom.notes = notes or ""
            bom.save()
            bom.items.all().delete()
        else:
            bom = BillOfMaterials.objects.create(
                company=company,
                finished_product=finished,
                name=clean_name,
                output_quantity=out_qty,
                is_default=bool(is_default),
                notes=notes or "",
            )

        seen_raw = set()
        for row in items:
            raw_id = str(row.get("raw_material_id") or "").strip()
            if not raw_id:
                raise ValidationError("Each BOM component requires raw_material_id.")
            if raw_id == str(finished.id):
                raise ValidationError("A finished product cannot list itself as a raw material.")
            if raw_id in seen_raw:
                raise ValidationError("Duplicate raw material in BOM components.")
            seen_raw.add(raw_id)

            raw_prod = Product.objects.filter(company=company, id=raw_id).first()
            if not raw_prod:
                raise ValidationError("Raw material product does not belong to this company.")
            qty = Decimal(str(row.get("quantity") or "0"))
            if qty <= Decimal("0"):
                raise ValidationError(f"Component quantity for '{raw_prod.name}' must be greater than zero.")
            scrap = Decimal(str(row.get("scrap_percent") or "0"))
            if scrap < Decimal("0") or scrap >= Decimal("100"):
                raise ValidationError("Scrap percent must be between 0 and 99.99.")
            wh = cls._resolve_warehouse(company, row.get("warehouse_id")) if row.get("warehouse_id") else None

            BillOfMaterialsItem.objects.create(
                bom=bom,
                raw_material=raw_prod,
                warehouse=wh,
                quantity=qty,
                scrap_percent=scrap,
            )

        return bom

    @classmethod
    @transaction.atomic
    def post_manufacturing_journal(
        cls,
        *,
        company,
        user,
        finished_product_id: str,
        quantity_produced: Any,
        txn_date,
        consumptions: List[Dict[str, Any]],
        destination_warehouse_id: Optional[str] = None,
        bom_id: Optional[str] = None,
        additional_costs: Optional[List[Dict[str, Any]]] = None,
        byproducts: Optional[List[Dict[str, Any]]] = None,
        batch_number: str = "",
        expiry_date=None,
        narration: str = "",
    ) -> ManufacturingJournal:
        qty_produced = Decimal(str(quantity_produced or "0"))
        if qty_produced <= Decimal("0"):
            raise ValidationError("Quantity produced must be greater than zero.")
        if not consumptions:
            raise ValidationError("At least one raw material consumption line is required.")

        cls._check_books_lock(company, txn_date)

        # Collect all product IDs and lock in deterministic sorted order to prevent deadlocks
        product_ids = {str(finished_product_id)}
        for c in consumptions:
            if not c.get("raw_material_id"):
                raise ValidationError("Each consumption line requires raw_material_id.")
            if str(c["raw_material_id"]) == str(finished_product_id):
                raise ValidationError("Finished product cannot be consumed as its own raw material.")
            product_ids.add(str(c["raw_material_id"]))
        for bp in (byproducts or []):
            if not bp.get("product_id"):
                raise ValidationError("Each by-product line requires product_id.")
            product_ids.add(str(bp["product_id"]))

        locked_products = {
            str(p.id): p
            for p in Product.objects.select_for_update()
            .filter(company=company, id__in=sorted(product_ids))
            .order_by("id")
        }
        if str(finished_product_id) not in locked_products:
            raise ValidationError("Finished product not found in this company.")

        finished_product = locked_products[str(finished_product_id)]
        dest_wh = cls._resolve_warehouse(company, destination_warehouse_id)

        bom = None
        if bom_id:
            bom = BillOfMaterials.objects.filter(company=company, id=bom_id, finished_product=finished_product).first()
            if not bom:
                raise ValidationError("Selected BOM does not belong to this finished product.")

        company_settings = getattr(company, "settings", None)
        allow_negative = getattr(company_settings, "allow_negative_stock", True)

        journal = ManufacturingJournal.objects.create(
            company=company,
            journal_number=cls._next_journal_number(company),
            date=txn_date,
            bom=bom,
            finished_product=finished_product,
            destination_warehouse=dest_wh,
            quantity_produced=qty_produced,
            batch_number=(batch_number or "")[:100],
            expiry_date=expiry_date,
            narration=narration or "",
            created_by=user,
        )

        # 1. Consume Raw Materials (OUT) at exact FIFO / Weighted-Average cost
        total_raw_cost = Decimal("0.00")
        for c in consumptions:
            raw_id = str(c["raw_material_id"])
            if raw_id not in locked_products:
                raise ValidationError("Raw material product not found in this company.")
            raw_prod = locked_products[raw_id]
            c_qty = Decimal(str(c.get("quantity") or "0"))
            if c_qty <= Decimal("0"):
                raise ValidationError(f"Consumption quantity for '{raw_prod.name}' must be greater than zero.")

            if raw_prod.stock_quantity < c_qty and not allow_negative:
                raise ValidationError(
                    f"Insufficient stock for raw material '{raw_prod.name}'. "
                    f"Available: {raw_prod.stock_quantity}, Required: {c_qty}."
                )

            c_wh = cls._resolve_warehouse(company, c.get("warehouse_id")) if c.get("warehouse_id") else dest_wh
            line_cost, unit_rate = StockService.calculate_cogs_valuation(raw_prod, c_qty)
            if line_cost <= Decimal("0.00") and c.get("rate"):
                unit_rate = Decimal(str(c["rate"])).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                line_cost = (unit_rate * c_qty).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

            raw_prod.stock_quantity -= c_qty
            raw_prod.save(update_fields=["stock_quantity", "updated_at"])

            out_entry = InventoryEntry.objects.create(
                company=company,
                product=raw_prod,
                warehouse=c_wh,
                voucher_id=journal.id,
                movement_type="OUT",
                quantity=c_qty.quantize(Decimal("0.01")),
                rate=unit_rate,
                total_value=line_cost,
            )
            ManufacturingConsumptionLine.objects.create(
                journal=journal,
                raw_material=raw_prod,
                warehouse=c_wh,
                quantity=c_qty,
                rate=unit_rate,
                total_cost=line_cost,
                inventory_entry=out_entry,
            )
            total_raw_cost += line_cost

        # 2. Additional Manufacturing Overheads (Wages, Power, Packing, etc.)
        total_additional_cost = Decimal("0.00")
        cost_lines_created = []
        for ac in (additional_costs or []):
            amt = Decimal(str(ac.get("amount") or "0")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if amt <= Decimal("0.00"):
                continue
            ledger = Ledger.objects.filter(company=company, id=ac.get("expense_ledger_id")).first()
            if not ledger:
                raise ValidationError("Additional cost ledger does not belong to this company.")
            line = ManufacturingAdditionalCostLine.objects.create(
                journal=journal,
                expense_ledger=ledger,
                description=str(ac.get("description") or "")[:200],
                amount=amt,
            )
            cost_lines_created.append(line)
            total_additional_cost += amt

        total_input_cost = (total_raw_cost + total_additional_cost).quantize(Decimal("0.01"))

        # 3. By-Products / Scrap Allocation (IN)
        total_byproduct_credit = Decimal("0.00")
        for bp in (byproducts or []):
            bp_prod = locked_products[str(bp["product_id"])]
            bp_qty = Decimal(str(bp.get("quantity") or "0"))
            if bp_qty <= Decimal("0"):
                raise ValidationError(f"By-product quantity for '{bp_prod.name}' must be greater than zero.")
            pct = Decimal(str(bp.get("cost_allocation_percent") or "0"))
            if pct < Decimal("0") or pct > Decimal("100"):
                raise ValidationError("By-product cost allocation percent must be between 0 and 100.")
            bp_value = (
                Decimal(str(bp["total_value"])).quantize(Decimal("0.01"))
                if bp.get("total_value") is not None
                else (total_input_cost * pct / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            )
            bp_rate = (bp_value / bp_qty).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            bp_wh = cls._resolve_warehouse(company, bp.get("warehouse_id")) if bp.get("warehouse_id") else dest_wh

            bp_prod.stock_quantity += bp_qty
            bp_prod.save(update_fields=["stock_quantity", "updated_at"])

            bp_entry = InventoryEntry.objects.create(
                company=company,
                product=bp_prod,
                warehouse=bp_wh,
                voucher_id=journal.id,
                movement_type="IN",
                quantity=bp_qty.quantize(Decimal("0.01")),
                rate=bp_rate,
                total_value=bp_value,
            )
            ManufacturingByProductLine.objects.create(
                journal=journal,
                product=bp_prod,
                warehouse=bp_wh,
                quantity=bp_qty,
                cost_allocation_percent=pct,
                rate=bp_rate,
                total_value=bp_value,
                inventory_entry=bp_entry,
            )
            total_byproduct_credit += bp_value

        if total_byproduct_credit > total_input_cost:
            raise ValidationError("Total by-product credit cannot exceed total manufacturing input cost.")

        # 4. Finished Good Production (IN) at exact effective unit cost
        effective_cost = (total_input_cost - total_byproduct_credit).quantize(Decimal("0.01"))
        unit_cost_4 = (effective_cost / qty_produced).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
        unit_cost_2 = unit_cost_4.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

        finished_product.stock_quantity += qty_produced
        if unit_cost_2 > Decimal("0.00"):
            finished_product.purchase_price = unit_cost_2
        finished_product.save(update_fields=["stock_quantity", "purchase_price", "updated_at"])

        fin_entry = InventoryEntry.objects.create(
            company=company,
            product=finished_product,
            warehouse=dest_wh,
            voucher_id=journal.id,
            movement_type="IN",
            quantity=qty_produced.quantize(Decimal("0.01")),
            rate=unit_cost_2,
            total_value=effective_cost,
            batch_number=journal.batch_number or None,
            expiry_date=journal.expiry_date,
        )

        # 5. Double-Entry Accounting Journal for Overheads (Total Debits == Total Credits)
        linked_voucher_id = None
        if total_additional_cost > Decimal("0.00") and cost_lines_created:
            fy = FinancialYear.objects.filter(
                company=company, start_date__lte=txn_date, end_date__gte=txn_date
            ).first()
            vch_num = f"JRN-{journal.journal_number}"
            vch = Voucher.objects.create(
                company=company,
                financial_year=fy,
                voucher_type="JOURNAL",
                voucher_number=vch_num,
                voucher_date=txn_date,
                narration=f"Manufacturing Overheads ({journal.journal_number}): {finished_product.name}",
                total_amount=total_additional_cost,
                status="POSTED",
                created_by=user,
            )
            stock_ledger = cls._get_or_create_stock_in_hand_ledger(company)
            LedgerEntry.objects.create(
                company=company,
                voucher=vch,
                ledger=stock_ledger,
                debit_amount=total_additional_cost,
                credit_amount=Decimal("0.00"),
                narration=f"Manufacturing overhead capitalization ({journal.journal_number})",
            )
            for cl in cost_lines_created:
                LedgerEntry.objects.create(
                    company=company,
                    voucher=vch,
                    ledger=cl.expense_ledger,
                    debit_amount=Decimal("0.00"),
                    credit_amount=cl.amount,
                    narration=cl.description or f"Manufacturing overhead ({journal.journal_number})",
                )
            linked_voucher_id = vch.id

        journal.raw_material_cost = total_raw_cost
        journal.additional_cost = total_additional_cost
        journal.byproduct_credit = total_byproduct_credit
        journal.total_effective_cost = effective_cost
        journal.effective_unit_cost = unit_cost_4
        journal.finished_inventory_entry = fin_entry
        journal.voucher_id = linked_voucher_id
        journal.save(
            update_fields=[
                "raw_material_cost",
                "additional_cost",
                "byproduct_credit",
                "total_effective_cost",
                "effective_unit_cost",
                "finished_inventory_entry",
                "voucher_id",
                "updated_at",
            ]
        )
        return journal

    @classmethod
    @transaction.atomic
    def cancel_manufacturing_journal(cls, *, company, journal_id: str, user) -> ManufacturingJournal:
        journal = ManufacturingJournal.objects.select_for_update().filter(company=company, id=journal_id).first()
        if not journal:
            raise ValidationError("Manufacturing journal not found.")
        if journal.status == "CANCELLED":
            raise ValidationError("Manufacturing journal is already cancelled.")

        cls._check_books_lock(company, journal.date)

        consumptions = list(journal.consumptions.select_related("raw_material", "warehouse").all())
        byproducts = list(journal.byproducts.select_related("product", "warehouse").all())

        product_ids = {str(journal.finished_product_id)}
        for c in consumptions:
            product_ids.add(str(c.raw_material_id))
        for bp in byproducts:
            product_ids.add(str(bp.product_id))

        locked_products = {
            str(p.id): p
            for p in Product.objects.select_for_update()
            .filter(company=company, id__in=sorted(product_ids))
            .order_by("id")
        }

        company_settings = getattr(company, "settings", None)
        allow_negative = getattr(company_settings, "allow_negative_stock", True)

        # 1. Reverse finished good IN
        fin_prod = locked_products[str(journal.finished_product_id)]
        if fin_prod.stock_quantity < journal.quantity_produced and not allow_negative:
            raise ValidationError(
                f"Cannot cancel {journal.journal_number}: finished good '{fin_prod.name}' stock "
                f"({fin_prod.stock_quantity}) is less than produced quantity ({journal.quantity_produced})."
            )
        fin_prod.stock_quantity -= journal.quantity_produced
        fin_prod.save(update_fields=["stock_quantity", "updated_at"])
        InventoryEntry.objects.create(
            company=company,
            product=fin_prod,
            warehouse=journal.destination_warehouse,
            voucher_id=journal.id,
            movement_type="OUT",
            quantity=journal.quantity_produced.quantize(Decimal("0.01")),
            rate=journal.effective_unit_cost.quantize(Decimal("0.01")),
            total_value=journal.total_effective_cost,
        )

        # 2. Reverse by-products IN
        for bp in byproducts:
            bp_prod = locked_products[str(bp.product_id)]
            if bp_prod.stock_quantity < bp.quantity and not allow_negative:
                raise ValidationError(
                    f"Cannot cancel {journal.journal_number}: by-product '{bp_prod.name}' has insufficient stock."
                )
            bp_prod.stock_quantity -= bp.quantity
            bp_prod.save(update_fields=["stock_quantity", "updated_at"])
            InventoryEntry.objects.create(
                company=company,
                product=bp_prod,
                warehouse=bp.warehouse,
                voucher_id=journal.id,
                movement_type="OUT",
                quantity=bp.quantity.quantize(Decimal("0.01")),
                rate=bp.rate,
                total_value=bp.total_value,
            )

        # 3. Restore consumed raw materials OUT -> IN
        for c in consumptions:
            raw_prod = locked_products[str(c.raw_material_id)]
            raw_prod.stock_quantity += c.quantity
            raw_prod.save(update_fields=["stock_quantity", "updated_at"])
            InventoryEntry.objects.create(
                company=company,
                product=raw_prod,
                warehouse=c.warehouse,
                voucher_id=journal.id,
                movement_type="IN",
                quantity=c.quantity.quantize(Decimal("0.01")),
                rate=c.rate,
                total_value=c.total_cost,
            )

        # 4. Cancel linked overhead voucher if present
        if journal.voucher_id:
            Voucher.objects.filter(company=company, id=journal.voucher_id).update(status="CANCELLED")

        journal.status = "CANCELLED"
        journal.cancelled_by = user
        journal.cancelled_at = timezone.now()
        journal.save(update_fields=["status", "cancelled_by", "cancelled_at", "updated_at"])
        return journal
