import io
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework import status
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

import logging
from apps.companies.models import Company, UserCompany
from apps.accounting.services.tally_migration_service import TallyMigrationService
from apps.accounting.services.universal_import_service import UniversalImportService
from apps.accounting.services.upload_security import (
    MAX_IMPORT_FILE_SIZE,
    MAX_XML_IMPORT_FILE_SIZE,
    UploadValidationError,
    read_validated_upload_bytes,
)

logger = logging.getLogger(__name__)
ALLOWED_IMPORT_EXTENSIONS = {'.xlsx', '.xls', '.csv', '.xml'}


def _read_safe_import_bytes(uploaded_file):
    fname = (getattr(uploaded_file, "name", "") or "").lower()
    max_bytes = MAX_XML_IMPORT_FILE_SIZE if fname.endswith(".xml") else MAX_IMPORT_FILE_SIZE
    return read_validated_upload_bytes(
        uploaded_file,
        allowed_extensions=ALLOWED_IMPORT_EXTENSIONS,
        max_bytes=max_bytes,
    )


def _parse_tally_dual_or_single(request):
    """Parses either standard single `file` or Tally 2-part `masters_file` + `transactions_file`."""
    masters_file = request.FILES.get("masters_file")
    transactions_file = request.FILES.get("transactions_file")
    if masters_file or transactions_file:
        parts = []
        for f in (masters_file, transactions_file):
            if not f:
                continue
            raw = _read_safe_import_bytes(f)
            parsed = UniversalImportService.detect_and_parse_file(raw, f.name)
            if "error" in parsed:
                return None, parsed["error"]
            if parsed.get("platform") != "TALLY":
                return None, f"'{f.name}' is not a valid Tally XML file."
            parts.append(parsed.get("data"))

        merged = TallyMigrationService.merge_parsed_data(*parts)
        summary_text = (
            f"Tally 2-Part XML ({len(merged['groups'])} Groups, "
            f"{len(merged['ledgers'])} Ledgers, "
            f"{len(merged['vouchers'])} Vouchers)"
        )
        return {
            "platform": "TALLY",
            "file_type": "XML",
            "entity_type": "FULL_MIGRATION",
            "data": merged,
            "confidence": 1.0,
            "summary_text": summary_text,
        }, None

    uploaded_file = request.FILES.get("file")
    if not uploaded_file:
        return None, "Please select a file to import (.xlsx, .csv, or Tally .xml)."

    raw = _read_safe_import_bytes(uploaded_file)
    parsed = UniversalImportService.detect_and_parse_file(raw, uploaded_file.name)
    if "error" in parsed:
        return None, parsed["error"]
    return parsed, None


class UniversalImportPreviewAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        company_id = request.data.get("company_id") or request.headers.get("X-Company-ID")
        if not company_id:
            user_company = UserCompany.objects.filter(user=request.user).first()
            if not user_company:
                return Response({"error": "No associated company found."}, status=status.HTTP_400_BAD_REQUEST)
            company = user_company.company
        else:
            company = get_object_or_404(Company, id=company_id)
            if not UserCompany.objects.filter(user=request.user, company=company).exists():
                return Response({"error": "Unauthorized access to company."}, status=status.HTTP_403_FORBIDDEN)

        try:
            parsed_info, err = _parse_tally_dual_or_single(request)
            if err:
                return Response({"error": err}, status=status.HTTP_400_BAD_REQUEST)

            preview_data = UniversalImportService.generate_preview(parsed_info, company)
            parsed_info.pop("data", None)

            return Response({
                "success": True,
                "parsed_info": parsed_info,
                "preview": preview_data,
                "cached_token": True
            })
        except UploadValidationError as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception:
            logger.exception("Preview parse failed")
            return Response({"error": "Failed to parse the uploaded import file."}, status=status.HTTP_400_BAD_REQUEST)


class UniversalImportExecuteAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        company_id = request.data.get("company_id") or request.headers.get("X-Company-ID")
        if not company_id:
            user_company = UserCompany.objects.filter(user=request.user).first()
            if not user_company:
                return Response({"error": "No associated company found."}, status=status.HTTP_400_BAD_REQUEST)
            company = user_company.company
        else:
            company = get_object_or_404(Company, id=company_id)
            if not UserCompany.objects.filter(user=request.user, company=company).exists():
                return Response({"error": "Unauthorized access to company."}, status=status.HTTP_403_FORBIDDEN)

        parsed_payload = request.data.get("parsed_payload")
        custom_mappings = request.data.get("custom_mappings")
        duplicate_strategy = request.data.get("duplicate_strategy", "MERGE")

        try:
            if request.FILES.get("masters_file") or request.FILES.get("transactions_file") or request.FILES.get("file"):
                parsed_info, err = _parse_tally_dual_or_single(request)
                if err:
                    return Response({"error": err}, status=status.HTTP_400_BAD_REQUEST)
            elif parsed_payload:
                parsed_info = parsed_payload
            else:
                return Response({"error": "Missing import file or parsed data payload."}, status=status.HTTP_400_BAD_REQUEST)

            if "error" in parsed_info:
                return Response({"error": parsed_info["error"]}, status=status.HTTP_400_BAD_REQUEST)

            res = UniversalImportService.execute_import(
                parsed_info=parsed_info,
                company=company,
                user=request.user,
                custom_mappings=custom_mappings,
                duplicate_strategy=duplicate_strategy
            )

            if res.get("success") and res.get("report") and "created_count" not in res:
                rc = res["report"].get("records_created", {})
                res["created_count"] = (
                    rc.get("ledgers", 0) + rc.get("products", 0) + rc.get("vouchers", 0)
                )
                res["message"] = (
                    f"Imported {rc.get('groups', 0)} groups, {rc.get('ledgers', 0)} ledgers, "
                    f"{rc.get('products', 0)} stock items, and {rc.get('vouchers', 0)} vouchers."
                )

            return Response(res, status=status.HTTP_200_OK if res.get("success") else status.HTTP_400_BAD_REQUEST)
        except UploadValidationError as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception:
            logger.exception("Import execution failed")
            return Response({"error": "Import execution failed due to an unexpected error."}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class UniversalImportTemplateAPIView(APIView):
    """
    Generates beautifully styled, standardized Excel templates with validation instructions.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        template_type = request.query_params.get("type", "parties").lower()

        wb = openpyxl.Workbook()
        ws = wb.active

        header_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
        header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
        border = Border(
            left=Side(style="thin", color="CBD5E1"),
            right=Side(style="thin", color="CBD5E1"),
            top=Side(style="thin", color="CBD5E1"),
            bottom=Side(style="thin", color="CBD5E1")
        )

        if template_type == "parties":
            ws.title = "Parties_Import_Template"
            headers = ["Party Name*", "Phone", "Email", "GSTIN", "PAN", "Address", "State", "Opening Balance", "Balance Type (Dr/Cr)"]
            sample_rows = [
                ["Apex Industrial Supplies", "9876543210", "accounts@apex.in", "27AAAAA0000A1Z5", "AAAAA0000A", "Plot 12, MIDC Industrial Area, Pune", "Maharashtra", "150000.00", "Dr (Receivable)"],
                ["Bharat Rubber Works", "9822012345", "billing@bharatrubber.com", "27BBBBB1111B1Z2", "BBBBB1111B", "Survey 45, GIDC Estate, Vapi", "Gujarat", "75000.00", "Cr (Payable)"],
                ["Om Hardware Stores", "9819000000", "", "", "", "Shop 4, Station Road, Mumbai", "Maharashtra", "25000.00", "Dr (Receivable)"]
            ]
        elif template_type == "inventory":
            ws.title = "Stock_Items_Template"
            headers = ["Item Name*", "Item Code / SKU", "Category", "Unit", "HSN Code", "Tax Rate (GST %)", "Sale Price", "Purchase Price", "Opening Stock Qty"]
            sample_rows = [
                ["V-Belt C 89 Industrial", "SKU-VB-C89", "Power Transmission Belts", "PCS", "40103999", "18.0", "450.00", "320.00", "120"],
                ["Timing Belt 800-8M-30", "SKU-TB-800", "Industrial Timing Belts", "PCS", "40103999", "18.0", "1250.00", "890.00", "45"],
                ["Conveyor Belt 3-Ply 600mm", "SKU-CB-600", "Heavy Duty Conveyors", "MTR", "40101290", "18.0", "850.00", "600.00", "300"]
            ]
        else:
            ws.title = "Opening_Balances_Template"
            headers = ["Ledger Name*", "Parent Group*", "Opening Debit Amount (₹)", "Opening Credit Amount (₹)"]
            sample_rows = [
                ["HDFC Current Account", "Bank Accounts", "450000.00", "0.00"],
                ["Cash-in-Hand", "Cash-in-Hand", "35000.00", "0.00"],
                ["Capital Account - Partner A", "Capital Account", "0.00", "485000.00"]
            ]

        # Write headers
        ws.append(headers)
        for col_num in range(1, len(headers) + 1):
            cell = ws.cell(row=1, column=col_num)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center")
            ws.column_dimensions[openpyxl.utils.get_column_letter(col_num)].width = 24

        # Write sample data
        for r in sample_rows:
            ws.append(r)
            row_idx = ws.max_row
            for col_num in range(1, len(r) + 1):
                c = ws.cell(row=row_idx, column=col_num)
                c.border = border
                c.alignment = Alignment(vertical="center")

        out = io.BytesIO()
        wb.save(out)
        out.seek(0)

        response = HttpResponse(out.read(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        response["Content-Disposition"] = f'attachment; filename="Vouch_{template_type.title()}_Template.xlsx"'
        return response
