from decimal import Decimal
from typing import Dict, List

from django.db import transaction
from django.db.models import Sum

from apps.accounting.models import LedgerEntry, PaymentAllocation, Voucher
from apps.accounting.services.effective_voucher_service import EffectiveVoucherService
from apps.accounting.services.period_service import PeriodBalanceService
from apps.accounting.services.statement_parser_service import normalize_reference
from apps.accounting.statement_recon_models import (
    InternalStatementSnapshot,
    StatementLine,
    StatementReconciliation,
)


def _q(val) -> Decimal:
    return Decimal(str(val or "0.00")).quantize(Decimal("0.01"))


class StatementPerspectiveService:
    """
    Normalizes both SriLekh internal ledger records and external counterparty statement lines
    into a single Canonical Reconciliation Perspective:
      + (Positive) = Amount receivable by our business from the counterparty
      - (Negative) = Amount payable by our business to the counterparty
    """

    PERSPECTIVE_INVERTED = "AUTO_COUNTERPARTY_INVERTED"
    PERSPECTIVE_SAME = "SAME_AS_OUR_BOOKS"

    @classmethod
    def normalize_external_line_amount(
        cls,
        raw_debit: Decimal,
        raw_credit: Decimal,
        perspective_mode: str = PERSPECTIVE_INVERTED,
    ) -> Decimal:
        """
        In our internal books:
          DR increases receivable / reduces payable (+)
          CR decreases receivable / increases payable (-)
        In a counterparty's own statement (AUTO_COUNTERPARTY_INVERTED):
          Their CR = our DR (+); their DR = our CR (-)
        If uploaded file is already from our perspective (SAME_AS_OUR_BOOKS):
          DR (+), CR (-)
        """
        dr = _q(raw_debit)
        cr = _q(raw_credit)
        if perspective_mode == cls.PERSPECTIVE_SAME:
            return _q(dr - cr)
        return _q(cr - dr)

    @classmethod
    @transaction.atomic
    def apply_external_perspective(
        cls,
        reconciliation: StatementReconciliation,
        perspective_mode: str = PERSPECTIVE_INVERTED,
    ) -> Dict[str, object]:
        lines = list(StatementLine.objects.filter(reconciliation=reconciliation).order_by("row_number", "id"))
        ext_sum = Decimal("0.00")
        for line in lines:
            signed = cls.normalize_external_line_amount(line.raw_debit, line.raw_credit, perspective_mode)
            line.canonical_signed_amount = signed
            if not line.is_excluded:
                ext_sum += signed

        if lines:
            StatementLine.objects.bulk_update(lines, ["canonical_signed_amount"])

        # Normalize external opening & closing balances if needed:
        # Opening + Sum(Signed Txns) should equal Closing
        op = _q(reconciliation.external_opening_balance)
        cl = _q(reconciliation.external_closing_balance)
        expected_cl = _q(op + ext_sum)
        ext_valid = (cl == expected_cl) if (reconciliation.external_closing_balance is not None and lines) else True

        cfg = dict(reconciliation.normalization_config or {})
        cfg["perspective_mode"] = perspective_mode
        reconciliation.normalization_config = cfg
        reconciliation.external_balance_valid = ext_valid

        warnings = [w for w in (reconciliation.balance_warnings or []) if not str(w).startswith("External statement")]
        if not ext_valid:
            warnings.append(
                f"External statement arithmetic mismatch: Opening ({op}) + Net Transactions ({ext_sum}) = {expected_cl}, "
                f"but stated Closing Balance is {cl} (diff {cl - expected_cl})."
            )
        reconciliation.balance_warnings = warnings
        reconciliation.save(update_fields=["normalization_config", "external_balance_valid", "balance_warnings", "updated_at"])
        return {
            "perspective_mode": perspective_mode,
            "external_net_transactions": str(ext_sum),
            "expected_closing": str(expected_cl),
            "external_balance_valid": ext_valid,
        }

    @classmethod
    @transaction.atomic
    def generate_internal_snapshot(cls, reconciliation: StatementReconciliation) -> Dict[str, object]:
        """
        Generates non-mutating InternalStatementSnapshot records from SriLekh's authoritative
        PeriodBalanceService + LedgerEntry aggregated per Voucher (no duplicate lines per voucher).
        """
        company = reconciliation.company
        ledger = reconciliation.party_ledger
        if not isinstance(ledger.opening_balance, Decimal):
            ledger.opening_balance = _q(ledger.opening_balance)
        d_from = reconciliation.period_start
        d_to = reconciliation.period_end

        bal_info = PeriodBalanceService.calculate_ledger_period_balance(ledger, d_from, d_to)
        op_raw = _q(bal_info["opening_balance"])
        op_signed = op_raw if bal_info["opening_type"] == "DR" else -op_raw

        cl_raw = _q(bal_info["closing_balance"])
        cl_signed = cl_raw if bal_info["closing_type"] == "DR" else -cl_raw

        # Aggregate LedgerEntry at Voucher level for this party ledger
        agg_rows = list(
            LedgerEntry.objects.filter(
                ledger=ledger,
                voucher__company=company,
                voucher__voucher_date__gte=d_from,
                voucher__voucher_date__lte=d_to,
                voucher__status__in=EffectiveVoucherService.ACCOUNTING_STATUSES,
            )
            .values("voucher_id")
            .annotate(tot_dr=Sum("debit_amount"), tot_cr=Sum("credit_amount"))
        )

        voucher_ids = [r["voucher_id"] for r in agg_rows]
        vouchers_by_id = {
            v.id: v
            for v in Voucher.objects.filter(id__in=voucher_ids, company=company)
            .defer("attachment_data", "attachment_mime")
            .order_by("voucher_date", "created_at")
        }

        # Batch fetch GST tax components per voucher
        tax_map: Dict[object, Dict[str, Decimal]] = {}
        if voucher_ids:
            tax_rows = (
                LedgerEntry.objects.filter(voucher_id__in=voucher_ids, ledger__ledger_type="TAX")
                .values("voucher_id", "ledger__name")
                .annotate(dr=Sum("debit_amount"), cr=Sum("credit_amount"))
            )
            for row in tax_rows:
                vid = row["voucher_id"]
                bucket = tax_map.setdefault(vid, {"cgst": Decimal("0.00"), "sgst": Decimal("0.00"), "igst": Decimal("0.00")})
                net = abs(_q(row["dr"]) - _q(row["cr"]))
                lname = (row["ledger__name"] or "").lower()
                if "cgst" in lname:
                    bucket["cgst"] += net
                elif "sgst" in lname:
                    bucket["sgst"] += net
                elif "igst" in lname:
                    bucket["igst"] += net

        # Batch fetch PaymentAllocations (both as invoice and as payment)
        alloc_by_voucher: Dict[object, Dict[str, object]] = {}
        if voucher_ids:
            for a in PaymentAllocation.objects.filter(company=company, invoice_voucher_id__in=voucher_ids).select_related("payment_voucher"):
                info = alloc_by_voucher.setdefault(a.invoice_voucher_id, {"amt": Decimal("0.00"), "refs": []})
                info["amt"] += _q(a.allocated_amount)
                if a.payment_voucher:
                    info["refs"].append(a.payment_voucher.voucher_number)
            for a in PaymentAllocation.objects.filter(company=company, payment_voucher_id__in=voucher_ids).select_related("invoice_voucher"):
                info = alloc_by_voucher.setdefault(a.payment_voucher_id, {"amt": Decimal("0.00"), "refs": []})
                info["amt"] += _q(a.allocated_amount)
                if a.invoice_voucher:
                    info["refs"].append(a.invoice_voucher.voucher_number)

        agg_map = {r["voucher_id"]: r for r in agg_rows}

        # Clear previous snapshots for this run before rebuilding
        InternalStatementSnapshot.objects.filter(reconciliation=reconciliation).delete()

        snapshots: List[InternalStatementSnapshot] = []
        running = op_signed
        net_txns = Decimal("0.00")

        ordered_vouchers = sorted(
            vouchers_by_id.values(),
            key=lambda x: (x.voucher_date, x.created_at, x.voucher_number),
        )
        for v in ordered_vouchers:
            r = agg_map[v.id]
            dr = _q(r["tot_dr"])
            cr = _q(r["tot_cr"])
            signed = _q(dr - cr)
            running = _q(running + signed)
            net_txns = _q(net_txns + signed)

            taxes = tax_map.get(v.id, {})
            cgst = _q(taxes.get("cgst", Decimal("0.00")))
            sgst = _q(taxes.get("sgst", Decimal("0.00")))
            igst = _q(taxes.get("igst", Decimal("0.00")))
            gst_tot = _q(cgst + sgst + igst)
            tds_amt = _q(getattr(v, "tds_amount", Decimal("0.00")))
            taxable = _q(max(Decimal("0.00"), _q(v.total_amount) - gst_tot))

            alloc_info = alloc_by_voucher.get(v.id, {"amt": Decimal("0.00"), "refs": []})
            alloc_amt = _q(alloc_info["amt"])
            unalloc_amt = _q(max(Decimal("0.00"), _q(v.total_amount) - alloc_amt))

            ref_primary = v.external_invoice_number or v.reference_number or v.voucher_number
            snapshots.append(
                InternalStatementSnapshot(
                    reconciliation=reconciliation,
                    company=company,
                    voucher=v,
                    voucher_id_ref=v.id,
                    voucher_number=v.voucher_number,
                    external_invoice_number=v.external_invoice_number or "",
                    reference_number=v.reference_number or "",
                    normalized_reference=normalize_reference(ref_primary),
                    transaction_date=v.voucher_date,
                    voucher_type=v.voucher_type,
                    narration=v.narration or "",
                    debit_amount=dr,
                    credit_amount=cr,
                    canonical_signed_amount=signed,
                    running_balance=running,
                    taxable_amount=taxable,
                    cgst_amount=cgst,
                    sgst_amount=sgst,
                    igst_amount=igst,
                    gst_total=gst_tot,
                    tds_amount=tds_amt,
                    allocated_amount=alloc_amt,
                    unallocated_amount=unalloc_amt,
                    allocation_refs=alloc_info["refs"],
                    is_out_of_period=False,
                    snapshot_metadata={
                        "voucher_total_amount": str(_q(v.total_amount)),
                        "status": v.status,
                    },
                )
            )

        if snapshots:
            InternalStatementSnapshot.objects.bulk_create(snapshots, batch_size=500)

        internal_valid = _q(op_signed + net_txns) == cl_signed
        reconciliation.internal_opening_balance = op_signed
        reconciliation.internal_closing_balance = cl_signed
        reconciliation.internal_balance_valid = internal_valid

        warnings = [w for w in (reconciliation.balance_warnings or []) if not str(w).startswith("Internal ledger")]
        if not internal_valid:
            warnings.append(
                f"Internal ledger arithmetic mismatch: Opening ({op_signed}) + Net ({net_txns}) != Closing ({cl_signed})."
            )
        reconciliation.balance_warnings = warnings
        reconciliation.save(
            update_fields=[
                "internal_opening_balance",
                "internal_closing_balance",
                "internal_balance_valid",
                "balance_warnings",
                "updated_at",
            ]
        )
        return {
            "snapshot_count": len(snapshots),
            "internal_opening_balance": str(op_signed),
            "internal_closing_balance": str(cl_signed),
            "internal_balance_valid": internal_valid,
        }
