from io import BytesIO
from xml.sax.saxutils import escape as xml_escape
from decimal import Decimal
from typing import Any, Dict, List

import openpyxl
from openpyxl.styles import Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from apps.accounting.statement_recon_models import (
    InternalStatementSnapshot,
    StatementDiscrepancy,
    StatementLine,
    StatementMatch,
    StatementMatchLine,
    StatementReconciliation,
)


def _q(val) -> Decimal:
    return Decimal(str(val or "0.00")).quantize(Decimal("0.01"))


def _safe_excel_cell(val):
    if isinstance(val, str) and val and val[0] in ("=", "+", "-", "@", "\t", "\r"):
        if val[0] == "-" and len(val) > 1 and (val[1].isdigit() or val[1] == "."):
            return val
        return "'" + val
    return val


class StatementExportService:
    """Generates Excel (9-sheet), PDF, and Counterparty Clarification reports."""

    @staticmethod
    def _collect_sets(reconciliation: StatementReconciliation):
        matches = list(
            StatementMatch.objects.filter(reconciliation=reconciliation)
            .exclude(confirmation_status="REJECTED")
            .prefetch_related("lines__external_line", "lines__internal_line")
        )
        matched_ext_ids = set()
        matched_int_ids = set()
        for m in matches:
            for ml in m.lines.all():
                if ml.side == "EXTERNAL" and ml.external_line_id:
                    matched_ext_ids.add(ml.external_line_id)
                elif ml.side == "INTERNAL" and ml.internal_line_id:
                    matched_int_ids.add(ml.internal_line_id)

        ext_lines = list(StatementLine.objects.filter(reconciliation=reconciliation, is_excluded=False).order_by("row_number"))
        int_lines = list(InternalStatementSnapshot.objects.filter(reconciliation=reconciliation).order_by("transaction_date"))
        unmatched_ext = [e for e in ext_lines if e.id not in matched_ext_ids]
        unmatched_int = [i for i in int_lines if i.id not in matched_int_ids]
        discrepancies = list(
            StatementDiscrepancy.objects.filter(reconciliation=reconciliation)
            .select_related("external_line", "internal_line")
            .order_by("created_at")
        )
        return matches, unmatched_ext, unmatched_int, discrepancies

    @classmethod
    def export_excel_bytes(cls, reconciliation: StatementReconciliation) -> bytes:
        matches, unmatched_ext, unmatched_int, discrepancies = cls._collect_sets(reconciliation)
        summary = reconciliation.summary_metrics or {}

        wb = openpyxl.Workbook()
        header_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
        header_font = Font(color="FFFFFF", bold=True)

        def setup_sheet(ws, headers: List[str], rows: List[List[Any]]):
            ws.append(headers)
            for cell in ws[1]:
                cell.fill = header_fill
                cell.font = header_font
            for r in rows:
                ws.append([_safe_excel_cell(c) for c in r])

        # 1. Summary
        ws_sum = wb.active
        ws_sum.title = "Summary"
        setup_sheet(
            ws_sum,
            ["Metric", "Value"],
            [
                ["Company", reconciliation.company.name],
                ["Counterparty", reconciliation.party_ledger.name],
                ["Counterparty GSTIN", reconciliation.party_ledger.gstin or "-"],
                ["Reconciliation Type", reconciliation.get_reconciliation_type_display()],
                ["Version", reconciliation.version],
                ["Status", reconciliation.status],
                ["Period", f"{reconciliation.period_start} to {reconciliation.period_end}"],
                ["External Opening Balance", str(reconciliation.external_opening_balance)],
                ["Internal Opening Balance", str(reconciliation.internal_opening_balance)],
                ["External Closing Balance", str(reconciliation.external_closing_balance)],
                ["Internal Closing Balance", str(reconciliation.internal_closing_balance)],
                ["Closing Balance Difference", str(summary.get("closing_balance_difference", "0.00"))],
                ["Matched Groups", summary.get("matched_groups", 0)],
                ["Matched Total", str(summary.get("matched_total", "0.00"))],
                ["Unmatched External Count", summary.get("unmatched_external_count", 0)],
                ["Unmatched Internal Count", summary.get("unmatched_internal_count", 0)],
                ["Unresolved Amount", str(reconciliation.unresolved_difference)],
            ],
        )

        # 2. Matched Transactions
        ws_m = wb.create_sheet("Matched Transactions")
        m_rows = []
        for m in matches:
            ext_refs = ", ".join(ml.external_line.external_reference or f"Row#{ml.external_line.row_number}" for ml in m.lines.all() if ml.side == "EXTERNAL" and ml.external_line)
            int_refs = ", ".join(ml.internal_line.voucher_number for ml in m.lines.all() if ml.side == "INTERNAL" and ml.internal_line)
            m_rows.append([
                m.match_type, m.matching_method, m.confidence_category, str(m.match_score),
                m.confirmation_status, ext_refs, int_refs,
                str(m.external_total), str(m.internal_total), str(m.amount_difference), m.match_explanation
            ])
        setup_sheet(ws_m, ["Match Type", "Method", "Confidence", "Score", "Status", "External Refs", "Internal Vouchers", "External Total", "Internal Total", "Difference", "Explanation"], m_rows)

        # 3. Unmatched External
        ws_ue = wb.create_sheet("Unmatched External")
        setup_sheet(
            ws_ue,
            ["Row#", "Date", "External Ref", "Doc Type", "Description", "Raw Debit", "Raw Credit", "Canonical Signed"],
            [[e.row_number, str(e.transaction_date or ""), e.external_reference, e.document_type, e.description, str(e.raw_debit), str(e.raw_credit), str(e.canonical_signed_amount)] for e in unmatched_ext],
        )

        # 4. Unmatched Internal
        ws_ui = wb.create_sheet("Unmatched Internal")
        setup_sheet(
            ws_ui,
            ["Date", "Voucher No", "External Inv No", "Type", "Narration", "Debit", "Credit", "Canonical Signed"],
            [[str(i.transaction_date), i.voucher_number, i.external_invoice_number, i.voucher_type, i.narration, str(i.debit_amount), str(i.credit_amount), str(i.canonical_signed_amount)] for i in unmatched_int],
        )

        # 5. Amount Mismatches
        ws_am = wb.create_sheet("Amount Mismatches")
        am_rows = [
            [
                d.discrepancy_type,
                d.external_line.external_reference if d.external_line else "",
                d.internal_line.voucher_number if d.internal_line else "",
                str(d.difference_amount),
                d.status,
                d.explanation,
            ]
            for d in discrepancies if d.discrepancy_type in ("AMOUNT_MISMATCH", "GST_DIFFERENCE", "TDS_DIFFERENCE")
        ]
        setup_sheet(ws_am, ["Type", "External Ref", "Internal Voucher", "Difference", "Status", "Explanation"], am_rows)

        # 6. Partial Settlements
        ws_ps = wb.create_sheet("Partial Settlements")
        ps_rows = [
            [
                m.confirmation_status,
                ", ".join(ml.external_line.external_reference or f"Row#{ml.external_line.row_number}" for ml in m.lines.all() if ml.side == "EXTERNAL" and ml.external_line),
                ", ".join(ml.internal_line.voucher_number for ml in m.lines.all() if ml.side == "INTERNAL" and ml.internal_line),
                str(m.external_total), str(m.internal_total), str(m.amount_difference), m.match_explanation
            ]
            for m in matches if m.match_type == "PARTIAL"
        ]
        setup_sheet(ws_ps, ["Status", "External Ref", "Internal Voucher", "External Paid", "Internal Bill", "Remaining/Diff", "Explanation"], ps_rows)

        # 7. Duplicate Candidates
        ws_dup = wb.create_sheet("Duplicate Candidates")
        dup_rows = [
            [
                d.discrepancy_type,
                d.external_line.external_reference if d.external_line else "",
                d.internal_line.voucher_number if d.internal_line else "",
                str(d.difference_amount),
                d.status,
                d.explanation,
            ]
            for d in discrepancies if d.discrepancy_type in ("DUPLICATE_EXTERNAL_ENTRY", "DUPLICATE_INTERNAL_ENTRY")
        ]
        setup_sheet(ws_dup, ["Type", "External Ref", "Internal Voucher", "Amount", "Status", "Explanation"], dup_rows)

        # 8. Resolved Discrepancies
        ws_res = wb.create_sheet("Resolved Discrepancies")
        res_rows = [
            [d.discrepancy_type, str(d.difference_amount), d.status, d.resolution_notes, d.explanation]
            for d in discrepancies if d.status not in ("OPEN", "DISPUTED")
        ]
        setup_sheet(ws_res, ["Type", "Difference", "Status", "Resolution Notes", "Explanation"], res_rows)

        # 9. Unresolved Discrepancies
        ws_unres = wb.create_sheet("Unresolved Discrepancies")
        unres_rows = [
            [d.discrepancy_type, str(d.difference_amount), d.status, d.explanation]
            for d in discrepancies if d.status in ("OPEN", "DISPUTED")
        ]
        setup_sheet(ws_unres, ["Type", "Difference", "Status", "Explanation"], unres_rows)

        buf = BytesIO()
        wb.save(buf)
        return buf.getvalue()

    @classmethod
    def export_pdf_bytes(cls, reconciliation: StatementReconciliation) -> bytes:
        matches, unmatched_ext, unmatched_int, discrepancies = cls._collect_sets(reconciliation)
        summary = reconciliation.summary_metrics or {}
        buf = BytesIO()
        doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=24, rightMargin=24, topMargin=24, bottomMargin=24)
        styles = getSampleStyleSheet()
        elements = []

        elements.append(Paragraph(f"<b>SriLekh Counterparty Statement Reconciliation Report (v{reconciliation.version})</b>", styles["Title"]))
        elements.append(Paragraph(
            f"Business: <b>{xml_escape(str(reconciliation.company.name))}</b> | Counterparty: <b>{xml_escape(str(reconciliation.party_ledger.name))}</b> "
            f"(GSTIN: {xml_escape(str(reconciliation.party_ledger.gstin or 'N/A'))}) | Type: <b>{xml_escape(str(reconciliation.reconciliation_type))}</b> | "
            f"Period: <b>{reconciliation.period_start} to {reconciliation.period_end}</b> | Status: <b>{xml_escape(str(reconciliation.status))}</b>",
            styles["Normal"],
        ))
        elements.append(Spacer(1, 10))

        bal_data = [
            ["Balance Comparison", "External Statement", "SriLekh Books", "Difference"],
            ["Opening Balance", str(reconciliation.external_opening_balance), str(reconciliation.internal_opening_balance), str(summary.get("opening_balance_difference", "0.00"))],
            ["Closing Balance", str(reconciliation.external_closing_balance), str(reconciliation.internal_closing_balance), str(summary.get("closing_balance_difference", "0.00"))],
            ["Unresolved Discrepancy Total", "-", "-", str(reconciliation.unresolved_difference)],
        ]
        t_bal = Table(bal_data, colWidths=[180, 140, 140, 140])
        t_bal.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E293B")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
        ]))
        elements.append(t_bal)
        elements.append(Spacer(1, 12))

        elements.append(Paragraph(
            f"<b>Summary:</b> Matched Groups: {summary.get('matched_groups', 0)} (Total {summary.get('matched_total', '0.00')}) | "
            f"Unmatched External: {len(unmatched_ext)} | Unmatched Internal: {len(unmatched_int)} | "
            f"Open Discrepancies: {summary.get('open_discrepancies_count', 0)}",
            styles["Normal"],
        ))
        elements.append(Spacer(1, 10))

        disc_rows = [["Type", "Ext Ref", "Int Voucher", "Diff Amount", "Status", "Explanation"]]
        for d in discrepancies[:60]:
            disc_rows.append([
                d.discrepancy_type,
                (d.external_line.external_reference if d.external_line else "-")[:20],
                (d.internal_line.voucher_number if d.internal_line else "-")[:20],
                str(d.difference_amount),
                d.status,
                (d.explanation or "")[:95],
            ])
        if len(disc_rows) > 1:
            t_disc = Table(disc_rows, colWidths=[130, 80, 80, 75, 90, 310])
            t_disc.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.lightgrey),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
            ]))
            elements.append(Paragraph("<b>Discrepancies</b>", styles["Heading3"]))
            elements.append(t_disc)

        if reconciliation.notes:
            elements.append(Spacer(1, 10))
            elements.append(Paragraph(f"<b>Notes:</b> {xml_escape(str(reconciliation.notes))}", styles["Normal"]))

        doc.build(elements)
        return buf.getvalue()

    @classmethod
    def build_clarification_report(cls, reconciliation: StatementReconciliation) -> Dict[str, Any]:
        discrepancies = list(
            StatementDiscrepancy.objects.filter(reconciliation=reconciliation, status__in=["OPEN", "DISPUTED"])
            .select_related("external_line", "internal_line")
            .order_by("created_at")
        )
        items = []
        for d in discrepancies:
            ext = d.external_line
            intl = d.internal_line
            items.append({
                "discrepancy_id": str(d.id),
                "discrepancy_type": d.discrepancy_type,
                "their_reference": ext.external_reference if ext else "-",
                "our_reference": intl.voucher_number if intl else "-",
                "their_amount": str(ext.canonical_signed_amount) if ext else "0.00",
                "our_amount": str(intl.canonical_signed_amount) if intl else "0.00",
                "difference": str(d.difference_amount),
                "date": str((ext.transaction_date if ext else None) or (intl.transaction_date if intl else "") or ""),
                "requested_clarification": d.explanation,
                "remarks": d.resolution_notes or "",
            })

        subject = f"Statement Reconciliation Clarification — {reconciliation.company.name} & {reconciliation.party_ledger.name} ({reconciliation.period_start} to {reconciliation.period_end})"
        body_lines = [
            f"Dear {reconciliation.party_ledger.name} Team,",
            "",
            f"We reconciled your account statement for {reconciliation.period_start} to {reconciliation.period_end} against our books at {reconciliation.company.name}.",
            f"Closing Balance Comparison: Your Statement = {reconciliation.external_closing_balance}, Our Books = {reconciliation.internal_closing_balance}.",
            f"Please review the following {len(items)} item(s) requiring clarification:",
            "",
        ]
        for idx, it in enumerate(items[:25], start=1):
            body_lines.append(
                f"{idx}. [{it['discrepancy_type']}] Date: {it['date']} | Their Ref: {it['their_reference']} | "
                f"Our Ref: {it['our_reference']} | Diff: {it['difference']} — {it['requested_clarification']}"
            )
        body_lines.extend(["", "Kindly share supporting documents / confirmation at your earliest convenience.", f"Regards,\n{reconciliation.company.name}"])

        return {
            "subject": subject,
            "message_text": "\n".join(body_lines),
            "items": items,
        }
