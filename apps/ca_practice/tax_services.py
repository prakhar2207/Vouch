from datetime import date
from decimal import Decimal
from typing import Any, Dict, List

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Sum

from apps.accounts.permissions import user_has_company_roles
from apps.accounting.models import Voucher
from apps.ca_practice.engagement_models import CAEngagementAuditLog
from apps.ca_practice.engagement_services import CADelegatedAccessService, CADelegatedContext
from apps.ca_practice.tax_models import (
    FilingSubmissionRecord,
    TaxAdjustment,
    TaxApproval,
    TaxWorkspace,
    TaxWorkpaper,
    TaxpayerActionRecord,
)


FORM_26_PARTS_METADATA = {
    'part_a': 'General Information & Taxpayer Identification (Sec 63 / Rule 47)',
    'part_b': 'Books of Account, Accounting Method & Financial Disclosures',
    'part_c': 'Statutory Allowances, Disallowances, Deductions & Tax Compliance',
    'part_d': 'CA Certification, Qualifications & UDIN Particulars',
    'schema_notice': 'Structured per Income-tax Act, 2025 Sec 63 & Rules, 2026 Rule 47; official ITD JSON utility schema verification pending.',
}


class CARestrictedTaxAccessService:
    """
    12-step strict authorization barrier for CA-only restricted tax workspaces.
    Never permits business owners, ordinary accountants, unverified CAs, unassigned CAs,
    or platform superusers without a verified CA engagement.
    """

    SIGNING_REQUIRED_FORMS = {'FORM_26', 'FORM_3CA_3CD', 'FORM_3CB_3CD'}

    @classmethod
    def resolve_tax_context(
        cls,
        user,
        engagement_id,
        *,
        tax_year: str = None,
        require_signing_eligibility: bool = False,
        ip_address: str = None,
    ) -> CADelegatedContext:
        ctx = CADelegatedAccessService.resolve_context(
            user,
            engagement_id,
            required_module='ACCOUNTING',
            required_action='READ',
            ip_address=ip_address,
        )
        if require_signing_eligibility and ctx.ca_profile.cop_status != 'ACTIVE':
            raise PermissionDenied(
                "An active Certificate of Practice (CoP) is required to sign or finalize statutory audit reports."
            )
        return ctx


class TaxFormVersioningService:
    """Selects Form 26 (Tax Year 2026-27+) vs Legacy Forms 3CA/3CB/3CD (historical periods)."""

    @staticmethod
    def resolve_form_for_period(tax_year: str, requested_form: str = None) -> Dict[str, str]:
        start_yr = int(tax_year.split('-')[0])
        if requested_form in ('ITR', 'TDS_24Q', 'TDS_26Q', 'TDS_27Q', 'TCS_27EQ'):
            return {
                'form_code': requested_form,
                'legal_regime': 'ITA_2025' if start_yr >= 2026 else 'ITA_1961',
                'schema_version': '2026.1-PROVISIONAL' if start_yr >= 2026 else '1961.LEGACY',
            }
        if start_yr >= 2026:
            return {
                'form_code': 'FORM_26',
                'legal_regime': 'ITA_2025',
                'schema_version': '2026.1-PROVISIONAL',
            }
        return {
            'form_code': requested_form if requested_form in ('FORM_3CA_3CD', 'FORM_3CB_3CD') else 'FORM_3CD' if False else 'FORM_3CB_3CD',
            'legal_regime': 'ITA_1961',
            'schema_version': '1961.LEGACY',
        }


class AccountingToTaxMapperService:
    """Computes source-mapped accounting totals with provenance from authoritative SriLekh vouchers."""

    @staticmethod
    def compute_mappings(company, financial_year: str) -> Dict[str, Any]:
        start_yr = int(financial_year.split('-')[0])
        start_d = date(start_yr, 4, 1)
        end_d = date(start_yr + 1, 3, 31)

        def _sum_vouchers(v_type: str) -> Decimal:
            return (
                Voucher.objects.filter(
                    company=company,
                    voucher_type=v_type,
                    status='POSTED',
                    voucher_date__gte=start_d,
                    voucher_date__lte=end_d,
                ).aggregate(total=Sum('total_amount'))['total']
                or Decimal('0.00')
            )

        sales = _sum_vouchers('SALES')
        purchases = _sum_vouchers('PURCHASE')
        payments = _sum_vouchers('PAYMENT')
        receipts = _sum_vouchers('RECEIPT')

        mappings: List[Dict[str, Any]] = [
            {
                'field_code': 'gross_turnover_sales',
                'label': 'Gross Turnover / Sales (Posted Sales Vouchers)',
                'source_model': 'accounting.Voucher',
                'period': financial_year,
                'calculated_amount': str(sales),
                'review_state': 'MAPPED_NEEDS_CA_REVIEW',
            },
            {
                'field_code': 'total_purchases',
                'label': 'Total Purchases (Posted Purchase Vouchers)',
                'source_model': 'accounting.Voucher',
                'period': financial_year,
                'calculated_amount': str(purchases),
                'review_state': 'MAPPED_NEEDS_CA_REVIEW',
            },
            {
                'field_code': 'total_payments',
                'label': 'Total Payments Outflow',
                'source_model': 'accounting.Voucher',
                'period': financial_year,
                'calculated_amount': str(payments),
                'review_state': 'MAPPED_NEEDS_CA_REVIEW',
            },
            {
                'field_code': 'total_receipts',
                'label': 'Total Receipts Inflow',
                'source_model': 'accounting.Voucher',
                'period': financial_year,
                'calculated_amount': str(receipts),
                'review_state': 'MAPPED_NEEDS_CA_REVIEW',
            },
        ]

        missing = []
        if not company.pan:
            missing.append('Company PAN is missing; required before finalization.')

        return {
            'mappings': mappings,
            'missing_disclosures': missing,
            'metadata': FORM_26_PARTS_METADATA,
        }


class TaxWorkspaceService:
    """Transactional lifecycle for CA-only tax workspaces, adjustments, sign-off, and taxpayer acceptance."""

    @staticmethod
    @transaction.atomic
    def get_or_create_workspace(ctx: CADelegatedContext, *, financial_year: str, tax_year: str, requested_form: str = None) -> TaxWorkspace:
        version_info = TaxFormVersioningService.resolve_form_for_period(tax_year, requested_form)
        ws, created = TaxWorkspace.objects.get_or_create(
            engagement=ctx.engagement,
            tax_year=tax_year,
            form_code=version_info['form_code'],
            defaults={
                'company': ctx.company,
                'financial_year': financial_year,
                'legal_regime': version_info['legal_regime'],
                'schema_version': version_info['schema_version'],
                'prepared_by': ctx.actor,
            },
        )
        if created:
            mapped = AccountingToTaxMapperService.compute_mappings(ctx.company, financial_year)
            TaxWorkpaper.objects.create(
                workspace=ws,
                version_number=1,
                schedule_data={'part_a': {'company_name': ctx.company.name, 'gstin': ctx.company.gstin}},
                source_mappings=mapped['mappings'],
                missing_disclosures=mapped['missing_disclosures'],
                created_by=ctx.actor,
            )
            FilingSubmissionRecord.objects.create(
                workspace=ws,
                submission_mode='LIVE_NOT_CONFIGURED',
                status='NOT_SUBMITTED',
                notes='Electronic portal submission is not configured in this environment.',
            )
        return ws

    @staticmethod
    @transaction.atomic
    def save_workpaper_version(ctx: CADelegatedContext, workspace: TaxWorkspace, *, schedule_data: dict, ca_overrides: dict = None) -> TaxWorkpaper:
        if workspace.status in ('CA_FINALIZED', 'TAXPAYER_ACCEPTED', 'FILED_CONFIRMED'):
            raise ValidationError(f"Cannot edit workpaper in finalized status '{workspace.status}'.")
        next_ver = workspace.current_version + 1
        mapped = AccountingToTaxMapperService.compute_mappings(ctx.company, workspace.financial_year)
        wp = TaxWorkpaper.objects.create(
            workspace=workspace,
            version_number=next_ver,
            schedule_data=schedule_data,
            source_mappings=mapped['mappings'],
            ca_overrides=ca_overrides or {},
            missing_disclosures=mapped['missing_disclosures'],
            created_by=ctx.actor,
        )
        workspace.current_version = next_ver
        workspace.status = 'PREPARED'
        workspace.prepared_by = ctx.actor
        workspace.save(update_fields=['current_version', 'status', 'prepared_by', 'updated_at'])
        return wp

    @staticmethod
    @transaction.atomic
    def add_tax_adjustment(ctx: CADelegatedContext, workspace: TaxWorkspace, data: dict) -> TaxAdjustment:
        orig = Decimal(str(data.get('original_value', '0.00')))
        adj = Decimal(str(data.get('adjustment_amount', '0.00')))
        return TaxAdjustment.objects.create(
            workspace=workspace,
            clause_code=data.get('clause_code', 'GENERAL'),
            description=data.get('description', ''),
            original_value=orig,
            adjustment_amount=adj,
            adjusted_value=orig + adj,
            legal_basis=data.get('legal_basis', ''),
            reason=data.get('reason', ''),
            author=ctx.actor,
        )

    @staticmethod
    @transaction.atomic
    def finalize_and_sign(ctx: CADelegatedContext, workspace: TaxWorkspace, *, udin: str = '', notes: str = '') -> TaxWorkspace:
        if workspace.form_code in CARestrictedTaxAccessService.SIGNING_REQUIRED_FORMS and ctx.ca_profile.cop_status != 'ACTIVE':
            raise PermissionDenied("Active CoP is required to sign and finalize Form 26 / Form 3CD.")

        latest_wp = workspace.workpapers.first()
        if latest_wp and latest_wp.missing_disclosures:
            raise ValidationError(f"Cannot finalize with missing required disclosures: {latest_wp.missing_disclosures}")

        TaxApproval.objects.create(
            workspace=workspace,
            signed_by=ctx.actor,
            icai_membership_number=ctx.ca_profile.icai_membership_number,
            cop_number=ctx.ca_profile.cop_number,
            firm_registration_number=ctx.practice.firm_registration_number,
            udin=udin,
            udin_status='RECORDED_UNVERIFIED' if udin else 'PENDING_UDIN',
            notes=notes,
        )
        workspace.status = 'AWAITING_TAXPAYER_ACTION'
        workspace.reviewed_by = ctx.actor
        workspace.save(update_fields=['status', 'reviewed_by', 'updated_at'])

        CAEngagementAuditLog.objects.create(
            actor=ctx.actor,
            actor_type='CA',
            practice=ctx.practice,
            company=ctx.company,
            engagement=ctx.engagement,
            action='TAX_REPORT_FINALIZED',
            scope_summary={'form_code': workspace.form_code, 'tax_year': workspace.tax_year},
        )
        return workspace

    @staticmethod
    @transaction.atomic
    def record_taxpayer_action(owner_user, workspace_id, *, decision: str, comment: str = '') -> TaxWorkspace:
        workspace = TaxWorkspace.objects.select_for_update().select_related('company', 'engagement', 'engagement__practice').get(id=workspace_id)
        if not user_has_company_roles(owner_user, workspace.company, ['OWNER', 'ADMIN']):
            raise PermissionDenied("Only an authorized Company Owner or Admin can record taxpayer acceptance.")
        if workspace.status != 'AWAITING_TAXPAYER_ACTION':
            raise ValidationError(f"Workspace is not awaiting taxpayer action (status: {workspace.status}).")
        if decision not in ('ACCEPTED', 'REJECTED'):
            raise ValidationError("Decision must be ACCEPTED or REJECTED.")

        TaxpayerActionRecord.objects.create(
            workspace=workspace,
            acted_by=owner_user,
            decision=decision,
            declaration_text='Taxpayer statutory review recorded without modifying CA workpapers.',
            comment=comment,
        )
        workspace.status = 'TAXPAYER_ACCEPTED' if decision == 'ACCEPTED' else 'REQUIRES_CORRECTION'
        workspace.save(update_fields=['status', 'updated_at'])
        return workspace
