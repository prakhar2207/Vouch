from datetime import date
from decimal import Decimal
from typing import Any, Dict, List

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.accounting.models import Voucher
from apps.ca_practice.compliance_models import (
    ComplianceDeadlineExtension,
    ComplianceObligation,
    ComplianceRule,
    ComplianceRuleVersion,
)
from apps.ca_practice.engagement_models import CAClientEngagement
from apps.gst.models import CompanyGSTConfig


DEFAULT_STATUTORY_RULES = [
    {
        'rule_code': 'GSTR1_MONTHLY',
        'title': 'GSTR-1 Monthly Return',
        'category': 'GST',
        'periodicity': 'MONTHLY',
        'due_date_rule': {'day_of_next_month': 11},
        'official_source': 'https://www.gst.gov.in/ (CGST Act Sec 37 / Rule 59)',
        'verification_status': 'VERIFIED',
    },
    {
        'rule_code': 'GSTR3B_MONTHLY',
        'title': 'GSTR-3B Monthly Summary Return',
        'category': 'GST',
        'periodicity': 'MONTHLY',
        'due_date_rule': {'day_of_next_month': 20},
        'official_source': 'https://www.gst.gov.in/ (CGST Act Sec 39 / Rule 61)',
        'verification_status': 'VERIFIED',
    },
    {
        'rule_code': 'GSTR9_ANNUAL',
        'title': 'GSTR-9 Annual Return',
        'category': 'GST',
        'periodicity': 'ANNUAL',
        'due_date_rule': {'month': 12, 'day': 31, 'following_fy': True},
        'official_source': 'https://www.gst.gov.in/ (CGST Act Sec 44)',
        'verification_status': 'VERIFIED',
    },
    {
        'rule_code': 'FORM_26_TAX_AUDIT',
        'title': 'Form No. 26 Tax Audit Report (ITA 2025)',
        'category': 'TAX_AUDIT',
        'periodicity': 'ANNUAL',
        'applicable_tax_years': ['2026-27', '2027-28'],
        'due_date_rule': {'month': 9, 'day': 30, 'following_fy': True},
        'official_source': 'https://www.incometax.gov.in/ (Income-tax Act, 2025 Sec 63 / Income-tax Rules, 2026 Rule 47)',
        'verification_status': 'REQUIRES_LEGAL_REVIEW',
    },
    {
        'rule_code': 'LEGACY_3CD_TAX_AUDIT',
        'title': 'Forms 3CA/3CB/3CD Tax Audit Report (Historical ITA 1961)',
        'category': 'TAX_AUDIT',
        'periodicity': 'ANNUAL',
        'applicable_tax_years': ['2023-24', '2024-25', '2025-26'],
        'due_date_rule': {'month': 9, 'day': 30, 'following_fy': True},
        'official_source': 'https://www.incometaxindia.gov.in/ (Income-tax Act, 1961 Sec 44AB)',
        'verification_status': 'VERIFIED',
    },
    {
        'rule_code': 'ITR_ANNUAL',
        'title': 'Income Tax Return (ITR)',
        'category': 'INCOME_TAX',
        'periodicity': 'ANNUAL',
        'due_date_rule': {'month': 10, 'day': 31, 'following_fy': True},
        'official_source': 'https://www.incometax.gov.in/',
        'verification_status': 'VERIFIED',
    },
    {
        'rule_code': 'TDS_26Q_QUARTERLY',
        'title': 'TDS Statement Form 26Q (Non-Salary)',
        'category': 'TDS_TCS',
        'periodicity': 'QUARTERLY',
        'due_date_rule': {'quarter_end_offset_days': 31},
        'official_source': 'https://www.incometax.gov.in/ (Rule 31A)',
        'verification_status': 'VERIFIED',
    },
]


class ComplianceRuleRegistryService:
    """Seeds and resolves versioned statutory compliance rules."""

    @staticmethod
    def sync_default_rules() -> List[ComplianceRuleVersion]:
        versions = []
        for spec in DEFAULT_STATUTORY_RULES:
            rule, _ = ComplianceRule.objects.get_or_create(
                rule_code=spec['rule_code'],
                defaults={
                    'title': spec['title'],
                    'category': spec['category'],
                    'periodicity': spec['periodicity'],
                },
            )
            rv, _ = ComplianceRuleVersion.objects.get_or_create(
                rule=rule,
                version_number=1,
                defaults={
                    'effective_from': date(2025, 4, 1),
                    'applicable_tax_years': spec.get('applicable_tax_years', []),
                    'due_date_rule': spec.get('due_date_rule', {}),
                    'official_source': spec['official_source'],
                    'verification_status': spec['verification_status'],
                },
            )
            versions.append(rv)
        return versions


class ComplianceEngineService:
    """Generates applicability-aware compliance obligations and manages deadline extensions."""

    @staticmethod
    def evaluate_tax_audit_applicability(
        company,
        *,
        financial_year: str = '2026-27',
        is_presumptive_44ad: bool = False,
    ) -> Dict[str, Any]:
        """
        Multi-condition tax audit applicability evaluation (never turnover-only).
        Evaluates turnover, cash receipt %, and presumptive taxation flags, returning
        a recommendation that requires CA review.
        """
        fy_start_year = int(financial_year.split('-')[0])
        start_d = date(fy_start_year, 4, 1)
        end_d = date(fy_start_year + 1, 3, 31)

        sales_total = (
            Voucher.objects.filter(
                company=company,
                voucher_type='SALES',
                status='POSTED',
                voucher_date__gte=start_d,
                voucher_date__lte=end_d,
            ).aggregate(total=Sum('total_amount'))['total']
            or Decimal('0.00')
        )
        receipts_total = (
            Voucher.objects.filter(
                company=company,
                voucher_type='RECEIPT',
                status='POSTED',
                voucher_date__gte=start_d,
                voucher_date__lte=end_d,
            ).aggregate(total=Sum('total_amount'))['total']
            or Decimal('0.00')
        )
        cash_receipts = (
            Voucher.objects.filter(
                company=company,
                voucher_type='RECEIPT',
                status='POSTED',
                voucher_date__gte=start_d,
                voucher_date__lte=end_d,
                narration__icontains='cash',
            ).aggregate(total=Sum('total_amount'))['total']
            or Decimal('0.00')
        )

        cash_pct = (cash_receipts / receipts_total * Decimal('100')) if receipts_total > 0 else Decimal('0.00')
        digital_95_plus = cash_pct <= Decimal('5.00')

        one_crore = Decimal('10000000.00')
        ten_crore = Decimal('100000000.00')

        if is_presumptive_44ad:
            determination = 'NEEDS_REVIEW'
            reason = 'Presumptive taxation (44AD/44ADA) flagged; CA must verify declared profit % and prior-year opt-out lock-in.'
        elif sales_total > ten_crore:
            determination = 'APPLICABLE'
            reason = f'Turnover (₹{sales_total}) exceeds ₹10 Cr threshold.'
        elif sales_total > one_crore and not digital_95_plus:
            determination = 'APPLICABLE'
            reason = f'Turnover (₹{sales_total}) exceeds ₹1 Cr and cash receipts ({cash_pct:.2f}%) exceed 5%.'
        elif sales_total > one_crore and digital_95_plus:
            determination = 'NEEDS_REVIEW'
            reason = f'Turnover between ₹1 Cr and ₹10 Cr with <=5% cash receipts ({cash_pct:.2f}%); CA must verify cash payments <=5% as well.'
        else:
            determination = 'NOT_APPLICABLE'
            reason = f'Turnover (₹{sales_total}) is within ₹1 Cr threshold (subject to CA verification of other clauses).'

        return {
            'financial_year': financial_year,
            'applicable_form': 'FORM_26' if fy_start_year >= 2026 else 'FORM_3CD',
            'turnover': str(sales_total),
            'receipts_total': str(receipts_total),
            'cash_receipt_pct': f'{cash_pct:.2f}',
            'digital_95_plus_receipts': digital_95_plus,
            'is_presumptive_44ad': is_presumptive_44ad,
            'determination': determination,
            'reasoning': reason,
            'requires_ca_review': True,
        }

    @classmethod
    @transaction.atomic
    def generate_obligations_for_engagement(
        cls,
        engagement: CAClientEngagement,
        *,
        financial_year: str = '2026-27',
        tax_year: str = '2026-27',
        period_month: str = '2026-04',
    ) -> List[ComplianceObligation]:
        if not engagement.company:
            return []

        versions = {rv.rule.rule_code: rv for rv in ComplianceRuleRegistryService.sync_default_rules()}
        fy_start_year = int(financial_year.split('-')[0])
        created_or_updated = []

        # 1. GST obligations only if company has GSTIN & scope permits GST
        if engagement.company.gstin and engagement.scope.can_view_gst:
            gst_cfg = CompanyGSTConfig.objects.filter(company=engagement.company).first()
            is_qrmp = getattr(gst_cfg, 'filing_frequency', 'MONTHLY') == 'QUARTERLY'
            yr, mo = [int(x) for x in period_month.split('-')]
            next_yr, next_mo = (yr + 1, 1) if mo == 12 else (yr, mo + 1)

            for code, day in (('GSTR1_MONTHLY', 13 if is_qrmp else 11), ('GSTR3B_MONTHLY', 22 if is_qrmp else 20)):
                rv = versions[code]
                due = date(next_yr, next_mo, day)
                ob, _ = ComplianceObligation.objects.get_or_create(
                    engagement=engagement,
                    compliance_code=code,
                    gstin=engagement.company.gstin,
                    reporting_period=period_month,
                    defaults={
                        'company': engagement.company,
                        'rule_version': rv,
                        'title': rv.rule.title,
                        'financial_year': financial_year,
                        'tax_year': tax_year,
                        'applicability': 'APPLICABLE',
                        'applicability_reasoning': {'frequency': 'QUARTERLY' if is_qrmp else 'MONTHLY'},
                        'original_due_date': due,
                        'current_effective_due_date': due,
                        'official_source': rv.official_source,
                    },
                )
                created_or_updated.append(ob)

        # 2. Tax Audit obligation: Form 26 for 2026-27+, Legacy 3CD for <2026-27
        audit_code = 'FORM_26_TAX_AUDIT' if fy_start_year >= 2026 else 'LEGACY_3CD_TAX_AUDIT'
        rv_audit = versions[audit_code]
        eval_result = cls.evaluate_tax_audit_applicability(engagement.company, financial_year=financial_year)
        audit_due = date(fy_start_year + 1, 9, 30)
        ob_audit, _ = ComplianceObligation.objects.get_or_create(
            engagement=engagement,
            compliance_code=audit_code,
            gstin='',
            reporting_period=f'FY-{financial_year}',
            defaults={
                'company': engagement.company,
                'rule_version': rv_audit,
                'title': rv_audit.rule.title,
                'financial_year': financial_year,
                'tax_year': tax_year,
                'applicability': eval_result['determination'],
                'applicability_reasoning': eval_result,
                'original_due_date': audit_due,
                'current_effective_due_date': audit_due,
                'official_source': rv_audit.official_source,
            },
        )
        created_or_updated.append(ob_audit)

        # 3. Annual ITR obligation
        rv_itr = versions['ITR_ANNUAL']
        itr_due = date(fy_start_year + 1, 10, 31)
        ob_itr, _ = ComplianceObligation.objects.get_or_create(
            engagement=engagement,
            compliance_code='ITR_ANNUAL',
            gstin='',
            reporting_period=f'TY-{tax_year}',
            defaults={
                'company': engagement.company,
                'rule_version': rv_itr,
                'title': rv_itr.rule.title,
                'financial_year': financial_year,
                'tax_year': tax_year,
                'applicability': 'APPLICABLE',
                'original_due_date': itr_due,
                'current_effective_due_date': itr_due,
                'official_source': rv_itr.official_source,
            },
        )
        created_or_updated.append(ob_itr)

        return created_or_updated

    @staticmethod
    @transaction.atomic
    def apply_deadline_extension(
        obligation: ComplianceObligation,
        *,
        new_due_date: date,
        notification_reference: str,
        official_source: str,
        actor,
    ) -> ComplianceDeadlineExtension:
        prev = obligation.current_effective_due_date or obligation.original_due_date
        ext = ComplianceDeadlineExtension.objects.create(
            obligation=obligation,
            previous_due_date=prev,
            new_effective_due_date=new_due_date,
            notification_reference=notification_reference,
            official_source=official_source,
            publication_date=timezone.localdate(),
            effective_date=timezone.localdate(),
            recorded_by=actor,
        )
        # Never overwrite original_due_date; only update current_effective_due_date
        obligation.current_effective_due_date = new_due_date
        obligation.save(update_fields=['current_effective_due_date', 'updated_at'])
        return ext
