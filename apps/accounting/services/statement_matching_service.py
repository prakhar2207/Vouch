from collections import defaultdict
from decimal import Decimal
from itertools import combinations
from typing import Dict, List, Optional, Set, Tuple

from django.db import transaction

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


def _doc_types_compatible(ext_doc_type: str, int_voucher_type: str, recon_type: str) -> bool:
    if ext_doc_type in ("OTHER", ""):
        return True
    if ext_doc_type == "INVOICE":
        return int_voucher_type in ("SALES", "PURCHASE", "OPENING_INVOICE", "OPENING_BILL")
    if ext_doc_type in ("PAYMENT", "RECEIPT"):
        return int_voucher_type in ("PAYMENT", "RECEIPT")
    if ext_doc_type == "CREDIT_NOTE":
        return int_voucher_type in ("CREDIT_NOTE", "JOURNAL")
    if ext_doc_type == "DEBIT_NOTE":
        return int_voucher_type in ("DEBIT_NOTE", "JOURNAL")
    if ext_doc_type == "JOURNAL":
        return int_voucher_type in ("JOURNAL", "CREDIT_NOTE", "DEBIT_NOTE")
    return True


def _token_similarity(a: str, b: str) -> float:
    ta = {w for w in (a or "").lower().split() if len(w) >= 3}
    tb = {w for w in (b or "").lower().split() if len(w) >= 3}
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / float(len(ta | tb))


class CounterpartyStatementMatchingService:
    """
    Deterministic, explainable, repeatable Counterparty Statement Matching & Discrepancy Engine.
    Never mutates accounting ledgers; preserves CONFIRMED decisions on re-run.
    """

    DEFAULT_DATE_TOLERANCE_DAYS = 5
    DEFAULT_AMOUNT_TOLERANCE = Decimal("1.00")

    @classmethod
    @transaction.atomic
    def run_matching(
        cls,
        reconciliation: StatementReconciliation,
        actor=None,
        date_tolerance_days: Optional[int] = None,
        amount_tolerance: Optional[Decimal] = None,
    ) -> Dict[str, object]:
        # Lock reconciliation row to prevent concurrent matching runs from duplicating matches/discrepancies
        reconciliation = StatementReconciliation.objects.select_for_update().get(id=reconciliation.id)
        if reconciliation.status == "FINALIZED":
            raise ValueError("Cannot run matching on a finalized reconciliation.")

        cfg = dict(reconciliation.normalization_config or {})
        date_tol = int(date_tolerance_days if date_tolerance_days is not None else cfg.get("date_tolerance_days", cls.DEFAULT_DATE_TOLERANCE_DAYS))
        amt_tol = _q(amount_tolerance if amount_tolerance is not None else cfg.get("amount_tolerance", cls.DEFAULT_AMOUNT_TOLERANCE))
        cfg["date_tolerance_days"] = date_tol
        cfg["amount_tolerance"] = str(amt_tol)
        reconciliation.normalization_config = cfg
        reconciliation.status = "MATCHING"
        reconciliation.save(update_fields=["normalization_config", "status", "updated_at"])

        # Preserve CONFIRMED / DISPUTED matches; clear prior SUGGESTED / REJECTED matches & OPEN discrepancies
        StatementMatch.objects.filter(
            reconciliation=reconciliation,
            confirmation_status__in=["SUGGESTED", "REJECTED"],
        ).delete()
        StatementDiscrepancy.objects.filter(
            reconciliation=reconciliation,
            status="OPEN",
        ).delete()

        ext_lines = list(
            StatementLine.objects.filter(reconciliation=reconciliation, is_excluded=False).order_by("row_number", "id")
        )
        int_lines = list(
            InternalStatementSnapshot.objects.filter(reconciliation=reconciliation).order_by("transaction_date", "voucher_number", "id")
        )

        # Compute remaining available amounts from already CONFIRMED matches
        ext_used: Dict[object, Decimal] = defaultdict(lambda: Decimal("0.00"))
        int_used: Dict[object, Decimal] = defaultdict(lambda: Decimal("0.00"))
        confirmed_matches = StatementMatch.objects.filter(
            reconciliation=reconciliation, confirmation_status__in=["CONFIRMED", "DISPUTED"]
        ).prefetch_related("lines")
        for m in confirmed_matches:
            for ml in m.lines.all():
                if ml.side == "EXTERNAL" and ml.external_line_id:
                    ext_used[ml.external_line_id] += _q(ml.allocated_amount)
                elif ml.side == "INTERNAL" and ml.internal_line_id:
                    int_used[ml.internal_line_id] += _q(ml.allocated_amount)

        ext_rem: Dict[object, Decimal] = {}
        for e in ext_lines:
            rem = _q(abs(e.canonical_signed_amount) - ext_used.get(e.id, Decimal("0.00")))
            if rem > Decimal("0.00"):
                ext_rem[e.id] = rem

        int_rem: Dict[object, Decimal] = {}
        for i in int_lines:
            rem = _q(abs(i.canonical_signed_amount) - int_used.get(i.id, Decimal("0.00")))
            if rem > Decimal("0.00"):
                int_rem[i.id] = rem

        new_matches: List[StatementMatch] = []
        new_match_lines: List[StatementMatchLine] = []
        new_discrepancies: List[StatementDiscrepancy] = []

        # 1. Duplicate Detection (never auto-deletes)
        dup_ext_count = cls._detect_duplicates_external(reconciliation, ext_lines, new_discrepancies)
        dup_int_count = cls._detect_duplicates_internal(reconciliation, int_lines, new_discrepancies)

        # Build fast lookup indexes for internal lines
        int_by_ref: Dict[str, List[InternalStatementSnapshot]] = defaultdict(list)
        for i in int_lines:
            if i.id not in int_rem:
                continue
            refs = {i.normalized_reference}
            if i.external_invoice_number:
                refs.add("".join(c for c in i.external_invoice_number.upper() if c.isalnum()))
            if i.voucher_number:
                refs.add("".join(c for c in i.voucher_number.upper() if c.isalnum()))
            if i.reference_number:
                refs.add("".join(c for c in i.reference_number.upper() if c.isalnum()))
            for r in refs:
                if r:
                    int_by_ref[r].append(i)

        int_by_signed_amt: Dict[Decimal, List[InternalStatementSnapshot]] = defaultdict(list)
        for i in int_lines:
            if i.id in int_rem:
                int_by_signed_amt[_q(i.canonical_signed_amount)].append(i)

        def create_match_record(
            ext_items: List[Tuple[StatementLine, Decimal]],
            int_items: List[Tuple[InternalStatementSnapshot, Decimal]],
            match_type: str,
            method: str,
            confidence: str,
            score: Decimal,
            reasons: List[str],
            explanation: str,
            date_diff: Optional[int],
        ) -> StatementMatch:
            ext_tot = _q(sum(a for _, a in ext_items))
            int_tot = _q(sum(a for _, a in int_items))
            m = StatementMatch(
                reconciliation=reconciliation,
                company=reconciliation.company,
                match_type=match_type,
                matching_method=method,
                confidence_category=confidence,
                match_score=score,
                match_reasons=reasons,
                match_explanation=explanation,
                evidence_refs={
                    "external_refs": [e.external_reference for e, _ in ext_items if e.external_reference],
                    "internal_vouchers": [i.voucher_number for i, _ in int_items],
                },
                external_total=ext_tot,
                internal_total=int_tot,
                amount_difference=_q(ext_tot - int_tot),
                date_difference_days=date_diff,
                confirmation_status="SUGGESTED",
                created_by=actor,
            )
            new_matches.append(m)
            for e, alloc in ext_items:
                new_match_lines.append(
                    StatementMatchLine(
                        match=m, company=reconciliation.company, side="EXTERNAL", external_line=e, allocated_amount=_q(alloc)
                    )
                )
                ext_rem[e.id] = _q(ext_rem[e.id] - alloc)
                if ext_rem[e.id] <= Decimal("0.00"):
                    ext_rem.pop(e.id, None)
            for i, alloc in int_items:
                new_match_lines.append(
                    StatementMatchLine(
                        match=m, company=reconciliation.company, side="INTERNAL", internal_line=i, allocated_amount=_q(alloc)
                    )
                )
                int_rem[i.id] = _q(int_rem[i.id] - alloc)
                if int_rem[i.id] <= Decimal("0.00"):
                    int_rem.pop(i.id, None)
            return m

        # 2. Level 1 — Exact Match (Reference + Exact Signed Amount + Compatible Type + Date <= date_tol)
        for e in ext_lines:
            if e.id not in ext_rem or not e.normalized_reference:
                continue
            cands = [
                i for i in int_by_ref.get(e.normalized_reference, [])
                if i.id in int_rem
                and _q(i.canonical_signed_amount) == _q(e.canonical_signed_amount)
                and _doc_types_compatible(e.document_type, i.voucher_type, reconciliation.reconciliation_type)
                and (e.transaction_date is None or abs((e.transaction_date - i.transaction_date).days) <= date_tol)
            ]
            if not cands:
                continue
            cands.sort(key=lambda i: abs((e.transaction_date - i.transaction_date).days) if e.transaction_date else 0)
            chosen = cands[0]
            ambiguous = len(cands) > 1
            ddiff = (e.transaction_date - chosen.transaction_date).days if e.transaction_date else None
            amt = min(ext_rem[e.id], int_rem[chosen.id])
            create_match_record(
                [(e, amt)],
                [(chosen, amt)],
                match_type="ONE_TO_ONE",
                method="EXACT",
                confidence="AMBIGUOUS" if ambiguous else "EXACT",
                score=Decimal("88.00") if ambiguous else Decimal("100.00"),
                reasons=["exact_reference", "exact_signed_amount", "date_within_tolerance"] + (["multiple_exact_candidates"] if ambiguous else []),
                explanation=(
                    f"Exact reference ({e.external_reference} == {chosen.external_invoice_number or chosen.voucher_number}) "
                    f"and exact amount ({amt})."
                ),
                date_diff=ddiff,
            )

        # 3. Level 2 — Strong Reference Match (Date mismatch, Amount mismatch, Partial settlement, GST/TDS difference)
        for e in ext_lines:
            if e.id not in ext_rem or not e.normalized_reference:
                continue
            cands = [
                i for i in int_by_ref.get(e.normalized_reference, [])
                if i.id in int_rem
                and (e.canonical_signed_amount * i.canonical_signed_amount) > 0  # same direction
            ]
            if not cands:
                continue
            cands.sort(key=lambda i: abs(abs(e.canonical_signed_amount) - abs(i.canonical_signed_amount)))
            chosen = cands[0]
            ambiguous = len(cands) > 1
            ddiff = (e.transaction_date - chosen.transaction_date).days if e.transaction_date else None
            e_abs = ext_rem[e.id]
            i_abs = int_rem[chosen.id]
            alloc = min(e_abs, i_abs)
            diff_amt = _q(e_abs - i_abs)

            reasons = ["strong_reference_match"]
            if ddiff is not None and abs(ddiff) > date_tol:
                reasons.append("date_outside_tolerance")
            if abs(diff_amt) > amt_tol:
                reasons.append("amount_difference")

            is_partial = (abs(diff_amt) > amt_tol) and (e_abs < i_abs)
            score = Decimal("80.00") if ambiguous else (Decimal("92.00") if abs(diff_amt) <= amt_tol else Decimal("86.00"))
            conf = "AMBIGUOUS" if ambiguous else ("HIGH" if abs(diff_amt) <= amt_tol else "MEDIUM")
            m = create_match_record(
                [(e, alloc)],
                [(chosen, alloc)],
                match_type="PARTIAL" if is_partial else "ONE_TO_ONE",
                method="STRONG_REFERENCE",
                confidence=conf,
                score=score,
                reasons=reasons,
                explanation=(
                    f"Matched by reference '{e.external_reference}' to SriLekh '{chosen.voucher_number}'. "
                    + (f"Amount difference: {diff_amt}." if abs(diff_amt) > Decimal("0.00") else "Amounts match.")
                ),
                date_diff=ddiff,
            )

            # Classify discrepancy on this matched pair
            if abs(diff_amt) > amt_tol:
                disc_type = "AMOUNT_MISMATCH"
                expl = f"Reference '{e.external_reference}' matched '{chosen.voucher_number}', but amounts differ by {diff_amt} (External {e_abs} vs Internal {i_abs})."
                if chosen.tds_amount > 0 and abs(abs(diff_amt) - chosen.tds_amount) <= Decimal("2.00"):
                    disc_type = "TDS_DIFFERENCE"
                    expl = f"Difference of {diff_amt} aligns with recorded TDS of {chosen.tds_amount} on {chosen.voucher_number}."
                elif e.tds_amount and abs(abs(diff_amt) - e.tds_amount) <= Decimal("2.00"):
                    disc_type = "TDS_DIFFERENCE"
                    expl = f"Counterparty statement reflects TDS deduction of {e.tds_amount} not recorded in {chosen.voucher_number}."
                elif e.tax_amount is not None and abs(e.tax_amount - chosen.gst_total) > Decimal("1.00"):
                    disc_type = "GST_DIFFERENCE"
                    expl = f"GST differs: External tax {e.tax_amount} vs Internal GST {chosen.gst_total} on {chosen.voucher_number}."
                elif is_partial:
                    disc_type = "PARTIAL_SETTLEMENT"
                    expl = f"Partial settlement: External {e_abs} against Internal {i_abs} ({chosen.voucher_number}); remaining {i_abs - e_abs}."

                new_discrepancies.append(
                    StatementDiscrepancy(
                        reconciliation=reconciliation,
                        company=reconciliation.company,
                        discrepancy_type=disc_type,
                        external_line=e,
                        internal_line=chosen,
                        match=m,
                        difference_amount=diff_amt,
                        difference_days=ddiff,
                        explanation=expl,
                        evidence={"external_ref": e.external_reference, "voucher_number": chosen.voucher_number},
                    )
                )
            elif ddiff is not None and abs(ddiff) > date_tol:
                new_discrepancies.append(
                    StatementDiscrepancy(
                        reconciliation=reconciliation,
                        company=reconciliation.company,
                        discrepancy_type="DATE_MISMATCH",
                        external_line=e,
                        internal_line=chosen,
                        match=m,
                        difference_amount=Decimal("0.00"),
                        difference_days=ddiff,
                        explanation=f"Transaction '{e.external_reference}' ({chosen.voucher_number}) has a {abs(ddiff)}-day date difference ({e.transaction_date} vs {chosen.transaction_date}).",
                        evidence={"external_date": str(e.transaction_date), "internal_date": str(chosen.transaction_date)},
                    )
                )

        # 4. Level 3 — Exact Amount + Date Tolerance Match (even when references differ, e.g. INV-100 vs PUR-032)
        for e in ext_lines:
            if e.id not in ext_rem:
                continue
            signed = _q(e.canonical_signed_amount)
            cands = [
                i for i in int_by_signed_amt.get(signed, [])
                if i.id in int_rem
                and _doc_types_compatible(e.document_type, i.voucher_type, reconciliation.reconciliation_type)
                and (e.transaction_date is None or abs((e.transaction_date - i.transaction_date).days) <= date_tol)
            ]
            if not cands:
                continue
            cands.sort(
                key=lambda i: (
                    abs((e.transaction_date - i.transaction_date).days) if e.transaction_date else 0,
                    -_token_similarity(e.description, i.narration),
                )
            )
            chosen = cands[0]
            ambiguous = len(cands) > 1
            ddiff = (e.transaction_date - chosen.transaction_date).days if e.transaction_date else None
            amt = min(ext_rem[e.id], int_rem[chosen.id])
            m = create_match_record(
                [(e, amt)],
                [(chosen, amt)],
                match_type="ONE_TO_ONE",
                method="AMOUNT_DATE",
                confidence="AMBIGUOUS" if ambiguous else "MEDIUM",
                score=Decimal("74.00") if ambiguous else Decimal("82.00"),
                reasons=["exact_amount", "date_within_tolerance"] + (["ambiguous_amount_date_candidates"] if ambiguous else []),
                explanation=(
                    f"Exact amount ({amt}) within {date_tol}-day window"
                    + (f" (external ref '{e.external_reference}' vs internal '{chosen.voucher_number}')" if e.external_reference else "")
                    + "."
                ),
                date_diff=ddiff,
            )
            if e.normalized_reference and chosen.normalized_reference and e.normalized_reference != chosen.normalized_reference:
                new_discrepancies.append(
                    StatementDiscrepancy(
                        reconciliation=reconciliation,
                        company=reconciliation.company,
                        discrepancy_type="REFERENCE_MISMATCH",
                        external_line=e,
                        internal_line=chosen,
                        match=m,
                        difference_amount=Decimal("0.00"),
                        difference_days=ddiff,
                        explanation=f"Amount ({amt}) and date match, but external ref '{e.external_reference}' differs from internal '{chosen.voucher_number}'.",
                        evidence={"external_ref": e.external_reference, "internal_ref": chosen.voucher_number},
                    )
                )

        # 5. Level 4 — Split Settlements (1:N and N:1, bounded subset-sum up to 4 lines within 30 days)
        cls._match_one_to_many(reconciliation, ext_lines, int_lines, ext_rem, int_rem, amt_tol, create_match_record)
        cls._match_many_to_one(reconciliation, ext_lines, int_lines, ext_rem, int_rem, amt_tol, create_match_record)

        # 6. Level 5 — Fuzzy Suggestions (rounding / small tolerance / description similarity)
        remaining_int = [i for i in int_lines if i.id in int_rem]
        for e in ext_lines:
            if e.id not in ext_rem:
                continue
            best_i = None
            best_score = Decimal("0.00")
            for i in remaining_int:
                if i.id not in int_rem:
                    continue
                if (e.canonical_signed_amount * i.canonical_signed_amount) <= 0:
                    continue
                ddiff = abs((e.transaction_date - i.transaction_date).days) if e.transaction_date else 0
                if ddiff > 15:
                    continue
                diff_amt = abs(ext_rem[e.id] - int_rem[i.id])
                max_amt = max(ext_rem[e.id], int_rem[i.id], Decimal("1.00"))
                if diff_amt > max(amt_tol, max_amt * Decimal("0.02")):
                    continue
                sim = _token_similarity(e.description, i.narration)
                cand_score = Decimal("60.00") + Decimal(str(round(sim * 15, 2))) - Decimal(str(ddiff))
                if cand_score > best_score:
                    best_score = cand_score
                    best_i = i

            if best_i is not None and best_score >= Decimal("45.00"):
                alloc = min(ext_rem[e.id], int_rem[best_i.id])
                ddiff = (e.transaction_date - best_i.transaction_date).days if e.transaction_date else None
                diff_amt = _q(ext_rem[e.id] - int_rem[best_i.id])
                m = create_match_record(
                    [(e, alloc)],
                    [(best_i, alloc)],
                    match_type="ONE_TO_ONE",
                    method="FUZZY",
                    confidence="LOW",
                    score=best_score,
                    reasons=["fuzzy_amount_date_description"],
                    explanation=f"Fuzzy suggestion between '{e.external_reference or e.description[:40]}' and '{best_i.voucher_number}' (diff {diff_amt}).",
                    date_diff=ddiff,
                )
                if abs(diff_amt) > Decimal("0.00"):
                    new_discrepancies.append(
                        StatementDiscrepancy(
                            reconciliation=reconciliation,
                            company=reconciliation.company,
                            discrepancy_type="AMOUNT_MISMATCH",
                            external_line=e,
                            internal_line=best_i,
                            match=m,
                            difference_amount=diff_amt,
                            difference_days=ddiff,
                            explanation=f"Fuzzy match with amount difference of {diff_amt}.",
                        )
                    )

        # 7. Remaining Unmatched Lines -> Discrepancies
        for e in ext_lines:
            if e.id not in ext_rem:
                continue
            rem_amt = ext_rem[e.id]
            signed_rem = rem_amt if e.canonical_signed_amount >= 0 else -rem_amt
            near_boundary = e.transaction_date is not None and (
                abs((e.transaction_date - reconciliation.period_end).days) <= 5
                or abs((e.transaction_date - reconciliation.period_start).days) <= 5
            )
            if e.document_type == "CREDIT_NOTE":
                dtype = "CREDIT_NOTE_MISSING"
                expl = f"Counterparty statement includes Credit Note '{e.external_reference or e.description[:40]}' ({signed_rem}) missing from SriLekh."
            elif e.document_type == "DEBIT_NOTE":
                dtype = "DEBIT_NOTE_MISSING"
                expl = f"Counterparty statement includes Debit Note '{e.external_reference or e.description[:40]}' ({signed_rem}) missing from SriLekh."
            elif near_boundary:
                dtype = "TIMING_DIFFERENCE"
                expl = f"Transaction '{e.external_reference or e.description[:40]}' ({signed_rem}) on {e.transaction_date} is near period boundary and may be a timing difference."
            else:
                dtype = "MISSING_IN_OUR_BOOKS"
                expl = f"External entry '{e.external_reference or e.description[:40]}' ({signed_rem}) on {e.transaction_date} is not recorded in SriLekh."

            new_discrepancies.append(
                StatementDiscrepancy(
                    reconciliation=reconciliation,
                    company=reconciliation.company,
                    discrepancy_type=dtype,
                    external_line=e,
                    difference_amount=signed_rem,
                    explanation=expl,
                    evidence={"external_ref": e.external_reference, "date": str(e.transaction_date), "doc_type": e.document_type},
                )
            )

        for i in int_lines:
            if i.id not in int_rem:
                continue
            rem_amt = int_rem[i.id]
            signed_rem = rem_amt if i.canonical_signed_amount >= 0 else -rem_amt
            near_boundary = abs((i.transaction_date - reconciliation.period_end).days) <= 5 or abs((i.transaction_date - reconciliation.period_start).days) <= 5
            if i.voucher_type == "CREDIT_NOTE":
                dtype = "CREDIT_NOTE_MISSING"
                expl = f"SriLekh Credit Note '{i.voucher_number}' ({signed_rem}) is missing from counterparty statement."
            elif i.voucher_type == "DEBIT_NOTE":
                dtype = "DEBIT_NOTE_MISSING"
                expl = f"SriLekh Debit Note '{i.voucher_number}' ({signed_rem}) is missing from counterparty statement."
            elif near_boundary:
                dtype = "TIMING_DIFFERENCE"
                expl = f"SriLekh '{i.voucher_number}' ({signed_rem}) on {i.transaction_date} is near period boundary and may be a timing difference."
            else:
                dtype = "MISSING_IN_COUNTERPARTY_BOOKS"
                expl = f"SriLekh '{i.voucher_number}' ({signed_rem}) on {i.transaction_date} is absent from counterparty statement."

            new_discrepancies.append(
                StatementDiscrepancy(
                    reconciliation=reconciliation,
                    company=reconciliation.company,
                    discrepancy_type=dtype,
                    internal_line=i,
                    difference_amount=-signed_rem,
                    explanation=expl,
                    evidence={"voucher_number": i.voucher_number, "date": str(i.transaction_date), "voucher_type": i.voucher_type},
                )
            )

        # 8. Opening & Closing Balance Discrepancies
        op_diff = _q(reconciliation.external_opening_balance - reconciliation.internal_opening_balance)
        if abs(op_diff) > Decimal("0.00"):
            new_discrepancies.append(
                StatementDiscrepancy(
                    reconciliation=reconciliation,
                    company=reconciliation.company,
                    discrepancy_type="OPENING_BALANCE_MISMATCH",
                    difference_amount=op_diff,
                    explanation=f"Opening balance differs by {op_diff} (External {reconciliation.external_opening_balance} vs Internal {reconciliation.internal_opening_balance}).",
                )
            )

        cl_diff = _q(reconciliation.external_closing_balance - reconciliation.internal_closing_balance)
        if abs(cl_diff) > Decimal("0.00"):
            new_discrepancies.append(
                StatementDiscrepancy(
                    reconciliation=reconciliation,
                    company=reconciliation.company,
                    discrepancy_type="CLOSING_BALANCE_MISMATCH",
                    difference_amount=cl_diff,
                    explanation=f"Closing balance differs by {cl_diff} (External {reconciliation.external_closing_balance} vs Internal {reconciliation.internal_closing_balance}).",
                )
            )

        if new_matches:
            StatementMatch.objects.bulk_create(new_matches, batch_size=500)
        if new_match_lines:
            StatementMatchLine.objects.bulk_create(new_match_lines, batch_size=1000)
        if new_discrepancies:
            StatementDiscrepancy.objects.bulk_create(new_discrepancies, batch_size=500)

        summary = cls.recalculate_summary(reconciliation)
        reconciliation.status = "MATCHES_GENERATED" if new_matches or not new_discrepancies else "UNDER_REVIEW"
        reconciliation.save(update_fields=["status", "updated_at"])
        return summary

    @staticmethod
    def _detect_duplicates_external(reconciliation, ext_lines, new_discrepancies) -> int:
        seen = {}
        count = 0
        to_update = []
        for e in ext_lines:
            if e.normalized_reference:
                key = ("ref", e.normalized_reference, _q(e.canonical_signed_amount))
            elif e.transaction_date:
                key = ("amt_date", e.transaction_date, _q(e.canonical_signed_amount), (e.description or "")[:40].lower())
            else:
                continue
            if key in seen:
                count += 1
                if e.validation_status == "VALID":
                    e.validation_status = "DUPLICATE_SUSPECT"
                    to_update.append(e)
                new_discrepancies.append(
                    StatementDiscrepancy(
                        reconciliation=reconciliation,
                        company=reconciliation.company,
                        discrepancy_type="DUPLICATE_EXTERNAL_ENTRY",
                        external_line=e,
                        difference_amount=e.canonical_signed_amount,
                        explanation=f"Potential duplicate external statement row #{e.row_number} matching row #{seen[key].row_number} ({e.external_reference or e.transaction_date}, {e.canonical_signed_amount}).",
                        evidence={"first_row": seen[key].row_number, "duplicate_row": e.row_number},
                    )
                )
            else:
                seen[key] = e
        if to_update:
            StatementLine.objects.bulk_update(to_update, ["validation_status"])
        return count

    @staticmethod
    def _detect_duplicates_internal(reconciliation, int_lines, new_discrepancies) -> int:
        seen = {}
        count = 0
        for i in int_lines:
            ref = i.external_invoice_number or i.reference_number
            norm_ref = "".join(c for c in ref.upper() if c.isalnum()) if ref else ""
            if not norm_ref:
                continue
            key = (norm_ref, _q(i.canonical_signed_amount), i.voucher_type)
            if key in seen:
                count += 1
                new_discrepancies.append(
                    StatementDiscrepancy(
                        reconciliation=reconciliation,
                        company=reconciliation.company,
                        discrepancy_type="DUPLICATE_INTERNAL_ENTRY",
                        internal_line=i,
                        difference_amount=i.canonical_signed_amount,
                        explanation=f"Potential duplicate internal entry '{i.voucher_number}' sharing ref '{ref}' and amount {i.canonical_signed_amount} with '{seen[key].voucher_number}'.",
                        evidence={"first_voucher": seen[key].voucher_number, "duplicate_voucher": i.voucher_number},
                    )
                )
            else:
                seen[key] = i
        return count

    @staticmethod
    def _match_one_to_many(reconciliation, ext_lines, int_lines, ext_rem, int_rem, amt_tol, create_match_record):
        pos_ints = [i for i in int_lines if i.id in int_rem and i.canonical_signed_amount > 0]
        neg_ints = [i for i in int_lines if i.id in int_rem and i.canonical_signed_amount < 0]

        for e in ext_lines:
            if e.id not in ext_rem:
                continue
            target = ext_rem[e.id]
            pool = pos_ints if e.canonical_signed_amount > 0 else neg_ints
            cands = [
                i for i in pool
                if i.id in int_rem
                and (e.transaction_date is None or abs((e.transaction_date - i.transaction_date).days) <= 30)
                and int_rem[i.id] < target
            ]
            if len(cands) < 2:
                continue
            cands = cands[:18]
            matched_combo = None
            for k in (2, 3, 4):
                if len(cands) < k:
                    break
                for combo in combinations(cands, k):
                    s = _q(sum(int_rem[x.id] for x in combo))
                    if abs(s - target) <= amt_tol:
                        matched_combo = combo
                        break
                if matched_combo:
                    break
            if matched_combo:
                create_match_record(
                    [(e, target)],
                    [(x, int_rem[x.id]) for x in matched_combo],
                    match_type="ONE_TO_MANY",
                    method="SPLIT_ALLOCATION",
                    confidence="MEDIUM",
                    score=Decimal("82.00"),
                    reasons=["one_to_many_split_settlement"],
                    explanation=f"External entry ({target}) equals sum of {len(matched_combo)} internal vouchers ({', '.join(x.voucher_number for x in matched_combo)}).",
                    date_diff=0,
                )

    @staticmethod
    def _match_many_to_one(reconciliation, ext_lines, int_lines, ext_rem, int_rem, amt_tol, create_match_record):
        pos_exts = [e for e in ext_lines if e.id in ext_rem and e.canonical_signed_amount > 0]
        neg_exts = [e for e in ext_lines if e.id in ext_rem and e.canonical_signed_amount < 0]

        for i in int_lines:
            if i.id not in int_rem:
                continue
            target = int_rem[i.id]
            pool = pos_exts if i.canonical_signed_amount > 0 else neg_exts
            cands = [
                e for e in pool
                if e.id in ext_rem
                and (e.transaction_date is None or abs((e.transaction_date - i.transaction_date).days) <= 30)
                and ext_rem[e.id] < target
            ]
            if len(cands) < 2:
                continue
            cands = cands[:18]
            matched_combo = None
            for k in (2, 3, 4):
                if len(cands) < k:
                    break
                for combo in combinations(cands, k):
                    s = _q(sum(ext_rem[x.id] for x in combo))
                    if abs(s - target) <= amt_tol:
                        matched_combo = combo
                        break
                if matched_combo:
                    break
            if matched_combo:
                create_match_record(
                    [(x, ext_rem[x.id]) for x in matched_combo],
                    [(i, target)],
                    match_type="MANY_TO_ONE",
                    method="SPLIT_ALLOCATION",
                    confidence="MEDIUM",
                    score=Decimal("82.00"),
                    reasons=["many_to_one_split_settlement"],
                    explanation=f"{len(matched_combo)} external entries sum to internal voucher '{i.voucher_number}' ({target}).",
                    date_diff=0,
                )

    @classmethod
    def recalculate_summary(cls, reconciliation: StatementReconciliation) -> Dict[str, object]:
        matches = list(StatementMatch.objects.filter(reconciliation=reconciliation).exclude(confirmation_status="REJECTED"))
        matched_ext_ids: Set[object] = set()
        matched_int_ids: Set[object] = set()
        for ml in StatementMatchLine.objects.filter(match__in=matches):
            if ml.side == "EXTERNAL" and ml.external_line_id:
                matched_ext_ids.add(ml.external_line_id)
            elif ml.side == "INTERNAL" and ml.internal_line_id:
                matched_int_ids.add(ml.internal_line_id)

        ext_lines = list(StatementLine.objects.filter(reconciliation=reconciliation, is_excluded=False))
        int_lines = list(InternalStatementSnapshot.objects.filter(reconciliation=reconciliation))

        unmatched_ext = [e for e in ext_lines if e.id not in matched_ext_ids]
        unmatched_int = [i for i in int_lines if i.id not in matched_int_ids]

        discrepancies = list(StatementDiscrepancy.objects.filter(reconciliation=reconciliation))
        open_disc = [
            d for d in discrepancies
            if d.status == "OPEN" and d.discrepancy_type not in ("CLOSING_BALANCE_MISMATCH",)
        ]
        unresolved_total = _q(
            sum(
                abs(d.difference_amount)
                for d in discrepancies
                if d.status in ("OPEN", "DISPUTED")
                and d.discrepancy_type not in ("OPENING_BALANCE_MISMATCH", "CLOSING_BALANCE_MISMATCH")
            )
        )
        closing_diff = _q(reconciliation.external_closing_balance - reconciliation.internal_closing_balance)
        opening_diff = _q(reconciliation.external_opening_balance - reconciliation.internal_opening_balance)

        summary = {
            "total_external_lines": len(ext_lines),
            "total_internal_lines": len(int_lines),
            "matched_groups": len(matches),
            "confirmed_groups": sum(1 for m in matches if m.confirmation_status == "CONFIRMED"),
            "suggested_groups": sum(1 for m in matches if m.confirmation_status == "SUGGESTED"),
            "matched_total": str(_q(sum(m.internal_total for m in matches))),
            "unmatched_external_count": len(unmatched_ext),
            "unmatched_external_total": str(_q(sum(abs(e.canonical_signed_amount) for e in unmatched_ext))),
            "unmatched_internal_count": len(unmatched_int),
            "unmatched_internal_total": str(_q(sum(abs(i.canonical_signed_amount) for i in unmatched_int))),
            "amount_mismatch_count": sum(1 for d in discrepancies if d.discrepancy_type == "AMOUNT_MISMATCH"),
            "partial_settlement_count": sum(1 for m in matches if m.match_type == "PARTIAL"),
            "duplicate_candidate_count": sum(
                1 for d in discrepancies if d.discrepancy_type in ("DUPLICATE_EXTERNAL_ENTRY", "DUPLICATE_INTERNAL_ENTRY")
            ),
            "open_discrepancies_count": len(open_disc),
            "total_discrepancies_count": len(discrepancies),
            "opening_balance_difference": str(opening_diff),
            "closing_balance_difference": str(closing_diff),
            "unresolved_amount": str(unresolved_total),
        }
        reconciliation.summary_metrics = summary
        reconciliation.unresolved_difference = unresolved_total
        reconciliation.save(update_fields=["summary_metrics", "unresolved_difference", "updated_at"])
        return summary
