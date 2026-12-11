"use client";

import { useState, useEffect } from "react";
import api from "@/utils/api";
import { useCompany } from "@/context/CompanyContext";

export interface BillingEntitlements {
  plan_id: string;
  plan_name: string;
  status: string;
  access_state: string;
  has_active_subscription: boolean;
  has_paid_access: boolean;
  in_trial: boolean;
  in_grace: boolean;
  trial_end_at: string | null;
  features: Record<string, boolean>;
  limits: Record<string, number>;
}

export function useBillingEntitlements() {
  const { activeCompany } = useCompany();
  const [loading, setLoading] = useState(true);
  const [entitlements, setEntitlements] = useState<BillingEntitlements | null>(null);
  const [trialEligible, setTrialEligible] = useState<boolean>(false);

  useEffect(() => {
    let active = true;
    const companyId = activeCompany?.id;
    if (!companyId) {
      setLoading(false);
      return;
    }

    setLoading(true);
    api
      .get(`/api/v1/billing/subscription/?company_id=${companyId}`)
      .then((res) => {
        if (!active) return;
        if (res.data?.entitlements) {
          setEntitlements(res.data.entitlements);
        }
        if (typeof res.data?.trial_eligible === "boolean") {
          setTrialEligible(res.data.trial_eligible);
        }
      })
      .catch(() => {
        // Offline or unauthenticated fallback: leave null so offline manual accounting still works
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [activeCompany?.id]);

  return { loading, entitlements, trialEligible };
}
