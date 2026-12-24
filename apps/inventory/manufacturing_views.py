from datetime import date as dt_date
from decimal import Decimal
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import CanManageInventory, IsCompanyMember
from apps.companies.models import Company
from apps.inventory.models import BillOfMaterials, ManufacturingJournal
from apps.inventory.services.manufacturing_service import ManufacturingService


def _serialize_bom(bom: BillOfMaterials) -> dict:
    return {
        "id": str(bom.id),
        "finished_product_id": str(bom.finished_product_id),
        "finished_product_name": bom.finished_product.name,
        "finished_product_sku": bom.finished_product.sku,
        "finished_product_unit": bom.finished_product.unit,
        "name": bom.name,
        "output_quantity": str(bom.output_quantity),
        "is_default": bom.is_default,
        "is_active": bom.is_active,
        "notes": bom.notes,
        "items": [
            {
                "id": str(it.id),
                "raw_material_id": str(it.raw_material_id),
                "raw_material_name": it.raw_material.name,
                "raw_material_sku": it.raw_material.sku,
                "raw_material_unit": it.raw_material.unit,
                "raw_material_stock": str(it.raw_material.stock_quantity),
                "raw_material_purchase_price": str(it.raw_material.purchase_price),
                "warehouse_id": str(it.warehouse_id) if it.warehouse_id else None,
                "warehouse_name": it.warehouse.name if it.warehouse else None,
                "quantity": str(it.quantity),
                "scrap_percent": str(it.scrap_percent),
            }
            for it in bom.items.select_related("raw_material", "warehouse").all()
        ],
        "created_at": bom.created_at.isoformat(),
    }


def _serialize_journal(j: ManufacturingJournal) -> dict:
    return {
        "id": str(j.id),
        "journal_number": j.journal_number,
        "date": j.date.isoformat(),
        "bom_id": str(j.bom_id) if j.bom_id else None,
        "bom_name": j.bom.name if j.bom else None,
        "finished_product_id": str(j.finished_product_id),
        "finished_product_name": j.finished_product.name,
        "finished_product_unit": j.finished_product.unit,
        "destination_warehouse_id": str(j.destination_warehouse_id),
        "destination_warehouse_name": j.destination_warehouse.name,
        "quantity_produced": str(j.quantity_produced),
        "raw_material_cost": str(j.raw_material_cost),
        "additional_cost": str(j.additional_cost),
        "byproduct_credit": str(j.byproduct_credit),
        "total_effective_cost": str(j.total_effective_cost),
        "effective_unit_cost": str(j.effective_unit_cost),
        "status": j.status,
        "voucher_id": str(j.voucher_id) if j.voucher_id else None,
        "batch_number": j.batch_number,
        "expiry_date": j.expiry_date.isoformat() if j.expiry_date else None,
        "narration": j.narration,
        "consumptions": [
            {
                "id": str(c.id),
                "raw_material_id": str(c.raw_material_id),
                "raw_material_name": c.raw_material.name,
                "raw_material_unit": c.raw_material.unit,
                "warehouse_id": str(c.warehouse_id),
                "warehouse_name": c.warehouse.name,
                "quantity": str(c.quantity),
                "rate": str(c.rate),
                "total_cost": str(c.total_cost),
            }
            for c in j.consumptions.select_related("raw_material", "warehouse").all()
        ],
        "byproducts": [
            {
                "id": str(bp.id),
                "product_id": str(bp.product_id),
                "product_name": bp.product.name,
                "warehouse_id": str(bp.warehouse_id),
                "warehouse_name": bp.warehouse.name,
                "quantity": str(bp.quantity),
                "cost_allocation_percent": str(bp.cost_allocation_percent),
                "rate": str(bp.rate),
                "total_value": str(bp.total_value),
            }
            for bp in j.byproducts.select_related("product", "warehouse").all()
        ],
        "additional_costs": [
            {
                "id": str(ac.id),
                "expense_ledger_id": str(ac.expense_ledger_id),
                "expense_ledger_name": ac.expense_ledger.name,
                "description": ac.description,
                "amount": str(ac.amount),
            }
            for ac in j.additional_costs.select_related("expense_ledger").all()
        ],
        "created_at": j.created_at.isoformat(),
    }


def _parse_date(val) -> dt_date:
    if isinstance(val, dt_date):
        return val
    if not val:
        return dt_date.today()
    return dt_date.fromisoformat(str(val).strip()[:10])


class BOMListCreateView(APIView):
    def get_permissions(self):
        if self.request.method in ["GET", "HEAD", "OPTIONS"]:
            return [IsAuthenticated(), IsCompanyMember()]
        return [IsAuthenticated(), CanManageInventory()]

    def get(self, request, company_id):
        company = get_object_or_404(Company, id=company_id, users__user=request.user)
        qs = (
            BillOfMaterials.objects.filter(company=company, is_active=True)
            .select_related("finished_product")
            .prefetch_related("items__raw_material", "items__warehouse")
            .order_by("finished_product__name", "name")
        )
        finished_id = request.query_params.get("finished_product_id")
        if finished_id:
            qs = qs.filter(finished_product_id=finished_id)
        return Response({"success": True, "data": [_serialize_bom(b) for b in qs]})

    def post(self, request, company_id):
        company = get_object_or_404(Company, id=company_id, users__user=request.user)
        try:
            bom = ManufacturingService.create_or_update_bom(
                company=company,
                finished_product_id=request.data.get("finished_product_id"),
                name=request.data.get("name", ""),
                output_quantity=Decimal(str(request.data.get("output_quantity") or "1")),
                items=request.data.get("items") or [],
                is_default=bool(request.data.get("is_default", True)),
                notes=request.data.get("notes", ""),
            )
            return Response({"success": True, "data": _serialize_bom(bom)}, status=status.HTTP_201_CREATED)
        except ValidationError as exc:
            msg = "; ".join(exc.messages) if hasattr(exc, "messages") else str(exc)
            return Response({"success": False, "error": msg}, status=status.HTTP_400_BAD_REQUEST)


class BOMDetailView(APIView):
    def get_permissions(self):
        if self.request.method in ["GET", "HEAD", "OPTIONS"]:
            return [IsAuthenticated(), IsCompanyMember()]
        return [IsAuthenticated(), CanManageInventory()]

    def get(self, request, company_id, bom_id):
        company = get_object_or_404(Company, id=company_id, users__user=request.user)
        bom = get_object_or_404(BillOfMaterials, id=bom_id, company=company)
        return Response({"success": True, "data": _serialize_bom(bom)})

    def patch(self, request, company_id, bom_id):
        company = get_object_or_404(Company, id=company_id, users__user=request.user)
        existing = get_object_or_404(BillOfMaterials, id=bom_id, company=company)
        try:
            bom = ManufacturingService.create_or_update_bom(
                company=company,
                bom_id=str(existing.id),
                finished_product_id=request.data.get("finished_product_id") or str(existing.finished_product_id),
                name=request.data.get("name") or existing.name,
                output_quantity=Decimal(str(request.data.get("output_quantity") or existing.output_quantity)),
                items=request.data.get("items") or [],
                is_default=bool(request.data.get("is_default", existing.is_default)),
                notes=request.data.get("notes", existing.notes),
            )
            return Response({"success": True, "data": _serialize_bom(bom)})
        except ValidationError as exc:
            msg = "; ".join(exc.messages) if hasattr(exc, "messages") else str(exc)
            return Response({"success": False, "error": msg}, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, company_id, bom_id):
        company = get_object_or_404(Company, id=company_id, users__user=request.user)
        bom = get_object_or_404(BillOfMaterials, id=bom_id, company=company)
        bom.is_active = False
        bom.is_default = False
        bom.save(update_fields=["is_active", "is_default", "updated_at"])
        return Response({"success": True})


class ManufacturingJournalListCreateView(APIView):
    def get_permissions(self):
        if self.request.method in ["GET", "HEAD", "OPTIONS"]:
            return [IsAuthenticated(), IsCompanyMember()]
        return [IsAuthenticated(), CanManageInventory()]

    def get(self, request, company_id):
        company = get_object_or_404(Company, id=company_id, users__user=request.user)
        qs = (
            ManufacturingJournal.objects.filter(company=company)
            .select_related("finished_product", "destination_warehouse", "bom")
            .prefetch_related(
                "consumptions__raw_material",
                "consumptions__warehouse",
                "byproducts__product",
                "byproducts__warehouse",
                "additional_costs__expense_ledger",
            )
            .order_by("-date", "-created_at")[:100]
        )
        return Response({"success": True, "data": [_serialize_journal(j) for j in qs]})

    def post(self, request, company_id):
        company = get_object_or_404(Company, id=company_id, users__user=request.user)
        try:
            txn_date = _parse_date(request.data.get("date"))
            exp_raw = request.data.get("expiry_date")
            exp_date = _parse_date(exp_raw) if exp_raw else None
            journal = ManufacturingService.post_manufacturing_journal(
                company=company,
                user=request.user,
                finished_product_id=request.data.get("finished_product_id"),
                quantity_produced=request.data.get("quantity_produced"),
                txn_date=txn_date,
                consumptions=request.data.get("consumptions") or [],
                destination_warehouse_id=request.data.get("destination_warehouse_id"),
                bom_id=request.data.get("bom_id"),
                additional_costs=request.data.get("additional_costs") or [],
                byproducts=request.data.get("byproducts") or [],
                batch_number=request.data.get("batch_number", ""),
                expiry_date=exp_date,
                narration=request.data.get("narration", ""),
            )
            return Response({"success": True, "data": _serialize_journal(journal)}, status=status.HTTP_201_CREATED)
        except (ValidationError, ValueError) as exc:
            msg = "; ".join(exc.messages) if hasattr(exc, "messages") else str(exc)
            return Response({"success": False, "error": msg}, status=status.HTTP_400_BAD_REQUEST)


class ManufacturingJournalDetailView(APIView):
    def get_permissions(self):
        return [IsAuthenticated(), IsCompanyMember()]

    def get(self, request, company_id, journal_id):
        company = get_object_or_404(Company, id=company_id, users__user=request.user)
        journal = get_object_or_404(ManufacturingJournal, id=journal_id, company=company)
        return Response({"success": True, "data": _serialize_journal(journal)})


class ManufacturingJournalCancelView(APIView):
    def get_permissions(self):
        return [IsAuthenticated(), CanManageInventory()]

    def post(self, request, company_id, journal_id):
        company = get_object_or_404(Company, id=company_id, users__user=request.user)
        try:
            journal = ManufacturingService.cancel_manufacturing_journal(
                company=company,
                journal_id=str(journal_id),
                user=request.user,
            )
            return Response({"success": True, "data": _serialize_journal(journal)})
        except ValidationError as exc:
            msg = "; ".join(exc.messages) if hasattr(exc, "messages") else str(exc)
            return Response({"success": False, "error": msg}, status=status.HTTP_400_BAD_REQUEST)
