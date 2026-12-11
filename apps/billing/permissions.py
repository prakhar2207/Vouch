from rest_framework.permissions import BasePermission
from rest_framework.exceptions import PermissionDenied
from apps.accounts.permissions import get_authorized_company
from apps.billing.services.entitlement_service import EntitlementService


class RequiresFeature:
    """
    Decorator / Validator for enforcing plan feature entitlements at the API view layer.
    """

    @classmethod
    def enforce(cls, request, company, feature_key: str, feature_title: str, required_tier: str):
        is_allowed = EntitlementService.check_feature_access(company.id, feature_key)
        if not is_allowed:
            raise PermissionDenied({
                "success": False,
                "error": f"{feature_title} requires an active paid plan or 7-day free trial. Start your free trial or upgrade to {required_tier} at /pricing.",
                "upgrade_required": True,
                "feature": feature_key,
                "required_tier": required_tier,
                "upgrade_url": "/pricing"
            })


def require_feature(feature_key: str, feature_title: str, required_tier: str = "Starter"):
    """
    DRF permission class factory that enforces a billing feature entitlement for the request's company.
    Allows access only when the company has an active paid subscription or active Autopay free trial.
    """
    class _FeatureEntitlementPermission(BasePermission):
        def has_permission(self, request, view):
            if not request.user or not request.user.is_authenticated:
                return False
            company_id = (
                view.kwargs.get("company_id")
                or request.headers.get("X-Company-ID")
                or request.query_params.get("company_id")
                or (request.data.get("company_id") if isinstance(getattr(request, "data", None), dict) else None)
            )
            company = get_authorized_company(request, company_id=company_id) if company_id else get_authorized_company(request)
            RequiresFeature.enforce(request, company, feature_key, feature_title, required_tier)
            return True

    _FeatureEntitlementPermission.__name__ = f"RequireFeature_{feature_key}"
    return _FeatureEntitlementPermission
