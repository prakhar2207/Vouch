import { offlineDb, SyncedProduct } from "../db/offlineDb";
import axios from "axios";
import api, { API_BASE_URL } from "@/utils/api";
import { getAuthEpoch, isAuthenticated } from "@/utils/auth";

export interface ProductQueryOptions {
  search?: string;
  lowStockOnly?: boolean;
  forceRefresh?: boolean;
}

const EMPTY_FETCH_COOLDOWN_MS = 30_000;

export class ProductsRepository {
  private inflightFetches = new Map<string, Promise<SyncedProduct[]>>();
  private lastFetchedAt = new Map<string, number>();

  /**
   * Reads products locally from IndexedDB.
   * Falls back to server only when local catalog is empty (respecting cooldown)
   * or forceRefresh is requested, deduplicating concurrent requests.
   */
  async getProducts(companyId: string, options: ProductQueryOptions = {}): Promise<{ data: SyncedProduct[]; isLocal: boolean }> {
    if (!companyId) return { data: [], isLocal: true };

    let products = await offlineDb.syncedProducts
      .where("companyId")
      .equals(companyId)
      .toArray();

    const lastFetch = this.lastFetchedAt.get(companyId) || 0;
    const withinCooldown = Date.now() - lastFetch < EMPTY_FETCH_COOLDOWN_MS;
    const shouldFetch = options.forceRefresh || (products.length === 0 && !withinCooldown);

    // Fallback if local product catalog is unpopulated or refresh is requested
    if (shouldFetch) {
      try {
        if (isAuthenticated()) {
          let inflight = this.inflightFetches.get(companyId);
          if (!inflight) {
            const epochAtStart = getAuthEpoch();
            inflight = api
              .get(`/api/v1/inventory/products/${companyId}/`, { headers: { "X-Company-ID": companyId }, timeout: 8000 })
              .then(async (res) => {
                if (getAuthEpoch() !== epochAtStart || !isAuthenticated()) {
                  return [];
                }
                this.lastFetchedAt.set(companyId, Date.now());
                const raw = res.data?.data || (Array.isArray(res.data) ? res.data : []);
                if (raw.length > 0) {
                  const toPut: SyncedProduct[] = raw.map((p: any) => ({
                    id: String(p.id),
                    companyId,
                    name: p.name,
                    brand: p.brand || "",
                    sku: p.sku || "",
                    hsnCode: p.hsn_code || "",
                    unit: p.unit || "PCS",
                    purchasePrice: Number(p.purchase_price) || 0,
                    salesPrice: Number(p.selling_price || p.sales_price) || 0,
                    gstRate: Number(p.gst_rate) || 0,
                    currentStock: Number(p.stock_quantity || p.current_stock) || 0,
                    reorderLevel: Number(p.reorder_level) || 0,
                    serverUpdatedAt: Date.now(),
                  }));
                  await offlineDb.syncedProducts.bulkPut(toPut);
                  return toPut;
                }
                return [];
              })
              .finally(() => {
                this.inflightFetches.delete(companyId);
              });
            this.inflightFetches.set(companyId, inflight);
          }
          const fetched = await inflight;
          if (fetched.length > 0) {
            products = fetched;
          }
        }
      } catch (err) {
        console.warn("[ProductsRepo] Fallback fetch failed:", err);
      }
    }

    let filtered = products;
    if (options.lowStockOnly) {
      filtered = filtered.filter(
        (p) => p.currentStock > 0 && p.currentStock <= (p.reorderLevel > 0 ? p.reorderLevel : 5)
      );
    }
    if (options.search) {
      const q = options.search.trim().toLowerCase();
      filtered = filtered.filter(
        (p) =>
          p.name.toLowerCase().includes(q) ||
          (p.sku && p.sku.toLowerCase().includes(q)) ||
          (p.hsnCode && p.hsnCode.toLowerCase().includes(q))
      );
    }

    if (process.env.NODE_ENV === "development") {
      console.log(`[LOCAL] products query (count=${filtered.length})`);
    }

    return { data: filtered, isLocal: true };
  }

  async getProductById(id: string): Promise<SyncedProduct | undefined> {
    return offlineDb.syncedProducts.get(id);
  }

  async saveProducts(companyId: string, products: SyncedProduct[]): Promise<void> {
    if (!products || products.length === 0) return;
    await offlineDb.syncedProducts.bulkPut(products);
  }
}

export const productsRepository = new ProductsRepository();
