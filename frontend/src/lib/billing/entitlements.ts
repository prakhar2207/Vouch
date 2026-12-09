import api from "@/utils/api";

export type FeatureEntitlementMap = Record<string, boolean>;

const CACHE_TTL_MS = 60_000;
const featureCache = new Map<string, { features: FeatureEntitlementMap; expiresAt: number }>();
const inflightRequests = new Map<string, Promise<FeatureEntitlementMap>>();

/**
 * Fetch active subscription feature flags for a company with short-TTL caching
 * and in-flight deduplication so views avoid firing 403-gated API calls.
 */
export async function getCompanyFeatureEntitlements(
  companyId: string
): Promise<FeatureEntitlementMap> {
  if (!companyId) return {};

  const now = Date.now();
  const cached = featureCache.get(companyId);
  if (cached && cached.expiresAt > now) {
    return cached.features;
  }

  const existing = inflightRequests.get(companyId);
  if (existing) {
    return existing;
  }

  const request = api
    .get(`/api/v1/billing/subscription/?company_id=${companyId}`, {
      headers: { "X-Company-ID": companyId },
      timeout: 8000,
    })
    .then((res) => {
      const rawFeatures = res.data?.entitlements?.features;
      const features: FeatureEntitlementMap =
        rawFeatures && typeof rawFeatures === "object" ? rawFeatures : {};
      featureCache.set(companyId, {
        features,
        expiresAt: Date.now() + CACHE_TTL_MS,
      });
      return features;
    })
    .catch(() => ({}))
    .finally(() => {
      inflightRequests.delete(companyId);
    });

  inflightRequests.set(companyId, request);
  return request;
}
