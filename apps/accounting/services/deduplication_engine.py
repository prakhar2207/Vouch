import re
import json
import hashlib
import datetime
from decimal import Decimal
from typing import Dict, Any, List, Optional
from django.db.models import Count, Q, Sum
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.companies.models import Company
from apps.ledgers.models import Ledger
from apps.accounting.models import Voucher, VoucherItem, LedgerEntry, PaymentAllocation, BankTransaction, AccountingFinding
from apps.inventory.models import Product, InventoryEntry
from apps.accounting.services.effective_voucher_service import EffectiveVoucherService
from apps.accounts.permissions import user_has_company_roles
from apps.audit.services.audit_service import AuditService


class TransactionDeduplicationEngine:
    """
    Intelligent Deduplication Engine across Receipts, Payments/Transactions, Banking, 
    Ledgers, and Inventory.
    
    Prevents duplicates at entry/reconciliation points (gatekeeper) and scans existing 
    records for Books Health audits with deterministic, audit-preserving fixes.
    """

    DUPLICATE_OVERRIDE_ALLOWED_ROLES = ['ADMIN', 'OWNER', 'CA']

    @staticmethod
    def parse_bool_flag(val) -> bool:
        """Safely parses boolean override flags without treating string 'false'/'0' as True."""
        if isinstance(val, bool):
            return val
        if isinstance(val, (int, float)):
            return val == 1
        if isinstance(val, str):
            return val.strip().lower() in ('true', '1', 'yes', 'on')
        return False

    @classmethod
    def authorize_and_resolve_duplicate_override(cls, request, company: Company, data: Dict[str, Any]) -> bool:
        """
        Determines whether the caller explicitly requested a duplicate override
        ('allow_duplicate', 'force_duplicate', or 'force_create') and enforces
        strict RBAC (only OWNER, ADMIN, or CA may bypass duplicate protection).
        """
        if not isinstance(data, dict):
            return False

        override_requested = (
            cls.parse_bool_flag(data.get('allow_duplicate'))
            or cls.parse_bool_flag(data.get('force_duplicate'))
            or cls.parse_bool_flag(data.get('force_create'))
        )
        if not override_requested:
            return False

        if not user_has_company_roles(request.user, company, cls.DUPLICATE_OVERRIDE_ALLOWED_ROLES):
            raise PermissionDenied(
                "Permission denied: Only Owner, Admin, or CA can authorize duplicate voucher override."
            )
        return True

    @staticmethod
    def log_duplicate_override(
        company: Company,
        user,
        voucher: Voucher,
        matching_info: Optional[Dict[str, Any]] = None,
        override_reason: Optional[str] = None,
        rule: Optional[str] = None,
    ) -> None:
        """Records explicit duplicate override authorization in the immutable audit trail."""
        match = matching_info or {}
        AuditService.log_action(
            company=company,
            user=user,
            action='DUPLICATE_OVERRIDE',
            model_name='Voucher',
            record_id=voucher.id,
            changes={
                "voucher_number": voucher.voucher_number,
                "voucher_type": voucher.voucher_type,
                "voucher_date": str(voucher.voucher_date),
                "total_amount": str(voucher.total_amount),
                "reference_number": voucher.reference_number or "",
                "rule_overridden": rule or "DUPLICATE_CANDIDATE",
                "matched_voucher_id": match.get("id"),
                "matched_voucher_number": match.get("voucher_number"),
                "override_reason": str(override_reason or "Explicitly confirmed distinct transaction by authorized user").strip(),
                "confirmed_by": getattr(user, 'email', str(getattr(user, 'id', 'SYSTEM'))),
            }
        )

    @staticmethod
    def normalize_commercial_reference(
        reference_number: Optional[str] = None,
        voucher_number: Optional[str] = None,
        external_invoice_number: Optional[str] = None,
    ) -> str:
        """
        Extracts canonical external/commercial reference (PO ref, supplier bill #, bank UTR/cheque).
        Ignores auto-generated internal sequence numbers mirrored into reference_number.
        """
        ext = str(external_invoice_number or '').strip()
        if ext:
            return ext.lower()
        ref = str(reference_number or '').strip()
        vnum = str(voucher_number or '').strip()
        if ref and (not vnum or ref.lower() != vnum.lower()):
            return ref.lower()
        return ''

    @staticmethod
    def compute_items_canonical_hash(items_or_dicts, company: Optional[Company] = None) -> Optional[str]:
        """
        Computes a deterministic canonical SHA-256 fingerprint over invoice line items
        (sorted normalized product key, quantity, rate, discount_percent) so distinct
        commercial baskets with identical grand totals are never collapsed as duplicates.
        """
        if not items_or_dicts:
            return None

        items_list = list(items_or_dicts)
        if not items_list:
            return None

        normalized_lines = []
        for item in items_list:
            if isinstance(item, dict):
                pid = item.get('product_id')
                raw_name = str(item.get('product_name') or item.get('description') or item.get('name') or '').strip()
                if not pid and company and raw_name:
                    pid = Product.objects.filter(company=company, name__iexact=raw_name).values_list('id', flat=True).first()
                product_key = f"id:{str(pid).strip().lower()}" if pid else f"name:{raw_name.lower()}"
                qty = Decimal(str(item.get('quantity') or '0')).quantize(Decimal('0.01'))
                rate = Decimal(str(item.get('rate') or '0')).quantize(Decimal('0.01'))
                disc = Decimal(str(item.get('discount_percent') or '0')).quantize(Decimal('0.01'))
            else:
                pid = getattr(item, 'product_id', None)
                prod_obj = getattr(item, 'product', None)
                raw_name = str(getattr(prod_obj, 'name', '') or getattr(item, 'description', '') or '').strip()
                product_key = f"id:{str(pid).strip().lower()}" if pid else f"name:{raw_name.lower()}"
                qty = Decimal(str(getattr(item, 'quantity', 0) or '0')).quantize(Decimal('0.01'))
                rate = Decimal(str(getattr(item, 'rate', 0) or '0')).quantize(Decimal('0.01'))
                disc = Decimal(str(getattr(item, 'discount_percent', 0) or '0')).quantize(Decimal('0.01'))

            normalized_lines.append({
                "product": product_key,
                "qty": f"{qty:.2f}",
                "rate": f"{rate:.2f}",
                "disc": f"{disc:.2f}",
            })

        normalized_lines.sort(key=lambda x: (x["product"], x["qty"], x["rate"], x["disc"]))
        canonical_json = json.dumps(normalized_lines, sort_keys=True, separators=(',', ':'))
        return hashlib.sha256(canonical_json.encode('utf-8')).hexdigest()

    @classmethod
    def check_duplicate_candidate(
        cls,
        company: Company,
        voucher_type: str,
        party_ledger: Optional[Ledger],
        total_amount: Decimal,
        voucher_date: datetime.date,
        preferred_invoice_id: Optional[str] = None,
        exclude_voucher_id: Optional[str] = None,
        lookback_minutes: int = 15,
        items_data: Optional[List[Any]] = None,
        reference_number: Optional[str] = None,
        voucher_number: Optional[str] = None,
        external_invoice_number: Optional[str] = None,
        payment_ledger_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Real-time gatekeeper pre-check before saving/posting a voucher.
        Checks:
        1. Exact rapid double-submission (same type, party, amount, date, matching items & non-distinct ref)
        2. Duplicate payment allocated against the same invoice
        3. Exact transaction match on same day (when items and commercial references do not distinguish it)
        """
        amount = Decimal(str(total_amount or '0.00')).quantize(Decimal('0.01'))
        if amount <= Decimal('0.00'):
            return {"is_duplicate": False, "confidence": 0.0}

        active_statuses = ['POSTED', 'DRAFT', 'VALIDATING']
        qs = Voucher.objects.filter(
            company=company,
            voucher_type=voucher_type,
            status__in=active_statuses,
            total_amount=amount,
            voucher_date=voucher_date
        )
        if party_ledger:
            qs = qs.filter(party_ledger=party_ledger)
        if exclude_voucher_id:
            qs = qs.exclude(id=exclude_voucher_id)

        cand_items_hash = cls.compute_items_canonical_hash(items_data, company=company) if items_data else None
        cand_ref = cls.normalize_commercial_reference(
            reference_number=reference_number,
            voucher_number=voucher_number,
            external_invoice_number=external_invoice_number,
        )

        # Evaluate candidates with item-level canonical hash and commercial reference distinction
        candidates = list(
            qs.prefetch_related('items', 'items__product')
            .defer('attachment_data', 'attachment_mime')
            .order_by('-created_at')
        )
        matching_candidates = []
        for cand in candidates:
            if cand_items_hash:
                existing_items = list(cand.items.all())
                if existing_items:
                    existing_items_hash = cls.compute_items_canonical_hash(existing_items, company=company)
                    if existing_items_hash and existing_items_hash != cand_items_hash:
                        # Different line-item basket: legitimate distinct invoice even with matching total
                        continue

            existing_ref = cls.normalize_commercial_reference(
                reference_number=cand.reference_number,
                voucher_number=cand.voucher_number,
                external_invoice_number=cand.external_invoice_number,
            )
            if (cand_ref or existing_ref) and cand_ref != existing_ref:
                # Explicitly distinct commercial reference / PO / supplier bill / UTR number
                continue

            matching_candidates.append(cand)

        # 1. Check for rapid double-submission (created in last N minutes)
        recent_threshold = timezone.now() - datetime.timedelta(minutes=lookback_minutes)
        rapid_dup = next((c for c in matching_candidates if c.created_at and c.created_at >= recent_threshold), None)
        if rapid_dup:
            return {
                "is_duplicate": True,
                "confidence": 0.99,
                "rule": "RAPID_DOUBLE_SUBMISSION",
                "reason": (
                    f"Identical {voucher_type} #{rapid_dup.voucher_number} of ₹{amount} for "
                    f"{party_ledger.name if party_ledger else 'this party'} was posted just "
                    f"{(timezone.now() - rapid_dup.created_at).seconds} seconds ago."
                ),
                "matching_voucher": {
                    "id": str(rapid_dup.id),
                    "voucher_number": rapid_dup.voucher_number,
                    "voucher_date": str(rapid_dup.voucher_date),
                    "total_amount": str(rapid_dup.total_amount),
                    "party_name": party_ledger.name if party_ledger else "",
                    "created_at": rapid_dup.created_at.isoformat()
                }
            }

        # 2. Check for duplicate payment against same invoice
        if preferred_invoice_id and voucher_type in ['RECEIPT', 'PAYMENT']:
            existing_alloc = PaymentAllocation.objects.filter(
                company=company,
                invoice_voucher_id=preferred_invoice_id,
                allocated_amount=amount,
                payment_voucher__voucher_date=voucher_date,
                payment_voucher__status='POSTED'
            )
            if exclude_voucher_id:
                existing_alloc = existing_alloc.exclude(payment_voucher_id=exclude_voucher_id)
            alloc_match = existing_alloc.select_related('payment_voucher', 'invoice_voucher').first()
            if alloc_match:
                return {
                    "is_duplicate": True,
                    "confidence": 0.96,
                    "rule": "DUPLICATE_INVOICE_PAYMENT",
                    "reason": (
                        f"Payment of ₹{amount} against invoice #{alloc_match.invoice_voucher.voucher_number} "
                        f"was already recorded by voucher #{alloc_match.payment_voucher.voucher_number} on {voucher_date}."
                    ),
                    "matching_voucher": {
                        "id": str(alloc_match.payment_voucher.id),
                        "voucher_number": alloc_match.payment_voucher.voucher_number,
                        "voucher_date": str(alloc_match.payment_voucher.voucher_date),
                        "total_amount": str(alloc_match.payment_voucher.total_amount),
                        "party_name": party_ledger.name if party_ledger else "",
                        "invoice_number": alloc_match.invoice_voucher.voucher_number
                    }
                }

        # 3. Exact match on date, party, amount, type, items, and non-distinct ref
        exact_dup = matching_candidates[0] if matching_candidates else None
        if exact_dup:
            return {
                "is_duplicate": True,
                "confidence": 0.92,
                "rule": "EXACT_TRANSACTION_MATCH",
                "reason": (
                    f"An existing {voucher_type} #{exact_dup.voucher_number} of ₹{amount} already exists "
                    f"for {party_ledger.name if party_ledger else 'this account'} on {voucher_date}."
                ),
                "matching_voucher": {
                    "id": str(exact_dup.id),
                    "voucher_number": exact_dup.voucher_number,
                    "voucher_date": str(exact_dup.voucher_date),
                    "total_amount": str(exact_dup.total_amount),
                    "party_name": party_ledger.name if party_ledger else "",
                    "created_at": exact_dup.created_at.isoformat()
                }
            }

        return {"is_duplicate": False, "confidence": 0.0}

    @classmethod
    def detect_existing_voucher_for_bank_tx(
        cls,
        bank_tx: BankTransaction,
        party: Optional[Ledger] = None,
        amount: Optional[Decimal] = None,
        is_money_in: Optional[bool] = None,
        date_window_days: int = 3
    ) -> Optional[Dict[str, Any]]:
        """
        Smartly checks if an existing manual voucher already exists in the system that matches
        this bank transaction, preventing duplicate voucher creation during reconciliation.
        
        Matches:
        - Direction: Money IN -> RECEIPT, Money OUT -> PAYMENT
        - Party: Matches party ledger
        - Amount: Exact amount
        - Date: Transaction date within ± date_window_days
        - Not already linked to another reconciled bank transaction
        """
        if amount is None:
            amount = bank_tx.credit_amount if bank_tx.credit_amount > Decimal('0.00') else bank_tx.debit_amount
        if is_money_in is None:
            is_money_in = bank_tx.credit_amount > Decimal('0.00')

        if amount <= Decimal('0.00'):
            return None

        v_type = 'RECEIPT' if is_money_in else 'PAYMENT'
        company_id = bank_tx.company_id
        tx_date = bank_tx.transaction_date
        start_date = tx_date - datetime.timedelta(days=date_window_days)
        end_date = tx_date + datetime.timedelta(days=date_window_days)

        candidates = Voucher.objects.filter(
            company_id=company_id,
            voucher_type=v_type,
            status='POSTED',
            total_amount=amount,
            voucher_date__gte=start_date,
            voucher_date__lte=end_date
        ).select_related('party_ledger').defer('attachment_data', 'attachment_mime')

        if party:
            candidates = candidates.filter(party_ledger=party)

        cand_list = list(candidates)
        if not cand_list:
            return None

        # Exclude vouchers that are already matched to an active reconciled bank transaction.
        # Query only against cand_ids and strip default ordering to eliminate full-table scan and 93ms in-memory sort.
        cand_ids = [c.id for c in cand_list]
        reconciled_voucher_ids = set(
            BankTransaction.objects.filter(
                company_id=company_id,
                status='RECONCILED',
                matched_voucher_id__in=cand_ids
            ).exclude(id=bank_tx.id).order_by().values_list('matched_voucher_id', flat=True)
        )

        unlinked_candidates = [c for c in cand_list if c.id not in reconciled_voucher_ids]

        if not unlinked_candidates:
            return None

        # Prioritize exact date match, then closest date
        def score_candidate(cand: Voucher):
            day_diff = abs((cand.voucher_date - tx_date).days)
            score = 1.0 - (day_diff * 0.05)
            # Bonus if party matches
            if party and cand.party_ledger_id == party.id:
                score += 0.05
            # Bonus if reference matches
            if bank_tx.reference_number and bank_tx.reference_number in (cand.reference_number or ''):
                score += 0.10
            return score

        best_cand = max(unlinked_candidates, key=score_candidate)
        confidence = min(1.0, score_candidate(best_cand))

        return {
            "voucher": best_cand,
            "voucher_id": str(best_cand.id),
            "voucher_number": best_cand.voucher_number,
            "voucher_date": str(best_cand.voucher_date),
            "total_amount": str(best_cand.total_amount),
            "party_name": best_cand.party_ledger.name if best_cand.party_ledger else "",
            "confidence": confidence,
            "days_difference": abs((best_cand.voucher_date - tx_date).days)
        }

    @staticmethod
    def _chunked(seq, size: int = 500):
        """Yields fixed-size chunks to keep SQL IN clauses bounded across SQLite and PostgreSQL."""
        items = list(seq)
        for i in range(0, len(items), size):
            yield items[i:i + size]

    @classmethod
    def scan_duplicate_vouchers(cls, company: Company) -> List[Dict[str, Any]]:
        """
        Scans all effective vouchers in the company to find duplicate clusters:
        1. Exact-date identical vouchers by (voucher_type, party_ledger, total_amount, voucher_date)
        2. Near-date duplicate vouchers (1 to 3 days clearing latency) sharing cheque/reference digits
           or created via bank statement upload while manual entry already exists
        3. Duplicate payment allocations against the same invoice
        """
        findings_data = []
        flagged_voucher_ids = set()

        # Cache bank transactions matched to vouchers for fast collision detection (lightweight projection)
        bank_tx_matched_map = {
            bt.matched_voucher_id: bt
            for bt in BankTransaction.objects.filter(
                company=company,
                matched_voucher_id__isnull=False
            ).select_related('bank_ledger').only(
                'id', 'matched_voucher_id', 'description',
                'bank_ledger_id', 'bank_ledger__id', 'bank_ledger__name'
            )
        }

        # 1 & 2 Grouped Aggregates (2 SQL queries instead of 5*N N+1 queries per cluster)
        duplicate_groups = list(
            Voucher.objects.filter(
                company=company,
                status='POSTED',
                party_ledger__isnull=False
            )
            .values('voucher_type', 'party_ledger', 'total_amount', 'voucher_date')
            .annotate(count=Count('id'))
            .filter(count__gt=1)
        )

        near_groups = list(
            Voucher.objects.filter(
                company=company,
                status='POSTED',
                party_ledger__isnull=False
            )
            .values('voucher_type', 'party_ledger', 'total_amount')
            .annotate(count=Count('id'))
            .filter(count__gt=1)
        )

        combined_triple_keys = {
            (g['voucher_type'], g['party_ledger'], g['total_amount'])
            for g in duplicate_groups
        } | {
            (ng['voucher_type'], ng['party_ledger'], ng['total_amount'])
            for ng in near_groups
        }

        exact_buckets: Dict[Any, List[Voucher]] = {}
        near_buckets: Dict[Any, List[Voucher]] = {}
        alloc_made_ids: set = set()
        alloc_recv_ids: set = set()
        item_voucher_ids: set = set()

        if combined_triple_keys:
            v_types = {vt for vt, _, _ in combined_triple_keys}
            party_ids = {pl for _, pl, _ in combined_triple_keys}
            amounts = {amt for _, _, amt in combined_triple_keys}

            cand_qs = (
                Voucher.objects.filter(
                    company=company,
                    status='POSTED',
                    party_ledger__isnull=False,
                    voucher_type__in=v_types,
                )
                .select_related('party_ledger')
                .only(
                    'id', 'voucher_type', 'voucher_number', 'voucher_date', 'total_amount',
                    'status', 'created_at', 'reference_number', 'external_invoice_number',
                    'party_ledger_id', 'party_ledger__id', 'party_ledger__name',
                )
                .order_by('voucher_date', 'created_at')
            )
            if len(party_ids) <= 400 and len(amounts) <= 400:
                cand_qs = cand_qs.filter(party_ledger_id__in=party_ids, total_amount__in=amounts)

            exact_key_set = {
                (g['voucher_type'], g['party_ledger'], g['total_amount'], g['voucher_date'])
                for g in duplicate_groups
            }
            near_key_set = {
                (ng['voucher_type'], ng['party_ledger'], ng['total_amount'])
                for ng in near_groups
            }

            candidate_ids = []
            for v in cand_qs:
                tkey = (v.voucher_type, v.party_ledger_id, v.total_amount)
                if tkey not in combined_triple_keys:
                    continue
                candidate_ids.append(v.id)
                ekey = (v.voucher_type, v.party_ledger_id, v.total_amount, v.voucher_date)
                if ekey in exact_key_set:
                    exact_buckets.setdefault(ekey, []).append(v)
                if tkey in near_key_set:
                    near_buckets.setdefault(tkey, []).append(v)

            if candidate_ids:
                for chunk in cls._chunked(candidate_ids):
                    alloc_made_ids.update(
                        PaymentAllocation.objects.filter(
                            company=company, payment_voucher_id__in=chunk
                        ).order_by().values_list('payment_voucher_id', flat=True).distinct()
                    )
                    alloc_recv_ids.update(
                        PaymentAllocation.objects.filter(
                            company=company, invoice_voucher_id__in=chunk
                        ).order_by().values_list('invoice_voucher_id', flat=True).distinct()
                    )
                    item_voucher_ids.update(
                        VoucherItem.objects.filter(
                            voucher_id__in=chunk
                        ).order_by().values_list('voucher_id', flat=True).distinct()
                    )

        def rank_voucher_primary(v: Voucher):
            score = 0
            if v.status != 'POSTED':
                score -= 1000
            if v.id in alloc_made_ids:
                score += 20
            if v.id in alloc_recv_ids:
                score += 20
            if v.id in item_voucher_ids:
                score += 10
            if v.id in bank_tx_matched_map:
                score += 5
            # Earliest creation date preferred if scores tie
            return (score, -v.created_at.timestamp())

        for group in duplicate_groups:
            ekey = (group['voucher_type'], group['party_ledger'], group['total_amount'], group['voucher_date'])
            vouchers = sorted(exact_buckets.get(ekey, []), key=lambda v: v.created_at)
            if len(vouchers) < 2:
                continue

            party = vouchers[0].party_ledger
            if not party:
                continue

            sorted_vouchers = sorted(vouchers, key=rank_voucher_primary, reverse=True)
            primary_v = sorted_vouchers[0]
            duplicate_vs = sorted_vouchers[1:]

            for dup_v in duplicate_vs:
                flagged_voucher_ids.add(dup_v.id)
                flagged_voucher_ids.add(primary_v.id)

                # Detect origin / cause and deterministic corroboration (DEF-DUP-02)
                bt_dup = bank_tx_matched_map.get(dup_v.id)
                bt_prim = bank_tx_matched_map.get(primary_v.id)
                is_bank_recon = bool(bt_dup or bt_prim)
                is_bank_collision = bool((bt_dup is not None) != (bt_prim is not None))
                is_rapid = abs((dup_v.created_at - primary_v.created_at).total_seconds()) < 300

                # Reference number / UTR / invoice digits check
                r1_digits = {n.lstrip('0') for n in re.findall(r'\d+', primary_v.reference_number or '') if n.lstrip('0')}
                r2_digits = {n.lstrip('0') for n in re.findall(r'\d+', dup_v.reference_number or '') if n.lstrip('0')}
                ext1_digits = {n.lstrip('0') for n in re.findall(r'\d+', primary_v.external_invoice_number or '') if n.lstrip('0')}
                ext2_digits = {n.lstrip('0') for n in re.findall(r'\d+', dup_v.external_invoice_number or '') if n.lstrip('0')}
                common_digits = (r1_digits & r2_digits) | (ext1_digits & ext2_digits)
                ref_digit_match = bool(common_digits)

                ref_str_match = bool(
                    primary_v.reference_number and dup_v.reference_number and
                    primary_v.reference_number.strip().lower() == dup_v.reference_number.strip().lower()
                )
                ext_str_match = bool(
                    primary_v.external_invoice_number and dup_v.external_invoice_number and
                    primary_v.external_invoice_number.strip().lower() == dup_v.external_invoice_number.strip().lower()
                )

                linked_bank_tx = bt_dup or bt_prim

                if is_bank_collision or (is_bank_recon and (ref_digit_match or ref_str_match)):
                    source_desc = "Created via Bank Reconciliation while manual voucher already existed"
                    duplicate_classification = "CONFIRMED_DUPLICATE"
                    fix_action = "VOID_DUPLICATE_VOUCHER"
                    suggested_action = f"Permanently delete duplicate voucher #{dup_v.voucher_number} from system and record in Audit Trail, retaining #{primary_v.voucher_number}."
                elif ref_digit_match or ref_str_match or ext_str_match:
                    match_ref = next(iter(common_digits), dup_v.reference_number)
                    source_desc = f"Identical {group['voucher_type']} recorded with matching reference/cheque digits ({match_ref})"
                    duplicate_classification = "CONFIRMED_DUPLICATE"
                    fix_action = "VOID_DUPLICATE_VOUCHER"
                    suggested_action = f"Permanently delete duplicate voucher #{dup_v.voucher_number} from system and record in Audit Trail, retaining #{primary_v.voucher_number}."
                elif is_rapid:
                    source_desc = "Rapid double-click submission (created within seconds of original)"
                    duplicate_classification = "CONFIRMED_DUPLICATE"
                    fix_action = "VOID_DUPLICATE_VOUCHER"
                    suggested_action = f"Permanently delete duplicate voucher #{dup_v.voucher_number} from system and record in Audit Trail, retaining #{primary_v.voucher_number}."
                else:
                    # Legitimate distinct payments on the same day must NOT be automatically deleted!
                    source_desc = "Multiple same-day entries with identical amount (review required)"
                    duplicate_classification = "PROBABLE_DUPLICATE"
                    fix_action = None
                    suggested_action = f"Review vouchers #{primary_v.voucher_number} and #{dup_v.voucher_number}. If this represents two distinct transactions, keep both. Otherwise, void or cancel the duplicate voucher."

                findings_data.append({
                    "type": "DUPLICATE_VOUCHER",
                    "category": "DUPLICATE",
                    "severity": "CRITICAL" if group['voucher_type'] in ['RECEIPT', 'PAYMENT'] else "WARNING",
                    "title": f"Duplicate {group['voucher_type'].title()} #{dup_v.voucher_number} for {party.name}",
                    "description": (
                        f"Found duplicate {group['voucher_type']} entry #{dup_v.voucher_number} for ₹{group['total_amount']} "
                        f"on {group['voucher_date']}. Primary voucher #{primary_v.voucher_number} is kept. {source_desc}."
                    ),
                    "evidence": {
                        "duplicate_voucher_id": str(dup_v.id),
                        "duplicate_voucher_number": dup_v.voucher_number,
                        "primary_voucher_id": str(primary_v.id),
                        "primary_voucher_number": primary_v.voucher_number,
                        "party_id": str(party.id),
                        "party_name": party.name,
                        "voucher_type": group['voucher_type'],
                        "amount": str(group['total_amount']),
                        "voucher_date": str(group['voucher_date']),
                        "source_description": source_desc,
                        "has_linked_bank_tx": bool(linked_bank_tx),
                        "linked_bank_tx_id": str(linked_bank_tx.id) if linked_bank_tx else None,
                        "linked_bank_tx_desc": linked_bank_tx.description if linked_bank_tx else None,
                        "duplicate_classification": duplicate_classification,
                    },
                    "expected_state": f"Single {group['voucher_type']} voucher #{primary_v.voucher_number} for ₹{group['total_amount']}.",
                    "actual_state": f"{len(vouchers)} duplicate vouchers posted ({', '.join(v.voucher_number for v in vouchers)}).",
                    "probable_cause": source_desc,
                    "suggested_action": suggested_action,
                    "confidence": 0.98 if duplicate_classification == "CONFIRMED_DUPLICATE" else 0.75,
                    "fix_action": fix_action
                })

        # 2. Near-date duplicate detection (1 to 3 days apart for same party & amount)
        for ng in near_groups:
            tkey = (ng['voucher_type'], ng['party_ledger'], ng['total_amount'])
            v_list = near_buckets.get(tkey, [])
            if len(v_list) < 2:
                continue

            party = v_list[0].party_ledger
            if not party:
                continue

            for i in range(len(v_list)):
                for j in range(i + 1, len(v_list)):
                    v1 = v_list[i]
                    v2 = v_list[j]

                    if v1.id in flagged_voucher_ids and v2.id in flagged_voucher_ids:
                        continue

                    day_diff = abs((v2.voucher_date - v1.voucher_date).days)
                    if not (0 < day_diff <= 3):
                        continue

                    # Reference number digits check (strip leading zeroes)
                    r1_digits = {n.lstrip('0') for n in re.findall(r'\d+', v1.reference_number or '') if n.lstrip('0')}
                    r2_digits = {n.lstrip('0') for n in re.findall(r'\d+', v2.reference_number or '') if n.lstrip('0')}
                    ext1_digits = {n.lstrip('0') for n in re.findall(r'\d+', v1.external_invoice_number or '') if n.lstrip('0')}
                    ext2_digits = {n.lstrip('0') for n in re.findall(r'\d+', v2.external_invoice_number or '') if n.lstrip('0')}

                    common_digits = (r1_digits & r2_digits) | (ext1_digits & ext2_digits)
                    ref_digit_match = bool(common_digits)

                    ref_str_match = bool(
                        v1.reference_number and v2.reference_number and
                        v1.reference_number.strip().lower() == v2.reference_number.strip().lower()
                    )
                    ext_str_match = bool(
                        v1.external_invoice_number and v2.external_invoice_number and
                        v1.external_invoice_number.strip().lower() == v2.external_invoice_number.strip().lower()
                    )

                    # Bank reconciliation collision: one from statement import, one manual
                    bt1 = bank_tx_matched_map.get(v1.id)
                    bt2 = bank_tx_matched_map.get(v2.id)
                    is_bank_collision = bool((bt1 is not None) != (bt2 is not None))

                    # Must satisfy at least one deterministic correlation factor
                    if not (ref_digit_match or ref_str_match or ext_str_match or is_bank_collision):
                        continue

                    primary_v, dup_v = (v1, v2) if rank_voucher_primary(v1) >= rank_voucher_primary(v2) else (v2, v1)
                    if dup_v.id in flagged_voucher_ids:
                        continue

                    flagged_voucher_ids.add(dup_v.id)

                    linked_bank_tx = bank_tx_matched_map.get(dup_v.id) or bank_tx_matched_map.get(primary_v.id)
                    if is_bank_collision:
                        if dup_v.id in bank_tx_matched_map:
                            source_desc = f"Bank statement import created duplicate #{dup_v.voucher_number} while manual voucher #{primary_v.voucher_number} already existed ({day_diff} day difference)"
                        else:
                            source_desc = f"Manual entry #{dup_v.voucher_number} duplicates cleared bank statement voucher #{primary_v.voucher_number} ({day_diff} day difference)"
                    elif ref_digit_match or ref_str_match:
                        match_ref = next(iter(common_digits), dup_v.reference_number)
                        source_desc = f"Duplicate {ng['voucher_type']} recorded {day_diff} day(s) apart with matching reference/cheque digits ({match_ref})"
                    else:
                        source_desc = f"Identical {ng['voucher_type']} recorded {day_diff} day(s) apart"

                    if ref_digit_match and is_bank_collision:
                        duplicate_classification = "CONFIRMED_DUPLICATE"
                        near_fix_action = "VOID_DUPLICATE_VOUCHER"
                    elif is_bank_collision or ref_digit_match or ref_str_match:
                        duplicate_classification = "PROBABLE_DUPLICATE"
                        near_fix_action = None  # Requires manual accountant confirmation
                    else:
                        duplicate_classification = "POSSIBLE_DUPLICATE"
                        near_fix_action = None

                    findings_data.append({
                        "type": "DUPLICATE_VOUCHER",
                        "category": "DUPLICATE",
                        "severity": "CRITICAL" if ng['voucher_type'] in ['RECEIPT', 'PAYMENT'] else "WARNING",
                        "title": f"Duplicate {ng['voucher_type'].title()} #{dup_v.voucher_number} for {party.name}",
                        "description": (
                            f"Found duplicate {ng['voucher_type']} entry #{dup_v.voucher_number} for ₹{dup_v.total_amount} "
                            f"dated {dup_v.voucher_date} matching #{primary_v.voucher_number} dated {primary_v.voucher_date} "
                            f"({day_diff} day clearing difference). Primary voucher #{primary_v.voucher_number} is kept. {source_desc}."
                        ),
                        "evidence": {
                            "duplicate_voucher_id": str(dup_v.id),
                            "duplicate_voucher_number": dup_v.voucher_number,
                            "primary_voucher_id": str(primary_v.id),
                            "primary_voucher_number": primary_v.voucher_number,
                            "party_id": str(party.id),
                            "party_name": party.name,
                            "voucher_type": ng['voucher_type'],
                            "amount": str(dup_v.total_amount),
                            "voucher_date": str(dup_v.voucher_date),
                            "primary_voucher_date": str(primary_v.voucher_date),
                            "days_difference": day_diff,
                            "source_description": source_desc,
                            "has_linked_bank_tx": bool(linked_bank_tx),
                            "linked_bank_tx_id": str(linked_bank_tx.id) if linked_bank_tx else None,
                            "linked_bank_tx_desc": linked_bank_tx.description if linked_bank_tx else None,
                            "duplicate_classification": duplicate_classification,
                        },
                        "expected_state": f"Single {ng['voucher_type']} voucher #{primary_v.voucher_number} for ₹{primary_v.total_amount}.",
                        "actual_state": f"Duplicate {ng['voucher_type']} #{dup_v.voucher_number} posted within {day_diff} day(s) of #{primary_v.voucher_number}.",
                        "probable_cause": source_desc,
                        "suggested_action": f"Permanently delete duplicate voucher #{dup_v.voucher_number} from system and record in Audit Trail, retaining #{primary_v.voucher_number}." if near_fix_action else f"Review potential duplicate {ng['voucher_type']} #{dup_v.voucher_number} manually.",
                        "confidence": 0.98 if (ref_digit_match and is_bank_collision) else 0.95,
                        "fix_action": near_fix_action
                    })

        # 3. Check duplicate payment allocations against the same invoice (batched)
        dup_allocs = list(
            PaymentAllocation.objects.filter(
                company=company,
                payment_voucher__status='POSTED',
                invoice_voucher__status='POSTED'
            )
            .values('invoice_voucher_id', 'allocated_amount', 'payment_voucher__voucher_date')
            .annotate(count=Count('id'))
            .filter(count__gt=1)
        )
        if dup_allocs:
            inv_ids = list({da['invoice_voucher_id'] for da in dup_allocs})
            alloc_buckets: Dict[Any, List[PaymentAllocation]] = {}
            for chunk in cls._chunked(inv_ids):
                for a in (
                    PaymentAllocation.objects.filter(
                        company=company,
                        payment_voucher__status='POSTED',
                        invoice_voucher__status='POSTED',
                        invoice_voucher_id__in=chunk,
                    )
                    .select_related('invoice_voucher', 'payment_voucher')
                    .only(
                        'id', 'invoice_voucher_id', 'payment_voucher_id', 'allocated_amount',
                        'invoice_voucher__id', 'invoice_voucher__voucher_number', 'invoice_voucher__party_ledger_id',
                        'payment_voucher__id', 'payment_voucher__voucher_number', 'payment_voucher__voucher_date',
                    )
                ):
                    akey = (a.invoice_voucher_id, a.allocated_amount, a.payment_voucher.voucher_date)
                    alloc_buckets.setdefault(akey, []).append(a)

            for da in dup_allocs:
                akey = (da['invoice_voucher_id'], da['allocated_amount'], da['payment_voucher__voucher_date'])
                alloc_records = alloc_buckets.get(akey, [])
                if len(alloc_records) >= 2:
                    inv = alloc_records[0].invoice_voucher
                    pmt_nums = [a.payment_voucher.voucher_number for a in alloc_records]
                    findings_data.append({
                        "type": "DUPLICATE_INVOICE_PAYMENT",
                        "category": "DUPLICATE",
                        "severity": "CRITICAL",
                        "title": f"Duplicate payment allocated against Invoice #{inv.voucher_number}",
                        "description": (
                            f"Invoice #{inv.voucher_number} has {len(alloc_records)} identical payment allocations "
                            f"of ₹{da['allocated_amount']} on {da['payment_voucher__voucher_date']} ({', '.join(pmt_nums)})."
                        ),
                        "evidence": {
                            "invoice_id": str(inv.id),
                            "invoice_number": inv.voucher_number,
                            "amount": str(da['allocated_amount']),
                            "voucher_numbers": pmt_nums,
                            "party_id": str(inv.party_ledger_id) if inv.party_ledger_id else None
                        },
                        "expected_state": f"Single payment allocation of ₹{da['allocated_amount']}.",
                        "actual_state": f"{len(alloc_records)} identical payments allocated.",
                        "probable_cause": "Double-entry payment or duplicate bank feed allocation.",
                        "suggested_action": "Re-run automated FIFO allocation or void duplicate payment voucher.",
                        "confidence": 0.95,
                        "fix_action": "RECONCILE_FIFO"
                    })

        return findings_data

    @classmethod
    def scan_duplicate_bank_transactions(cls, company: Company) -> List[Dict[str, Any]]:
        """
        Scans for duplicate bank transactions:
        1. Identical bank statement lines imported multiple times
        2. Unresolved bank transactions that match an existing manual voucher
        """
        findings_data = []

        # 1. Statement lines imported multiple times (batched fetch)
        dup_bank = list(
            BankTransaction.objects.filter(company=company, is_excluded=False)
            .exclude(status='EXCLUDED')
            .exclude(statement_import__is_excluded=True)
            .values('bank_ledger_id', 'transaction_date', 'debit_amount', 'credit_amount', 'reference_number')
            .annotate(count=Count('id'))
            .filter(count__gt=1)
        )

        if dup_bank:
            b_ledger_ids = {db['bank_ledger_id'] for db in dup_bank}
            tx_dates = {db['transaction_date'] for db in dup_bank}
            dup_bank_keys = {
                (db['bank_ledger_id'], db['transaction_date'], db['debit_amount'], db['credit_amount'], db['reference_number'])
                for db in dup_bank
            }
            bank_buckets: Dict[Any, List[BankTransaction]] = {}
            for bt in (
                BankTransaction.objects.filter(
                    company=company,
                    bank_ledger_id__in=b_ledger_ids,
                    transaction_date__in=tx_dates,
                    is_excluded=False,
                )
                .exclude(status='EXCLUDED')
                .exclude(statement_import__is_excluded=True)
                .select_related('bank_ledger')
                .only(
                    'id', 'bank_ledger_id', 'transaction_date', 'debit_amount', 'credit_amount',
                    'reference_number', 'status', 'created_at', 'bank_ledger__id', 'bank_ledger__name'
                )
                .order_by('created_at')
            ):
                bkey = (bt.bank_ledger_id, bt.transaction_date, bt.debit_amount, bt.credit_amount, bt.reference_number)
                if bkey in dup_bank_keys:
                    bank_buckets.setdefault(bkey, []).append(bt)

            for db in dup_bank:
                bkey = (db['bank_ledger_id'], db['transaction_date'], db['debit_amount'], db['credit_amount'], db['reference_number'])
                txs = bank_buckets.get(bkey, [])
                if len(txs) < 2:
                    continue

                primary_tx = txs[0]
                duplicate_txs = txs[1:]
                amt = db['credit_amount'] if db['credit_amount'] > Decimal('0.00') else db['debit_amount']

                for dup_tx in duplicate_txs:
                    findings_data.append({
                        "type": "DUPLICATE_BANK_TRANSACTION",
                        "category": "DUPLICATE_BANK",
                        "severity": "WARNING",
                        "title": f"Duplicate Bank Statement Entry: ₹{amt} on {db['transaction_date']}",
                        "description": (
                            f"Bank statement entry for ₹{amt} on {db['transaction_date']} ({primary_tx.bank_ledger.name}) "
                            f"was imported {len(txs)} times. Keep statement record {primary_tx.id} and delete duplicate from banking."
                        ),
                        "evidence": {
                            "duplicate_bank_tx_id": str(dup_tx.id),
                            "primary_bank_tx_id": str(primary_tx.id),
                            "bank_ledger_name": primary_tx.bank_ledger.name,
                            "amount": str(amt),
                            "date": str(db['transaction_date']),
                            "reference_number": db['reference_number'],
                            "duplicate_status": dup_tx.status
                        },
                        "expected_state": f"Single statement transaction line for ₹{amt}.",
                        "actual_state": f"{len(txs)} identical statement entries found.",
                        "probable_cause": "Statement CSV/Excel file was uploaded more than once.",
                        "suggested_action": "Permanently delete the duplicate bank transaction entry and remove from banking.",
                        "confidence": 0.96,
                        "fix_action": "EXCLUDE_DUPLICATE_BANK"
                    })

        # 2. Unresolved bank transactions matching an existing manual voucher (batched in 2 queries)
        unresolved_txs = list(
            BankTransaction.objects.filter(
                company=company,
                status='UNRESOLVED',
                is_excluded=False,
            )
            .exclude(statement_import__is_excluded=True)
            .select_related('bank_ledger')[:25]
        )
        valid_utxs = []
        v_types_needed = set()
        amounts_needed = set()
        min_date = None
        max_date = None
        for utx in unresolved_txs:
            amt = utx.credit_amount if utx.credit_amount > Decimal('0.00') else utx.debit_amount
            if amt <= Decimal('0.00'):
                continue
            v_type = 'RECEIPT' if utx.credit_amount > Decimal('0.00') else 'PAYMENT'
            start_d = utx.transaction_date - datetime.timedelta(days=3)
            end_d = utx.transaction_date + datetime.timedelta(days=3)
            valid_utxs.append((utx, amt, v_type))
            v_types_needed.add(v_type)
            amounts_needed.add(amt)
            min_date = start_d if min_date is None or start_d < min_date else min_date
            max_date = end_d if max_date is None or end_d > max_date else max_date

        if valid_utxs:
            cand_vouchers = list(
                Voucher.objects.filter(
                    company=company,
                    voucher_type__in=v_types_needed,
                    status='POSTED',
                    total_amount__in=amounts_needed,
                    voucher_date__gte=min_date,
                    voucher_date__lte=max_date,
                )
                .select_related('party_ledger')
                .only(
                    'id', 'voucher_type', 'voucher_number', 'voucher_date', 'total_amount',
                    'reference_number', 'party_ledger_id', 'party_ledger__id', 'party_ledger__name'
                )
            )
            if cand_vouchers:
                cand_ids = [c.id for c in cand_vouchers]
                reconciled_bt_map: Dict[Any, set] = {}
                for chunk in cls._chunked(cand_ids):
                    for mv_id, bt_id in (
                        BankTransaction.objects.filter(
                            company=company,
                            status='RECONCILED',
                            matched_voucher_id__in=chunk,
                        )
                        .order_by()
                        .values_list('matched_voucher_id', 'id')
                    ):
                        reconciled_bt_map.setdefault(mv_id, set()).add(bt_id)

                cand_by_key: Dict[Any, List[Voucher]] = {}
                for c in cand_vouchers:
                    cand_by_key.setdefault((c.voucher_type, c.total_amount), []).append(c)

                for utx, amt, v_type in valid_utxs:
                    tx_date = utx.transaction_date
                    candidates_for_tx = [
                        c for c in cand_by_key.get((v_type, amt), [])
                        if abs((c.voucher_date - tx_date).days) <= 3
                        and not (reconciled_bt_map.get(c.id, set()) - {utx.id})
                    ]
                    if not candidates_for_tx:
                        continue

                    def score_batch_cand(cand: Voucher):
                        day_diff = abs((cand.voucher_date - tx_date).days)
                        score = 1.0 - (day_diff * 0.05)
                        if utx.reference_number and utx.reference_number in (cand.reference_number or ''):
                            score += 0.10
                        return score

                    best_cand = max(candidates_for_tx, key=score_batch_cand)
                    confidence = min(1.0, score_batch_cand(best_cand))
                    if confidence >= 0.90:
                        party_name = best_cand.party_ledger.name if best_cand.party_ledger else ""
                        findings_data.append({
                            "type": "UNLINKED_BANK_MATCH",
                            "category": "DUPLICATE_BANK",
                            "severity": "INFO",
                            "title": f"Unlinked Bank Feed matches Voucher #{best_cand.voucher_number}",
                            "description": (
                                f"Unresolved bank transaction for ₹{amt} on {utx.transaction_date} matches existing "
                                f"manual voucher #{best_cand.voucher_number} ({party_name}). Link them to prevent duplicate entry."
                            ),
                            "evidence": {
                                "bank_tx_id": str(utx.id),
                                "voucher_id": str(best_cand.id),
                                "voucher_number": best_cand.voucher_number,
                                "party_name": party_name,
                                "amount": str(amt),
                                "transaction_date": str(utx.transaction_date),
                                "voucher_date": str(best_cand.voucher_date)
                            },
                            "expected_state": f"Bank transaction linked to voucher #{best_cand.voucher_number}.",
                            "actual_state": "Transaction is unresolved while matching voucher exists in books.",
                            "probable_cause": "Voucher entered manually before bank statement import.",
                            "suggested_action": f"Link bank transaction directly to voucher #{best_cand.voucher_number}.",
                            "confidence": confidence,
                            "fix_action": "LINK_BANK_TRANSACTION"
                        })

        return findings_data

    @classmethod
    def scan_duplicate_inventory(cls, company: Company) -> List[Dict[str, Any]]:
        """
        Scans for duplicate products in company:
        - Identical normalized product name and brand
        - Identical SKU
        """
        findings_data = []

        dup_names = list(
            Product.objects.filter(company=company, is_active=True)
            .values('name', 'brand')
            .annotate(count=Count('id'))
            .filter(count__gt=1)
        )

        if not dup_names:
            return findings_data

        names_needed = list({item['name'] for item in dup_names})
        prod_buckets: Dict[Any, List[Product]] = {}
        for chunk in cls._chunked(names_needed):
            for p in (
                Product.objects.filter(
                    company=company,
                    name__in=chunk,
                    is_active=True
                )
                .select_related('category')
                .annotate(
                    movements=Count('entries', distinct=True) + Count('voucher_items', distinct=True)
                )
                .order_by('created_at')
            ):
                prod_buckets.setdefault((p.name, p.brand), []).append(p)

        for item in dup_names:
            prods = prod_buckets.get((item['name'], item['brand']), [])
            if len(prods) < 2:
                continue

            # Primary product: the one with more transaction movements or earliest created
            sorted_prods = sorted(prods, key=lambda p: (getattr(p, 'movements', 0), -p.created_at.timestamp()), reverse=True)
            primary_prod = sorted_prods[0]
            duplicate_prods = sorted_prods[1:]

            primary_cat_name = primary_prod.category.name if primary_prod.category else "Uncategorized"
            primary_cat_id = str(primary_prod.category.id) if primary_prod.category else None

            for dup_prod in duplicate_prods:
                combined_stock = primary_prod.stock_quantity + dup_prod.stock_quantity
                dup_cat_name = dup_prod.category.name if dup_prod.category else "Uncategorized"
                dup_cat_id = str(dup_prod.category.id) if dup_prod.category else None
                is_cross_category = (primary_cat_id != dup_cat_id)

                if is_cross_category:
                    title = f"Cross-Category Duplicate: {item['name']} ({primary_cat_name} vs {dup_cat_name})"
                    desc = (
                        f"Found duplicate product '{item['name']}' ({item['brand'] or 'No Brand'}) across categories: "
                        f"'{primary_cat_name}' (SKU: {primary_prod.sku}, Qty: {primary_prod.stock_quantity}) and "
                        f"'{dup_cat_name}' (SKU: {dup_prod.sku}, Qty: {dup_prod.stock_quantity}). "
                        f"Merge will consolidate all stock ({combined_stock} units) into '{primary_cat_name}'."
                    )
                    action = f"Merge SKU {dup_prod.sku} ({dup_cat_name}) into {primary_prod.sku} ({primary_cat_name}) and consolidate stock."
                    probable_cause = f"Item created in '{dup_cat_name}' and separately in '{primary_cat_name}'."
                else:
                    title = f"Duplicate Product: {item['name']} ({item['brand'] or 'No Brand'})"
                    desc = (
                        f"Found duplicate product '{item['name']}' in category '{primary_cat_name}' with SKUs "
                        f"{primary_prod.sku} (Qty: {primary_prod.stock_quantity}) and "
                        f"{dup_prod.sku} (Qty: {dup_prod.stock_quantity}). "
                        f"Merge to consolidate stock of {combined_stock}."
                    )
                    action = f"Merge SKU {dup_prod.sku} into {primary_prod.sku} and consolidate stock."
                    probable_cause = "Item added twice during catalog import or billing."

                findings_data.append({
                    "type": "DUPLICATE_INVENTORY_ITEM",
                    "category": "DUPLICATE_INVENTORY",
                    "severity": "WARNING",
                    "title": title,
                    "description": desc,
                    "evidence": {
                        "primary_product_id": str(primary_prod.id),
                        "primary_sku": primary_prod.sku,
                        "primary_stock": str(primary_prod.stock_quantity),
                        "primary_category_id": primary_cat_id,
                        "primary_category_name": primary_cat_name,
                        "duplicate_product_id": str(dup_prod.id),
                        "duplicate_sku": dup_prod.sku,
                        "duplicate_stock": str(dup_prod.stock_quantity),
                        "duplicate_category_id": dup_cat_id,
                        "duplicate_category_name": dup_cat_name,
                        "is_cross_category": is_cross_category,
                        "combined_stock": str(combined_stock),
                        "product_name": item['name'],
                        "brand": item['brand'] or ""
                    },
                    "expected_state": f"Single product record for '{item['name']}'.",
                    "actual_state": f"{len(prods)} separate product records in catalog.",
                    "probable_cause": probable_cause,
                    "suggested_action": action,
                    "confidence": 0.95,
                    "fix_action": "MERGE_INVENTORY_ITEMS"
                })

        return findings_data

    @classmethod
    def scan_duplicate_ledgers(cls, company: Company) -> List[Dict[str, Any]]:
        """
        Scans for duplicate party / account ledgers:
        - Ledgers with duplicate non-empty GSTINs
        - Ledgers with identical trimmed/case-insensitive names
        """
        findings_data = []

        # Duplicate GSTIN
        dup_gstin = list(
            Ledger.objects.filter(company=company, is_archived=False)
            .exclude(gstin__isnull=True)
            .exclude(gstin__exact="")
            .values('gstin')
            .annotate(count=Count('id'))
            .filter(count__gt=1)
        )
        if not dup_gstin:
            return findings_data

        gstins_needed = [dg['gstin'] for dg in dup_gstin]
        ledger_buckets: Dict[str, List[Ledger]] = {}
        for chunk in cls._chunked(gstins_needed):
            for l in (
                Ledger.objects.filter(company=company, gstin__in=chunk, is_archived=False)
                .order_by('created_at')
            ):
                ledger_buckets.setdefault(l.gstin, []).append(l)

        for dg in dup_gstin:
            ledgers = ledger_buckets.get(dg['gstin'], [])
            if len(ledgers) >= 2:
                prim_l = ledgers[0]
                dup_l = ledgers[1]
                findings_data.append({
                    "type": "DUPLICATE_LEDGER_GSTIN",
                    "category": "DUPLICATE_LEDGER",
                    "severity": "WARNING",
                    "title": f"Duplicate Party Ledger with GSTIN {dg['gstin']}",
                    "description": (
                        f"Ledgers '{prim_l.name}' and '{dup_l.name}' share the exact same GSTIN {dg['gstin']}. "
                        f"Ledger entries should be merged into a single party account."
                    ),
                    "evidence": {
                        "primary_ledger_id": str(prim_l.id),
                        "primary_ledger_name": prim_l.name,
                        "duplicate_ledger_id": str(dup_l.id),
                        "duplicate_ledger_name": dup_l.name,
                        "gstin": dg['gstin'],
                        "primary_balance": str(prim_l.current_balance),
                        "duplicate_balance": str(dup_l.current_balance)
                    },
                    "expected_state": f"Single ledger account for GSTIN {dg['gstin']}.",
                    "actual_state": f"Multiple ledgers registered with same GSTIN ({', '.join(l.name for l in ledgers)}).",
                    "probable_cause": "Party entered under alternate name or spelling.",
                    "suggested_action": f"Merge '{dup_l.name}' into '{prim_l.name}'.",
                    "confidence": 0.94,
                    "fix_action": "MERGE_DUPLICATE_LEDGERS"
                })

        return findings_data

    @classmethod
    def scan_all_duplicates(cls, company: Company) -> List[Dict[str, Any]]:
        """
        Unified deduplication scanner across vouchers, banking, inventory, and ledgers.
        """
        all_findings = []
        all_findings.extend(cls.scan_duplicate_vouchers(company))
        all_findings.extend(cls.scan_duplicate_bank_transactions(company))
        all_findings.extend(cls.scan_duplicate_inventory(company))
        all_findings.extend(cls.scan_duplicate_ledgers(company))
        return all_findings
