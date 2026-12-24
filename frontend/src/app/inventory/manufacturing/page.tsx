"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import DashboardLayout from "@/components/DashboardLayout";
import { useCompany } from "@/context/CompanyContext";
import { useToast } from "@/context/ToastContext";
import { api } from "@/utils/api";
import {
  ArrowLeft,
  Factory,
  Layers,
  Plus,
  RotateCcw,
  Trash2,
} from "lucide-react";

interface ProductOption {
  id: string;
  name: string;
  sku: string;
  unit: string;
  stock_quantity: string;
  purchase_price: string;
}

interface WarehouseOption {
  id: string;
  name: string;
}

interface LedgerOption {
  id: string;
  name: string;
  ledger_type: string;
}

export default function ManufacturingWorkspacePage() {
  const { activeCompany } = useCompany();
  const { toast } = useToast();
  const companyId = activeCompany?.id;

  const [tab, setTab] = useState<"journal" | "boms">("journal");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);

  const [products, setProducts] = useState<ProductOption[]>([]);
  const [warehouses, setWarehouses] = useState<WarehouseOption[]>([]);
  const [ledgers, setLedgers] = useState<LedgerOption[]>([]);
  const [boms, setBoms] = useState<any[]>([]);
  const [journals, setJournals] = useState<any[]>([]);

  // Manufacturing Journal Form
  const today = new Date().toISOString().slice(0, 10);
  const [finishedProductId, setFinishedProductId] = useState("");
  const [selectedBomId, setSelectedBomId] = useState("");
  const [destWarehouseId, setDestWarehouseId] = useState("");
  const [qtyProduced, setQtyProduced] = useState("1");
  const [txnDate, setTxnDate] = useState(today);
  const [batchNumber, setBatchNumber] = useState("");
  const [narration, setNarration] = useState("");
  const [consumptions, setConsumptions] = useState<Array<{ raw_material_id: string; quantity: string; warehouse_id: string }>>([
    { raw_material_id: "", quantity: "1", warehouse_id: "" },
  ]);
  const [additionalCosts, setAdditionalCosts] = useState<Array<{ expense_ledger_id: string; description: string; amount: string }>>([]);
  const [byproducts, setByproducts] = useState<Array<{ product_id: string; quantity: string; cost_allocation_percent: string }>>([]);

  // BOM Form
  const [bomFinishedId, setBomFinishedId] = useState("");
  const [bomName, setBomName] = useState("");
  const [bomOutputQty, setBomOutputQty] = useState("1");
  const [bomItems, setBomItems] = useState<Array<{ raw_material_id: string; quantity: string; scrap_percent: string }>>([
    { raw_material_id: "", quantity: "1", scrap_percent: "0" },
  ]);

  const loadAll = useCallback(async () => {
    if (!companyId) return;
    setLoading(true);
    try {
      const [prodRes, whRes, ldrRes, bomRes, jrnRes] = await Promise.all([
        api.get(`/api/v1/inventory/products/${companyId}/`),
        api.get(`/api/v1/inventory/warehouses/${companyId}/`),
        api.get(`/api/v1/ledgers/${companyId}/`).catch(() => ({ data: [] })),
        api.get(`/api/v1/inventory/boms/${companyId}/`),
        api.get(`/api/v1/inventory/manufacturing/${companyId}/`),
      ]);
      const pList = prodRes.data?.data || prodRes.data?.results || prodRes.data || [];
      const wList = whRes.data?.data || whRes.data?.results || whRes.data || [];
      const lList = ldrRes.data?.data || ldrRes.data?.results || ldrRes.data || [];
      setProducts(Array.isArray(pList) ? pList : []);
      setWarehouses(Array.isArray(wList) ? wList : []);
      setLedgers(Array.isArray(lList) ? lList : []);
      setBoms(bomRes.data?.data || []);
      setJournals(jrnRes.data?.data || []);
      if (Array.isArray(wList) && wList.length > 0 && !destWarehouseId) {
        setDestWarehouseId(wList[0].id);
      }
    } catch (err: any) {
      toast.error("Load Failed", err?.response?.data?.error || "Could not load manufacturing workspace.");
    } finally {
      setLoading(false);
    }
  }, [companyId, destWarehouseId, toast]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const productMap = useMemo(() => {
    const m: Record<string, ProductOption> = {};
    for (const p of products) m[p.id] = p;
    return m;
  }, [products]);

  const applyBomScaling = (bomId: string, targetQtyStr: string) => {
    const bom = boms.find((b) => b.id === bomId);
    if (!bom) return;
    const outQty = Math.max(0.0001, parseFloat(bom.output_quantity || "1"));
    const targetQty = Math.max(0, parseFloat(targetQtyStr || "0"));
    const factor = targetQty / outQty;
    setConsumptions(
      (bom.items || []).map((it: any) => {
        const base = parseFloat(it.quantity || "0") * factor;
        const scrap = parseFloat(it.scrap_percent || "0");
        const scaled = base * (1 + scrap / 100);
        return {
          raw_material_id: it.raw_material_id,
          quantity: scaled.toFixed(4).replace(/\.?0+$/, "") || "0",
          warehouse_id: it.warehouse_id || destWarehouseId || "",
        };
      })
    );
  };

  const handleFinishedProductChange = (pid: string) => {
    setFinishedProductId(pid);
    const matchingBom = boms.find((b) => b.finished_product_id === pid && b.is_default) || boms.find((b) => b.finished_product_id === pid);
    if (matchingBom) {
      setSelectedBomId(matchingBom.id);
      applyBomScaling(matchingBom.id, qtyProduced);
    } else {
      setSelectedBomId("");
    }
  };

  const estimatedRawCost = useMemo(() => {
    return consumptions.reduce((sum, c) => {
      const p = productMap[c.raw_material_id];
      const rate = parseFloat(p?.purchase_price || "0");
      const qty = parseFloat(c.quantity || "0");
      return sum + (Number.isFinite(rate * qty) ? rate * qty : 0);
    }, 0);
  }, [consumptions, productMap]);

  const estimatedExtraCost = useMemo(() => {
    return additionalCosts.reduce((sum, a) => sum + (parseFloat(a.amount || "0") || 0), 0);
  }, [additionalCosts]);

  const estimatedByproductPct = useMemo(() => {
    return byproducts.reduce((sum, b) => sum + (parseFloat(b.cost_allocation_percent || "0") || 0), 0);
  }, [byproducts]);

  const estimatedEffectiveTotal = Math.max(0, (estimatedRawCost + estimatedExtraCost) * (1 - estimatedByproductPct / 100));
  const estimatedUnitCost = (parseFloat(qtyProduced || "0") || 0) > 0 ? estimatedEffectiveTotal / parseFloat(qtyProduced) : 0;

  const handlePostManufacturing = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!companyId || !finishedProductId) {
      toast.error("Missing Finished Good", "Select a finished product to manufacture.");
      return;
    }
    setBusy(true);
    try {
      const res = await api.post(`/api/v1/inventory/manufacturing/${companyId}/`, {
        finished_product_id: finishedProductId,
        bom_id: selectedBomId || undefined,
        destination_warehouse_id: destWarehouseId || undefined,
        quantity_produced: qtyProduced,
        date: txnDate,
        batch_number: batchNumber,
        narration,
        consumptions: consumptions.filter((c) => c.raw_material_id && parseFloat(c.quantity) > 0),
        additional_costs: additionalCosts.filter((a) => a.expense_ledger_id && parseFloat(a.amount) > 0),
        byproducts: byproducts.filter((b) => b.product_id && parseFloat(b.quantity) > 0),
      });
      toast.success("Manufacturing Posted", `Posted ${res.data?.data?.journal_number || "Manufacturing Journal"} successfully.`);
      setBatchNumber("");
      setNarration("");
      await loadAll();
    } catch (err: any) {
      toast.error("Manufacturing Failed", err?.response?.data?.error || "Could not post manufacturing journal.");
    } finally {
      setBusy(false);
    }
  };

  const handleCancelJournal = async (journalId: string, journalNumber: string) => {
    if (!companyId || !window.confirm(`Reverse & cancel ${journalNumber}? Consumed raw materials will be restored and produced stock reversed.`)) {
      return;
    }
    setBusy(true);
    try {
      await api.post(`/api/v1/inventory/manufacturing/${companyId}/${journalId}/cancel/`, {});
      toast.success("Journal Cancelled", `${journalNumber} reversed atomically.`);
      await loadAll();
    } catch (err: any) {
      toast.error("Cancellation Blocked", err?.response?.data?.error || "Could not cancel manufacturing journal.");
    } finally {
      setBusy(false);
    }
  };

  const handleCreateBom = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!companyId || !bomFinishedId || !bomName.trim()) {
      toast.error("Missing Fields", "Finished product and BOM name are required.");
      return;
    }
    setBusy(true);
    try {
      await api.post(`/api/v1/inventory/boms/${companyId}/`, {
        finished_product_id: bomFinishedId,
        name: bomName.trim(),
        output_quantity: bomOutputQty,
        is_default: true,
        items: bomItems.filter((i) => i.raw_material_id && parseFloat(i.quantity) > 0),
      });
      toast.success("BOM Saved", `Saved Bill of Materials '${bomName.trim()}'.`);
      setBomName("");
      await loadAll();
      setTab("journal");
    } catch (err: any) {
      toast.error("BOM Save Failed", err?.response?.data?.error || "Could not save BOM.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <DashboardLayout>
      <div className="p-4 sm:p-6 max-w-6xl mx-auto space-y-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-border/60 pb-4">
          <div>
            <Link href="/inventory" className="text-xs text-muted-foreground hover:text-foreground inline-flex items-center gap-1 mb-1">
              <ArrowLeft className="w-3.5 h-3.5" /> Back to Inventory
            </Link>
            <h1 className="text-2xl font-black tracking-tight flex items-center gap-2">
              <Factory className="w-6 h-6 text-indigo-500" />
              <span>Manufacturing Journal &amp; Bill of Materials (BOM)</span>
            </h1>
            <p className="text-xs text-muted-foreground">
              Tally-grade production conversion: atomically consume raw materials + overheads into finished goods at exact FIFO/weighted cost.
            </p>
          </div>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => setTab("journal")}
              className={`px-3.5 py-2 rounded-xl text-xs font-semibold border cursor-pointer ${
                tab === "journal" ? "bg-primary text-primary-foreground border-primary" : "bg-card border-border"
              }`}
            >
              Manufacturing Journal
            </button>
            <button
              type="button"
              onClick={() => setTab("boms")}
              className={`px-3.5 py-2 rounded-xl text-xs font-semibold border cursor-pointer flex items-center gap-1.5 ${
                tab === "boms" ? "bg-primary text-primary-foreground border-primary" : "bg-card border-border"
              }`}
            >
              <Layers className="w-3.5 h-3.5" />
              <span>BOM Recipes ({boms.length})</span>
            </button>
          </div>
        </div>

        {loading ? (
          <div className="p-12 text-center text-sm text-muted-foreground">Loading manufacturing workspace...</div>
        ) : tab === "journal" ? (
          <div className="space-y-6">
            <form onSubmit={handlePostManufacturing} className="bg-card border border-border rounded-2xl p-5 space-y-5 shadow-xs">
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3 text-xs">
                <div className="lg:col-span-2">
                  <label className="block font-semibold mb-1">Finished Good to Produce *</label>
                  <select
                    required
                    value={finishedProductId}
                    onChange={(e) => handleFinishedProductChange(e.target.value)}
                    className="w-full px-3 py-2 rounded-xl border border-border bg-background"
                  >
                    <option value="">Select finished product...</option>
                    {products.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name} (Stock: {p.stock_quantity} {p.unit})
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block font-semibold mb-1">Quantity Produced *</label>
                  <input
                    type="number"
                    step="0.0001"
                    min="0.0001"
                    required
                    value={qtyProduced}
                    onChange={(e) => {
                      setQtyProduced(e.target.value);
                      if (selectedBomId) applyBomScaling(selectedBomId, e.target.value);
                    }}
                    className="w-full px-3 py-2 rounded-xl border border-border bg-background font-mono"
                  />
                </div>
                <div>
                  <label className="block font-semibold mb-1">BOM Recipe</label>
                  <select
                    value={selectedBomId}
                    onChange={(e) => {
                      setSelectedBomId(e.target.value);
                      if (e.target.value) applyBomScaling(e.target.value, qtyProduced);
                    }}
                    className="w-full px-3 py-2 rounded-xl border border-border bg-background"
                  >
                    <option value="">Manual / Custom</option>
                    {boms
                      .filter((b) => !finishedProductId || b.finished_product_id === finishedProductId)
                      .map((b) => (
                        <option key={b.id} value={b.id}>
                          {b.name} (Out: {b.output_quantity})
                        </option>
                      ))}
                  </select>
                </div>
                <div>
                  <label className="block font-semibold mb-1">Date</label>
                  <input type="date" value={txnDate} onChange={(e) => setTxnDate(e.target.value)} className="w-full px-3 py-2 rounded-xl border border-border bg-background" />
                </div>
              </div>

              {/* Raw Material Consumption */}
              <div className="space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold uppercase tracking-wider text-muted-foreground">Components / Raw Materials Consumed (OUT)</span>
                  <button
                    type="button"
                    onClick={() => setConsumptions([...consumptions, { raw_material_id: "", quantity: "1", warehouse_id: destWarehouseId }])}
                    className="text-xs font-semibold text-primary inline-flex items-center gap-1 cursor-pointer"
                  >
                    <Plus className="w-3.5 h-3.5" /> Add Raw Material
                  </button>
                </div>
                {consumptions.map((c, idx) => {
                  const p = productMap[c.raw_material_id];
                  return (
                    <div key={idx} className="grid grid-cols-1 sm:grid-cols-12 gap-2 items-center text-xs">
                      <select
                        value={c.raw_material_id}
                        onChange={(e) => {
                          const next = [...consumptions];
                          next[idx].raw_material_id = e.target.value;
                          setConsumptions(next);
                        }}
                        className="sm:col-span-5 px-3 py-2 rounded-xl border border-border bg-background"
                      >
                        <option value="">Select raw material...</option>
                        {products
                          .filter((pr) => pr.id !== finishedProductId)
                          .map((pr) => (
                            <option key={pr.id} value={pr.id}>
                              {pr.name} (Avail: {pr.stock_quantity} {pr.unit} @ ₹{pr.purchase_price})
                            </option>
                          ))}
                      </select>
                      <input
                        type="number"
                        step="0.0001"
                        min="0.0001"
                        placeholder="Qty"
                        value={c.quantity}
                        onChange={(e) => {
                          const next = [...consumptions];
                          next[idx].quantity = e.target.value;
                          setConsumptions(next);
                        }}
                        className="sm:col-span-2 px-3 py-2 rounded-xl border border-border bg-background font-mono"
                      />
                      <select
                        value={c.warehouse_id || destWarehouseId}
                        onChange={(e) => {
                          const next = [...consumptions];
                          next[idx].warehouse_id = e.target.value;
                          setConsumptions(next);
                        }}
                        className="sm:col-span-3 px-3 py-2 rounded-xl border border-border bg-background"
                      >
                        {warehouses.map((w) => (
                          <option key={w.id} value={w.id}>{w.name}</option>
                        ))}
                      </select>
                      <div className="sm:col-span-1 text-right font-mono text-muted-foreground">
                        ₹{((parseFloat(p?.purchase_price || "0") || 0) * (parseFloat(c.quantity || "0") || 0)).toFixed(2)}
                      </div>
                      <button
                        type="button"
                        onClick={() => setConsumptions(consumptions.filter((_, i) => i !== idx))}
                        className="sm:col-span-1 text-rose-500 hover:text-rose-600 justify-self-end cursor-pointer"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                  );
                })}
              </div>

              {/* Additional Overheads & By-Products */}
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 pt-2 border-t border-border/50">
                <div className="space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-bold uppercase tracking-wider text-muted-foreground">Additional Manufacturing Overheads</span>
                    <button
                      type="button"
                      onClick={() => setAdditionalCosts([...additionalCosts, { expense_ledger_id: "", description: "", amount: "0" }])}
                      className="text-xs font-semibold text-primary cursor-pointer"
                    >
                      + Add Cost
                    </button>
                  </div>
                  {additionalCosts.map((ac, idx) => (
                    <div key={idx} className="grid grid-cols-12 gap-2 text-xs items-center">
                      <select
                        value={ac.expense_ledger_id}
                        onChange={(e) => {
                          const n = [...additionalCosts];
                          n[idx].expense_ledger_id = e.target.value;
                          setAdditionalCosts(n);
                        }}
                        className="col-span-5 px-2.5 py-2 rounded-xl border border-border bg-background"
                      >
                        <option value="">Expense / Overhead Ledger...</option>
                        {ledgers.map((l) => (
                          <option key={l.id} value={l.id}>{l.name}</option>
                        ))}
                      </select>
                      <input
                        placeholder="Wages / Power..."
                        value={ac.description}
                        onChange={(e) => {
                          const n = [...additionalCosts];
                          n[idx].description = e.target.value;
                          setAdditionalCosts(n);
                        }}
                        className="col-span-4 px-2.5 py-2 rounded-xl border border-border bg-background"
                      />
                      <input
                        type="number"
                        step="0.01"
                        placeholder="₹"
                        value={ac.amount}
                        onChange={(e) => {
                          const n = [...additionalCosts];
                          n[idx].amount = e.target.value;
                          setAdditionalCosts(n);
                        }}
                        className="col-span-2 px-2.5 py-2 rounded-xl border border-border bg-background font-mono"
                      />
                      <button type="button" onClick={() => setAdditionalCosts(additionalCosts.filter((_, i) => i !== idx))} className="col-span-1 text-rose-500 cursor-pointer">
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                  ))}
                </div>

                <div className="space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-bold uppercase tracking-wider text-muted-foreground">Co-Products / By-Products / Scrap (IN)</span>
                    <button
                      type="button"
                      onClick={() => setByproducts([...byproducts, { product_id: "", quantity: "1", cost_allocation_percent: "0" }])}
                      className="text-xs font-semibold text-primary cursor-pointer"
                    >
                      + Add By-Product
                    </button>
                  </div>
                  {byproducts.map((bp, idx) => (
                    <div key={idx} className="grid grid-cols-12 gap-2 text-xs items-center">
                      <select
                        value={bp.product_id}
                        onChange={(e) => {
                          const n = [...byproducts];
                          n[idx].product_id = e.target.value;
                          setByproducts(n);
                        }}
                        className="col-span-6 px-2.5 py-2 rounded-xl border border-border bg-background"
                      >
                        <option value="">Select by-product / scrap...</option>
                        {products.map((p) => (
                          <option key={p.id} value={p.id}>{p.name}</option>
                        ))}
                      </select>
                      <input
                        type="number"
                        step="0.01"
                        placeholder="Qty"
                        value={bp.quantity}
                        onChange={(e) => {
                          const n = [...byproducts];
                          n[idx].quantity = e.target.value;
                          setByproducts(n);
                        }}
                        className="col-span-2 px-2.5 py-2 rounded-xl border border-border bg-background font-mono"
                      />
                      <input
                        type="number"
                        step="0.01"
                        placeholder="% Cost"
                        value={bp.cost_allocation_percent}
                        onChange={(e) => {
                          const n = [...byproducts];
                          n[idx].cost_allocation_percent = e.target.value;
                          setByproducts(n);
                        }}
                        className="col-span-3 px-2.5 py-2 rounded-xl border border-border bg-background font-mono"
                      />
                      <button type="button" onClick={() => setByproducts(byproducts.filter((_, i) => i !== idx))} className="col-span-1 text-rose-500 cursor-pointer">
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                  ))}
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs pt-2 border-t border-border/50">
                <input
                  placeholder="Batch / Lot Number (optional)"
                  value={batchNumber}
                  onChange={(e) => setBatchNumber(e.target.value)}
                  className="px-3 py-2 rounded-xl border border-border bg-background"
                />
                <input
                  placeholder="Narration / Production Notes"
                  value={narration}
                  onChange={(e) => setNarration(e.target.value)}
                  className="sm:col-span-2 px-3 py-2 rounded-xl border border-border bg-background"
                />
              </div>

              {/* Cost Summary & Submit */}
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 bg-muted/40 rounded-xl p-4">
                <div className="flex flex-wrap gap-5 text-xs">
                  <div>
                    <div className="text-muted-foreground">Est. Raw Material Cost</div>
                    <div className="font-bold font-mono">₹{estimatedRawCost.toFixed(2)}</div>
                  </div>
                  <div>
                    <div className="text-muted-foreground">Additional Overheads</div>
                    <div className="font-bold font-mono">₹{estimatedExtraCost.toFixed(2)}</div>
                  </div>
                  <div>
                    <div className="text-muted-foreground">Est. Effective Cost</div>
                    <div className="font-bold font-mono text-indigo-600 dark:text-indigo-400">₹{estimatedEffectiveTotal.toFixed(2)}</div>
                  </div>
                  <div>
                    <div className="text-muted-foreground">Est. Unit Cost</div>
                    <div className="font-bold font-mono text-emerald-600 dark:text-emerald-400">₹{estimatedUnitCost.toFixed(2)}</div>
                  </div>
                </div>
                <button
                  type="submit"
                  disabled={busy}
                  className="px-5 py-2.5 rounded-xl bg-primary text-primary-foreground text-xs font-bold hover:opacity-90 disabled:opacity-50 cursor-pointer"
                >
                  {busy ? "Posting..." : "Post Manufacturing Journal"}
                </button>
              </div>
            </form>

            {/* Journal History */}
            <div className="bg-card border border-border rounded-2xl overflow-hidden">
              <div className="px-5 py-3 border-b border-border/60 font-bold text-sm">Recent Manufacturing Journals</div>
              <div className="overflow-x-auto">
                <table className="w-full text-xs">
                  <thead className="bg-muted/40 text-muted-foreground">
                    <tr>
                      <th className="text-left p-3">Journal #</th>
                      <th className="text-left p-3">Date</th>
                      <th className="text-left p-3">Finished Good</th>
                      <th className="text-right p-3">Produced</th>
                      <th className="text-right p-3">Effective Cost</th>
                      <th className="text-right p-3">Unit Cost</th>
                      <th className="text-left p-3">Status</th>
                      <th className="text-right p-3">Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {journals.length === 0 ? (
                      <tr><td colSpan={8} className="p-6 text-center text-muted-foreground">No manufacturing journals posted yet.</td></tr>
                    ) : journals.map((j) => (
                      <tr key={j.id} className="border-t border-border/40">
                        <td className="p-3 font-mono font-bold">{j.journal_number}</td>
                        <td className="p-3">{j.date}</td>
                        <td className="p-3 font-semibold">{j.finished_product_name}</td>
                        <td className="p-3 text-right font-mono">{j.quantity_produced} {j.finished_product_unit}</td>
                        <td className="p-3 text-right font-mono">₹{j.total_effective_cost}</td>
                        <td className="p-3 text-right font-mono">₹{j.effective_unit_cost}</td>
                        <td className="p-3">
                          <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold ${j.status === "POSTED" ? "bg-emerald-500/15 text-emerald-600" : "bg-rose-500/15 text-rose-500"}`}>
                            {j.status}
                          </span>
                        </td>
                        <td className="p-3 text-right">
                          {j.status === "POSTED" && (
                            <button
                              type="button"
                              onClick={() => void handleCancelJournal(j.id, j.journal_number)}
                              className="inline-flex items-center gap-1 text-rose-500 hover:underline cursor-pointer"
                            >
                              <RotateCcw className="w-3 h-3" /> Reverse
                            </button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        ) : (
          <div className="space-y-6">
            <form onSubmit={handleCreateBom} className="bg-card border border-border rounded-2xl p-5 space-y-4">
              <div className="font-bold text-sm">Create Bill of Materials (BOM) Recipe</div>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
                <div>
                  <label className="block font-semibold mb-1">Finished Product *</label>
                  <select required value={bomFinishedId} onChange={(e) => setBomFinishedId(e.target.value)} className="w-full px-3 py-2 rounded-xl border border-border bg-background">
                    <option value="">Select finished product...</option>
                    {products.map((p) => (
                      <option key={p.id} value={p.id}>{p.name}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block font-semibold mb-1">BOM Recipe Name *</label>
                  <input required value={bomName} onChange={(e) => setBomName(e.target.value)} placeholder="Standard Mix" className="w-full px-3 py-2 rounded-xl border border-border bg-background" />
                </div>
                <div>
                  <label className="block font-semibold mb-1">Unit of Manufacture (Output Qty) *</label>
                  <input type="number" step="0.0001" min="0.0001" required value={bomOutputQty} onChange={(e) => setBomOutputQty(e.target.value)} className="w-full px-3 py-2 rounded-xl border border-border bg-background font-mono" />
                </div>
              </div>

              <div className="space-y-2">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-semibold">Raw Material Components</span>
                  <button type="button" onClick={() => setBomItems([...bomItems, { raw_material_id: "", quantity: "1", scrap_percent: "0" }])} className="text-primary font-semibold cursor-pointer">+ Add Component</button>
                </div>
                {bomItems.map((it, idx) => (
                  <div key={idx} className="grid grid-cols-12 gap-2 text-xs items-center">
                    <select
                      value={it.raw_material_id}
                      onChange={(e) => {
                        const n = [...bomItems];
                        n[idx].raw_material_id = e.target.value;
                        setBomItems(n);
                      }}
                      className="col-span-6 px-3 py-2 rounded-xl border border-border bg-background"
                    >
                      <option value="">Select raw material...</option>
                      {products.filter((p) => p.id !== bomFinishedId).map((p) => (
                        <option key={p.id} value={p.id}>{p.name} ({p.unit})</option>
                      ))}
                    </select>
                    <input
                      type="number"
                      step="0.0001"
                      placeholder="Qty"
                      value={it.quantity}
                      onChange={(e) => {
                        const n = [...bomItems];
                        n[idx].quantity = e.target.value;
                        setBomItems(n);
                      }}
                      className="col-span-3 px-3 py-2 rounded-xl border border-border bg-background font-mono"
                    />
                    <input
                      type="number"
                      step="0.01"
                      placeholder="Scrap %"
                      value={it.scrap_percent}
                      onChange={(e) => {
                        const n = [...bomItems];
                        n[idx].scrap_percent = e.target.value;
                        setBomItems(n);
                      }}
                      className="col-span-2 px-3 py-2 rounded-xl border border-border bg-background font-mono"
                    />
                    <button type="button" onClick={() => setBomItems(bomItems.filter((_, i) => i !== idx))} className="col-span-1 text-rose-500 cursor-pointer">
                      <Trash2 className="w-4 h-4" />
                    </button>
                  </div>
                ))}
              </div>
              <button type="submit" disabled={busy} className="px-4 py-2 rounded-xl bg-primary text-primary-foreground text-xs font-bold cursor-pointer">
                {busy ? "Saving..." : "Save BOM Recipe"}
              </button>
            </form>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {boms.map((b) => (
                <div key={b.id} className="bg-card border border-border rounded-2xl p-4 space-y-2 text-xs">
                  <div className="flex items-center justify-between">
                    <div className="font-bold text-sm">{b.finished_product_name}</div>
                    <span className="px-2 py-0.5 rounded-full bg-indigo-500/15 text-indigo-500 font-semibold">{b.name}</span>
                  </div>
                  <div className="text-muted-foreground">Output Quantity: <span className="font-mono font-bold text-foreground">{b.output_quantity} {b.finished_product_unit}</span></div>
                  <ul className="space-y-1 pt-1 border-t border-border/40">
                    {(b.items || []).map((it: any) => (
                      <li key={it.id} className="flex justify-between font-mono">
                        <span>{it.raw_material_name}</span>
                        <span>{it.quantity} {it.raw_material_unit} {parseFloat(it.scrap_percent) > 0 ? `(+${it.scrap_percent}% scrap)` : ""}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </DashboardLayout>
  );
}
