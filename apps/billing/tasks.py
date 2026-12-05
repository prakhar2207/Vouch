import logging
from celery import shared_task
from apps.billing.services.subscription_service import SubscriptionService

logger = logging.getLogger(__name__)


@shared_task(name="apps.billing.tasks.reconcile_open_subscriptions_task", ignore_result=True)
def reconcile_open_subscriptions_task():
    """
    Periodic reconciliation job detecting missing, delayed, or inconsistent Razorpay
    subscription webhook updates without creating duplicate charges.
    """
    result = SubscriptionService.reconcile_open_subscriptions()
    logger.info(f"Razorpay subscription reconciliation sweep complete: {result}")
    return result
