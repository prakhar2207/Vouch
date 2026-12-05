import datetime
from decimal import Decimal
from typing import Dict, Any, List, Optional
from django.db import transaction
from django.db.models import Sum, Count, Q, Avg, F
from django.utils import timezone

from apps.companies.models import Company
from apps.ledgers.models import Ledger
from apps.accounting.models import Voucher, VoucherItem, LedgerEntry, PaymentAllocation, BankTransaction, AccountingFinding
from apps.inventory.models import Product

_BATCH_OPS_KEY = object()

class AccountingIntegrityEngine:
    """
    Deterministic mathematical and accounting integrity verification engine.
    Audits actual database records across 11 core accounting dimensions.
    The backend remains the authoritative source of truth.
    """

    @classmethod
    def _get_or_create_finding(
        cls,
        company: Company,
        category: str,
        title: str,
        defaults: Dict[str, Any],
        existing_findings_map: Optional[Dict[Any, Any]] = None
    ) -> AccountingFinding:
        """
        Gets existing finding or creates new one without executing redundant SELECT/UPDATE queries.
        Updates fields in-memory if existing finding has changed and batches DB writes when run via run_all_checks.
        """
        finding = None
        batch_ops = existing_findings_map.get(_BATCH_OPS_KEY) if existing_findings_map is not None else None
        if existing_findings_map is not None:
            finding = existing_findings_map.get((category, title)) or existing_findings_map.get(title)
        else:
            finding = AccountingFinding.objects.filter(
                company=company,
                category=category,
                title=title,
                is_resolved=False
            ).first()

        if finding:
            changed = False
            if finding.category != category:
                finding.category = category
                changed = True
            for k, val in defaults.items():
                if getattr(finding, k) != val:
                    setattr(finding, k, val)
                    changed = True
            if changed:
                if batch_ops is not None:
                    batch_ops["updates"][finding.id] = finding
                else:
                    finding.save()
        else:
            if batch_ops is not None:
                finding = AccountingFinding(
                    company=company,
                    category=category,
                    title=title,
                    is_resolved=False,
                    created_at=timezone.now(),
                    **defaults
                )
                batch_ops["creates"].append(finding)
            else:
                finding = AccountingFinding.objects.create(
                    company=company,
                    category=category,
                    title=title,
                    is_resolved=False,
                    **defaults
                )
            if existing_findings_map is not None:
                existing_findings_map[(category, title)] = finding
                existing_findings_map[title] = finding

        return finding

    @classmethod
    @transaction.atomic
    def run_all_checks(cls, company: Company) -> Dict[str, Any]:
        """
        Runs all 11 integrity checks for a company and generates/updates AccountingFinding records.
        Returns a comprehensive health report with transparent scoring.
        """
        # Prefetch ALL unresolved findings for this company in 1 single query
        existing_findings_list = list(AccountingFinding.objects.filter(company=company, is_resolved=False))
        prior_severity_by_id = {f.id: f.severity for f in existing_findings_list}
        existing_findings_map: Dict[Any, Any] = {
            f.title: f for f in existing_findings_list
        }
        for f in existing_findings_list:
            existing_findings_map[(f.category, f.title)] = f
        batch_ops: Dict[str, Any] = {"creates": [], "updates": {}}
        existing_findings_map[_BATCH_OPS_KEY] = batch_ops

        # Query bank transaction status counts once in 1 query for reconciliation check and score deduction
        bank_status_counts = dict(
            BankTransaction.objects.filter(
                company=company,
                status__in=['UNRESOLVED', 'MATCHED_SUGGESTED']
            ).values('status').annotate(c=Count('id')).values_list('status', 'c')
        )
        unresolved_bank = bank_status_counts.get('UNRESOLVED', 0)

        findings: List[AccountingFinding] = []

        findings.extend(cls.check_trial_balance(company, existing_findings_map=existing_findings_map))
        findings.extend(cls.check_party_balances(company, existing_findings_map=existing_findings_map))
        findings.extend(cls.check_payment_allocations(company, existing_findings_map=existing_findings_map))
        findings.extend(cls.check_wrong_party(company, existing_findings_map=existing_findings_map))
        findings.extend(cls.check_duplicate_entries(company, existing_findings_map=existing_findings_map))
        findings.extend(cls.check_gst(company, existing_findings_map=existing_findings_map))
        findings.extend(cls.check_inventory(company, existing_findings_map=existing_findings_map))
        findings.extend(cls.check_bank_reconciliation(company, existing_findings_map=existing_findings_map, bank_status_counts=bank_status_counts))
        findings.extend(cls.check_cash_and_liquidity(company, existing_findings_map=existing_findings_map))
        findings.extend(cls.check_document_numbering(company, existing_findings_map=existing_findings_map))
        findings.extend(cls.check_tds_compliance(company, existing_findings_map=existing_findings_map))

        # Persist all new and modified findings in at most 2 batch queries
        if batch_ops["creates"]:
            AccountingFinding.objects.bulk_create(batch_ops["creates"])
        if batch_ops["updates"]:
            AccountingFinding.objects.bulk_update(
                list(batch_ops["updates"].values()),
                fields=[
                    "category", "severity", "description", "evidence",
                    "expected_state", "actual_state", "probable_cause",
                    "suggested_action", "confidence", "fix_action"
                ]
            )

        # Single batch auto-resolve: resolve any previously open findings (including legacy MARGIN_RISK/UNUSUAL_ACTIVITY) no longer detected
        detected_ids = {f.id for f in findings if f.id}
        stale_ids = [f.id for f in existing_findings_list if f.id not in detected_ids]
        if stale_ids:
            AccountingFinding.objects.filter(id__in=stale_ids).update(
                is_resolved=True,
                resolved_at=timezone.now()
            )

            # Resolve only alerts tied to findings the authoritative scan resolved.
            from apps.notifications.models import Notification
            Notification.objects.filter(
                company=company, event_type="BOOKS_HEALTH_FINDING",
                related_object_type="AccountingFinding", related_object_id__in=[str(i) for i in stale_ids],
                resolved_at__isnull=True,
            ).update(resolved_at=timezone.now())

        # Emit alerts on first detection or severity escalation, never on each report poll.
        severity_rank = {"INFO": 0, "WARNING": 1, "CRITICAL": 2}
        alertable = [
            f for f in findings
            if not f.is_resolved and f.severity in ("WARNING", "CRITICAL")
            and (f.id not in prior_severity_by_id or severity_rank.get(f.severity, 0) > severity_rank.get(prior_severity_by_id.get(f.id), 0))
        ]
        if alertable:
            from apps.notifications.services import NotificationService
            recipients = list(company.users.filter(role__in=["OWNER", "ADMIN", "CA"], user__is_active=True).select_related("user"))
            for finding in alertable:
                for membership in recipients:
                    NotificationService.send_notification(
                        user=membership.user, company=company,
                        event_type="BOOKS_HEALTH_FINDING",
                        event_key=f"books-health:{finding.pk}",
                        title=f"Books Health: {finding.title}", message=finding.description,
                        link=f"/health?finding={finding.pk}", severity=finding.severity.lower(),
                        category="accounting", related_object_type="AccountingFinding",
                        related_object_id=finding.pk,
                    )

        # Calculate transparent Bookkeeping Health Score
        score_data = cls.calculate_health_score(company, findings, unresolved_bank=unresolved_bank)
        metrics = {
            "total_checks": len(score_data["checks_summary"]),
            "passed_checks": score_data["passed_count"],
            "critical_findings_count": score_data["critical_count"],
            "warning_findings_count": score_data["warning_count"],
            "info_findings_count": score_data["info_count"],
        }
        score_breakdown = {
            "base_score": 100,
            "core_integrity_score": score_data.get("core_integrity_score", score_data["score"]),
            "reconciliation_score": score_data.get("reconciliation_score", 100),
            "critical_deductions": score_data["critical_count"] * 15,
            "warning_deductions": score_data["warning_count"] * 5,
            "unresolved_bank_deductions": min(35, unresolved_bank * 1),
            "formula": "Blended 75% Core Ledger Integrity + 25% Operational Reconciliation Pipeline"
        }

        return {
            "timestamp": timezone.now().isoformat(),
            "health_score": score_data["score"],
            "core_integrity_score": score_data.get("core_integrity_score", score_data["score"]),
            "reconciliation_score": score_data.get("reconciliation_score", 100),
            "health_status": score_data["status"],
            "status": score_data["status"],
            "score_breakdown": score_breakdown,
            "metrics": metrics,
            "checks": score_data["checks_summary"],
            "checks_summary": score_data["checks_summary"],
            "critical_count": score_data["critical_count"],
            "warning_count": score_data["warning_count"],
            "info_count": score_data["info_count"],
            "passed_checks_count": score_data["passed_count"],
            "findings": [
                {
                    "id": str(f.id),
                    "severity": f.severity,
                    "category": f.category,
                    "title": f.title,
                    "description": f.description,
                    "evidence": f.evidence or {},
                    "expected_state": f.expected_state,
                    "actual_state": f.actual_state,
                    "probable_cause": f.probable_cause,
                    "suggested_action": f.suggested_action,
                    "suggested_fix": f.suggested_action,
                    "confidence": f.confidence,
                    "fix_action": f.fix_action,
                    "fix_type": f.fix_action,
                    "is_actionable": bool(f.fix_action),
                    "status": "RESOLVED" if f.is_resolved else "UNRESOLVED",
                    "is_resolved": f.is_resolved,
                    "created_at": f.created_at.isoformat()
                } for f in findings
            ]
        }

    @classmethod
    def check_trial_balance(cls, company: Company, existing_findings_map: Optional[Dict[str, Any]] = None) -> List[AccountingFinding]:
        """1. Check: Total Debit == Total Credit across all posted entries."""
        findings = []
        entries = LedgerEntry.objects.filter(company=company, voucher__status__in=['POSTED', 'REVERSED', 'CORRECTED'])
        totals = entries.aggregate(
            total_dr=Sum('debit_amount'),
            total_cr=Sum('credit_amount')
        )
        total_dr = Decimal(str(totals['total_dr'] or '0.00'))
        total_cr = Decimal(str(totals['total_cr'] or '0.00'))

        diff = abs(total_dr - total_cr)
        if diff > Decimal('0.01'):
            # Investigate root cause with single grouped query instead of N+1 voucher loop
            unbalanced_vouchers = []
            entry_totals = LedgerEntry.objects.filter(
                company=company, voucher__status='POSTED'
            ).values('voucher_id', 'voucher__voucher_number').annotate(
                dr=Sum('debit_amount'), cr=Sum('credit_amount')
            )
            for et in entry_totals:
                v_dr = Decimal(str(et['dr'] or '0.00'))
                v_cr = Decimal(str(et['cr'] or '0.00'))
                if abs(v_dr - v_cr) > Decimal('0.01'):
                    unbalanced_vouchers.append({
                        "voucher_number": et['voucher__voucher_number'],
                        "dr": str(v_dr),
                        "cr": str(v_cr),
                        "diff": str(abs(v_dr - v_cr))
                    })

            cause = f"Trial Balance has an imbalance of ₹{diff}."
            if unbalanced_vouchers:
                cause += f" Found {len(unbalanced_vouchers)} unbalanced posted vouchers (e.g. {unbalanced_vouchers[0]['voucher_number']})."
            else:
                cause += " Discrepancy likely stems from opening balance equity offset or manual adjustment."

            finding = cls._get_or_create_finding(
                company=company,
                category='TRIAL_BALANCE',
                title=f"Trial balance difference of ₹{diff}",
                defaults={
                    "severity": "CRITICAL",
                    "description": f"The books do not balance. Total Debits: ₹{total_dr}, Total Credits: ₹{total_cr}. Difference: ₹{diff}.",
                    "evidence": {
                        "total_debit": str(total_dr),
                        "total_credit": str(total_cr),
                        "difference": str(diff),
                        "unbalanced_vouchers": unbalanced_vouchers[:5]
                    },
                    "expected_state": f"Total Debits (₹{total_dr}) should exactly equal Total Credits.",
                    "actual_state": f"Debits ₹{total_dr} vs Credits ₹{total_cr} (Gap: ₹{diff}).",
                    "probable_cause": cause,
                    "suggested_action": "Run balance reconciliation or check unbalanced vouchers.",
                    "confidence": 1.0,
                    "fix_action": "RECALCULATE_BALANCE"
                },
                existing_findings_map=existing_findings_map
            )
            findings.append(finding)
        elif existing_findings_map is None:
            AccountingFinding.objects.filter(company=company, category='TRIAL_BALANCE', is_resolved=False).update(
                is_resolved=True, resolved_at=timezone.now()
            )

        return findings

    @classmethod
    def check_party_balances(cls, company: Company, existing_findings_map: Optional[Dict[str, Any]] = None) -> List[AccountingFinding]:
        """2. Check: Cached current_balance matches derived sum of entries for all parties."""
        findings = []
        parties = list(Ledger.objects.filter(company=company, ledger_type__in=['CUSTOMER', 'SUPPLIER'], is_archived=False))
        if not parties:
            return findings

        party_ids = [p.id for p in parties]

        # Batch 1: Find all party ledgers that have double-entry opening vouchers (1 single query)
        ledgers_with_opening = set(
            LedgerEntry.objects.filter(
                company=company,
                ledger_id__in=party_ids,
                voucher__status__in=['POSTED', 'REVERSED', 'CORRECTED'],
                voucher__voucher_type__in=['OPENING', 'OPENING_INVOICE', 'OPENING_BILL']
            ).values_list('ledger_id', flat=True).distinct()
        )

        # Batch 2: Aggregate DR and CR sums grouped by ledger_id (1 single query)
        entry_totals = LedgerEntry.objects.filter(
            company=company,
            ledger_id__in=party_ids,
            voucher__status__in=['POSTED', 'REVERSED', 'CORRECTED']
        ).values('ledger_id').annotate(
            dr=Sum('debit_amount'),
            cr=Sum('credit_amount')
        )
        totals_map = {row['ledger_id']: row for row in entry_totals}

        # Pre-fetch existing unresolved findings to avoid N SELECT queries in loop
        if existing_findings_map is None:
            existing_findings = {
                f.title: f for f in AccountingFinding.objects.filter(
                    company=company,
                    category__in=['PARTY_BALANCE', 'WRONG_PARTY'],
                    is_resolved=False
                )
            }
        else:
            existing_findings = existing_findings_map

        for p in parties:
            has_op = p.id in ledgers_with_opening
            op = Decimal('0.00') if has_op else Decimal(str(p.opening_balance or '0.00'))

            t = totals_map.get(p.id)
            dr = Decimal(str(t['dr'] or '0.00')) if t else Decimal('0.00')
            cr = Decimal(str(t['cr'] or '0.00')) if t else Decimal('0.00')

            if p.opening_balance_type == 'CREDIT':
                op_dr = Decimal('0.00')
                op_cr = op
            else:
                op_dr = op
                op_cr = Decimal('0.00')

            total_dr = op_dr + dr
            total_cr = op_cr + cr

            if p.normal_balance == 'CREDIT':
                expected = total_cr - total_dr
            else:
                expected = total_dr - total_cr

            current = Decimal(str(p.current_balance or '0.00'))
            diff = abs(expected - current)

            if diff > Decimal('0.01'):
                title = f"Ledger balance mismatch for {p.name}"
                defaults = {
                    "severity": "WARNING",
                    "description": f"{p.name} shows recorded balance of ₹{current}, but sum of transactions equals ₹{expected}. Difference: ₹{diff}.",
                    "evidence": {
                        "ledger_id": str(p.id),
                        "party_name": p.name,
                        "recorded_balance": str(current),
                        "expected_balance": str(expected),
                        "difference": str(diff)
                    },
                    "expected_state": f"Recorded balance should equal ₹{expected}.",
                    "actual_state": f"Recorded balance is currently ₹{current}.",
                    "probable_cause": "Cached balance was not updated following an offline or concurrent transaction.",
                    "suggested_action": f"Recalculate balance for {p.name} from source-of-truth entries.",
                    "confidence": 0.99,
                    "fix_action": "RECALCULATE_BALANCE"
                }
                finding = cls._get_or_create_finding(
                    company=company,
                    category='PARTY_BALANCE',
                    title=title,
                    defaults=defaults,
                    existing_findings_map=existing_findings
                )
                findings.append(finding)

        return findings

    @classmethod
    def check_payment_allocations(cls, company: Company, existing_findings_map: Optional[Dict[str, Any]] = None) -> List[AccountingFinding]:
        """3. Check: Payment allocations do not exceed invoice total or cross company boundaries."""
        findings = []
        cross_company_allocs = PaymentAllocation.objects.filter(
            company=company,
            payment_voucher__isnull=False,
            invoice_voucher__isnull=False,
        ).exclude(
            payment_voucher__company_id=F('invoice_voucher__company_id')
        ).select_related('payment_voucher', 'invoice_voucher').only(
            'id',
            'payment_voucher__id', 'payment_voucher__voucher_number',
            'invoice_voucher__id', 'invoice_voucher__voucher_number',
        )

        for alloc in cross_company_allocs:
            finding = cls._get_or_create_finding(
                company=company,
                category='PAYMENT',
                title=f"Cross-company payment allocation #{alloc.id}",
                defaults={
                    "severity": "CRITICAL",
                    "description": f"Payment #{alloc.payment_voucher.voucher_number} is allocated to invoice #{alloc.invoice_voucher.voucher_number} from another company.",
                    "evidence": {"allocation_id": str(alloc.id)},
                    "expected_state": "Allocations must stay strictly within the same company.",
                    "actual_state": "Cross-company leak detected.",
                    "probable_cause": "Corrupted offline command sync or invalid foreign key assignment.",
                    "suggested_action": "Remove illegal cross-company allocation.",
                    "confidence": 1.0
                },
                existing_findings_map=existing_findings_map
            )
            findings.append(finding)

        # Check for over-allocated invoices (1 grouped query instead of N+1)
        alloc_totals = PaymentAllocation.objects.filter(
            company=company
        ).values('invoice_voucher_id').annotate(
            total=Sum('allocated_amount')
        )
        alloc_map = {row['invoice_voucher_id']: Decimal(str(row['total'] or '0.00')) for row in alloc_totals if row['invoice_voucher_id']}

        active_overalloc_titles = set()
        if alloc_map:
            invoices = list(
                Voucher.objects.filter(
                    company=company,
                    id__in=list(alloc_map.keys()),
                    voucher_type__in=['SALES', 'PURCHASE', 'OPENING_INVOICE', 'OPENING_BILL'],
                    status='POSTED'
                ).select_related('party_ledger').only(
                    'id', 'voucher_number', 'total_amount', 'party_ledger_id',
                    'party_ledger__id', 'party_ledger__name'
                )
            )
            overalloc_invoices = [
                inv for inv in invoices
                if alloc_map.get(inv.id, Decimal('0.00')) > Decimal(str(inv.total_amount or '0.00')) + Decimal('0.05')
            ]
            linked_alloc_map: Dict[Any, List[PaymentAllocation]] = {}
            if overalloc_invoices:
                overalloc_ids = [inv.id for inv in overalloc_invoices]
                for la in PaymentAllocation.objects.filter(
                    invoice_voucher_id__in=overalloc_ids
                ).select_related('payment_voucher', 'payment_voucher__party_ledger').only(
                    'id', 'invoice_voucher_id', 'allocated_amount',
                    'payment_voucher__id', 'payment_voucher__voucher_number', 'payment_voucher__party_ledger_id',
                    'payment_voucher__party_ledger__id', 'payment_voucher__party_ledger__name',
                ):
                    linked_alloc_map.setdefault(la.invoice_voucher_id, []).append(la)

            for inv in overalloc_invoices:
                total_alloc = alloc_map.get(inv.id, Decimal('0.00'))
                inv_total = Decimal(str(inv.total_amount or '0.00'))
                title = f"Invoice #{inv.voucher_number} is over-allocated"
                active_overalloc_titles.add(title)

                # Forensic inspection: check if any allocations are cross-party
                linked_allocs = linked_alloc_map.get(inv.id, [])
                cross_party_details = []
                for la in linked_allocs:
                    if la.payment_voucher and la.payment_voucher.party_ledger_id != inv.party_ledger_id:
                        p_name = la.payment_voucher.party_ledger.name if la.payment_voucher.party_ledger else 'Unknown'
                        cross_party_details.append(f"Payment #{la.payment_voucher.voucher_number} from '{p_name}' (₹{la.allocated_amount})")

                if cross_party_details:
                    probable_cause = f"Invoice party was updated, but allocations from earlier party/cash remained attached: {', '.join(cross_party_details)}."
                    suggested_action = "Decouple obsolete cross-party allocations to restore clean open invoice balance."
                else:
                    probable_cause = f"Invoice total was reduced or payment allocated exceeds invoice amount by ₹{total_alloc - inv_total}."
                    suggested_action = "Trim excess allocation and restore unallocated balance to payment voucher."

                finding = cls._get_or_create_finding(
                    company=company,
                    category='PAYMENT',
                    title=title,
                    defaults={
                        "severity": "CRITICAL",
                        "description": f"Invoice #{inv.voucher_number} ({inv.party_ledger.name if inv.party_ledger else 'Unknown'}) total is ₹{inv.total_amount}, but total payments allocated equal ₹{total_alloc} (excess: ₹{total_alloc - inv_total}).",
                        "evidence": {
                            "voucher_id": str(inv.id),
                            "voucher_number": inv.voucher_number,
                            "party_id": str(inv.party_ledger_id) if inv.party_ledger_id else None,
                            "party_name": inv.party_ledger.name if inv.party_ledger else "Unknown",
                            "total_amount": str(inv.total_amount),
                            "allocated_amount": str(total_alloc),
                            "excess": str(total_alloc - inv.total_amount),
                            "cross_party_details": cross_party_details
                        },
                        "expected_state": f"Allocations cannot exceed invoice total (₹{inv.total_amount}).",
                        "actual_state": f"Allocated: ₹{total_alloc}.",
                        "probable_cause": probable_cause,
                        "suggested_action": suggested_action,
                        "confidence": 0.99,
                        "fix_action": "FIX_OVER_ALLOCATION"
                    },
                    existing_findings_map=existing_findings_map
                )
                findings.append(finding)

        # Batch resolve only if standalone
        if existing_findings_map is None:
            AccountingFinding.objects.filter(
                company=company,
                category='PAYMENT',
                title__endswith='is over-allocated',
                is_resolved=False
            ).exclude(title__in=active_overalloc_titles).update(
                is_resolved=True,
                resolved_at=timezone.now()
            )

        # Check for failed or unresolved payment allocation tasks
        from apps.accounting.models import PaymentAllocationTask
        failed_tasks = PaymentAllocationTask.objects.filter(
            company=company,
            status='FAILED'
        ).select_related('payment_voucher', 'preferred_invoice')[:20]

        for pt in failed_tasks:
            finding = cls._get_or_create_finding(
                company=company,
                category='PAYMENT',
                title=f"Payment allocation needs attention for #{pt.payment_voucher.voucher_number}",
                defaults={
                    "severity": "WARNING" if pt.status == 'PARTIALLY_ALLOCATED' else "CRITICAL",
                    "description": f"Payment #{pt.payment_voucher.voucher_number} of ₹{pt.target_amount} has status '{pt.status}'. Remaining unallocated: ₹{pt.remaining_amount}. {f'Error: {pt.last_error}' if pt.last_error else ''}",
                    "evidence": {
                        "task_id": str(pt.id),
                        "payment_voucher_id": str(pt.payment_voucher_id),
                        "target_amount": str(pt.target_amount),
                        "allocated_amount": str(pt.allocated_amount),
                        "remaining_amount": str(pt.remaining_amount),
                        "status": pt.status,
                        "error": pt.last_error,
                    },
                    "expected_state": f"Payment #{pt.payment_voucher.voucher_number} should be fully settled.",
                    "actual_state": f"Task status: {pt.status} with ₹{pt.remaining_amount} unallocated.",
                    "probable_cause": pt.last_error or "Automated allocation found no matching open invoices or hit concurrency conflict.",
                    "suggested_action": "Retry payment allocation or manually map invoice in Cash & Bank.",
                    "confidence": 0.95,
                    "fix_action": "RECONCILE_FIFO"
                },
                existing_findings_map=existing_findings_map
            )
            findings.append(finding)

        return findings

    @classmethod
    def check_wrong_party(cls, company: Company, existing_findings_map: Optional[Dict[str, Any]] = None) -> List[AccountingFinding]:
        """4. Check: Detects invoices/payments likely assigned to the wrong party."""
        findings = []
        recent_vouchers = list(
            Voucher.objects.filter(
                company=company,
                voucher_type__in=['SALES', 'PURCHASE'],
                status='POSTED'
            )
            .select_related('party_ledger')
            .only(
                'id', 'voucher_number', 'external_invoice_number', 'total_amount',
                'party_ledger_id', 'party_ledger__id', 'party_ledger__name'
            )
            .order_by('-voucher_date', '-created_at', 'id')[:50]
        )

        ext_nums = {v.external_invoice_number for v in recent_vouchers if v.party_ledger_id and v.external_invoice_number}
        if not ext_nums:
            return findings

        ext_matches_map: Dict[Any, List[Voucher]] = {}
        for ov in (
            Voucher.objects.filter(
                company=company,
                external_invoice_number__in=ext_nums,
                status='POSTED',
                party_ledger__isnull=False,
            )
            .select_related('party_ledger')
            .only(
                'id', 'voucher_number', 'external_invoice_number', 'total_amount',
                'party_ledger_id', 'party_ledger__id', 'party_ledger__name'
            )
        ):
            ext_matches_map.setdefault((ov.external_invoice_number, ov.total_amount), []).append(ov)

        for v in recent_vouchers:
            if not v.party_ledger or not v.external_invoice_number:
                continue

            other_parties_with_same_bill = [
                ov for ov in ext_matches_map.get((v.external_invoice_number, v.total_amount), [])
                if ov.party_ledger_id != v.party_ledger_id
            ]
            for other_v in other_parties_with_same_bill:
                finding = cls._get_or_create_finding(
                    company=company,
                    category='WRONG_PARTY',
                    title=f"Possible wrong party on invoice #{v.voucher_number}",
                    defaults={
                        "severity": "WARNING",
                        "description": f"Invoice #{v.voucher_number} for ₹{v.total_amount} is currently under {v.party_ledger.name}. However, supplier bill #{v.external_invoice_number} for ₹{other_v.total_amount} was also found under {other_v.party_ledger.name}.",
                        "evidence": {
                            "voucher_id": str(v.id),
                            "voucher_number": v.voucher_number,
                            "current_party_id": str(v.party_ledger.id),
                            "current_party_name": v.party_ledger.name,
                            "suggested_party_id": str(other_v.party_ledger.id),
                            "suggested_party_name": other_v.party_ledger.name,
                            "amount": str(v.total_amount)
                        },
                        "expected_state": f"Invoice should belong to {other_v.party_ledger.name}.",
                        "actual_state": f"Assigned to {v.party_ledger.name}.",
                        "probable_cause": "Clerical mistake during bill entry.",
                        "suggested_action": f"Move invoice #{v.voucher_number} from {v.party_ledger.name} to {other_v.party_ledger.name}.",
                        "confidence": 0.94,
                        "fix_action": "MOVE_PARTY"
                    },
                    existing_findings_map=existing_findings_map
                )
                findings.append(finding)

        return findings

    @classmethod
    def check_duplicate_entries(cls, company: Company, existing_findings_map: Optional[Dict[str, Any]] = None) -> List[AccountingFinding]:
        """
        5. Check: Intelligent Deduplication Engine across Receipts, Payments/Transactions,
        Banking, Inventory, and Ledgers.
        Flags duplicates with structured evidence and actionable preview/fix mechanisms.
        """
        from apps.accounting.services.deduplication_engine import TransactionDeduplicationEngine
        findings: List[AccountingFinding] = []

        scanned_items = TransactionDeduplicationEngine.scan_all_duplicates(company)
        active_titles = set()

        # Pre-fetch existing duplicate findings to eliminate SELECT ... FOR UPDATE (N+1 queries)
        if existing_findings_map is None:
            existing_findings = {
                f.title: f for f in AccountingFinding.objects.filter(
                    company=company,
                    category__in=['DUPLICATE', 'DUPLICATE_BANK', 'DUPLICATE_INVENTORY', 'DUPLICATE_LEDGER'],
                    is_resolved=False
                )
            }
        else:
            existing_findings = existing_findings_map

        for item in scanned_items:
            active_titles.add(item['title'])
            defaults = {
                "severity": item['severity'],
                "description": item['description'],
                "evidence": item.get('evidence', {}),
                "expected_state": item.get('expected_state', ''),
                "actual_state": item.get('actual_state', ''),
                "probable_cause": item.get('probable_cause', ''),
                "suggested_action": item.get('suggested_action', ''),
                "confidence": item.get('confidence', 0.95),
                "fix_action": item.get('fix_action')
            }
            finding = cls._get_or_create_finding(
                company=company,
                category=item['category'],
                title=item['title'],
                defaults=defaults,
                existing_findings_map=existing_findings
            )
            findings.append(finding)

        # Auto-resolve previously open duplicate findings only if standalone and stale findings exist
        if existing_findings_map is None:
            stale = AccountingFinding.objects.filter(
                company=company,
                category__in=['DUPLICATE', 'DUPLICATE_BANK', 'DUPLICATE_INVENTORY', 'DUPLICATE_LEDGER'],
                is_resolved=False
            ).exclude(title__in=active_titles)
            if stale.exists():
                stale.update(is_resolved=True, resolved_at=timezone.now())

        return findings

    @classmethod
    def check_duplicate_invoices(cls, company: Company) -> List[AccountingFinding]:
        """Backward-compatibility alias pointing to check_duplicate_entries."""
        return cls.check_duplicate_entries(company)

    @classmethod
    def check_gst(cls, company: Company, existing_findings_map: Optional[Dict[str, Any]] = None) -> List[AccountingFinding]:
        """6. Check: GST rate and place-of-supply consistency."""
        findings = []
        company_state = (company.state_code or "").strip()

        recent_vouchers = Voucher.objects.filter(
            company=company,
            voucher_type__in=['SALES', 'PURCHASE'],
            status='POSTED'
        ).select_related('party_ledger').prefetch_related('items').only(
            'id', 'voucher_number', 'buyer_state_code', 'party_ledger_id', 'party_ledger__state_code'
        ).order_by('-voucher_date', '-created_at', 'id')[:50]

        for v in recent_vouchers:
            buyer_state = (v.buyer_state_code or (v.party_ledger.state_code if v.party_ledger else "") or "").strip()
            if not company_state or not buyer_state:
                continue

            is_intra = (company_state == buyer_state)
            items = v.items.all()
            for itm in items:
                igst = Decimal(str(itm.igst_amount or '0.00'))
                cgst = Decimal(str(itm.cgst_amount or '0.00'))
                # Intra-state check: Should not have IGST
                if is_intra and igst > Decimal('0.50') and cgst == Decimal('0.00'):
                    half_tax = str(round(igst / Decimal('2.0'), 2))
                    finding = cls._get_or_create_finding(
                        company=company,
                        category='GST',
                        title=f"GST mismatch on Invoice #{v.voucher_number}",
                        defaults={
                            "severity": "WARNING",
                            "description": f"This transaction appears to be intra-state (State {company_state}), but IGST of ₹{igst} was applied instead of CGST + SGST.",
                            "evidence": {
                                "voucher_number": v.voucher_number,
                                "company_state": company_state,
                                "buyer_state": buyer_state,
                                "igst_amount": str(igst),
                                "expected_cgst": half_tax,
                                "expected_sgst": half_tax
                            },
                            "expected_state": f"CGST: ₹{half_tax}, SGST: ₹{half_tax}.",
                            "actual_state": f"IGST: ₹{igst}.",
                            "probable_cause": "Wrong tax type selected during invoice creation.",
                            "suggested_action": "Review invoice tax breakdown and correct.",
                            "confidence": 0.95
                        },
                        existing_findings_map=existing_findings_map
                    )
                    findings.append(finding)
                    break

        return findings

    @classmethod
    def check_inventory(cls, company: Company, existing_findings_map: Optional[Dict[str, Any]] = None) -> List[AccountingFinding]:
        """7. Check: Negative stock, orphan test items, and inventory valuation discrepancies."""
        findings = []
        neg_products = Product.objects.filter(company=company, is_active=True, stock_quantity__lt=0)

        for p in neg_products:
            finding = cls._get_or_create_finding(
                company=company,
                category='INVENTORY',
                title=f"Negative stock for {p.name}",
                defaults={
                    "severity": "WARNING",
                    "description": f"{p.name} has a recorded stock of {p.stock_quantity} {p.unit or 'units'}. Sales exceeded recorded purchases.",
                    "evidence": {
                        "product_id": str(p.id),
                        "product_name": p.name,
                        "current_stock": str(p.stock_quantity),
                        "unit": p.unit or "units",
                        "action_url": f"/inventory",
                        "action_label": "View Inventory"
                    },
                    "expected_state": "Physical stock cannot be less than zero.",
                    "actual_state": f"Stock is {p.stock_quantity}.",
                    "probable_cause": "Supplier purchase bill was not entered before recording the sale.",
                    "suggested_action": "Enter pending purchase bills or post a stock adjustment.",
                    "confidence": 0.99
                },
                existing_findings_map=existing_findings_map
            )
            findings.append(finding)

        # Audit: In-stock items with zero purchase price (distorts stock valuation)
        zero_cost_prods = Product.objects.filter(company=company, is_active=True, stock_quantity__gt=0, purchase_price=0)
        if zero_cost_prods.exists():
            z_count = zero_cost_prods.count()
            sample_names = ", ".join(zero_cost_prods.values_list('name', flat=True)[:3])
            sample_items = [
                {"id": str(item["id"]), "name": item["name"], "stock_quantity": str(item["stock_quantity"])}
                for item in zero_cost_prods.values('id', 'name', 'stock_quantity')[:5]
            ]
            finding = cls._get_or_create_finding(
                company=company,
                category='INVENTORY',
                title=f"{z_count} in-stock item{'s' if z_count > 1 else ''} have zero cost price",
                defaults={
                    "severity": "INFO",
                    "description": f"{z_count} products (including {sample_names}) have physical stock on hand but ₹0.00 purchase price, which understates your inventory valuation on the Balance Sheet.",
                    "evidence": {
                        "zero_cost_count": z_count,
                        "sample_items": sample_items,
                        "action_url": "/inventory",
                        "action_label": "Update Item Prices"
                    },
                    "expected_state": "All active items in stock should have a recorded cost price.",
                    "actual_state": f"{z_count} items have purchase_price = 0.00.",
                    "probable_cause": "Items imported from sales list or entered without opening supplier invoice.",
                    "suggested_action": "Update product purchase prices in the Inventory catalog.",
                    "confidence": 0.90
                },
                existing_findings_map=existing_findings_map
            )
            findings.append(finding)

        return findings

    @classmethod
    def check_negative_margins(cls, company: Company, existing_findings_map: Optional[Dict[str, Any]] = None) -> List[AccountingFinding]:
        """
        Check retired: In B2B accounting and wholesale trade, past sales invoices cannot be
        arbitrarily amended after monthly GST returns (GSTR-1 / GSTR-3B) are filed.
        Additionally, selling below cost is common during promotional clearance, bulk lot sales,
        or authorized inventory write-downs. Hence, this check is retired to eliminate false alarms.
        """
        # Auto-resolve any legacy margin findings if called directly
        AccountingFinding.objects.filter(
            company=company,
            category__in=['MARGIN_RISK', 'UNUSUAL_ACTIVITY'],
            is_resolved=False
        ).update(is_resolved=True, resolved_at=timezone.now())
        return []

    @classmethod
    def check_unusual_transactions(cls, company: Company, existing_findings_map: Optional[Dict[str, Any]] = None) -> List[AccountingFinding]:
        """Backward-compatibility alias pointing to check_negative_margins (retired)."""
        return cls.check_negative_margins(company, existing_findings_map=existing_findings_map)

    @classmethod
    def check_bank_reconciliation(
        cls,
        company: Company,
        existing_findings_map: Optional[Dict[str, Any]] = None,
        bank_status_counts: Optional[Dict[str, int]] = None
    ) -> List[AccountingFinding]:
        """9. Check: Unresolved bank transactions requiring attention."""
        findings = []
        if bank_status_counts is not None:
            unres_count = sum(bank_status_counts.values())
        else:
            unres_count = BankTransaction.objects.filter(
                company=company,
                status__in=['UNRESOLVED', 'MATCHED_SUGGESTED']
            ).count()

        if unres_count > 0:
            totals = BankTransaction.objects.filter(
                company=company,
                status__in=['UNRESOLVED', 'MATCHED_SUGGESTED']
            ).aggregate(dr=Sum('debit_amount'), cr=Sum('credit_amount'))

            total_val = Decimal(str(totals['dr'] or '0.00')) + Decimal(str(totals['cr'] or '0.00'))
            finding = cls._get_or_create_finding(
                company=company,
                category='BANK',
                title=f"{unres_count} bank transactions need review",
                defaults={
                    "severity": "WARNING",
                    "description": f"There are {unres_count} bank transactions totaling ₹{total_val} that have not yet been reconciled into the books.",
                    "evidence": {
                        "unresolved_count": unres_count,
                        "total_amount": str(total_val),
                        "debit_total": str(totals['dr'] or '0.00'),
                        "credit_total": str(totals['cr'] or '0.00'),
                        "action_url": "/banking",
                        "action_label": "Open Bank Reconciliation"
                    },
                    "expected_state": "All bank statement rows should be accounted for in vouchers.",
                    "actual_state": f"{unres_count} rows unresolved.",
                    "probable_cause": "Recent bank statement uploaded without final matching.",
                    "suggested_action": "Go to Bank Reconciliation to review suggestions and match parties.",
                    "confidence": 0.95,
                    "fix_action": "NAVIGATE_BANK_RECON"
                },
                existing_findings_map=existing_findings_map
            )
            findings.append(finding)

        return findings

    @classmethod
    def check_cash_and_liquidity(cls, company: Company, existing_findings_map: Optional[Dict[str, Any]] = None) -> List[AccountingFinding]:
        """
        10. Check: Cash Drawer Deficit & Bank Overdraft Safety.
        In Indian business accounting:
        - Physical cash-in-hand can NEVER be negative. A negative cash balance means unrecorded
          cash receipts/sales or omitted bank withdrawals (Contra), and will cause immediate
          CA audit qualification and Income Tax scrutiny (Section 40A(3) / 269ST).
        - Negative bank balances without an approved CC/OD facility risk cheque bounce charges,
          ECS return penalties, and supplier trust erosion.
        """
        findings = []
        active_titles = set()

        if existing_findings_map is None:
            legacy = AccountingFinding.objects.filter(
                company=company,
                category='OPENING_BALANCE',
                is_resolved=False
            )
            if legacy.exists():
                legacy.update(is_resolved=True, resolved_at=timezone.now())

        # Single combined query for Cash and Bank ledgers
        liquid_ledgers = list(Ledger.objects.filter(
            company=company,
            ledger_type__in=['CASH', 'BANK', 'BANK_OD', 'BANK_OCC', 'OD', 'CC'],
            is_archived=False
        ).select_related('group'))

        cash_ledgers = [l for l in liquid_ledgers if l.ledger_type == 'CASH']
        bank_ledgers = [l for l in liquid_ledgers if l.ledger_type in ['BANK', 'BANK_OD', 'BANK_OCC', 'OD', 'CC']]

        # 1. Cash Ledgers (Negative Cash in Hand)
        for cl in cash_ledgers:
            bal = Decimal(str(cl.current_balance or '0.00'))
            if bal < Decimal('-0.05'):
                deficit = abs(bal)
                title = f"Negative cash in hand: {cl.name} is ₹{deficit:.2f} in deficit"
                active_titles.add(title)
                finding = cls._get_or_create_finding(
                    company=company,
                    category='LIQUIDITY',
                    title=title,
                    defaults={
                        "severity": "CRITICAL",
                        "description": (
                            f"The cash account '{cl.name}' has a negative balance of -₹{deficit:.2f}. "
                            f"In Indian accounting and tax law, cash-in-hand can never physically be negative. "
                            f"This indicates cash expenses or supplier payouts were recorded without recording incoming cash sales or bank cash withdrawals."
                        ),
                        "evidence": {
                            "ledger_id": str(cl.id),
                            "ledger_name": cl.name,
                            "current_balance": str(bal),
                            "deficit": str(deficit)
                        },
                        "expected_state": f"Cash ledger balance must be ≥ ₹0.00 at all times.",
                        "actual_state": f"Negative cash balance of -₹{deficit:.2f}.",
                        "probable_cause": "Omitted cash sales, unrecorded cash receipts from customers, or unentered bank cash withdrawal (Contra).",
                        "suggested_action": "Record missing cash receipts or record a Contra entry for cash withdrawn from the bank.",
                        "confidence": 1.0,
                        "fix_action": "RECORD_CASH_CONTRA"
                    },
                    existing_findings_map=existing_findings_map
                )
                findings.append(finding)

        # 2. Bank Ledgers (Overdrawn Bank Accounts & OD Limit Breaches)
        for bl in bank_ledgers:
            bal = Decimal(str(bl.current_balance or '0.00'))
            if bl.is_bank_od:
                # Bank OD / CC facility: utilized credit balance is normal up to sanctioned credit limit
                credit_limit = Decimal(str(bl.credit_limit or '0.00'))
                if credit_limit > Decimal('0.00'):
                    utilized = abs(bal) if bal < Decimal('0.00') else Decimal('0.00')
                    if utilized > credit_limit + Decimal('500.00'):
                        excess = utilized - credit_limit
                        title = f"OD limit breached: {bl.name} exceeded sanctioned limit by ₹{excess:.2f}"
                        active_titles.add(title)
                        finding = cls._get_or_create_finding(
                            company=company,
                            category='LIQUIDITY',
                            title=title,
                            defaults={
                                "severity": "CRITICAL",
                                "description": (
                                    f"The Bank OD/CC account '{bl.name}' has utilized ₹{utilized:.2f} of credit, "
                                    f"exceeding the sanctioned credit limit of ₹{credit_limit:.2f} by ₹{excess:.2f}. "
                                    f"Transactions drawn beyond the limit may attract penal interest or be declined by the bank."
                                ),
                                "evidence": {
                                    "ledger_id": str(bl.id),
                                    "ledger_name": bl.name,
                                    "current_balance": str(bal),
                                    "credit_limit": str(credit_limit),
                                    "overdrawn_amount": str(excess),
                                    "action_url": "/banking",
                                    "action_label": "Review Bank Account"
                                },
                                "expected_state": f"OD utilization (₹{utilized:.2f}) must remain within sanctioned limit (₹{credit_limit:.2f}).",
                                "actual_state": f"Sanctioned limit exceeded by ₹{excess:.2f}.",
                                "probable_cause": "Supplier payouts or withdrawals exceeded the approved OD/CC sanction limit.",
                                "suggested_action": "Deposit customer funds or request the bank for an ad-hoc limit enhancement.",
                                "confidence": 0.98,
                                "fix_action": "REVIEW_BANK_BALANCE"
                            },
                            existing_findings_map=existing_findings_map
                        )
                        findings.append(finding)
                # If within limit (or no limit set), OD account is operating normally; do not flag as deficit.
                continue

            # Standard Current / Savings Bank Account (not an OD account)
            # Threshold of -₹500 to ignore minor bank SMS / maintenance charge deductions
            if bal < Decimal('-500.00'):
                overdrawn = abs(bal)
                title = f"Negative bank balance: {bl.name} is overdrawn by ₹{overdrawn:.2f}"
                active_titles.add(title)
                finding = cls._get_or_create_finding(
                    company=company,
                    category='LIQUIDITY',
                    title=title,
                    defaults={
                        "severity": "WARNING",
                        "description": (
                            f"The bank ledger '{bl.name}' shows a negative balance of -₹{overdrawn:.2f}. "
                            f"If this is not an approved Cash Credit (CC) or Overdraft (OD) account, "
                            f"payments and cheques issued from this account may bounce with penalty charges."
                        ),
                        "evidence": {
                            "ledger_id": str(bl.id),
                            "ledger_name": bl.name,
                            "current_balance": str(bal),
                            "overdrawn_amount": str(overdrawn),
                            "action_url": "/banking",
                            "action_label": "Review Bank Account"
                        },
                        "expected_state": f"Bank ledger balance should be positive or within an approved OD limit.",
                        "actual_state": f"Overdrawn by ₹{overdrawn:.2f}.",
                        "probable_cause": "Supplier payments or cheques entered in books before customer receipts were deposited and cleared.",
                        "suggested_action": "Deposit customer funds or update account group to Bank OD A/c if this is an approved overdraft facility.",
                        "confidence": 0.95,
                        "fix_action": "REVIEW_BANK_BALANCE"
                    },
                    existing_findings_map=existing_findings_map
                )
                findings.append(finding)

        # Batch auto-resolve only if standalone and stale findings exist
        if existing_findings_map is None:
            stale = AccountingFinding.objects.filter(
                company=company,
                category='LIQUIDITY',
                is_resolved=False
            ).exclude(title__in=active_titles)
            if stale.exists():
                stale.update(is_resolved=True, resolved_at=timezone.now())

        return findings

    @classmethod
    def check_opening_balances(cls, company: Company, existing_findings_map: Optional[Dict[str, Any]] = None) -> List[AccountingFinding]:
        """Backward-compatibility alias pointing to check_cash_and_liquidity."""
        return cls.check_cash_and_liquidity(company, existing_findings_map=existing_findings_map)

    @classmethod
    def check_document_numbering(cls, company: Company, existing_findings_map: Optional[Dict[str, Any]] = None) -> List[AccountingFinding]:
        """11. Check: Duplicate voucher sequence numbers and missing sequence gaps within same FY."""
        import re
        findings = []
        # 1. Duplicate sequence check
        dups = Voucher.objects.filter(company=company).values('financial_year', 'voucher_type', 'voucher_number').annotate(c=Count('id')).filter(c__gt=1)
        for item in dups[:3]:
            finding = cls._get_or_create_finding(
                company=company,
                category='NUMBERING',
                title=f"Duplicate voucher number #{item['voucher_number']}",
                defaults={
                    "severity": "CRITICAL",
                    "description": f"Voucher number #{item['voucher_number']} ({item['voucher_type']}) exists more than once in the same financial year.",
                    "evidence": item,
                    "expected_state": "Every voucher number must be uniquely sequential.",
                    "actual_state": f"Number #{item['voucher_number']} appears {item['c']} times.",
                    "probable_cause": "Manual number override or concurrent sequence allocation.",
                    "suggested_action": "Resync sequence numbering.",
                    "confidence": 1.0
                },
                existing_findings_map=existing_findings_map
            )
            findings.append(finding)

        # 2. Sequence gap check for statutory outward document series (SALES, CREDIT_NOTE, DEBIT_NOTE).
        # Note: PURCHASE invoices are supplier-issued and must NEVER be checked for internal sequential gaps.
        for v_type in ['SALES', 'CREDIT_NOTE', 'DEBIT_NOTE']:
            v_nums = list(
                Voucher.objects.filter(
                    company=company,
                    voucher_type=v_type,
                    status__in=['POSTED', 'DRAFT', 'VALIDATING']
                ).values_list('voucher_number', flat=True)
            )
            num_map = {}
            for vn in v_nums:
                m = re.search(r'(\d+)$', vn)
                if m:
                    try:
                        val = int(m.group(1))
                        prefix = vn[:m.start(1)]
                        num_map.setdefault(prefix, []).append((val, vn))
                    except ValueError:
                        pass

            for prefix, val_list in num_map.items():
                if len(val_list) >= 2:
                    sorted_vals = sorted(val_list, key=lambda x: x[0])
                    for i in range(len(sorted_vals) - 1):
                        curr_num, curr_vn = sorted_vals[i]
                        next_num, next_vn = sorted_vals[i + 1]
                        if (next_num - curr_num) > 1 and (next_num - curr_num) <= 10:
                            missing_sample = f"{prefix}{curr_num + 1}"
                            finding = cls._get_or_create_finding(
                                company=company,
                                category='NUMBERING',
                                title=f"Sequence gap in {v_type}: missing {missing_sample}",
                                defaults={
                                    "severity": "WARNING",
                                    "description": f"A gap of {next_num - curr_num - 1} number(s) was found between {curr_vn} and {next_vn} in {v_type} series.",
                                    "evidence": {"series": prefix, "from": curr_vn, "to": next_vn, "gap_count": next_num - curr_num - 1},
                                    "expected_state": "Continuous sequential document numbering (required for GSTR-1 Table 13).",
                                    "actual_state": f"Jumped from {curr_vn} to {next_vn}.",
                                    "probable_cause": "A deleted or unrecorded invoice in the sequential series.",
                                    "suggested_action": "Check if an invoice was cancelled or skipped, or document reason for audit trail.",
                                    "confidence": 0.90
                                },
                                existing_findings_map=existing_findings_map
                            )
                            findings.append(finding)
                            break # Limit to 1 gap finding per series to prevent spamming

        # Auto-resolve any legacy/stale purchase sequence gap findings
        AccountingFinding.objects.filter(
            company=company,
            category='NUMBERING',
            title__startswith='Sequence gap in PURCHASE',
            is_resolved=False
        ).update(is_resolved=True, resolved_at=timezone.now())

        return findings

    @classmethod
    def check_tds_compliance(cls, company: Company, existing_findings_map: Optional[Dict[str, Any]] = None) -> List[AccountingFinding]:
        """
        12. Check: Validates TDS statutory compliance:
        - Flags vendors with TDS deducted who have missing or invalid PANs (Section 206AA penal rate risk).
        """
        findings = []
        tds_vouchers = list(
            Voucher.objects.filter(
                company=company,
                tds_amount__gt=Decimal('0.00'),
                status='POSTED'
            )
            .select_related('party_ledger')
            .only(
                'id', 'voucher_number', 'tds_amount', 'tds_section',
                'party_ledger_id', 'party_ledger__id', 'party_ledger__name',
                'party_ledger__pan', 'party_ledger__gstin'
            )
            .order_by('-voucher_date', '-created_at', 'id')[:50]
        )

        from apps.accounting.services.tds_service import TDSService
        for v in tds_vouchers:
            party = v.party_ledger
            party_pan = getattr(party, 'pan', None) or (getattr(party, 'gstin', '')[:10] if getattr(party, 'gstin', '') else None)
            if not TDSService.validate_pan(party_pan):
                finding = cls._get_or_create_finding(
                    company=company,
                    category='GST',
                    title=f"Missing payee PAN on TDS deduction: Bill #{v.voucher_number}",
                    defaults={
                        "severity": "WARNING",
                        "description": (
                            f"Voucher #{v.voucher_number} has TDS deducted (₹{v.tds_amount} u/s {v.tds_section}), "
                            f"but vendor '{party.name if party else 'Unknown'}' is missing a valid 10-digit PAN. "
                            f"Under Section 206AA of the Income Tax Act, failure to furnish PAN mandates a 20% penal deduction rate and invalidates Form 26Q."
                        ),
                        "evidence": {
                            "voucher_id": str(v.id),
                            "voucher_number": v.voucher_number,
                            "party_name": party.name if party else None,
                            "tds_section": v.tds_section,
                            "tds_amount": str(v.tds_amount)
                        },
                        "expected_state": "Valid 10-character PAN required for all TDS deductees.",
                        "actual_state": f"PAN is '{party_pan or 'None'}'.",
                        "probable_cause": "Supplier PAN was not entered in ledger master.",
                        "suggested_action": "Update party master with valid PAN before filing quarterly Form 26Q return.",
                        "confidence": 0.95,
                        "fix_action": "UPDATE_PARTY_PAN"
                    },
                    existing_findings_map=existing_findings_map
                )
                findings.append(finding)
        return findings

    @classmethod
    def calculate_health_score(cls, company: Company, findings: List[AccountingFinding], unresolved_bank: Optional[int] = None) -> Dict[str, Any]:
        """
        Computes transparent dual-tier data-quality scores:
        1. Core Ledger Integrity (Audit-Ready Score):
           - Checks fundamental accounting invariants (Trial Balance, Party Balances, Payment Allocations, Duplicate Vouchers, Cash Deficit).
        2. Operational Reconciliation Score:
           - Measures pending pipeline tasks (Bank Statement imports pending match, inventory zero-cost catalog items).
        3. Blended Overall Health Score:
           - 75% Core Integrity + 25% Operational Pipeline.
        """
        active_findings = [f for f in findings if not f.is_resolved]

        CORE_CATEGORIES = {'TRIAL_BALANCE', 'PARTY_BALANCE', 'PAYMENT', 'WRONG_PARTY', 'NUMBERING', 'LIQUIDITY', 'TDS'}
        RECON_CATEGORIES = {'BANK', 'BANK_RECONCILIATION', 'INVENTORY', 'GST', 'DUPLICATE', 'DUPLICATE_BANK', 'DUPLICATE_INVENTORY', 'DUPLICATE_LEDGER'}

        core_critical = sum(1 for f in active_findings if f.severity == 'CRITICAL' and f.category in CORE_CATEGORIES)
        core_warning = sum(1 for f in active_findings if f.severity == 'WARNING' and f.category in CORE_CATEGORIES)

        recon_critical = sum(1 for f in active_findings if f.severity == 'CRITICAL' and f.category in RECON_CATEGORIES)
        recon_warning = sum(1 for f in active_findings if f.severity == 'WARNING' and f.category in RECON_CATEGORIES)

        critical_count = sum(1 for f in active_findings if f.severity == 'CRITICAL')
        warning_count = sum(1 for f in active_findings if f.severity == 'WARNING')
        info_count = sum(1 for f in active_findings if f.severity == 'INFO')

        if unresolved_bank is None:
            unresolved_bank = BankTransaction.objects.filter(company=company, status='UNRESOLVED').count()

        # Core Integrity Score: Fundamental double-entry accounting correctness (Trial balance, party ledgers, cash drawer safety)
        core_penalty = min(100, (core_critical * 25) + (core_warning * 5))
        core_integrity_score = max(0, 100 - core_penalty)

        # Operational Reconciliation Score: Pipeline tasks pending review (duplicate entries, bank reconciliation, inventory catalog)
        bank_penalty = min(35, unresolved_bank * 1)
        recon_penalty = min(90, bank_penalty + (recon_critical * 10) + (recon_warning * 2))
        reconciliation_score = max(10, 100 - recon_penalty)

        # Blended Score: 70% Core Integrity + 30% Operational Reconciliation
        score = int(round((core_integrity_score * 0.70) + (reconciliation_score * 0.30)))

        status = 'HEALTHY'
        if core_critical > 0 or critical_count > 0:
            status = 'CRITICAL'
        elif warning_count > 0 or unresolved_bank > 0:
            status = 'NEEDS_ATTENTION'

        check_configs = [
            {
                "name": "Trial Balance Equilibrium",
                "category": "TRIAL_BALANCE",
                "description": "Verifies total debits equal total credits across all posted entries.",
                "match": lambda f: f.category == 'TRIAL_BALANCE',
            },
            {
                "name": "Party Ledger Balances",
                "category": "PARTY_BALANCE",
                "description": "Ensures recorded party balances match the audit sum of all posted transactions.",
                "match": lambda f: (f.category in ['PARTY_BALANCE', 'WRONG_PARTY']) and 'balance' in f.title.lower(),
            },
            {
                "name": "Payment Allocations",
                "category": "PAYMENT",
                "description": "Validates payment links stay strictly within company boundaries and do not over-allocate invoices.",
                "match": lambda f: f.category == 'PAYMENT',
            },
            {
                "name": "Party Assignment Integrity",
                "category": "WRONG_PARTY",
                "description": "Detects invoices and payments assigned to incorrect party accounts.",
                "match": lambda f: f.category == 'WRONG_PARTY' and 'invoice' in f.title.lower(),
            },
            {
                "name": "Duplicate Transactions & Entries",
                "category": "DUPLICATE",
                "description": "Scans for duplicate receipts, payments, bank reconciliations, inventory items, and ledgers.",
                "match": lambda f: f.category in ['DUPLICATE', 'DUPLICATE_BANK', 'DUPLICATE_INVENTORY', 'DUPLICATE_LEDGER'],
            },
            {
                "name": "GST Rates & Place of Supply",
                "category": "GST",
                "description": "Verifies GST rates, CGST/SGST/IGST tax splits, and interstate place of supply rules.",
                "match": lambda f: f.category == 'GST',
            },
            {
                "name": "Inventory & Stock Levels",
                "category": "INVENTORY",
                "description": "Monitors stock quantities to prevent negative inventory and valuation drift.",
                "match": lambda f: f.category == 'INVENTORY',
            },
            {
                "name": "Bank Reconciliation",
                "category": "BANK_RECONCILIATION",
                "description": "Ensures all imported bank feed transactions are reconciled against book vouchers.",
                "match": lambda f: f.category in ['BANK', 'BANK_RECONCILIATION'],
            },
            {
                "name": "Cash & Bank Liquidity Safety",
                "category": "LIQUIDITY",
                "description": "Detects negative cash in hand (cash deficit) and unplanned bank overdrafts.",
                "match": lambda f: f.category in ['LIQUIDITY', 'OPENING_BALANCE'],
            },
            {
                "name": "Voucher Sequence Numbering",
                "category": "NUMBERING",
                "description": "Guarantees sequential document numbering without gaps or duplicates within each financial year.",
                "match": lambda f: f.category == 'NUMBERING',
            },
            {
                "name": "TDS & Statutory Withholding",
                "category": "TDS",
                "description": "Validates TDS Section 206AA compliance, PAN verification, and Form 26Q statutory readiness.",
                "match": lambda f: f.category == 'TDS' or 'tds' in f.title.lower(),
            },
        ]

        checks_summary = []
        for cfg in check_configs:
            matched = [f for f in findings if cfg["match"](f) and not f.is_resolved]
            count = len(matched)

            if any(f.severity == 'CRITICAL' for f in matched):
                chk_status = "CRITICAL"
                severity = "CRITICAL"
            elif any(f.severity == 'WARNING' for f in matched) or (cfg["category"] == "BANK_RECONCILIATION" and unresolved_bank > 0):
                chk_status = "WARNING"
                severity = "WARNING"
            elif any(f.severity == 'INFO' for f in matched):
                chk_status = "WARNING"
                severity = "INFO"
            else:
                chk_status = "PASSED"
                severity = "PASSED"

            passed = (chk_status == "PASSED")

            checks_summary.append({
                "name": cfg["name"],
                "category": cfg["category"],
                "status": chk_status,
                "severity": severity,
                "findings_count": count,
                "description": cfg["description"],
                "passed": passed,
            })

        passed_count = sum(1 for c in checks_summary if c["passed"])

        return {
            "score": score,
            "core_integrity_score": core_integrity_score,
            "reconciliation_score": reconciliation_score,
            "status": status,
            "checks_summary": checks_summary,
            "critical_count": critical_count,
            "warning_count": warning_count,
            "info_count": info_count,
            "passed_count": passed_count
        }

    @classmethod
    def diagnose_balance_mismatch(cls, company: Company) -> Dict[str, Any]:
        """
        Flagship feature: 'Why is my balance not matching?'
        Investigates Trial Balance and Balance Sheet discrepancies,
        identifies specific causes with evidence, and suggests actionable fixes.
        """
        # 1. Check Trial Balance
        entries = LedgerEntry.objects.filter(company=company, voucher__status__in=['POSTED', 'REVERSED', 'CORRECTED'])
        totals = entries.aggregate(dr=Sum('debit_amount'), cr=Sum('credit_amount'))
        total_dr = Decimal(str(totals['dr'] or '0.00'))
        total_cr = Decimal(str(totals['cr'] or '0.00'))
        diff = abs(total_dr - total_cr)

        # Check Opening Balance Suspense
        suspense_ledger = Ledger.objects.filter(company=company, name__icontains="Opening Balance Suspense").first()
        suspense_bal = Decimal(str(suspense_ledger.current_balance or '0.00')) if suspense_ledger else Decimal('0.00')

        # Check Bank Reconciliation gap
        unresolved_bank_count = BankTransaction.objects.filter(company=company, status='UNRESOLVED').count()

        if diff <= Decimal('0.01'):
            return {
                "is_balanced": True,
                "discrepancy": "0.00",
                "total_debit": str(total_dr),
                "total_credit": str(total_cr),
                "trial_balance": {
                    "is_balanced": True,
                    "total_debit": str(total_dr),
                    "total_credit": str(total_cr),
                    "net_imbalance": "0.00"
                },
                "bank_reconciliation": {
                    "unresolved_count": unresolved_bank_count,
                    "reconciliation_gap": "0.00"
                },
                "opening_balance_suspense": {
                    "is_balanced": abs(suspense_bal) <= Decimal('0.01'),
                    "suspense_amount": str(abs(suspense_bal))
                },
                "diagnostic_summary": f"Trial balance is mathematically balanced (Total Debits = Total Credits = ₹{total_dr:,.2f}).",
                "message": f"Your books are mathematically balanced! Total Debits equal Total Credits (₹{total_dr:,.2f}).",
                "causes": [],
                "recommended_actions": [
                    "Trial balance is in perfect balance. No journal adjustment required."
                ]
            }

        # 2. Identify candidate causes
        causes = []

        # Cause A: Unbalanced vouchers (single grouped query)
        entry_totals = LedgerEntry.objects.filter(
            company=company,
            voucher__status__in=['POSTED', 'REVERSED', 'CORRECTED']
        ).values('voucher_id', 'voucher__voucher_number').annotate(
            dr=Sum('debit_amount'), cr=Sum('credit_amount')
        )
        for et in entry_totals:
            v_dr = Decimal(str(et['dr'] or '0.00'))
            v_cr = Decimal(str(et['cr'] or '0.00'))
            if abs(v_dr - v_cr) > Decimal('0.01'):
                causes.append({
                    "type": "UNBALANCED_VOUCHER",
                    "title": f"Unbalanced Voucher #{et['voucher__voucher_number']}",
                    "voucher_id": str(et['voucher_id']),
                    "difference": str(abs(v_dr - v_cr)),
                    "evidence": f"Voucher #{et['voucher__voucher_number']} has Dr ₹{v_dr} and Cr ₹{v_cr}",
                    "confidence": 98,
                    "suggested_fix": f"Re-post voucher #{et['voucher__voucher_number']} with balancing line items."
                })

        # Cause B: Party balance drift (single grouped query)
        parties = list(Ledger.objects.filter(company=company, ledger_type__in=['CUSTOMER', 'SUPPLIER'], is_archived=False))
        if parties:
            party_ids = [p.id for p in parties]
            ledgers_with_opening = set(
                LedgerEntry.objects.filter(
                    company=company,
                    ledger_id__in=party_ids,
                    voucher__status__in=['POSTED', 'REVERSED', 'CORRECTED'],
                    voucher__voucher_type__in=['OPENING', 'OPENING_INVOICE', 'OPENING_BILL']
                ).values_list('ledger_id', flat=True).distinct()
            )
            party_entry_totals = LedgerEntry.objects.filter(
                company=company,
                ledger_id__in=party_ids,
                voucher__status__in=['POSTED', 'REVERSED', 'CORRECTED']
            ).values('ledger_id').annotate(
                dr=Sum('debit_amount'), cr=Sum('credit_amount')
            )
            p_map = {row['ledger_id']: row for row in party_entry_totals}
            for p in parties:
                has_op = p.id in ledgers_with_opening
                op = Decimal('0.00') if has_op else Decimal(str(p.opening_balance or '0.00'))
                t = p_map.get(p.id)
                p_dr = Decimal(str(t['dr'] or '0.00')) if t else Decimal('0.00')
                p_cr = Decimal(str(t['cr'] or '0.00')) if t else Decimal('0.00')
                if p.opening_balance_type == 'CREDIT':
                    op_dr = Decimal('0.00')
                    op_cr = op
                else:
                    op_dr = op
                    op_cr = Decimal('0.00')
                total_dr = op_dr + p_dr
                total_cr = op_cr + p_cr
                expected = (total_cr - total_dr) if p.normal_balance == 'CREDIT' else (total_dr - total_cr)
                if abs(expected - Decimal(str(p.current_balance or '0.00'))) == diff:
                    causes.append({
                        "type": "PARTY_BALANCE_DRIFT",
                        "title": f"Cached balance mismatch on {p.name}",
                        "party_id": str(p.id),
                        "difference": str(diff),
                        "evidence": f"Expected balance ₹{expected}, recorded balance ₹{p.current_balance}. Exactly matches Trial Balance difference of ₹{diff}.",
                        "confidence": 95,
                        "suggested_fix": f"Recalculate {p.name}'s balance."
                    })

        # Cause C: Opening balance equity offset
        adj = Ledger.objects.filter(company=company, name__icontains="Opening Balance Adjustment").first()
        if adj and abs(adj.current_balance - diff) < Decimal('1.00'):
            causes.append({
                "type": "OPENING_BALANCE_OFFSET",
                "title": "Unallocated Opening Balance Adjustment",
                "difference": str(diff),
                "evidence": f"Opening Balance Adjustment account has balance ₹{adj.current_balance}, which matches the difference.",
                "confidence": 90,
                "suggested_fix": "Verify that all customer and supplier opening balances were imported."
            })

        return {
            "is_balanced": False,
            "discrepancy": str(diff),
            "total_debit": str(total_dr),
            "total_credit": str(total_cr),
            "trial_balance": {
                "is_balanced": False,
                "total_debit": str(total_dr),
                "total_credit": str(total_cr),
                "net_imbalance": str(diff)
            },
            "bank_reconciliation": {
                "unresolved_count": unresolved_bank_count,
                "reconciliation_gap": str(diff)
            },
            "opening_balance_suspense": {
                "is_balanced": abs(suspense_bal) <= Decimal('0.01'),
                "suspense_amount": str(abs(suspense_bal))
            },
            "diagnostic_summary": f"Trial balance difference of ₹{diff:,.2f} detected.",
            "message": f"Your Trial Balance is off by ₹{diff:,.2f}. Total Debits: ₹{total_dr:,.2f}, Total Credits: ₹{total_cr:,.2f}.",
            "causes": causes[:5],
            "recommended_actions": [c.get("suggested_fix") for c in causes if c.get("suggested_fix")]
        }

# Backward compatibility alias
IntegrityEngine = AccountingIntegrityEngine
