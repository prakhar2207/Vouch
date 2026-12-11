"""
Official SriLekh Subscription Plans and Tier-Wise Feature Matrix
Single Source of Truth derived directly from docs/vouch_tier_feature_matrix.md
All amounts are in integer paise (1 INR = 100 paise).
Tax Baseline: Base Annual Subscription (+ 18% GST).
"""

from decimal import Decimal

TIER_FEATURES = {
    "starter": {
        "b2b_edi_network": True,
        "sales_invoicing": True,
        "double_entry_accounting": True,
        "gst_compliance": True,
        "inventory_management": True,
        "banking_reconciliation": True,
        "offline_pwa": True,
        "audit_trail": True,
        "bi_sales_timeline": False,
        "bi_monthly_trajectory": False,
        "bi_brand_mix": False,
        "bi_sales_forecast": False,
        "bi_rfm_segmentation": False,
        "bi_inventory_turnover": False,
        "bi_pareto_matrix": False,
        "bi_churn_radar": False,
        "bi_cash_cycle": False,
    },
    "growth": {
        "b2b_edi_network": True,
        "sales_invoicing": True,
        "double_entry_accounting": True,
        "gst_compliance": True,
        "inventory_management": True,
        "banking_reconciliation": True,
        "offline_pwa": True,
        "audit_trail": True,
        "bi_sales_timeline": True,
        "bi_monthly_trajectory": True,
        "bi_brand_mix": True,
        "bi_sales_forecast": False,
        "bi_rfm_segmentation": False,
        "bi_inventory_turnover": False,
        "bi_pareto_matrix": False,
        "bi_churn_radar": False,
        "bi_cash_cycle": False,
    },
    "pro_ai": {
        "b2b_edi_network": True,
        "sales_invoicing": True,
        "double_entry_accounting": True,
        "gst_compliance": True,
        "inventory_management": True,
        "banking_reconciliation": True,
        "offline_pwa": True,
        "audit_trail": True,
        "bi_sales_timeline": True,
        "bi_monthly_trajectory": True,
        "bi_brand_mix": True,
        "bi_sales_forecast": True,
        "bi_rfm_segmentation": True,
        "bi_inventory_turnover": True,
        "bi_pareto_matrix": False,
        "bi_churn_radar": False,
        "bi_cash_cycle": False,
    },
    "enterprise": {
        "b2b_edi_network": True,
        "sales_invoicing": True,
        "double_entry_accounting": True,
        "gst_compliance": True,
        "inventory_management": True,
        "banking_reconciliation": True,
        "offline_pwa": True,
        "audit_trail": True,
        "bi_sales_timeline": True,
        "bi_monthly_trajectory": True,
        "bi_brand_mix": True,
        "bi_sales_forecast": True,
        "bi_rfm_segmentation": True,
        "bi_inventory_turnover": True,
        "bi_pareto_matrix": True,
        "bi_churn_radar": True,
        "bi_cash_cycle": True,
    },
}

TIER_LIMITS = {
    "starter": {"ocr_fast_daily": 5, "ocr_deep_daily": 1},
    "growth": {"ocr_fast_daily": 15, "ocr_deep_daily": 3},
    "pro_ai": {"ocr_fast_daily": 35, "ocr_deep_daily": 6},
    "enterprise": {"ocr_fast_daily": 100, "ocr_deep_daily": 20},
}


DEFAULT_FREE_TRIAL_DAYS = 7


def _build_plan(
    *,
    plan_id: str,
    plan_code: str,
    name: str,
    tagline: str,
    description: str,
    target_persona: str,
    billing_interval: str,
    billing_period: str,
    billing_interval_count: int,
    default_total_count: int,
    base_amount_paise: int,
    tax_amount_paise: int,
    total_amount_paise: int,
    tier_order: int,
    trial_days: int = DEFAULT_FREE_TRIAL_DAYS,
):
    return {
        "id": plan_id,
        "plan_code": plan_code,
        "name": name,
        "tagline": tagline,
        "description": description,
        "target_persona": target_persona,
        "billing_interval": billing_interval,
        "billing_period": billing_period,
        "billing_interval_count": billing_interval_count,
        "default_total_count": default_total_count,
        "trial_days": trial_days,
        "base_amount_paise": base_amount_paise,
        "tax_rate": Decimal("18.00"),
        "tax_amount_paise": tax_amount_paise,
        "total_amount_paise": total_amount_paise,
        "currency": "INR",
        "tier_order": tier_order,
        "features": TIER_FEATURES[plan_code],
        "limits": TIER_LIMITS[plan_code],
    }


APPROVED_PLANS = [
    # Annual Plans (original IDs preserved for backward compatibility)
    _build_plan(
        plan_id="starter",
        plan_code="starter",
        name="Starter",
        tagline="Micro-Retail / Dukaan",
        description="Essential double-entry accounting, GST invoicing, B2B network, and daily OCR automation for micro-retailers.",
        target_persona="Micro-Retail / Dukaan",
        billing_interval="annual",
        billing_period="yearly",
        billing_interval_count=1,
        default_total_count=10,
        base_amount_paise=59900,   # ₹599
        tax_amount_paise=10782,    # ₹107.82
        total_amount_paise=70682,  # ₹706.82
        tier_order=1,
    ),
    _build_plan(
        plan_id="growth",
        plan_code="growth",
        name="Growth",
        tagline="Small Retail & Traders",
        description="Comprehensive accounting plus Business Analytics, 7-day sales trends, brand contribution mix, and higher OCR capacity.",
        target_persona="Small Retail & Traders",
        billing_interval="annual",
        billing_period="yearly",
        billing_interval_count=1,
        default_total_count=10,
        base_amount_paise=149900,   # ₹1,499
        tax_amount_paise=26982,     # ₹269.82
        total_amount_paise=176882,  # ₹1,768.82
        tier_order=2,
    ),
    _build_plan(
        plan_id="pro_ai",
        plan_code="pro_ai",
        name="Pro AI",
        tagline="Wholesalers & Stockists",
        description="Predictive 30-day sales forecasting, RFM customer segmentation, inventory turnover analytics, and expanded OCR automation.",
        target_persona="Wholesalers & Stockists",
        billing_interval="annual",
        billing_period="yearly",
        billing_interval_count=1,
        default_total_count=10,
        base_amount_paise=259900,   # ₹2,599
        tax_amount_paise=46782,     # ₹467.82
        total_amount_paise=306682,  # ₹3,066.82
        tier_order=3,
    ),
    _build_plan(
        plan_id="enterprise",
        plan_code="enterprise",
        name="Enterprise",
        tagline="Large Distributors",
        description="Full platform access with 80/20 Pareto Matrix, Churn Radar, Cash Conversion Cycle analytics, and high-volume OCR scanning.",
        target_persona="Large Distributors",
        billing_interval="annual",
        billing_period="yearly",
        billing_interval_count=1,
        default_total_count=10,
        base_amount_paise=399900,   # ₹3,999
        tax_amount_paise=71982,     # ₹719.82
        total_amount_paise=471882,  # ₹4,718.82
        tier_order=4,
    ),
    # Monthly Plans
    _build_plan(
        plan_id="starter_monthly",
        plan_code="starter",
        name="Starter",
        tagline="Micro-Retail / Dukaan",
        description="Essential double-entry accounting, GST invoicing, B2B network, and daily OCR automation for micro-retailers.",
        target_persona="Micro-Retail / Dukaan",
        billing_interval="monthly",
        billing_period="monthly",
        billing_interval_count=1,
        default_total_count=120,
        base_amount_paise=6900,    # ₹69
        tax_amount_paise=1242,     # ₹12.42
        total_amount_paise=8142,   # ₹81.42
        tier_order=11,
    ),
    _build_plan(
        plan_id="growth_monthly",
        plan_code="growth",
        name="Growth",
        tagline="Small Retail & Traders",
        description="Comprehensive accounting plus Business Analytics, 7-day sales trends, brand contribution mix, and higher OCR capacity.",
        target_persona="Small Retail & Traders",
        billing_interval="monthly",
        billing_period="monthly",
        billing_interval_count=1,
        default_total_count=120,
        base_amount_paise=16900,   # ₹169
        tax_amount_paise=3042,     # ₹30.42
        total_amount_paise=19942,  # ₹199.42
        tier_order=12,
    ),
    _build_plan(
        plan_id="pro_ai_monthly",
        plan_code="pro_ai",
        name="Pro AI",
        tagline="Wholesalers & Stockists",
        description="Predictive 30-day sales forecasting, RFM customer segmentation, inventory turnover analytics, and expanded OCR automation.",
        target_persona="Wholesalers & Stockists",
        billing_interval="monthly",
        billing_period="monthly",
        billing_interval_count=1,
        default_total_count=120,
        base_amount_paise=27900,   # ₹279
        tax_amount_paise=5022,     # ₹50.22
        total_amount_paise=32922,  # ₹329.22
        tier_order=13,
    ),
    _build_plan(
        plan_id="enterprise_monthly",
        plan_code="enterprise",
        name="Enterprise",
        tagline="Large Distributors",
        description="Full platform access with 80/20 Pareto Matrix, Churn Radar, Cash Conversion Cycle analytics, and high-volume OCR scanning.",
        target_persona="Large Distributors",
        billing_interval="monthly",
        billing_period="monthly",
        billing_interval_count=1,
        default_total_count=120,
        base_amount_paise=42900,   # ₹429
        tax_amount_paise=7722,     # ₹77.22
        total_amount_paise=50622,  # ₹506.22
        tier_order=14,
    ),
    # Quarterly Plans (period=monthly, interval=3)
    _build_plan(
        plan_id="starter_quarterly",
        plan_code="starter",
        name="Starter",
        tagline="Micro-Retail / Dukaan",
        description="Essential double-entry accounting, GST invoicing, B2B network, and daily OCR automation for micro-retailers.",
        target_persona="Micro-Retail / Dukaan",
        billing_interval="quarterly",
        billing_period="monthly",
        billing_interval_count=3,
        default_total_count=40,
        base_amount_paise=18900,   # ₹189
        tax_amount_paise=3402,     # ₹34.02
        total_amount_paise=22302,  # ₹223.02
        tier_order=21,
    ),
    _build_plan(
        plan_id="growth_quarterly",
        plan_code="growth",
        name="Growth",
        tagline="Small Retail & Traders",
        description="Comprehensive accounting plus Business Analytics, 7-day sales trends, brand contribution mix, and higher OCR capacity.",
        target_persona="Small Retail & Traders",
        billing_interval="quarterly",
        billing_period="monthly",
        billing_interval_count=3,
        default_total_count=40,
        base_amount_paise=44900,   # ₹449
        tax_amount_paise=8082,     # ₹80.82
        total_amount_paise=52982,  # ₹529.82
        tier_order=22,
    ),
    _build_plan(
        plan_id="pro_ai_quarterly",
        plan_code="pro_ai",
        name="Pro AI",
        tagline="Wholesalers & Stockists",
        description="Predictive 30-day sales forecasting, RFM customer segmentation, inventory turnover analytics, and expanded OCR automation.",
        target_persona="Wholesalers & Stockists",
        billing_interval="quarterly",
        billing_period="monthly",
        billing_interval_count=3,
        default_total_count=40,
        base_amount_paise=74900,   # ₹749
        tax_amount_paise=13482,    # ₹134.82
        total_amount_paise=88382,  # ₹883.82
        tier_order=23,
    ),
    _build_plan(
        plan_id="enterprise_quarterly",
        plan_code="enterprise",
        name="Enterprise",
        tagline="Large Distributors",
        description="Full platform access with 80/20 Pareto Matrix, Churn Radar, Cash Conversion Cycle analytics, and high-volume OCR scanning.",
        target_persona="Large Distributors",
        billing_interval="quarterly",
        billing_period="monthly",
        billing_interval_count=3,
        default_total_count=40,
        base_amount_paise=114900,  # ₹1,149
        tax_amount_paise=20682,    # ₹206.82
        total_amount_paise=135582, # ₹1,355.82
        tier_order=24,
    ),
]

# Baseline fallback entitlements for unsubscribed/free workspaces (Manual Accounting Only)
DEFAULT_BASELINE_ENTITLEMENTS = {
    "plan_id": "free_tier",
    "plan_name": "Free Starter Access",
    "status": "active",
    "features": {
        "b2b_edi_network": False,
        "sales_invoicing": True,
        "double_entry_accounting": True,
        "gst_compliance": False,
        "inventory_management": True,
        "banking_reconciliation": False,
        "offline_pwa": True,
        "audit_trail": True,
        "bi_sales_timeline": False,
        "bi_monthly_trajectory": False,
        "bi_brand_mix": False,
        "bi_sales_forecast": False,
        "bi_rfm_segmentation": False,
        "bi_inventory_turnover": False,
        "bi_pareto_matrix": False,
        "bi_churn_radar": False,
        "bi_cash_cycle": False,
    },
    "limits": {
        "ocr_fast_daily": 0,
        "ocr_deep_daily": 0,
    },
}
