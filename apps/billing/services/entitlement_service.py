import logging
from datetime import timedelta
from typing import Dict, Any, Tuple, Optional
from django.utils import timezone
from django.db import transaction
from django.db.models import F
from apps.billing.models import SubscriptionPlan, Subscription, DailyUsageTracker
from apps.billing.constants import APPROVED_PLANS, DEFAULT_BASELINE_ENTITLEMENTS

logger = logging.getLogger(__name__)


class EntitlementService:
    """
    Centralized Feature Entitlement Engine.
    SriLekh's plans control backend functionality, API access, and operational limits.
    """

    @classmethod
    def sync_default_plans(cls) -> int:
        """
        Idempotently synchronizes the approved pricing & feature matrix into the database.
        """
        created_or_updated = 0
        for plan_data in APPROVED_PLANS:
            plan, created = SubscriptionPlan.objects.update_or_create(
                id=plan_data["id"],
                defaults={
                    "name": plan_data["name"],
                    "tagline": plan_data["tagline"],
                    "description": plan_data["description"],
                    "target_persona": plan_data["target_persona"],
                    "billing_interval": plan_data["billing_interval"],
                    "base_amount_paise": plan_data["base_amount_paise"],
                    "tax_rate": plan_data["tax_rate"],
                    "tax_amount_paise": plan_data["tax_amount_paise"],
                    "total_amount_paise": plan_data["total_amount_paise"],
                    "currency": plan_data["currency"],
                    "tier_order": plan_data["tier_order"],
                    "features": plan_data["features"],
                    "limits": plan_data["limits"],
                    "is_active": True,
                }
            )
            created_or_updated += 1
        return created_or_updated

    @classmethod
    def get_company_subscription(cls, company_id) -> Optional[Subscription]:
        """
        Retrieves the primary active subscription for the given company.
        Cancelled subscriptions retain prepaid access until current_period_end unless ended_at has passed.
        """
        if not company_id:
            return None
        now = timezone.now()
        from django.db.models import Q
        return Subscription.objects.filter(
            company_id=company_id,
            status__in=('active', 'cancelled'),
            current_period_end__gte=now
        ).filter(
            Q(ended_at__isnull=True) | Q(ended_at__gte=now)
        ).select_related('plan').first()

    @classmethod
    def get_company_entitlements(cls, company_id) -> Dict[str, Any]:
        """
        Authoritative calculation of company entitlements, features, and limits.
        Falls back to baseline free tier if no active subscription exists.
        """
        sub = cls.get_company_subscription(company_id)
        if sub and sub.plan:
            plan = sub.plan
            features = dict(plan.features)
            limits = dict(plan.limits)

            # Support subscription-level overrides via metadata (e.g. enterprise promotions or internal quotas)
            if isinstance(sub.metadata, dict):
                custom_feats = sub.metadata.get("features")
                if isinstance(custom_feats, dict):
                    features.update(custom_feats)
                custom_lims = sub.metadata.get("limits")
                if isinstance(custom_lims, dict):
                    limits.update(custom_lims)

            return {
                "has_active_subscription": True,
                "subscription_id": str(sub.id),
                "plan_id": plan.id,
                "plan_name": plan.name,
                "billing_interval": sub.billing_interval,
                "status": sub.status,
                "current_period_start": sub.current_period_start.isoformat(),
                "current_period_end": sub.current_period_end.isoformat(),
                "next_billing_at": sub.next_billing_at.isoformat() if sub.next_billing_at else None,
                "features": features,
                "limits": limits,
            }

        # Baseline fallback
        baseline = dict(DEFAULT_BASELINE_ENTITLEMENTS)
        baseline["has_active_subscription"] = False
        baseline["subscription_id"] = None
        baseline["current_period_start"] = None
        baseline["current_period_end"] = None
        baseline["next_billing_at"] = None
        return baseline

    @classmethod
    def check_feature_access(cls, company_id, feature_key: str) -> bool:
        """
        Checks whether the specified feature is unlocked for the company.
        """
        entitlements = cls.get_company_entitlements(company_id)
        features = entitlements.get("features", {})
        return bool(features.get(feature_key, False))

    @classmethod
    def check_and_increment_usage(
        cls,
        company_id,
        metric: str,
        limit_key: str
    ) -> Tuple[bool, int, int]:
        """
        Checks daily usage against the active plan limit.
        If within limit, increments atomically in the database and returns (True, new_count, max_limit).
        If limit is reached, returns (False, current_count, max_limit) without incrementing.
        """
        entitlements = cls.get_company_entitlements(company_id)
        limits = entitlements.get("limits", {})
        max_limit = limits.get(limit_key, 0)

        # 0 means disabled or no quota
        if max_limit <= 0:
            return False, 0, 0

        today = timezone.localdate()

        with transaction.atomic():
            tracker, created = DailyUsageTracker.objects.select_for_update().get_or_create(
                company_id=company_id,
                metric=metric,
                date=today,
                defaults={"count": 0}
            )

            if tracker.count >= max_limit:
                logger.warning(
                    f"Plan limit exceeded for company={company_id}, metric={metric}: "
                    f"{tracker.count}/{max_limit} on {today}"
                )
                return False, tracker.count, max_limit

            tracker.count += 1
            tracker.save(update_fields=["count"])
            return True, tracker.count, max_limit

    @classmethod
    def get_daily_usage(cls, company_id, metric: str) -> int:
        """
        Gets current usage count for today.
        """
        today = timezone.localdate()
        tracker = DailyUsageTracker.objects.filter(
            company_id=company_id,
            metric=metric,
            date=today
        ).first()
        return tracker.count if tracker else 0

    @classmethod
    def reset_company_usage(cls, company_id, metric: Optional[str] = None) -> int:
        """
        Resets daily usage trackers for the company, immediately unblocking rate-limited actions.
        """
        qs = DailyUsageTracker.objects.filter(company_id=company_id)
        if metric:
            qs = qs.filter(metric=metric)
        deleted_count, _ = qs.delete()
        return deleted_count

    @classmethod
    def grant_enterprise_subscription(
        cls,
        company_id,
        user_id=None,
        days: int = 3650,
        custom_limits: Optional[Dict[str, int]] = None,
        custom_features: Optional[Dict[str, bool]] = None,
        notes: str = "Enterprise access grant"
    ) -> Subscription:
        """
        Grants or upgrades a company to the Enterprise tier with long-term validity
        and elevated operational quotas.
        """
        cls.sync_default_plans()

        enterprise_plan = SubscriptionPlan.objects.get(id="enterprise")
        now = timezone.now()
        period_end = now + timedelta(days=days)

        merged_limits = dict(enterprise_plan.limits)
        # Default generous quotas for administrative grants
        merged_limits.update({
            "ocr_fast_daily": 1000,
            "ocr_deep_daily": 200,
        })
        if custom_limits:
            merged_limits.update(custom_limits)

        metadata = {
            "granted_by": "system_admin",
            "notes": notes,
            "limits": merged_limits,
        }
        if custom_features:
            metadata["features"] = custom_features

        with transaction.atomic():
            sub = Subscription.objects.filter(company_id=company_id).first()
            if sub:
                sub.plan = enterprise_plan
                sub.status = "active"
                sub.billing_interval = "annual"
                sub.current_period_start = now
                sub.current_period_end = period_end
                sub.cancelled_at = None
                sub.ended_at = None
                if user_id:
                    sub.user_id = user_id
                sub.metadata = metadata
                sub.save()
            else:
                sub = Subscription.objects.create(
                    company_id=company_id,
                    user_id=user_id,
                    plan=enterprise_plan,
                    billing_interval="annual",
                    status="active",
                    current_period_start=now,
                    current_period_end=period_end,
                    metadata=metadata
                )

            # Reset usage trackers so company is unblocked immediately
            cls.reset_company_usage(company_id)

        logger.info(f"Granted Enterprise subscription to company={company_id} until {period_end.isoformat()}")
        return sub

