import os
import uuid
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.db.models import Q, Sum
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsCompanyMember, get_authorized_company, user_has_company_roles
from apps.accounting.models import FinancialYear, Voucher
from apps.accounting.services.statement_export_service import StatementExportService
from apps.accounting.services.statement_matching_service import CounterpartyStatementMatchingService
from apps.accounting.services.statement_parser_service import (
    ALLOWED_STATEMENT_EXTENSIONS,
    CLIENT_PARSED_STATEMENT_EXTENSIONS,
    PARSER_VERSION,
    StatementParserService,
    detect_column_mapping,
    normalize_reference,
    parse_decimal_amount,
    parse_statement_date,
)
from apps.accounting.services.statement_perspective_service import StatementPerspectiveService
from apps.accounting.services.statement_storage_service import (
    StatementStorageCorruptionError,
    StatementStorageNotFoundError,
    StatementStorageService,
    StatementStorageUnavailableError,
)
from apps.accounting.services.upload_security import (
    MAX_IMPORT_FILE_SIZE,
    MAX_IMPORT_ROWS,
    UploadValidationError,
    validate_upload_filename,
)
from apps.accounting.statement_recon_models import (
    InternalStatementSnapshot,
    StatementDiscrepancy,
    StatementImportBatch,
    StatementLine,
    StatementMappingTemplate,
    StatementMatch,
    StatementMatchLine,
    StatementReconciliation,
    StatementReconciliationAuditLog,
)
from apps.audit.services.audit_service import AuditService
from apps.ledgers.models import Ledger

RECON_WRITE_ROLES = ["ADMIN", "OWNER", "CA", "ACCOUNTANT"]


def _q(val) -> Decimal:
    return Decimal(str(val or "0.00")).quantize(Decimal("0.01"))


def _log_audit(recon: StatementReconciliation, company, actor, action: str, details=None):
    StatementReconciliationAuditLog.objects.create(
        reconciliation=recon,
        company=company,
        actor=actor,
        action=action,
        details=details or {},
    )
    audit_action = (
        "CREATE" if action in ("CREATED", "REOPENED_NEW_VERSION")
        else ("IMPORT" if action == "FILE_UPLOADED"
              else ("RESOLVE" if action.startswith("DISCREPANCY_") else "RECONCILE"))
    )
    AuditService.log_action(
        company=company,
        user=actor,
        action=audit_action,
        model_name="StatementReconciliation",
        record_id=recon.id,
        changes={"recon_action": action, **(details or {})},
    )


def _get_recon_or_404(request, recon_id):
    company = get_authorized_company(request)
    if not company:
        return None, None, Response({"success": False, "error": "Company not authorized."}, status=403)
    recon = (
        StatementReconciliation.objects.filter(id=recon_id, company=company)
        .select_related("party_ledger", "party_ledger__group", "created_by", "finalized_by")
        .first()
    )
    if not recon:
        return company, None, Response({"success": False, "error": "Reconciliation run not found."}, status=404)
    return company, recon, None


def _require_write_role(request, company):
    if not user_has_company_roles(request.user, company, RECON_WRITE_ROLES):
        return Response(
            {"success": False, "error": "Insufficient permissions for reconciliation mutations."},
            status=status.HTTP_403_FORBIDDEN,
        )
    return None


def _serialize_recon_summary(r: StatementReconciliation) -> dict:
    return {
        "id": str(r.id),
        "company_id": str(r.company_id),
        "party_id": str(r.party_ledger_id),
        "party_name": r.party_ledger.name,
        "party_gstin": r.party_ledger.gstin or "",
        "party_pan": r.party_ledger.pan or "",
        "party_role": r.party_ledger.canonical_role,
        "reconciliation_type": r.reconciliation_type,
        "version": r.version,
        "parent_reconciliation_id": str(r.parent_reconciliation_id) if r.parent_reconciliation_id else None,
        "period_start": str(r.period_start),
        "period_end": str(r.period_end),
        "statement_date": str(r.statement_date) if r.statement_date else None,
        "currency": r.currency,
        "status": r.status,
        "external_opening_balance": str(r.external_opening_balance),
        "internal_opening_balance": str(r.internal_opening_balance),
        "external_closing_balance": str(r.external_closing_balance),
        "internal_closing_balance": str(r.internal_closing_balance),
        "unresolved_difference": str(r.unresolved_difference),
        "external_balance_valid": r.external_balance_valid,
        "internal_balance_valid": r.internal_balance_valid,
        "balance_warnings": r.balance_warnings or [],
        "normalization_config": r.normalization_config or {},
        "summary_metrics": r.summary_metrics or {},
        "notes": r.notes,
        "created_by_email": r.created_by.email if r.created_by else None,
        "finalized_at": r.finalized_at.isoformat() if r.finalized_at else None,
        "created_at": r.created_at.isoformat(),
        "updated_at": r.updated_at.isoformat(),
    }


class StatementReconDashboardAPIView(APIView):
    permission_classes = [IsAuthenticated, IsCompanyMember]

    def get(self, request):
        company = get_authorized_company(request)
        if not company:
            return Response({"success": False, "error": "Unauthorized company."}, status=403)

        qs = StatementReconciliation.objects.filter(company=company).select_related("party_ledger")

        recon_type = request.query_params.get("type")
        if recon_type in ("SUPPLIER", "CUSTOMER"):
            qs = qs.filter(reconciliation_type=recon_type)
        party_id = request.query_params.get("party_id")
        if party_id:
            qs = qs.filter(party_ledger_id=party_id)
        st = request.query_params.get("status")
        if st:
            qs = qs.filter(status=st)
        from_date = request.query_params.get("from_date")
        if from_date:
            qs = qs.filter(period_end__gte=from_date)
        to_date = request.query_params.get("to_date")
        if to_date:
            qs = qs.filter(period_start__lte=to_date)
        if request.query_params.get("unresolved_only") in ("1", "true", "True"):
            qs = qs.filter(unresolved_difference__gt=Decimal("0.00"))
        assigned_to = request.query_params.get("assigned_to")
        if assigned_to:
            qs = qs.filter(assigned_to_id=assigned_to)

        runs = list(qs[:200])
        completed_statuses = {"RECONCILED", "FINALIZED"}
        in_progress_statuses = {
            "DRAFT", "FILE_UPLOADED", "PARSING", "AWAITING_REVIEW", "READY_TO_MATCH",
            "MATCHING", "MATCHES_GENERATED", "UNDER_REVIEW", "PARTIALLY_RECONCILED",
        }

        matched_txns = 0
        unmatched_ext = 0
        unmatched_int = 0
        amount_mismatches = 0
        unresolved_count = 0
        total_unresolved_amt = Decimal("0.00")

        for r in runs:
            sm = r.summary_metrics or {}
            matched_txns += int(sm.get("matched_groups", 0))
            unmatched_ext += int(sm.get("unmatched_external_count", 0))
            unmatched_int += int(sm.get("unmatched_internal_count", 0))
            amount_mismatches += int(sm.get("amount_mismatch_count", 0))
            unresolved_count += int(sm.get("open_discrepancies_count", 0))
            total_unresolved_amt += _q(r.unresolved_difference)

        return Response({
            "success": True,
            "data": {
                "kpis": {
                    "total_runs": len(runs),
                    "completed_runs": sum(1 for r in runs if r.status in completed_statuses),
                    "in_progress_runs": sum(1 for r in runs if r.status in in_progress_statuses),
                    "matched_transactions": matched_txns,
                    "unmatched_external": unmatched_ext,
                    "unmatched_internal": unmatched_int,
                    "amount_mismatches": amount_mismatches,
                    "unresolved_differences": unresolved_count,
                    "total_unresolved_amount": str(_q(total_unresolved_amt)),
                },
                "runs": [_serialize_recon_summary(r) for r in runs[:50]],
            },
        })


class StatementReconListCreateAPIView(APIView):
    permission_classes = [IsAuthenticated, IsCompanyMember]

    def get(self, request):
        company = get_authorized_company(request)
        if not company:
            return Response({"success": False, "error": "Unauthorized company."}, status=403)
        qs = StatementReconciliation.objects.filter(company=company).select_related("party_ledger", "created_by")
        recon_type = request.query_params.get("type")
        if recon_type in ("SUPPLIER", "CUSTOMER"):
            qs = qs.filter(reconciliation_type=recon_type)
        party_id = request.query_params.get("party_id")
        if party_id:
            qs = qs.filter(party_ledger_id=party_id)
        return Response({"success": True, "data": [_serialize_recon_summary(r) for r in qs[:100]]})

    def post(self, request):
        company = get_authorized_company(request)
        if not company:
            return Response({"success": False, "error": "Unauthorized company."}, status=403)
        denied = _require_write_role(request, company)
        if denied:
            return denied

        data = request.data
        recon_type = data.get("reconciliation_type")
        if recon_type not in ("SUPPLIER", "CUSTOMER"):
            return Response({"success": False, "error": "reconciliation_type must be SUPPLIER or CUSTOMER."}, status=400)

        party_id = data.get("party_id") or data.get("party_ledger_id")
        party = Ledger.objects.filter(id=party_id, company=company).select_related("group").first()
        if not party:
            return Response({"success": False, "error": "Party ledger not found in this company."}, status=404)

        p_start, _ = parse_statement_date(data.get("period_start"))
        p_end, _ = parse_statement_date(data.get("period_end"))
        if not p_start or not p_end or p_start > p_end:
            return Response({"success": False, "error": "Valid period_start and period_end are required."}, status=400)

        stmt_date, _ = parse_statement_date(data.get("statement_date"))
        fy = None
        if data.get("financial_year_id"):
            fy = FinancialYear.objects.filter(id=data["financial_year_id"], company=company).first()

        prior_version = (
            StatementReconciliation.objects.filter(
                company=company, party_ledger=party, reconciliation_type=recon_type, period_start=p_start, period_end=p_end
            )
            .order_by("-version")
            .first()
        )
        next_ver = (prior_version.version + 1) if prior_version else 1

        recon = StatementReconciliation.objects.create(
            company=company,
            party_ledger=party,
            reconciliation_type=recon_type,
            version=next_ver,
            parent_reconciliation=prior_version,
            period_start=p_start,
            period_end=p_end,
            statement_date=stmt_date or p_end,
            financial_year=fy,
            currency=str(data.get("currency") or "INR")[:10],
            external_opening_balance=_q(data.get("external_opening_balance")),
            external_closing_balance=_q(data.get("external_closing_balance")),
            normalization_config={
                "perspective_mode": data.get("perspective_mode") or StatementPerspectiveService.PERSPECTIVE_INVERTED,
                "date_tolerance_days": int(data.get("date_tolerance_days") or 5),
                "amount_tolerance": str(_q(data.get("amount_tolerance") or "1.00")),
            },
            notes=str(data.get("notes") or ""),
            created_by=request.user,
            assigned_to=request.user,
        )
        _log_audit(recon, company, request.user, "CREATED", {"version": next_ver, "party": party.name})
        return Response({"success": True, "data": _serialize_recon_summary(recon)}, status=201)


class StatementReconDetailAPIView(APIView):
    permission_classes = [IsAuthenticated, IsCompanyMember]

    def get(self, request, recon_id):
        company, recon, err = _get_recon_or_404(request, recon_id)
        if err:
            return err

        batches = [
            {
                "id": str(b.id),
                "original_filename": b.original_filename,
                "file_type": b.file_type,
                "file_size": b.file_size,
                "file_hash": b.file_hash,
                "import_status": b.import_status,
                "parsing_status": b.parsing_status,
                "worksheet_name": b.worksheet_name,
                "available_worksheets": b.available_worksheets,
                "raw_headers": b.raw_headers,
                "raw_rows_preview": b.raw_rows_preview[:50],
                "column_mapping": b.column_mapping,
                "duplicate_file_warning": b.duplicate_file_warning,
                "parsing_warnings": b.parsing_warnings,
                "imported_at": b.imported_at.isoformat(),
            }
            for b in recon.import_batches.all()
        ]

        ext_lines = [
            {
                "id": str(e.id),
                "row_number": e.row_number,
                "page_number": e.page_number,
                "transaction_date": str(e.transaction_date) if e.transaction_date else None,
                "raw_date_str": e.raw_date_str,
                "external_reference": e.external_reference,
                "description": e.description,
                "document_type": e.document_type,
                "raw_debit": str(e.raw_debit),
                "raw_credit": str(e.raw_credit),
                "canonical_signed_amount": str(e.canonical_signed_amount),
                "running_balance": str(e.running_balance) if e.running_balance is not None else None,
                "tax_amount": str(e.tax_amount) if e.tax_amount is not None else None,
                "tds_amount": str(e.tds_amount) if e.tds_amount is not None else None,
                "validation_status": e.validation_status,
                "is_excluded": e.is_excluded,
            }
            for e in recon.external_lines.all()[:500]
        ]

        int_lines = [
            {
                "id": str(i.id),
                "voucher_id": str(i.voucher_id_ref),
                "voucher_number": i.voucher_number,
                "external_invoice_number": i.external_invoice_number,
                "reference_number": i.reference_number,
                "transaction_date": str(i.transaction_date),
                "voucher_type": i.voucher_type,
                "narration": i.narration,
                "debit_amount": str(i.debit_amount),
                "credit_amount": str(i.credit_amount),
                "canonical_signed_amount": str(i.canonical_signed_amount),
                "running_balance": str(i.running_balance) if i.running_balance is not None else None,
                "gst_total": str(i.gst_total),
                "tds_amount": str(i.tds_amount),
                "allocated_amount": str(i.allocated_amount),
                "unallocated_amount": str(i.unallocated_amount),
            }
            for i in recon.internal_lines.all()[:500]
        ]

        matches = []
        for m in recon.matches.prefetch_related("lines__external_line", "lines__internal_line").all()[:500]:
            matches.append({
                "id": str(m.id),
                "match_type": m.match_type,
                "matching_method": m.matching_method,
                "confidence_category": m.confidence_category,
                "match_score": str(m.match_score),
                "match_reasons": m.match_reasons,
                "match_explanation": m.match_explanation,
                "external_total": str(m.external_total),
                "internal_total": str(m.internal_total),
                "amount_difference": str(m.amount_difference),
                "date_difference_days": m.date_difference_days,
                "confirmation_status": m.confirmation_status,
                "notes": m.notes,
                "external_lines": [
                    {
                        "id": str(ml.external_line_id),
                        "row_number": ml.external_line.row_number,
                        "date": str(ml.external_line.transaction_date or ""),
                        "reference": ml.external_line.external_reference,
                        "description": ml.external_line.description,
                        "debit": str(ml.external_line.raw_debit),
                        "credit": str(ml.external_line.raw_credit),
                        "allocated_amount": str(ml.allocated_amount),
                    }
                    for ml in m.lines.all() if ml.side == "EXTERNAL" and ml.external_line
                ],
                "internal_lines": [
                    {
                        "id": str(ml.internal_line_id),
                        "voucher_id": str(ml.internal_line.voucher_id_ref),
                        "voucher_number": ml.internal_line.voucher_number,
                        "external_invoice_number": ml.internal_line.external_invoice_number,
                        "date": str(ml.internal_line.transaction_date),
                        "voucher_type": ml.internal_line.voucher_type,
                        "narration": ml.internal_line.narration,
                        "debit": str(ml.internal_line.debit_amount),
                        "credit": str(ml.internal_line.credit_amount),
                        "allocated_amount": str(ml.allocated_amount),
                    }
                    for ml in m.lines.all() if ml.side == "INTERNAL" and ml.internal_line
                ],
            })

        discrepancies = [
            {
                "id": str(d.id),
                "discrepancy_type": d.discrepancy_type,
                "external_line_id": str(d.external_line_id) if d.external_line_id else None,
                "external_ref": d.external_line.external_reference if d.external_line else None,
                "external_date": str(d.external_line.transaction_date) if (d.external_line and d.external_line.transaction_date) else None,
                "internal_line_id": str(d.internal_line_id) if d.internal_line_id else None,
                "internal_voucher": d.internal_line.voucher_number if d.internal_line else None,
                "internal_date": str(d.internal_line.transaction_date) if d.internal_line else None,
                "difference_amount": str(d.difference_amount),
                "difference_days": d.difference_days,
                "explanation": d.explanation,
                "evidence": d.evidence,
                "status": d.status,
                "resolution_notes": d.resolution_notes,
                "draft_voucher_id": str(d.draft_voucher_id) if d.draft_voucher_id else None,
            }
            for d in recon.discrepancies.select_related("external_line", "internal_line").all()[:500]
        ]

        audits = [
            {
                "id": str(a.id),
                "action": a.action,
                "actor": a.actor.email if a.actor else "System",
                "details": a.details,
                "created_at": a.created_at.isoformat(),
            }
            for a in recon.audit_logs.select_related("actor").all()[:100]
        ]

        return Response({
            "success": True,
            "data": {
                **_serialize_recon_summary(recon),
                "batches": batches,
                "external_lines": ext_lines,
                "internal_lines": int_lines,
                "matches": matches,
                "discrepancies": discrepancies,
                "audit_logs": audits,
            },
        })

    def patch(self, request, recon_id):
        company, recon, err = _get_recon_or_404(request, recon_id)
        if err:
            return err
        denied = _require_write_role(request, company)
        if denied:
            return denied
        if recon.status == "FINALIZED":
            return Response({"success": False, "error": "Finalized reconciliation cannot be edited. Reopen as a new version."}, status=400)

        for fld in ("notes",):
            if fld in request.data:
                setattr(recon, fld, str(request.data[fld]))
        for bal_fld in ("external_opening_balance", "external_closing_balance"):
            if bal_fld in request.data and request.data[bal_fld] is not None:
                setattr(recon, bal_fld, _q(request.data[bal_fld]))
        recon.save()
        return Response({"success": True, "data": _serialize_recon_summary(recon)})


class StatementUploadAPIView(APIView):
    permission_classes = [IsAuthenticated, IsCompanyMember]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def post(self, request, recon_id):
        company, recon, err = _get_recon_or_404(request, recon_id)
        if err:
            return err
        denied = _require_write_role(request, company)
        if denied:
            return denied
        if recon.status == "FINALIZED":
            return Response({"success": False, "error": "Cannot upload to a finalized reconciliation."}, status=400)

        uploaded = request.FILES.get("file")
        client_parsed = bool(request.data.get("client_parsed"))
        if not uploaded and not client_parsed:
            return Response({"success": False, "error": "No statement file provided."}, status=400)

        batch_id = uuid.uuid4()
        if uploaded:
            try:
                stored = StatementParserService.validate_and_store_upload(uploaded, company.id, batch_id)
                extracted = StatementParserService.extract_tabular_data(
                    stored["raw_bytes"],
                    stored["file_type"],
                    worksheet_name=request.data.get("worksheet_name", ""),
                    page_selection=request.data.get("page_selection", ""),
                )
            except UploadValidationError as exc:
                return Response({"success": False, "error": str(exc)}, status=400)
            except StatementStorageUnavailableError as exc:
                return Response({"success": False, "error": str(exc)}, status=503)
            except StatementStorageCorruptionError as exc:
                return Response({"success": False, "error": str(exc)}, status=500)
        else:
            raw_filename = str(request.data.get("original_filename") or "").strip()
            try:
                ext = validate_upload_filename(raw_filename, CLIENT_PARSED_STATEMENT_EXTENSIONS)
                file_size = int(request.data.get("file_size") or 0)
                if file_size <= 0 or file_size > MAX_IMPORT_FILE_SIZE:
                    raise UploadValidationError("Invalid or oversized file_size for client-parsed statement.")
                headers = request.data.get("headers") or []
                rows = request.data.get("rows") or []
                if not isinstance(headers, list) or not isinstance(rows, list):
                    raise UploadValidationError("headers and rows must be lists.")
                if len(rows) > MAX_IMPORT_ROWS:
                    raise UploadValidationError(f"Statement exceeds maximum {MAX_IMPORT_ROWS} rows limit.")
            except (UploadValidationError, TypeError, ValueError) as exc:
                return Response({"success": False, "error": str(exc)}, status=400)

            clean_headers = [str(h or "").strip()[:120] for h in headers[:100]]
            clean_rows = [
                ["" if cell is None else str(cell)[:500] for cell in r[:100]]
                for r in rows
                if isinstance(r, list)
            ]
            file_hash = str(request.data.get("file_hash") or "").strip().lower()
            if len(file_hash) != 64 or any(c not in "0123456789abcdef" for c in file_hash):
                import hashlib
                import json as _json
                file_hash = hashlib.sha256(
                    _json.dumps({"filename": raw_filename, "headers": clean_headers, "rows": clean_rows}, sort_keys=True).encode("utf-8")
                ).hexdigest()

            file_type_map = {
                ".pdf": "PDF",
                ".xlsx": "XLSX",
                ".csv": "CSV",
                ".png": "IMAGE",
                ".jpg": "IMAGE",
                ".jpeg": "IMAGE",
                ".webp": "IMAGE",
            }
            col_map = detect_column_mapping(clean_headers) if clean_headers else {}
            stored = {
                "original_filename": raw_filename[:255],
                "file_type": file_type_map[ext],
                "content_type": str(request.data.get("content_type") or "")[:120],
                "file_size": file_size,
                "file_hash": file_hash,
                "storage_backend": "CLIENT_PARSED",
                "storage_key": "",
                "storage_path": "",
            }
            extracted = {
                "headers": clean_headers,
                "rows": clean_rows,
                "column_mapping": col_map,
                "worksheet_name": str(request.data.get("worksheet_name") or "")[:120],
                "available_worksheets": [str(w)[:120] for w in (request.data.get("available_worksheets") or [])[:50]],
                "parsing_status": "PARSED" if clean_rows else "EMPTY_OR_SCANNED",
                "warnings": [str(w)[:300] for w in (request.data.get("warnings") or [])[:20]],
            }

        dup_exists = StatementImportBatch.objects.filter(
            company=company,
            file_hash=stored["file_hash"],
            reconciliation__party_ledger=recon.party_ledger,
        ).exists()
        warnings = list(extracted["warnings"])
        if dup_exists:
            warnings.insert(0, "Duplicate upload detected: this exact file was previously imported for this counterparty.")

        try:
            batch = StatementImportBatch.objects.create(
                id=batch_id,
                reconciliation=recon,
                company=company,
                original_filename=stored["original_filename"],
                file_type=stored["file_type"],
                content_type=stored.get("content_type", ""),
                file_size=stored["file_size"],
                file_hash=stored["file_hash"],
                storage_backend=stored["storage_backend"],
                storage_key=stored["storage_key"],
                storage_path=stored["storage_path"],
                file_availability="CLIENT_PARSED" if stored["storage_backend"] == "CLIENT_PARSED" else "AVAILABLE",
                import_status="PARSED" if extracted["rows"] else "UPLOADED",
                parsing_status=extracted["parsing_status"],
                parser_version=PARSER_VERSION,
                worksheet_name=extracted["worksheet_name"],
                available_worksheets=extracted["available_worksheets"],
                raw_headers=extracted["headers"],
                raw_rows_preview=extracted["rows"][:200],
                column_mapping=extracted["column_mapping"],
                duplicate_file_warning=dup_exists,
                parsing_warnings=warnings,
                imported_by=request.user,
            )
        except Exception:
            StatementStorageService.delete_object_best_effort(stored["storage_backend"], stored["storage_key"])
            raise

        # Auto-populate StatementLine rows using detected mapping so user can review/edit immediately
        lines_data, norm_warnings, det_op, det_cl = StatementParserService.build_normalized_lines(
            extracted["headers"],
            extracted["rows"],
            extracted["column_mapping"],
            date_format_hint=request.data.get("date_format_hint", ""),
        )
        warnings.extend(norm_warnings)
        if norm_warnings:
            batch.parsing_warnings = warnings
            batch.save(update_fields=["parsing_warnings"])

        StatementLine.objects.filter(reconciliation=recon).delete()
        line_objs = [
            StatementLine(
                reconciliation=recon,
                import_batch=batch,
                company=company,
                **ld,
            )
            for ld in lines_data
        ]
        if line_objs:
            StatementLine.objects.bulk_create(line_objs, batch_size=500)

        if det_op is not None and recon.external_opening_balance == Decimal("0.00"):
            recon.external_opening_balance = det_op
        if det_cl is not None and recon.external_closing_balance == Decimal("0.00"):
            recon.external_closing_balance = det_cl
        recon.status = "AWAITING_REVIEW"
        recon.save(update_fields=["external_opening_balance", "external_closing_balance", "status", "updated_at"])

        perspective_mode = (recon.normalization_config or {}).get("perspective_mode", StatementPerspectiveService.PERSPECTIVE_INVERTED)
        StatementPerspectiveService.apply_external_perspective(recon, perspective_mode=perspective_mode)
        _log_audit(recon, company, request.user, "FILE_UPLOADED", {"filename": stored["original_filename"], "rows": len(line_objs)})

        return Response({
            "success": True,
            "data": {
                "batch_id": str(batch.id),
                "file_hash": batch.file_hash,
                "duplicate_file_warning": dup_exists,
                "parsing_status": batch.parsing_status,
                "available_worksheets": batch.available_worksheets,
                "worksheet_name": batch.worksheet_name,
                "headers": batch.raw_headers,
                "column_mapping": batch.column_mapping,
                "warnings": warnings,
                "line_count": len(line_objs),
            },
        }, status=201)


class StatementMapColumnsAPIView(APIView):
    permission_classes = [IsAuthenticated, IsCompanyMember]

    def post(self, request, recon_id):
        company, recon, err = _get_recon_or_404(request, recon_id)
        if err:
            return err
        denied = _require_write_role(request, company)
        if denied:
            return denied
        if recon.status == "FINALIZED":
            return Response({"success": False, "error": "Finalized reconciliation cannot be modified."}, status=400)

        data = request.data
        manual_rows = data.get("manual_rows")
        perspective_mode = data.get("perspective_mode") or (recon.normalization_config or {}).get(
            "perspective_mode", StatementPerspectiveService.PERSPECTIVE_INVERTED
        )

        if "external_opening_balance" in data and data["external_opening_balance"] is not None:
            recon.external_opening_balance = _q(data["external_opening_balance"])
        if "external_closing_balance" in data and data["external_closing_balance"] is not None:
            recon.external_closing_balance = _q(data["external_closing_balance"])

        if isinstance(manual_rows, list):
            batch = recon.import_batches.first()
            if not batch:
                batch = StatementImportBatch.objects.create(
                    reconciliation=recon,
                    company=company,
                    original_filename="manual_entry.json",
                    file_type="MANUAL",
                    file_size=0,
                    file_hash="manual",
                    import_status="CONFIRMED",
                    parsing_status="PARSED",
                    imported_by=request.user,
                )
            StatementLine.objects.filter(reconciliation=recon).delete()
            new_objs = []
            for idx, r in enumerate(manual_rows, start=1):
                dt, _ = parse_statement_date(r.get("transaction_date"))
                dr, _ = parse_decimal_amount(r.get("raw_debit"))
                cr, _ = parse_decimal_amount(r.get("raw_credit"))
                new_objs.append(
                    StatementLine(
                        reconciliation=recon,
                        import_batch=batch,
                        company=company,
                        row_number=idx,
                        raw_data=r,
                        transaction_date=dt,
                        raw_date_str=str(r.get("transaction_date") or ""),
                        external_reference=str(r.get("external_reference") or "")[:120],
                        normalized_reference=normalize_reference(r.get("external_reference")),
                        description=str(r.get("description") or ""),
                        document_type=r.get("document_type") or "OTHER",
                        raw_debit=dr,
                        raw_credit=cr,
                        raw_amount=dr - cr,
                        is_excluded=bool(r.get("is_excluded", False)),
                        validation_status="EXCLUDED" if r.get("is_excluded") else "VALID",
                    )
                )
            if new_objs:
                StatementLine.objects.bulk_create(new_objs, batch_size=500)
        elif data.get("batch_id") and isinstance(data.get("column_mapping"), dict):
            batch = StatementImportBatch.objects.filter(id=data["batch_id"], reconciliation=recon, company=company).first()
            if not batch:
                return Response({"success": False, "error": "Import batch not found."}, status=404)
            col_map = data["column_mapping"]
            raw_bytes = None
            if batch.storage_key or batch.storage_path:
                try:
                    raw_bytes = StatementStorageService.read_and_verify_statement_bytes(batch)
                except (StatementStorageNotFoundError, StatementStorageCorruptionError, StatementStorageUnavailableError):
                    raw_bytes = None
            if raw_bytes is not None:
                extracted = StatementParserService.extract_tabular_data(
                    raw_bytes, batch.file_type, worksheet_name=data.get("worksheet_name", batch.worksheet_name)
                )
                rows_to_parse = extracted["rows"]
                headers = extracted["headers"]
            else:
                rows_to_parse = batch.raw_rows_preview
                headers = batch.raw_headers

            lines_data, norm_warnings, det_op, det_cl = StatementParserService.build_normalized_lines(
                headers, rows_to_parse, col_map, date_format_hint=data.get("date_format_hint", "")
            )
            batch.column_mapping = col_map
            batch.import_status = "CONFIRMED"
            batch.parsing_status = "PARSED"
            batch.parsing_warnings = norm_warnings
            batch.save()

            StatementLine.objects.filter(reconciliation=recon).delete()
            line_objs = [StatementLine(reconciliation=recon, import_batch=batch, company=company, **ld) for ld in lines_data]
            if line_objs:
                StatementLine.objects.bulk_create(line_objs, batch_size=500)

        # Save reusable template only when explicitly requested
        if data.get("save_template") and data.get("template_name"):
            StatementMappingTemplate.objects.create(
                company=company,
                party_ledger=recon.party_ledger,
                name=str(data["template_name"])[:150],
                reconciliation_type=recon.reconciliation_type,
                column_mapping=data.get("column_mapping") or {},
                perspective_mode=perspective_mode,
                date_format_hint=str(data.get("date_format_hint") or "")[:40],
                created_by=request.user,
            )

        # Handle row-level exclusions
        excluded_ids = data.get("exclude_line_ids") or []
        if excluded_ids:
            StatementLine.objects.filter(reconciliation=recon, id__in=excluded_ids).update(
                is_excluded=True, validation_status="EXCLUDED"
            )

        recon.status = "READY_TO_MATCH"
        recon.save(update_fields=["external_opening_balance", "external_closing_balance", "status", "updated_at"])
        norm_res = StatementPerspectiveService.apply_external_perspective(recon, perspective_mode=perspective_mode)
        _log_audit(recon, company, request.user, "STAGING_CONFIRMED", norm_res)
        return Response({"success": True, "data": {**_serialize_recon_summary(recon), **norm_res}})


class StatementGenerateInternalAPIView(APIView):
    permission_classes = [IsAuthenticated, IsCompanyMember]

    def post(self, request, recon_id):
        company, recon, err = _get_recon_or_404(request, recon_id)
        if err:
            return err
        denied = _require_write_role(request, company)
        if denied:
            return denied
        if recon.status == "FINALIZED":
            return Response({"success": False, "error": "Finalized reconciliation cannot be modified."}, status=400)

        res = StatementPerspectiveService.generate_internal_snapshot(recon)
        _log_audit(recon, company, request.user, "INTERNAL_SNAPSHOT_GENERATED", res)
        return Response({"success": True, "data": {**_serialize_recon_summary(recon), **res}})


class StatementRunMatchingAPIView(APIView):
    permission_classes = [IsAuthenticated, IsCompanyMember]

    def post(self, request, recon_id):
        company, recon, err = _get_recon_or_404(request, recon_id)
        if err:
            return err
        denied = _require_write_role(request, company)
        if denied:
            return denied
        if recon.status == "FINALIZED":
            return Response({"success": False, "error": "Cannot re-run matching on a finalized reconciliation."}, status=400)

        # Ensure internal snapshot exists
        if not recon.internal_lines.exists():
            StatementPerspectiveService.generate_internal_snapshot(recon)

        date_tol = request.data.get("date_tolerance_days")
        amt_tol = request.data.get("amount_tolerance")
        summary = CounterpartyStatementMatchingService.run_matching(
            recon,
            actor=request.user,
            date_tolerance_days=int(date_tol) if date_tol is not None else None,
            amount_tolerance=_q(amt_tol) if amt_tol is not None else None,
        )
        _log_audit(recon, company, request.user, "MATCHING_EXECUTED", summary)
        return Response({"success": True, "data": summary})


class StatementMatchDecisionAPIView(APIView):
    permission_classes = [IsAuthenticated, IsCompanyMember]

    @transaction.atomic
    def post(self, request, recon_id, match_id):
        company, recon, err = _get_recon_or_404(request, recon_id)
        if err:
            return err
        denied = _require_write_role(request, company)
        if denied:
            return denied
        recon = StatementReconciliation.objects.select_for_update().get(id=recon.id)
        if recon.status == "FINALIZED":
            return Response({"success": False, "error": "Reconciliation is finalized."}, status=400)

        match = StatementMatch.objects.select_for_update().filter(id=match_id, reconciliation=recon, company=company).first()
        if not match:
            return Response({"success": False, "error": "Match not found."}, status=404)

        action = str(request.data.get("action") or "").upper()
        if action not in ("CONFIRM", "REJECT", "DISPUTE", "ADD_NOTE"):
            return Response({"success": False, "error": "Invalid action."}, status=400)

        if action == "CONFIRM":
            if match.confirmation_status == "CONFIRMED":
                summary = CounterpartyStatementMatchingService.recalculate_summary(recon)
                return Response({"success": True, "data": {**summary, "idempotent": True}})

            other_confirmed = StatementMatchLine.objects.filter(
                match__reconciliation=recon,
                match__confirmation_status__in=["CONFIRMED", "DISPUTED"],
            ).exclude(match=match)

            ext_used = {
                r["external_line_id"]: _q(r["tot"])
                for r in other_confirmed.filter(side="EXTERNAL", external_line_id__isnull=False)
                .values("external_line_id").annotate(tot=Sum("allocated_amount"))
            }
            int_used = {
                r["internal_line_id"]: _q(r["tot"])
                for r in other_confirmed.filter(side="INTERNAL", internal_line_id__isnull=False)
                .values("internal_line_id").annotate(tot=Sum("allocated_amount"))
            }
            for ml in match.lines.select_related("external_line", "internal_line").all():
                if ml.side == "EXTERNAL" and ml.external_line:
                    if ml.external_line.is_excluded:
                        return Response({"success": False, "error": "Cannot confirm match containing an excluded statement line."}, status=400)
                    avail = _q(abs(ml.external_line.canonical_signed_amount) - ext_used.get(ml.external_line_id, Decimal("0.00")))
                    if _q(ml.allocated_amount) > avail:
                        return Response(
                            {"success": False, "error": f"Over-allocation blocked: external line only has {avail} remaining."},
                            status=400,
                        )
                elif ml.side == "INTERNAL" and ml.internal_line:
                    avail = _q(abs(ml.internal_line.canonical_signed_amount) - int_used.get(ml.internal_line_id, Decimal("0.00")))
                    if _q(ml.allocated_amount) > avail:
                        return Response(
                            {"success": False, "error": f"Over-allocation blocked: internal voucher {ml.internal_line.voucher_number} only has {avail} remaining."},
                            status=400,
                        )

            match.confirmation_status = "CONFIRMED"
            match.confirmed_by = request.user
            match.confirmed_at = timezone.now()
        elif action == "REJECT":
            match.confirmation_status = "REJECTED"
        elif action == "DISPUTE":
            match.confirmation_status = "DISPUTED"

        if "notes" in request.data:
            match.notes = str(request.data["notes"])
        match.save()

        recon.status = "UNDER_REVIEW"
        recon.reviewed_by = request.user
        recon.save(update_fields=["status", "reviewed_by", "updated_at"])
        summary = CounterpartyStatementMatchingService.recalculate_summary(recon)
        _log_audit(recon, company, request.user, f"MATCH_{action}", {"match_id": str(match.id)})
        return Response({"success": True, "data": summary})


class StatementBulkConfirmAPIView(APIView):
    permission_classes = [IsAuthenticated, IsCompanyMember]

    def post(self, request, recon_id):
        company, recon, err = _get_recon_or_404(request, recon_id)
        if err:
            return err
        denied = _require_write_role(request, company)
        if denied:
            return denied
        if recon.status == "FINALIZED":
            return Response({"success": False, "error": "Reconciliation is finalized."}, status=400)

        # Strictly exclude AMBIGUOUS, LOW, MEDIUM, or matches with material amount difference
        eligible_qs = StatementMatch.objects.filter(
            reconciliation=recon,
            company=company,
            confirmation_status="SUGGESTED",
            confidence_category__in=["EXACT", "HIGH"],
            amount_difference=Decimal("0.00"),
        )
        eligible = list(eligible_qs)
        total_amt = _q(sum(m.internal_total for m in eligible))
        if request.data.get("dry_run"):
            return Response({
                "success": True,
                "data": {"eligible_count": len(eligible), "eligible_total": str(total_amt), "dry_run": True},
            })

        now = timezone.now()
        eligible_qs.update(confirmation_status="CONFIRMED", confirmed_by=request.user, confirmed_at=now)
        summary = CounterpartyStatementMatchingService.recalculate_summary(recon)
        _log_audit(recon, company, request.user, "BULK_CONFIRMED", {"count": len(eligible), "total": str(total_amt)})
        return Response({"success": True, "data": {**summary, "confirmed_count": len(eligible), "confirmed_total": str(total_amt)}})


class StatementManualMatchAPIView(APIView):
    permission_classes = [IsAuthenticated, IsCompanyMember]

    @transaction.atomic
    def post(self, request, recon_id):
        company, recon, err = _get_recon_or_404(request, recon_id)
        if err:
            return err
        denied = _require_write_role(request, company)
        if denied:
            return denied
        recon = StatementReconciliation.objects.select_for_update().get(id=recon.id)
        if recon.status == "FINALIZED":
            return Response({"success": False, "error": "Reconciliation is finalized."}, status=400)

        ext_ids = list(dict.fromkeys(request.data.get("external_line_ids") or []))
        int_ids = list(dict.fromkeys(request.data.get("internal_line_ids") or []))
        if not ext_ids or not int_ids:
            return Response({"success": False, "error": "Select at least one external and one internal transaction."}, status=400)

        exts = list(StatementLine.objects.filter(reconciliation=recon, company=company, is_excluded=False, id__in=ext_ids))
        ints = list(InternalStatementSnapshot.objects.filter(reconciliation=recon, company=company, id__in=int_ids))
        if len(exts) != len(ext_ids) or len(ints) != len(int_ids):
            return Response({"success": False, "error": "Invalid or excluded line selection for this reconciliation."}, status=400)

        ext_signs = {1 if e.canonical_signed_amount > 0 else (-1 if e.canonical_signed_amount < 0 else 0) for e in exts}
        int_signs = {1 if i.canonical_signed_amount > 0 else (-1 if i.canonical_signed_amount < 0 else 0) for i in ints}
        if 0 in ext_signs or 0 in int_signs or len(ext_signs) > 1 or len(int_signs) > 1 or ext_signs != int_signs:
            return Response(
                {"success": False, "error": "Selected lines must have compatible non-zero accounting directions."},
                status=400,
            )

        active_lines = StatementMatchLine.objects.filter(
            match__reconciliation=recon,
            match__confirmation_status__in=["CONFIRMED", "DISPUTED"],
        )
        ext_used = {
            r["external_line_id"]: _q(r["tot"])
            for r in active_lines.filter(side="EXTERNAL", external_line_id__in=ext_ids)
            .values("external_line_id").annotate(tot=Sum("allocated_amount"))
        }
        int_used = {
            r["internal_line_id"]: _q(r["tot"])
            for r in active_lines.filter(side="INTERNAL", internal_line_id__in=int_ids)
            .values("internal_line_id").annotate(tot=Sum("allocated_amount"))
        }

        ext_allocs = []
        for e in exts:
            rem = _q(abs(e.canonical_signed_amount) - ext_used.get(e.id, Decimal("0.00")))
            if rem <= Decimal("0.00"):
                return Response({"success": False, "error": f"External line Row #{e.row_number} has no remaining unallocated amount."}, status=400)
            ext_allocs.append((e, rem))

        int_allocs = []
        for i in ints:
            rem = _q(abs(i.canonical_signed_amount) - int_used.get(i.id, Decimal("0.00")))
            if rem <= Decimal("0.00"):
                return Response({"success": False, "error": f"Internal voucher {i.voucher_number} has no remaining unallocated amount."}, status=400)
            int_allocs.append((i, rem))

        ext_tot = _q(sum(a for _, a in ext_allocs))
        int_tot = _q(sum(a for _, a in int_allocs))
        if request.data.get("allocated_amount") is not None:
            req_amt = _q(request.data["allocated_amount"])
            if req_amt <= Decimal("0.00"):
                return Response({"success": False, "error": "Allocation amount must be positive."}, status=400)
            if req_amt > ext_tot or req_amt > int_tot:
                return Response({"success": False, "error": "Requested allocation exceeds remaining available amount."}, status=400)
            if len(ext_allocs) == 1 and len(int_allocs) == 1:
                ext_allocs[0] = (ext_allocs[0][0], req_amt)
                int_allocs[0] = (int_allocs[0][0], req_amt)
                ext_tot = req_amt
                int_tot = req_amt

        m_type = "ONE_TO_ONE" if len(exts) == 1 and len(ints) == 1 else ("ONE_TO_MANY" if len(exts) == 1 else "MANY_TO_ONE")

        match = StatementMatch.objects.create(
            reconciliation=recon,
            company=company,
            match_type=m_type,
            matching_method="MANUAL",
            confidence_category="EXACT",
            match_score=Decimal("100.00"),
            match_reasons=["manual_user_match"],
            match_explanation=str(request.data.get("notes") or "Manually matched by user."),
            external_total=ext_tot,
            internal_total=int_tot,
            amount_difference=_q(ext_tot - int_tot),
            confirmation_status="CONFIRMED",
            created_by=request.user,
            confirmed_by=request.user,
            confirmed_at=timezone.now(),
        )
        for e, amt in ext_allocs:
            StatementMatchLine.objects.create(
                match=match, company=company, side="EXTERNAL", external_line=e, allocated_amount=amt
            )
        for i, amt in int_allocs:
            StatementMatchLine.objects.create(
                match=match, company=company, side="INTERNAL", internal_line=i, allocated_amount=amt
            )

        summary = CounterpartyStatementMatchingService.recalculate_summary(recon)
        _log_audit(recon, company, request.user, "MANUAL_MATCH", {"match_id": str(match.id)})
        return Response({"success": True, "data": summary}, status=201)


class StatementDiscrepancyResolveAPIView(APIView):
    permission_classes = [IsAuthenticated, IsCompanyMember]

    @transaction.atomic
    def post(self, request, recon_id, disc_id):
        company, recon, err = _get_recon_or_404(request, recon_id)
        if err:
            return err
        denied = _require_write_role(request, company)
        if denied:
            return denied
        if recon.status == "FINALIZED":
            return Response({"success": False, "error": "Reconciliation is finalized."}, status=400)

        disc = StatementDiscrepancy.objects.select_for_update().filter(id=disc_id, reconciliation=recon, company=company).first()
        if not disc:
            return Response({"success": False, "error": "Discrepancy not found."}, status=404)

        action = str(request.data.get("action") or "").upper()
        notes = str(request.data.get("notes") or "")
        status_map = {
            "MARK_TIMING": "TIMING_DIFFERENCE",
            "MARK_ADJUSTED": "ALREADY_ADJUSTED",
            "MARK_DISPUTED": "DISPUTED",
            "MARK_DUPLICATE": "DUPLICATE_CONFIRMED",
            "RESOLVE": "RESOLVED",
            "CARRY_FORWARD": "CARRIED_FORWARD",
            "CREATE_DRAFT_VOUCHER": "DRAFT_VOUCHER_CREATED",
        }
        if action not in status_map:
            return Response({"success": False, "error": f"Unsupported action '{action}'."}, status=400)

        if action == "CREATE_DRAFT_VOUCHER":
            if disc.draft_voucher_id:
                return Response({"success": False, "error": "A draft correction voucher has already been created for this discrepancy."}, status=400)
            ext = disc.external_line
            v_type = request.data.get("voucher_type") or (
                "CREDIT_NOTE" if disc.discrepancy_type == "CREDIT_NOTE_MISSING"
                else ("DEBIT_NOTE" if disc.discrepancy_type == "DEBIT_NOTE_MISSING" else "JOURNAL")
            )
            amt = _q(abs(disc.difference_amount))
            draft = Voucher.objects.create(
                company=company,
                financial_year=recon.financial_year,
                voucher_type=v_type,
                voucher_number=f"DRAFT-REC-{str(disc.id)[:8].upper()}",
                external_invoice_number=ext.external_reference if ext else None,
                voucher_date=(ext.transaction_date if ext and ext.transaction_date else recon.period_end),
                party_ledger=recon.party_ledger,
                narration=f"[DRAFT FROM RECON v{recon.version}] {disc.explanation}",
                status="DRAFT",
                total_amount=amt,
                created_by=request.user,
            )
            disc.draft_voucher = draft

        disc.status = status_map[action]
        disc.resolution_notes = notes or disc.resolution_notes
        disc.resolved_by = request.user
        disc.resolved_at = timezone.now()
        disc.save()

        recon.status = "UNDER_REVIEW"
        recon.reviewed_by = request.user
        recon.save(update_fields=["status", "reviewed_by", "updated_at"])
        summary = CounterpartyStatementMatchingService.recalculate_summary(recon)
        _log_audit(recon, company, request.user, f"DISCREPANCY_{action}", {"discrepancy_id": str(disc.id)})
        return Response({"success": True, "data": summary})


class StatementFinalizeAPIView(APIView):
    permission_classes = [IsAuthenticated, IsCompanyMember]

    @transaction.atomic
    def post(self, request, recon_id):
        company, recon, err = _get_recon_or_404(request, recon_id)
        if err:
            return err
        denied = _require_write_role(request, company)
        if denied:
            return denied
        recon = StatementReconciliation.objects.select_for_update().get(id=recon.id)
        if recon.status == "FINALIZED":
            return Response({"success": False, "error": "This reconciliation is already finalized."}, status=400)

        summary = CounterpartyStatementMatchingService.recalculate_summary(recon)
        open_count = int(summary.get("open_discrepancies_count", 0))
        allow_partial = bool(request.data.get("allow_partial", False))
        if open_count > 0 and not allow_partial:
            return Response(
                {
                    "success": False,
                    "error": f"Cannot mark fully reconciled: {open_count} open discrepancies remain. Resolve them or pass allow_partial=true to finalize as partially reconciled.",
                },
                status=400,
            )

        recon.status = "FINALIZED"
        recon.finalized_by = request.user
        recon.finalized_at = timezone.now()
        recon.save(update_fields=["status", "finalized_by", "finalized_at", "updated_at"])
        _log_audit(recon, company, request.user, "FINALIZED", {"open_discrepancies": open_count, "allow_partial": allow_partial})
        return Response({"success": True, "data": _serialize_recon_summary(recon)})


class StatementReopenAPIView(APIView):
    permission_classes = [IsAuthenticated, IsCompanyMember]

    @transaction.atomic
    def post(self, request, recon_id):
        company, recon, err = _get_recon_or_404(request, recon_id)
        if err:
            return err
        denied = _require_write_role(request, company)
        if denied:
            return denied
        recon = StatementReconciliation.objects.select_for_update().get(id=recon.id)

        # Create a new versioned run instead of mutating finalized historical state
        new_recon = StatementReconciliation.objects.create(
            company=company,
            party_ledger=recon.party_ledger,
            reconciliation_type=recon.reconciliation_type,
            version=recon.version + 1,
            parent_reconciliation=recon,
            period_start=recon.period_start,
            period_end=recon.period_end,
            statement_date=recon.statement_date,
            financial_year=recon.financial_year,
            currency=recon.currency,
            status="DRAFT",
            external_opening_balance=recon.external_opening_balance,
            external_closing_balance=recon.external_closing_balance,
            normalization_config=recon.normalization_config,
            notes=f"Reopened from v{recon.version}. {recon.notes}".strip(),
            created_by=request.user,
            assigned_to=request.user,
        )
        recon.reopened_by = request.user
        recon.reopened_at = timezone.now()
        recon.save(update_fields=["reopened_by", "reopened_at", "updated_at"])
        _log_audit(recon, company, request.user, "REOPENED_NEW_VERSION", {"new_version_id": str(new_recon.id), "new_version": new_recon.version})
        return Response({"success": True, "data": _serialize_recon_summary(new_recon)}, status=201)


class StatementExportExcelAPIView(APIView):
    permission_classes = [IsAuthenticated, IsCompanyMember]

    def get(self, request, recon_id):
        company, recon, err = _get_recon_or_404(request, recon_id)
        if err:
            return err
        xlsx_bytes = StatementExportService.export_excel_bytes(recon)
        _log_audit(recon, company, request.user, "EXPORTED_EXCEL", {})
        resp = HttpResponse(xlsx_bytes, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        safe_name = "".join(c for c in recon.party_ledger.name[:25] if c.isalnum() or c in ("_", "-", " ")).strip() or "party"
        resp["Content-Disposition"] = f'attachment; filename="reconciliation_{safe_name}_v{recon.version}.xlsx"'
        resp["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
        resp["Pragma"] = "no-cache"
        return resp


class StatementExportPDFAPIView(APIView):
    permission_classes = [IsAuthenticated, IsCompanyMember]

    def get(self, request, recon_id):
        company, recon, err = _get_recon_or_404(request, recon_id)
        if err:
            return err
        pdf_bytes = StatementExportService.export_pdf_bytes(recon)
        _log_audit(recon, company, request.user, "EXPORTED_PDF", {})
        resp = HttpResponse(pdf_bytes, content_type="application/pdf")
        safe_name = "".join(c for c in recon.party_ledger.name[:25] if c.isalnum() or c in ("_", "-", " ")).strip() or "party"
        resp["Content-Disposition"] = f'attachment; filename="reconciliation_{safe_name}_v{recon.version}.pdf"'
        resp["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
        resp["Pragma"] = "no-cache"
        return resp


class StatementClarificationReportAPIView(APIView):
    permission_classes = [IsAuthenticated, IsCompanyMember]

    def get(self, request, recon_id):
        company, recon, err = _get_recon_or_404(request, recon_id)
        if err:
            return err
        report = StatementExportService.build_clarification_report(recon)
        return Response({"success": True, "data": report})


class StatementSourceFileDownloadAPIView(APIView):
    permission_classes = [IsAuthenticated, IsCompanyMember]

    def get(self, request, recon_id, batch_id):
        company, recon, err = _get_recon_or_404(request, recon_id)
        if err:
            return err
        batch = StatementImportBatch.objects.filter(id=batch_id, reconciliation=recon, company=company).first()
        if not batch or not (batch.storage_key or batch.storage_path):
            return Response({"success": False, "error": "Source file not found."}, status=404)
        try:
            data = StatementStorageService.read_and_verify_statement_bytes(batch)
        except StatementStorageNotFoundError:
            return Response({"success": False, "error": "Source file unavailable."}, status=404)
        except StatementStorageCorruptionError:
            return Response({"success": False, "error": "Source file integrity check failed (checksum mismatch)."}, status=409)
        except StatementStorageUnavailableError as exc:
            return Response({"success": False, "error": str(exc)}, status=503)

        _log_audit(recon, company, request.user, "SOURCE_FILE_DOWNLOADED", {"batch_id": str(batch.id), "backend": batch.storage_backend})
        resp = HttpResponse(data, content_type=batch.content_type or "application/octet-stream")
        safe_fn = "".join(c for c in batch.original_filename if c.isalnum() or c in (".", "_", "-", " ")).strip() or "statement"
        resp["Content-Disposition"] = f'attachment; filename="{safe_fn}"'
        resp["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
        resp["Pragma"] = "no-cache"
        return resp


class StatementStorageHealthAPIView(APIView):
    permission_classes = [IsAuthenticated, IsCompanyMember]

    def get(self, request):
        company = get_authorized_company(request)
        if not company:
            return Response({"success": False, "error": "Unauthorized company."}, status=403)
        health = StatementStorageService.check_storage_health(company=company)
        return Response({"success": True, "data": health})


class StatementImageExtractAPIView(APIView):
    """
    Subscription-gated OCR endpoint for extracting statement tables from
    client-rendered scanned PDF page images or uploaded statement photos.
    """
    permission_classes = [IsAuthenticated, IsCompanyMember]
    parser_classes = [JSONParser]

    def post(self, request):
        import base64
        company = get_authorized_company(request)
        if not company:
            return Response({"success": False, "error": "Unauthorized company."}, status=403)
        denied = _require_write_role(request, company)
        if denied:
            return denied

        from apps.billing.services.entitlement_service import EntitlementService
        entitlements = EntitlementService.get_company_entitlements(company.id)
        if not entitlements.get("has_paid_access"):
            return Response(
                {
                    "success": False,
                    "subscription_required": True,
                    "upgrade_url": "/pricing",
                    "error": (
                        "Scanned PDF and image statement OCR is available for subscribed accounts only. "
                        "Please upgrade your plan at /pricing or upload a text-based PDF, XLSX, or CSV."
                    ),
                },
                status=403,
            )

        images_in = request.data.get("images") or []
        if not isinstance(images_in, list) or len(images_in) == 0:
            return Response({"success": False, "error": "No statement images provided."}, status=400)
        if len(images_in) > 10:
            return Response({"success": False, "error": "Maximum 10 page images allowed per extraction."}, status=400)

        allowed_mimes = {"image/png", "image/jpeg", "image/jpg", "image/webp"}
        decoded_images = []
        for idx, item in enumerate(images_in):
            if not isinstance(item, dict):
                return Response({"success": False, "error": f"Invalid image entry at index {idx}."}, status=400)
            b64 = str(item.get("base64") or "").strip()
            mime = str(item.get("mime_type") or "image/jpeg").split(";")[0].strip().lower()
            if mime == "image/jpg":
                mime = "image/jpeg"
            if mime not in allowed_mimes:
                return Response({"success": False, "error": f"Unsupported image MIME type '{mime}'."}, status=400)
            if "," in b64:
                b64 = b64.split(",", 1)[1]
            try:
                raw = base64.b64decode(b64)
            except Exception:
                return Response({"success": False, "error": f"Invalid base64 image payload at index {idx}."}, status=400)
            if len(raw) == 0 or len(raw) > 10 * 1024 * 1024:
                return Response({"success": False, "error": f"Image {idx + 1} must be between 1 byte and 10MB."}, status=400)
            if mime == "image/png" and not raw.startswith(b"\x89PNG\r\n\x1a\n"):
                return Response({"success": False, "error": "Invalid PNG signature."}, status=400)
            if mime == "image/jpeg" and not raw.startswith(b"\xff\xd8\xff"):
                return Response({"success": False, "error": "Invalid JPEG signature."}, status=400)
            if mime == "image/webp" and not (raw[:4] == b"RIFF" and raw[8:12] == b"WEBP"):
                return Response({"success": False, "error": "Invalid WebP signature."}, status=400)
            decoded_images.append((raw, mime))

        allowed, current_count, max_limit = EntitlementService.check_and_increment_usage(
            company_id=company.id,
            metric="ocr_fast_scans",
            limit_key="ocr_fast_daily",
        )
        if not allowed:
            return Response(
                {
                    "success": False,
                    "quota_exceeded": True,
                    "upgrade_url": "/pricing",
                    "error": (
                        f"Daily OCR quota exceeded ({current_count}/{max_limit} scans used today). "
                        "Please upgrade your subscription plan at /pricing for higher scan limits."
                    ),
                },
                status=403,
            )

        try:
            extracted = StatementParserService.extract_statement_table_from_images(decoded_images)
        except UploadValidationError as exc:
            return Response({"success": False, "error": str(exc)}, status=400)

        return Response({"success": True, "data": extracted}, status=200)


class StatementMappingTemplateListAPIView(APIView):
    permission_classes = [IsAuthenticated, IsCompanyMember]

    def get(self, request):
        company = get_authorized_company(request)
        if not company:
            return Response({"success": False, "error": "Unauthorized company."}, status=403)
        qs = StatementMappingTemplate.objects.filter(company=company).select_related("party_ledger")
        return Response({
            "success": True,
            "data": [
                {
                    "id": str(t.id),
                    "name": t.name,
                    "party_id": str(t.party_ledger_id) if t.party_ledger_id else None,
                    "party_name": t.party_ledger.name if t.party_ledger else None,
                    "reconciliation_type": t.reconciliation_type,
                    "column_mapping": t.column_mapping,
                    "perspective_mode": t.perspective_mode,
                    "date_format_hint": t.date_format_hint,
                }
                for t in qs[:100]
            ],
        })


class StatementPartyHistoryAPIView(APIView):
    permission_classes = [IsAuthenticated, IsCompanyMember]

    def get(self, request, party_id):
        company = get_authorized_company(request)
        if not company:
            return Response({"success": False, "error": "Unauthorized company."}, status=403)
        party = Ledger.objects.filter(id=party_id, company=company).first()
        if not party:
            return Response({"success": False, "error": "Party not found."}, status=404)
        runs = StatementReconciliation.objects.filter(company=company, party_ledger=party).order_by("-period_end", "-version")
        carried = StatementDiscrepancy.objects.filter(
            company=company,
            reconciliation__party_ledger=party,
            status__in=["OPEN", "CARRIED_FORWARD", "DISPUTED"],
        ).select_related("reconciliation", "external_line", "internal_line")[:100]
        return Response({
            "success": True,
            "data": {
                "party_id": str(party.id),
                "party_name": party.name,
                "runs": [_serialize_recon_summary(r) for r in runs[:50]],
                "unresolved_or_carried_items": [
                    {
                        "id": str(d.id),
                        "reconciliation_id": str(d.reconciliation_id),
                        "period": f"{d.reconciliation.period_start} to {d.reconciliation.period_end}",
                        "discrepancy_type": d.discrepancy_type,
                        "difference_amount": str(d.difference_amount),
                        "status": d.status,
                        "explanation": d.explanation,
                    }
                    for d in carried
                ],
            },
        })
