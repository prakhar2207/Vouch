import { offlineDb, type ClientAccountingOperation, type OutboxItem, type InboxItem, type SyncedVoucher } from "../db/offlineDb";
import { ClientKeyManager } from "./clientKeyManager";
import { canonicalJsonStringify, computeCanonicalSha256, getCanonicalOperationDict } from "./canonicalJson";
import { buildCanonicalTransaction, hashCanonicalTransaction, type CanonicalTransactionEnvelope } from "./canonicalTransaction";
import { getAccessToken, getAuthEpoch, getUser, isAuthenticated } from "@/utils/auth";
import { apiFetch, API_BASE_URL, ensureValidSession } from "@/utils/api";

export interface VoucherMutationParams {
  companyId: string;
  voucherType: "SALES" | "PURCHASE" | "PAYMENT" | "RECEIPT" | "CONTRA" | "JOURNAL" | "CREDIT_NOTE" | "DEBIT_NOTE" | string;
  voucherDate: string;
  payload: any;
  transactionId?: string;
  sourceEntity?: { type?: string; value: string; name: string; state_code?: string };
  destinationEntity?: { type?: string; value: string; name: string; state_code?: string };
}

export class ClientOperationManager {
  private static syncChannel = (() => {
    const ch = typeof window !== "undefined" && "BroadcastChannel" in window
      ? new BroadcastChannel("vouch_local_sync")
      : null;
    (ch as unknown as { unref?: () => void } | null)?.unref?.();
    return ch;
  })();

  public static getReplicaId(): string {
    return ClientKeyManager.getReplicaId();
  }

  /**
   * Unified authoritative entry point for recording local voucher mutations offline.
   * Generates a Canonical Transaction, creates a signed AccountingOperation,
   * stores to IndexedDB operationLog, updates local projections (vouchers, products, ledgers),
   * and queues to Outbox for protocol CRDT merge.
   * 
   * Strict fail-closed: zero fallback to unsigned operations or fake signatures.
   */
  public static async recordLocalVoucherMutation(params: VoucherMutationParams): Promise<{
    localId: string;
    transactionId: string;
    operationId: string;
    status: string;
  }> {
    const replicaId = this.getReplicaId();
    const timestamp = Date.now();
    const localId = typeof crypto !== "undefined" && crypto.randomUUID
      ? crypto.randomUUID()
      : `cmd-${timestamp}-${Math.random().toString(36).substring(2, 9)}`;

    const transactionId = params.transactionId || `TX-${params.voucherType.toUpperCase()}-${localId.substring(0, 10).toUpperCase()}`;

    // 1. Determine causal parents from existing operations for this transaction
    const existingOps = await offlineDb.operationLog
      .where("transactionId")
      .equals(transactionId)
      .sortBy("logicalTimestamp");
    const parents = existingOps.length > 0 ? [existingOps[existingOps.length - 1].operationId] : [];
    const logicalTimestamp = existingOps.length > 0 ? existingOps[existingOps.length - 1].logicalTimestamp + 1 : 1;

    // 2. Map voucherType to protocol OperationType
    let operationType = "TRANSACTION_ISSUED";
    let operationClass = "CAUSAL";
    const vTypeUpper = params.voucherType.toUpperCase();
    if (vTypeUpper === "PURCHASE") {
      operationType = "PURCHASE_INVOICE_CREATED";
    } else if (vTypeUpper === "PAYMENT" || vTypeUpper === "RECEIPT") {
      operationType = "PAYMENT_ALLOCATED";
      operationClass = "COMMUTATIVE";
    } else if (vTypeUpper === "CREDIT_NOTE") {
      operationType = "CREDIT_NOTE_ISSUED";
      operationClass = "COMPENSATING";
    } else if (vTypeUpper === "DEBIT_NOTE") {
      operationType = "DEBIT_NOTE_ISSUED";
      operationClass = "COMPENSATING";
    } else if (vTypeUpper === "CONTRA") {
      operationType = "CONTRA_CREATED";
      operationClass = "COMMUTATIVE";
    } else if (vTypeUpper === "JOURNAL") {
      operationType = "JOURNAL_CREATED";
    }

    // 3. Build RFC 8785 Compliant Canonical Transaction Envelope
    const rawItems = params.payload.items || [];
    const canonicalTx = buildCanonicalTransaction({
      transaction_id: transactionId,
      transaction_type: params.voucherType,
      issued_at: params.voucherDate,
      source_entity: {
        type: params.sourceEntity?.type || "GSTIN",
        value: params.sourceEntity?.value || params.companyId,
        name: params.sourceEntity?.name || "Self Enterprise",
        state_code: params.sourceEntity?.state_code || null
      },
      destination_entity: {
        type: params.destinationEntity?.type || "GSTIN",
        value: params.destinationEntity?.value || params.payload.party_gstin || params.payload.party_ledger_id || "PARTY-UNSPECIFIED",
        name: params.destinationEntity?.name || params.payload.party_name || "Counterparty",
        state_code: params.destinationEntity?.state_code || params.payload.party_state_code || null
      },
      items: rawItems.map((it: any, i: number) => ({
        line_id: it.line_id || `L${i + 1}`,
        sku: it.sku || it.product_sku || it.product_id || `ITEM-${i + 1}`,
        name: it.name || it.product_name || "Line Item",
        hsn_code: it.hsn_code || "0000",
        quantity: it.quantity || 1,
        unit: it.unit || "PCS",
        unit_price: it.rate || it.unit_price || 0,
        discount_amount: it.discount_amount || 0,
        taxable_amount: it.taxable_amount || ((it.quantity || 1) * (it.rate || it.unit_price || 0)),
        tax_rate_percent: it.gst_rate || it.tax_rate_percent || 18
      })),
      tax_summary: {
        cgst: params.payload.cgst_amount || 0,
        sgst: params.payload.sgst_amount || 0,
        igst: params.payload.igst_amount || 0,
        cess: params.payload.cess_amount || 0,
        total_tax: params.payload.total_tax || params.payload.tax_amount || 0
      },
      totals: {
        subtotal: params.payload.subtotal || params.payload.taxable_amount || 0,
        total_tax: params.payload.total_tax || params.payload.tax_amount || 0,
        shipping: params.payload.shipping_charges || params.payload.cartage_amount || 0,
        discount: params.payload.discount_amount || params.payload.total_discount || 0,
        grand_total: params.payload.grand_total || params.payload.total_amount || 0
      },
      causal_dependencies: parents
    });

    // Compute deterministic SHA-256 hash of canonical transaction
    const canonicalTxHash = await hashCanonicalTransaction(canonicalTx);

    // 4. Construct AccountingOperation and sign with Ed25519
    const randomHex = Math.random().toString(36).substring(2, 10).toUpperCase();
    const operationId = `OP-CLI-${randomHex}`;

    const opPayload = {
      ...params.payload,
      company_id: params.companyId,
      voucher_type: params.voucherType,
      voucher_date: params.voucherDate,
      canonical_tx_hash: canonicalTxHash,
      canonical_transaction: canonicalTx
    };

    // Construct canonical operation dictionary matching server-side Python AccountingOperation.payload_hash
    const canonicalOpDict = getCanonicalOperationDict({
      operation_id: operationId,
      transaction_id: transactionId,
      replica_id: replicaId,
      operation_type: operationType,
      payload: opPayload,
      logical_timestamp: logicalTimestamp,
      parents,
      operation_class: operationClass,
      tenant_id: params.companyId
    });

    const payloadHash = await computeCanonicalSha256(canonicalOpDict);

    // Cryptographic Ed25519 signing using ClientKeyManager (FAIL-CLOSED: NEVER FALLBACK)
    const signature = await ClientKeyManager.signPayloadHash(payloadHash);
    if (!signature || signature.length !== 128) {
      throw new Error("Cryptographic Signing Failed: Generated invalid signature length.");
    }

    const currentUserId = getUser()?.id || null;
    const op: ClientAccountingOperation = {
      operationId,
      transactionId,
      companyId: params.companyId,
      userId: currentUserId,
      replicaId,
      operationType,
      operationClass,
      payload: opPayload,
      logicalTimestamp,
      parents,
      payloadHash,
      signature,
      status: "PENDING",
      createdAt: timestamp
    };

    // 5. Store in local Operation Log and Outbox Queue
    await offlineDb.operationLog.put(op);
    await offlineDb.outboxQueue.add({
      operationId,
      transactionId,
      companyId: params.companyId,
      userId: currentUserId,
      status: "QUEUED",
      retryCount: 0,
      createdAt: timestamp,
      nextRetryAt: timestamp
    });

    // 6. Project mutation immediately into local IndexedDB projections
    await this.applyLocalProjections({
      localId,
      transactionId,
      companyId: params.companyId,
      voucherType: params.voucherType,
      voucherDate: params.voucherDate,
      payload: params.payload,
      canonicalTx
    });

    // 7. Notify other tabs & UI via BroadcastChannel & DOM events
    this.broadcastLocalMutation(params.companyId);

    // 8. Trigger background sync if online
    if (typeof navigator !== "undefined" && navigator.onLine) {
      this.syncOutboxWithServer().catch(err => console.warn("Background sync error:", err));
    }

    return {
      localId,
      transactionId,
      operationId,
      status: "QUEUED_OFFLINE"
    };
  }

  /**
   * Applies the local operation onto IndexedDB synced tables (syncedVouchers, syncedProducts, syncedLedgers)
   * so the offline UI reflects state changes immediately without waiting for server sync.
   */
  private static async applyLocalProjections(params: {
    localId: string;
    transactionId: string;
    companyId: string;
    voucherType: string;
    voucherDate: string;
    payload: any;
    canonicalTx: CanonicalTransactionEnvelope;
  }) {
    try {
      const p = params.payload;
      const totalAmount = Number(p.total_amount || p.grand_total || p.totalAmount || params.canonicalTx.totals.grand_total || 0);
      const partyName = p.party_name || p.partyName || p.customer_name || p.supplier_name || params.canonicalTx.destination_entity.name || "Party";
      const partyLedgerId = p.party_ledger_id || p.partyLedgerId || p.party_id || null;

      // Projection 1: Local SyncedVoucher
      const projectedVoucher: SyncedVoucher = {
        id: params.localId,
        companyId: params.companyId,
        voucherType: params.voucherType.toUpperCase(),
        voucherNumber: params.payload?.voucher_number || params.transactionId,
        voucherDate: params.voucherDate,
        dueDate: p.due_date || params.voucherDate,
        partyLedgerId,
        partyName,
        status: "PENDING_SYNC",
        totalAmount,
        narration: p.narration || `Created offline via SriLekh Protocol`,
        serverUpdatedAt: Date.now(),
        isOffline: true,
        syncStatus: "OFFLINE_PENDING",
      };
      await offlineDb.syncedVouchers.put(projectedVoucher);

      // Projection 2: Local Product Inventory Movements
      const items = params.canonicalTx.items || [];
      const vType = params.voucherType.toUpperCase();
      for (const line of items) {
        const qty = Number(line.quantity || 0);
        if (qty > 0) {
          const product = await offlineDb.syncedProducts
            .where("sku")
            .equalsIgnoreCase(line.sku)
            .first();

          if (product && product.id) {
            let delta = 0;
            if (vType === "SALES" || vType === "DEBIT_NOTE") {
              delta = -qty;
            } else if (vType === "PURCHASE" || vType === "CREDIT_NOTE") {
              delta = qty;
            }

            const baseStock = typeof product.currentStock === "number" ? product.currentStock : Number((product as { current_stock?: number }).current_stock ?? 0);
            const rawStock = baseStock + delta;
            if (rawStock < 0) {
              console.warn(`[Inventory Invariant Warning] Product ${product.id} stock projected negative (${rawStock}). Retaining exact arithmetic state for accounting review without clamp masking.`);
            }
            await offlineDb.syncedProducts.update(product.id, {
              currentStock: rawStock,
              serverUpdatedAt: Date.now()
            });
          }
        }
      }

      // Projection 3: Local Party Ledger Balance
      if (partyLedgerId) {
        const ledger = await offlineDb.syncedLedgers.get(partyLedgerId);
        if (ledger) {
          const isSales = vType === "SALES" || vType === "DEBIT_NOTE";
          const isPurchase = vType === "PURCHASE" || vType === "CREDIT_NOTE";
          const delta = isSales ? totalAmount : (isPurchase ? -totalAmount : 0);
          await offlineDb.syncedLedgers.update(partyLedgerId, {
            currentBalance: (ledger.currentBalance || 0) + delta,
            serverUpdatedAt: Date.now()
          });
        }
      }
    } catch (projErr) {
      console.warn("Failed to apply local projection:", projErr);
    }
  }

  private static broadcastLocalMutation(companyId: string) {
    try {
      this.syncChannel?.postMessage({ type: "LOCAL_INGEST", companyId });
      if (typeof window !== "undefined") {
        window.dispatchEvent(
          new CustomEvent("vouch:sync-complete", {
            detail: { companyId, totalRecords: 1, timestamp: Date.now(), localMutation: true }
          })
        );
      }
    } catch (e) {
      // Ignore broadcast errors
    }
  }

  /**
   * Flushes queued outbox operations to the SriLekh backend protocol endpoint.
   */
  private static activeSyncPromise: Promise<{ syncedCount: number; receivedCount: number; status: string }> | null = null;

  public static async syncOutboxWithServer(apiBaseUrl?: string): Promise<{
    syncedCount: number;
    receivedCount: number;
    status: string;
  }> {
    if (typeof navigator !== "undefined" && !navigator.onLine) {
      return { syncedCount: 0, receivedCount: 0, status: "OFFLINE" };
    }
    if (this.activeSyncPromise) {
      return await this.activeSyncPromise;
    }

    const runner = async () => {
      // Cross-tab synchronization lock: Prevents duplicate sync loops in separate browser tabs
      if (typeof navigator !== "undefined" && "locks" in navigator && typeof (navigator as any).locks?.request === "function") {
        return await (navigator as any).locks.request("vouch_outbox_sync_mutex", { ifAvailable: true }, async (lock: any) => {
          if (!lock) {
            return { syncedCount: 0, receivedCount: 0, status: "LOCKED_BY_OTHER_TAB" };
          }
          return await this._doSyncOutboxWithServer(apiBaseUrl);
        });
      }
      return await this._doSyncOutboxWithServer(apiBaseUrl);
    };

    this.activeSyncPromise = runner();
    try {
      return await this.activeSyncPromise;
    } finally {
      this.activeSyncPromise = null;
    }
  }

  private static async _doSyncOutboxWithServer(apiBaseUrl?: string): Promise<{
    syncedCount: number;
    receivedCount: number;
    status: string;
  }> {

    const baseUrl = apiBaseUrl || API_BASE_URL || "";

    // Crash/reload recovery: reset any orphaned IN_FLIGHT outbox rows back to QUEUED under mutex
    try {
      const orphanedInFlight = await offlineDb.outboxQueue.where("status").equals("IN_FLIGHT").toArray();
      for (const orphan of orphanedInFlight) {
        if (orphan.id) {
          await offlineDb.outboxQueue.update(orphan.id, { status: "QUEUED" });
        }
      }
    } catch (err) {
      console.warn("[ClientOperationManager] Failed recovering IN_FLIGHT outbox items:", err);
    }

    const queuedOps = await offlineDb.outboxQueue
      .where("status")
      .equals("QUEUED")
      .toArray();
      
    const failedOps = await offlineDb.outboxQueue
      .where("status")
      .equals("FAILED")
      .toArray();

    const eligibleFailedOps = failedOps.filter(item => {
      const retryCount = item.retryCount || 0;
      if (retryCount >= 5) return false;
      const nextRetryAt = item.nextRetryAt || 0;
      return Date.now() >= nextRetryAt;
    });

    const queued = [...queuedOps, ...eligibleFailedOps];

    if (queued.length === 0) {
      return { syncedCount: 0, receivedCount: 0, status: "IDLE" };
    }

    if (!isAuthenticated()) {
      return { syncedCount: 0, receivedCount: 0, status: "UNAUTHENTICATED" };
    }

    const startEpoch = getAuthEpoch();
    const startUserId = getUser()?.id || null;
    const sessionOk = await ensureValidSession();
    if (!sessionOk || !isAuthenticated() || getAuthEpoch() !== startEpoch || getUser()?.id !== startUserId) {
      return { syncedCount: 0, receivedCount: 0, status: "UNAUTHENTICATED" };
    }

    const token = getAccessToken();
    const replicaId = this.getReplicaId();

    // Group outbox items by transactionId
    const byTx: Record<string, OutboxItem[]> = {};
    for (const item of queued) {
      if (!byTx[item.transactionId]) byTx[item.transactionId] = [];
      byTx[item.transactionId].push(item);
    }

    let totalSynced = 0;
    let totalReceived = 0;

    for (const [txId, items] of Object.entries(byTx)) {
      if (getAuthEpoch() !== startEpoch || !isAuthenticated() || getUser()?.id !== startUserId) {
        return { syncedCount: totalSynced, receivedCount: totalReceived, status: "ABORTED_ON_LOGOUT" };
      }

      const opIds = items.map(i => i.operationId);
      const ops = await offlineDb.operationLog.where("operationId").anyOf(opIds).toArray();
      if (ops.length === 0) continue;

      const firstOp = ops[0];
      const companyId = String(firstOp.payload?.company_id || firstOp.payload?.company || "").trim();
      if (!companyId) {
        console.warn(`[Sync skipped] Missing company_id on outbox transaction ${txId}. Cannot sync without company context.`);
        continue;
      }

      // STRICT USER & TENANT GUARD: Require active user & matching tenant before pushing queued records
      const currentUserId = getUser()?.id || null;
      const opUserId = firstOp.userId || items.find((i) => i.userId)?.userId;
      if (!currentUserId || (opUserId && String(opUserId) !== String(currentUserId))) {
        console.warn(`[User Guard] Refusing to push transaction ${txId}: queued by user ${opUserId || "unknown"}, current session user is ${currentUserId || "anonymous"}.`);
        continue;
      }
      const activeCompanyId = typeof window !== "undefined" && typeof localStorage !== "undefined"
        ? (localStorage.getItem("vouch_active_company_id") || localStorage.getItem("activeCompanyId") || localStorage.getItem("vouch_active_company"))
        : null;
      if (!activeCompanyId || companyId !== activeCompanyId) {
        console.warn(`[Tenant Guard] Refusing to push transaction ${txId} for company ${companyId} under active session ${activeCompanyId || "none"}`);
        continue;
      }
      const canonicalTx = firstOp.payload?.canonical_transaction;
      const canonicalTxHash = firstOp.payload?.canonical_tx_hash;

      // Ensure device is registered with server
      if (companyId && token) {
        try {
          await ClientKeyManager.registerDeviceWithServer({
            companyId,
            accessToken: token,
            apiBaseUrl: baseUrl
          });
        } catch (regErr) {
          console.warn("Device registration check failed, proceeding with sync:", regErr);
        }
      }

      try {
        const payload: Record<string, any> = {
          transaction_id: txId,
          client_replica_id: replicaId,
          company_id: companyId,
          canonical_tx_hash: canonicalTxHash,
          canonical_transaction: canonicalTx,
          client_operations: ops.map(o => ({
            operation_id: o.operationId,
            transaction_id: o.transactionId,
            replica_id: o.replicaId,
            operation_type: o.operationType,
            operation_class: o.operationClass,
            payload: o.payload,
            logical_timestamp: o.logicalTimestamp,
            parents: o.parents,
            signature: o.signature
          }))
        };

        for (const item of items) {
          if (item.id) {
            await offlineDb.outboxQueue.update(item.id, { status: "IN_FLIGHT" });
          }
        }

        const headers: Record<string, string> = {
          "Content-Type": "application/json",
          "X-Idempotency-Key": opIds[0] || txId,
        };
        if (token) {
          headers["Authorization"] = `Bearer ${token}`;
        }
        if (companyId) {
          headers["X-Company-ID"] = companyId;
        }

        const res = await apiFetch(`${baseUrl}/api/v1/protocol/sync/`, {
          method: "POST",
          headers,
          body: JSON.stringify(payload)
        });

        // Do not mutate local state if logout/user switch or tenant switch occurred while request was in flight
        const postCompanyId = typeof window !== "undefined" && typeof localStorage !== "undefined"
          ? (localStorage.getItem("vouch_active_company_id") || localStorage.getItem("activeCompanyId") || localStorage.getItem("vouch_active_company"))
          : null;
        if (getAuthEpoch() !== startEpoch || !isAuthenticated() || getUser()?.id !== startUserId || postCompanyId !== companyId) {
          return { syncedCount: totalSynced, receivedCount: totalReceived, status: "ABORTED_ON_SESSION_CHANGE" };
        }

        if (res.ok) {
          const data = await res.json();
          if (data.status === "SYNC_SUCCESS") {
            // Mark items as COMPLETED
            for (const item of items) {
              if (item.id) {
                await offlineDb.outboxQueue.update(item.id, { status: "COMPLETED" });
              }
              await offlineDb.operationLog.update(item.operationId, { status: "SYNCED" });
            }
            totalSynced += items.length;

            // Ingest server operations for 2-way sync
            const serverOps = data.server_operations_to_apply || [];
            for (const sOp of serverOps) {
              const existing = await offlineDb.operationLog.get(sOp.operation_id);
              if (!existing) {
                const incomingOp: ClientAccountingOperation = {
                  operationId: sOp.operation_id,
                  transactionId: sOp.transaction_id,
                  replicaId: sOp.replica_id,
                  operationType: sOp.operation_type,
                  operationClass: sOp.operation_class,
                  payload: sOp.payload,
                  logicalTimestamp: sOp.logical_timestamp,
                  parents: sOp.parents || [],
                  payloadHash: sOp.payload_hash || "",
                  signature: sOp.signature,
                  status: "COMMITTED",
                  createdAt: Date.now()
                };
                await offlineDb.operationLog.put(incomingOp);
                await offlineDb.inboxQueue.add({
                  operationId: sOp.operation_id,
                  transactionId: sOp.transaction_id,
                  status: "APPLIED",
                  receivedAt: Date.now()
                });
                totalReceived++;
              }
            }

            // Update sync cursor
            await offlineDb.syncCursors.put({
              transactionId: txId,
              cursor: data.state_commitment || "",
              lastSyncedAt: Date.now()
            });
          } else {
            if (data.status === "SYNC_REJECTED" && typeof window !== "undefined") {
              window.dispatchEvent(new CustomEvent("vouch_sync_rejected", {
                detail: {
                  transactionId: txId,
                  reason: data.reason || "Sync rejected by server",
                  status: data.status
                }
              }));
            }
            for (const item of items) {
              if (item.id) {
                const newRetryCount = (item.retryCount || 0) + 1;
                await offlineDb.outboxQueue.update(item.id, {
                  status: "FAILED",
                  retryCount: newRetryCount,
                  nextRetryAt: Date.now() + Math.pow(2, newRetryCount) * 1000,
                  lastError: data.reason || `Status: ${data.status}`
                });
              }
            }
          }
        } else {
          const isTerminalReject =
            res.status === 400 || res.status === 403 || res.status === 404 || res.status === 409 || res.status === 422;
          for (const item of items) {
            if (item.id) {
              const newRetryCount = isTerminalReject ? 10 : (item.retryCount || 0) + 1;
              await offlineDb.outboxQueue.update(item.id, {
                status: "FAILED",
                retryCount: newRetryCount,
                nextRetryAt: isTerminalReject ? undefined : Date.now() + Math.pow(2, newRetryCount) * 1000,
                lastError: `HTTP ${res.status}`
              });
            }
          }
        }
      } catch (err: unknown) {
        const errorMsg = err instanceof Error ? err.message : String(err || "Network Error");
        for (const item of items) {
          if (item.id) {
            const newRetryCount = (item.retryCount || 0) + 1;
            await offlineDb.outboxQueue.update(item.id, {
              status: "FAILED",
              retryCount: newRetryCount,
              nextRetryAt: Date.now() + Math.pow(2, newRetryCount) * 1000,
              lastError: errorMsg
            });
          }
        }
      }
    }

    return { syncedCount: totalSynced, receivedCount: totalReceived, status: "SYNC_DONE" };
  }
}
