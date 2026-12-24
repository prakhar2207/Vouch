"use client";
import React, { useState } from "react";
import { usePathname } from "next/navigation";
import { useShortcuts } from "@/context/ShortcutContext";

export default function HelpModal() {
  const { isHelpOpen, setIsHelpOpen, startTour } = useShortcuts();
  const pathname = usePathname();
  const [tab, setTab] = useState<"SHORTCUTS" | "GUIDE">("GUIDE");
  const [expandedTopic, setExpandedTopic] = useState<string>("sales");
  const [guideQuery, setGuideQuery] = useState("");

  if (!isHelpOpen) return null;

  const isSalesPage = pathname.includes("/sales");
  const isPurchasePage = pathname.includes("/purchases");
  const isGridPage = pathname.includes("/vouchers/grid");
  const isVoucherPage = isSalesPage || isPurchasePage || isGridPage || pathname.includes("/vouchers");

  const categories = [
    {
      title: "Voucher Types (Standard F-Keys)",
      shortcuts: [
        { key: "F4", label: "Contra Voucher", desc: "Bank & cash transfers", active: pathname.includes("CONTRA") },
        { key: "F5", label: "Payment Voucher", desc: "Pay suppliers & expenses", active: pathname.includes("PAYMENT") },
        { key: "F6", label: "Receipt Voucher", desc: "Receive money from customers", active: pathname.includes("RECEIPT") },
        { key: "F7", label: "Journal Voucher", desc: "Adjustments & non-cash entries", active: pathname.includes("JOURNAL") },
        { key: "F8", label: "Sales Invoice", desc: "Customer GST bill generation", active: isSalesPage },
        { key: "F9", label: "Purchase Invoice", desc: "Inward bill & AI Scanner", active: isPurchasePage },
        { key: "Alt + F6", label: "Credit Note", desc: "Sales returns & tax reversal", active: pathname.includes("credit-note") },
        { key: "Alt + F5", label: "Debit Note", desc: "Purchase returns & tax reversal", active: pathname.includes("credit-note") },
      ],
    },
    {
      title: "Fast Keyboard Actions",
      shortcuts: [
        { key: "Ctrl + A", label: "Accept / Save Form", desc: "Instantly submit without mouse", active: isVoucherPage },
        { key: "Alt + C", label: "Create on the Fly", desc: "Add new Customer/Product inside form", active: isVoucherPage },
        { key: "Ctrl + Enter", label: "Alter / Edit Master", desc: "Modify focused Customer/Product without leaving form", active: isVoucherPage },
        { key: "Alt + D", label: "Delete Line / Voucher", desc: "Delete current line item or voucher", active: isVoucherPage },
        { key: "Alt + N", label: "Tally Calculator", desc: "Quick arithmetic tape & 1-click GST (Ctrl+N also supported)", active: true },
        { key: "Alt + E", label: "Export Data", desc: "Export to Excel, CSV, or Tally XML", active: true },
        { key: "Alt + P", label: "Print Active Invoice", desc: "Generate GST print preview", active: isSalesPage || isPurchasePage },
        { key: "Tab / Enter", label: "Next Cell / Field", desc: "Move between input boxes", active: isGridPage || isVoucherPage },
      ],
    },
    {
      title: "System & Navigation",
      shortcuts: [
        { key: "Ctrl + K", label: "Command Palette", desc: "Instant search for ledgers & items", active: true },
        { key: "F2", label: "Change Working Date", desc: "Adjust current voucher date", active: true },
        { key: "Alt + F2", label: "Change Period", desc: "Switch financial year or date window", active: true },
        { key: "Ctrl + M", label: "Return from Calculator", desc: "Switch back from calculator to entry", active: true },
        { key: "Esc", label: "Back / Close", desc: "Step back or dismiss popup", active: true },
        { key: "F1", label: "Help & Tutorials", desc: "Toggle this guide anytime", active: true },
      ],
    },
  ];

  const tutorials = [
    {
      id: "sales",
      title: "🧾 1. How to Create a Sales Invoice (F8)",
      content: (
        <div className="space-y-2 text-xs text-foreground/80">
          <p><strong>Step 1:</strong> Press <kbd className="px-1.5 py-0.5 bg-muted rounded font-mono text-foreground">F8</kbd> from any screen to open the Sales Invoice page.</p>
          <p><strong>Step 2:</strong> Select your <strong>Customer (Party)</strong>. If the customer is new, simply press <kbd className="px-1.5 py-0.5 bg-muted rounded font-mono text-foreground">Alt + C</kbd> to add them right there.</p>
          <p><strong>Step 3:</strong> Enter your line items, quantities, and rates. The system automatically detects whether it's local (CGST + SGST) or out-of-state (IGST) and computes taxes.</p>
          <p><strong>Step 4:</strong> Press <kbd className="px-1.5 py-0.5 bg-muted rounded font-mono text-foreground">Ctrl + A</kbd> to immediately save and post the invoice to your accounts and deduct inventory stock!</p>
        </div>
      ),
    },
    {
      id: "ocr",
      title: "🤖 2. How the AI Bill Scanner Works (F9)",
      content: (
        <div className="space-y-2 text-xs text-foreground/80">
          <p><strong>Step 1:</strong> Press <kbd className="px-1.5 py-0.5 bg-muted rounded font-mono text-foreground">F9</kbd> to open Purchase Invoices.</p>
          <p><strong>Step 2:</strong> Click <strong>Browse Document</strong> or drop a PDF/photo of your vendor bill.</p>
          <p><strong>Step 3:</strong> In a few seconds, our AI reads the bill in-memory (zero privacy risks) and opens a <strong>Split-Screen View</strong>: your original document on the left, and pre-filled invoice fields on the right.</p>
          <p><strong>Step 4:</strong> Review the extracted line items, modify anything if needed, and click <strong>Approve & Save</strong> to update accounts and add stock.</p>
        </div>
      ),
    },
    {
      id: "altc",
      title: "✨ 3. Create Masters on the Fly (Alt + C)",
      content: (
        <div className="space-y-2 text-xs text-foreground/80">
          <p>Whenever you are creating an invoice and realize a customer or product does not exist yet:</p>
          <p>• Press <kbd className="px-1.5 py-0.5 bg-muted rounded font-mono text-foreground">Alt + C</kbd> anywhere on the screen.</p>
          <p>• A quick popup lets you enter the Customer Name, GSTIN, State, or Product HSN and Rate.</p>
          <p>• Hit Save, and the new item is <strong>automatically selected in your active invoice</strong> without losing your work.</p>
        </div>
      ),
    },
    {
      id: "analytics",
      title: "📈 4. Understanding Growth Status & Customer Groups",
      content: (
        <div className="space-y-2 text-xs text-foreground/80">
          <p><strong>• Sales Pace (Booming / Constant / Declining):</strong> We monitor your daily revenue trajectory. If sales are growing faster than previous days, your status is <strong>Booming 🚀</strong>. If sales are slowing down, it alerts you as <strong>Declining 📉</strong> so you can follow up with buyers.</p>
          <p><strong>• Customer Value Groups:</strong></p>
          <p className="pl-2">⭐ <strong>High Value (VIP):</strong> Your most active customers with highest total spend. Prioritize fast fulfillment for them!</p>
          <p className="pl-2">⚡ <strong>Medium Value:</strong> Reliable repeat buyers.</p>
          <p className="pl-2">💤 <strong>Low Value:</strong> Haven't purchased in a while or small volume. Call them to re-engage.</p>
        </div>
      ),
    },
    {
      id: "grid",
      title: "⌨️ 5. Pure Keyboard Data Entry (AG Grid)",
      keywords: "ag grid journal bulk entry keyboard tab dr cr balanced",
      content: (
        <div className="space-y-2 text-xs text-foreground/80">
          <p>Visit <strong>More → Journal Matrix (F7) / AG Grid</strong> for fast multi-line journals or payments:</p>
          <p>• Use <kbd className="px-1.5 py-0.5 bg-muted rounded font-mono text-foreground">Tab</kbd> or <kbd className="px-1.5 py-0.5 bg-muted rounded font-mono text-foreground">Enter</kbd> to move from cell to cell.</p>
          <p>• Type <strong>Dr</strong> or <strong>Cr</strong> to switch column focus.</p>
          <p>• Watch the live <strong>Balanced</strong> indicator at the bottom bar.</p>
          <p>• Press <kbd className="px-1.5 py-0.5 bg-muted rounded font-mono text-foreground">Ctrl + A</kbd> to save immediately.</p>
        </div>
      ),
    },
    {
      id: "payments",
      title: "💸 6. Recording Payments (F5), Receipts (F6) & Contra (F4)",
      keywords: "payment receipt contra bank cash transfer allocation settle bill",
      content: (
        <div className="space-y-2 text-xs text-foreground/80">
          <p><strong>Step 1:</strong> Open <strong>Cash &amp; Bank</strong> or press <kbd className="px-1.5 py-0.5 bg-muted rounded font-mono text-foreground">F5</kbd> (Payment), <kbd className="px-1.5 py-0.5 bg-muted rounded font-mono text-foreground">F6</kbd> (Receipt), or <kbd className="px-1.5 py-0.5 bg-muted rounded font-mono text-foreground">F4</kbd> (Contra).</p>
          <p><strong>Step 2:</strong> Choose the Cash/Bank account and Party ledger, enter the amount, and select pending invoices to settle bill-by-bill (or record as On Account / Advance).</p>
          <p><strong>Step 3:</strong> Save with <kbd className="px-1.5 py-0.5 bg-muted rounded font-mono text-foreground">Ctrl + A</kbd> to update party outstandings and cash/bank balances immediately.</p>
        </div>
      ),
    },
    {
      id: "stmt_recon",
      title: "🔍 7. Reconcile Supplier & Customer Statements",
      keywords: "counterparty statement reconciliation matcher pdf xlsx csv ocr discrepancy tds gst",
      content: (
        <div className="space-y-2 text-xs text-foreground/80">
          <p><strong>Step 1:</strong> Open <strong>More → Statement Reconciliation</strong> (or press <kbd className="px-1.5 py-0.5 bg-muted rounded font-mono text-foreground">Ctrl + K</kbd> and search <em>Statement</em>).</p>
          <p><strong>Step 2:</strong> Click <strong>New Reconciliation</strong>, pick <strong>Supplier</strong> or <strong>Customer</strong>, select the Party Ledger, and set the reporting period.</p>
          <p><strong>Step 3:</strong> Upload the party&apos;s statement (<strong>PDF, XLSX, CSV</strong> — parsed securely in your browser; scanned PDFs &amp; photos supported for subscribed accounts) or use Manual Entry.</p>
          <p><strong>Step 4:</strong> Map columns if needed, click <strong>Generate &amp; Run Matching</strong>, then review exact/suggested matches, TDS/GST differences, missing credit/debit notes, and timing differences before finalizing or exporting PDF/Excel.</p>
        </div>
      ),
    },
    {
      id: "banking",
      title: "🏦 8. Bank Reconciliation & Statement Import",
      keywords: "bank reconciliation statement csv xlsx utr narration auto match",
      content: (
        <div className="space-y-2 text-xs text-foreground/80">
          <p><strong>Step 1:</strong> Go to <strong>More → Bank Reconciliation</strong> and select your Bank Ledger.</p>
          <p><strong>Step 2:</strong> Upload your bank statement (PDF, CSV, or XLSX). SriLekh parses transactions locally and flags duplicates.</p>
          <p><strong>Step 3:</strong> Confirm suggested matches against existing Payment/Receipt vouchers, or create new vouchers directly from unmatched bank lines.</p>
        </div>
      ),
    },
    {
      id: "manufacturing",
      title: "🏭 9. Manufacturing Journal & Bill of Materials (BOM)",
      keywords: "manufacturing bom raw material finished good scrap overhead stock journal production",
      content: (
        <div className="space-y-2 text-xs text-foreground/80">
          <p><strong>Step 1 (Define BOM):</strong> Go to <strong>Inventory → Manufacturing &amp; BOM → BOM Recipes</strong>. Select the Finished Good, set the Output Quantity (Unit of Manufacture), and list all Raw Materials (+ optional scrap %).</p>
          <p><strong>Step 2 (Post Production):</strong> Switch to the <strong>Manufacturing Journal</strong> tab, select the Finished Good and Quantity Produced. SriLekh auto-scales all raw materials from the BOM.</p>
          <p><strong>Step 3 (Overheads &amp; By-Products):</strong> Add factory overheads (Wages, Power) or scrap/by-products. Posting atomically deducts raw materials at FIFO/weighted cost, adds finished goods at the exact effective unit cost, and posts a balanced overhead journal.</p>
        </div>
      ),
    },
    {
      id: "tally_import_export",
      title: "🔄 10. Tally XML Import & Export",
      keywords: "tally xml master transactions import export migration tallyprime",
      content: (
        <div className="space-y-2 text-xs text-foreground/80">
          <p><strong>Importing from Tally:</strong> Go to <strong>Inventory → Import Stock</strong> (or <strong>/import</strong>). Upload Tally&apos;s <code>Master.xml</code> first (ledgers, groups, stock items, opening balances), then upload <code>Transactions.xml</code> (sales, purchases, receipts, payments, journals).</p>
          <p><strong>Exporting to Tally:</strong> Go to <strong>More → Export to Tally XML</strong> (or press <kbd className="px-1.5 py-0.5 bg-muted rounded font-mono text-foreground">Alt + O</kbd>) to download TallyPrime-compatible XML for your CA.</p>
        </div>
      ),
    },
    {
      id: "gst",
      title: "🛡️ 11. GST Filing, GSTR-1, GSTR-2B & E-Invoicing",
      keywords: "gst gstr1 gstr2b gstr3b itc reconciliation eway bill einvoice",
      content: (
        <div className="space-y-2 text-xs text-foreground/80">
          <p><strong>Step 1:</strong> Ensure your company GSTIN is configured in <strong>Settings</strong>.</p>
          <p><strong>Step 2:</strong> Open <strong>GST</strong> from the top navigation bar to view GSTR-1 outward summary, GSTR-3B liability, and GSTR-2B ITC matching.</p>
          <p><strong>Step 3:</strong> Upload your GSTR-2B JSON/Excel to auto-reconcile eligible Input Tax Credit against your purchase bills.</p>
        </div>
      ),
    },
    {
      id: "health_offline",
      title: "🩺 12. Books Health Audit & Offline PWA Mode",
      keywords: "books health audit trial balance offline pwa sync",
      content: (
        <div className="space-y-2 text-xs text-foreground/80">
          <p><strong>Books Health (/health):</strong> Click <strong>Run Audit</strong> anytime to check double-entry equilibrium, duplicate vouchers, negative stock, and GST/TDS anomalies.</p>
          <p><strong>Offline PWA Mode:</strong> Install SriLekh as a desktop/mobile app. Even without internet, you can create sales invoices—your outbox syncs automatically once you reconnect.</p>
        </div>
      ),
    },
  ];

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm animate-in fade-in duration-200 p-4">
      <div className="w-full max-w-3xl bg-card border border-border/80 rounded-2xl shadow-2xl overflow-hidden flex flex-col text-foreground max-h-[85vh]">
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-border/60 bg-muted/20">
          <div className="flex items-center gap-3">
            <span className="px-2.5 py-1 bg-blue-500/10 text-blue-600 dark:text-blue-400 border border-blue-500/25 rounded-md text-xs font-mono font-bold">
              F1
            </span>
            <div>
              <h3 className="text-lg font-bold text-foreground">User Guide & Shortcuts Hub</h3>
              <p className="text-xs text-muted-foreground">Everything you need to master your accounting system</p>
            </div>
          </div>
          <div className="flex items-center gap-3">
            <button
              onClick={() => {
                setIsHelpOpen(false);
                startTour();
              }}
              className="px-3.5 py-1.5 bg-gradient-to-r from-blue-600 to-indigo-600 hover:from-blue-500 hover:to-indigo-500 text-white rounded-xl text-xs font-bold shadow-md shadow-blue-500/20 transition-all flex items-center gap-1.5 cursor-pointer"
            >
              <span>🚀 Start Interactive Tour</span>
            </button>
            <button
              onClick={() => setIsHelpOpen(false)}
              className="text-muted-foreground hover:text-foreground text-sm font-bold p-1.5 rounded-lg hover:bg-muted/70 transition-colors cursor-pointer"
            >
              ✕
            </button>
          </div>
        </div>

        {/* Tab Switcher */}
        <div className="flex border-b border-border/60 bg-muted/10 px-6 pt-2 gap-2">
          <button
            onClick={() => setTab("SHORTCUTS")}
            className={`px-4 py-2 text-xs font-bold border-b-2 transition-all cursor-pointer ${
              tab === "SHORTCUTS"
                ? "border-primary text-primary"
                : "border-transparent text-muted-foreground hover:text-foreground"
            }`}
          >
            ⌨️ Keyboard Shortcuts Cheat Sheet
          </button>
          <button
            onClick={() => setTab("GUIDE")}
            className={`px-4 py-2 text-xs font-bold border-b-2 transition-all cursor-pointer ${
              tab === "GUIDE"
                ? "border-primary text-primary"
                : "border-transparent text-muted-foreground hover:text-foreground"
            }`}
          >
            📚 How-To Tutorials & System Guide
          </button>
        </div>

        {/* Content Body */}
        <div className="p-6 overflow-y-auto space-y-6 flex-1 bg-background/50">
          {tab === "SHORTCUTS" && (
            <div className="space-y-6">
              {categories.map((cat, idx) => (
                <div key={idx} className="space-y-3">
                  <h4 className="text-xs font-bold text-muted-foreground uppercase tracking-wider border-b border-border/60 pb-1.5">
                    {cat.title}
                  </h4>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                    {cat.shortcuts.map((sc, sIdx) => (
                      <div
                        key={sIdx}
                        className={`flex items-center justify-between p-3 rounded-xl border transition-all ${
                          sc.active
                            ? "bg-primary/10 border-primary/30 shadow-xs"
                            : "bg-card hover:bg-muted/40 border-border/70 shadow-2xs"
                        }`}
                      >
                        <div className="space-y-0.5">
                          <div className="flex items-center gap-2">
                            <span className="text-sm font-semibold text-foreground">{sc.label}</span>
                            {sc.active && (
                              <span className="px-1.5 py-0.2 bg-blue-500/20 text-blue-600 dark:text-blue-400 text-[10px] rounded font-semibold">
                                On This Page
                              </span>
                            )}
                          </div>
                          <div className="text-xs text-muted-foreground">{sc.desc}</div>
                        </div>
                        <kbd className="px-2.5 py-1 bg-muted border border-border/80 text-foreground font-mono text-xs font-bold rounded-lg shadow-2xs whitespace-nowrap">
                          {sc.key}
                        </kbd>
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          )}

          {tab === "GUIDE" && (
            <div className="space-y-3">
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 p-3.5 bg-blue-500/10 border border-blue-500/20 rounded-xl text-xs text-blue-600 dark:text-blue-400 font-medium">
                <span>💡 Click any topic below to see step-by-step instructions for SriLekh.</span>
                <input
                  type="text"
                  value={guideQuery}
                  onChange={(e) => setGuideQuery(e.target.value)}
                  placeholder="Search guide (e.g. BOM, GST, Statement)..."
                  className="px-3 py-1.5 rounded-lg border border-blue-500/30 bg-background text-foreground text-xs w-full sm:w-64"
                />
              </div>

              {tutorials
                .filter((item) => {
                  const q = guideQuery.trim().toLowerCase();
                  if (!q) return true;
                  return (
                    item.title.toLowerCase().includes(q) ||
                    ((item as { keywords?: string }).keywords || "").toLowerCase().includes(q)
                  );
                })
                .map((item) => (
                <div
                  key={item.id}
                  className="bg-card border border-border/70 rounded-xl overflow-hidden shadow-2xs transition-colors"
                >
                  <button
                    onClick={() => setExpandedTopic(expandedTopic === item.id ? "" : item.id)}
                    className="w-full text-left p-4 font-semibold text-sm text-foreground hover:bg-muted/40 flex items-center justify-between transition-colors cursor-pointer"
                  >
                    <span>{item.title}</span>
                    <span className="text-muted-foreground text-xs">{expandedTopic === item.id ? "▲ Collapse" : "▼ Read"}</span>
                  </button>
                  {expandedTopic === item.id && (
                    <div className="p-4 pt-1 border-t border-border/40 text-xs text-muted-foreground leading-relaxed">
                      {item.content}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="px-6 py-3 bg-muted/30 border-t border-border/60 text-xs text-muted-foreground flex items-center justify-between">
          <span>Press <kbd className="px-1.5 py-0.5 bg-muted border border-border/60 rounded font-mono text-foreground font-semibold">Esc</kbd> anytime to close</span>
          <span className="font-mono text-[11px] text-muted-foreground/80">SriLekh Keyboard Platform</span>
        </div>
      </div>
    </div>
  );
}
