"use client";

export interface RazorpayPaymentSuccessPayload {
  razorpay_order_id?: string;
  razorpay_subscription_id?: string;
  razorpay_payment_id: string;
  razorpay_signature: string;
}

export interface RazorpayErrorPayload {
  code?: string;
  description?: string;
  source?: string;
  step?: string;
  reason?: string;
  message?: string;
  metadata?: Record<string, string | number | boolean>;
}

interface RazorpayInstance {
  on: (event: string, callback: (response: { error?: RazorpayErrorPayload }) => void) => void;
  open: () => void;
}

interface RazorpayConstructor {
  new (options: Record<string, unknown>): RazorpayInstance;
}

declare global {
  interface Window {
    Razorpay?: RazorpayConstructor;
  }
}

export interface RazorpayCheckoutOptions {
  key: string;
  amount?: number;
  currency?: string;
  orderId?: string;
  subscriptionId?: string;
  name?: string;
  description?: string;
  prefill?: {
    name?: string;
    email?: string;
    contact?: string;
  };
  notes?: Record<string, string | number | boolean>;
  onSuccess: (paymentData: RazorpayPaymentSuccessPayload) => void;
  onError?: (err: RazorpayErrorPayload | Error) => void;
  onDismiss?: () => void;
}

/**
 * Dynamically loads the official Razorpay Checkout.js script.
 */
const RAZORPAY_SCRIPT_SRC = "https://checkout.razorpay.com/v1/checkout.js";
let scriptLoadPromise: Promise<boolean> | null = null;

export function loadRazorpayScript(): Promise<boolean> {
  if (typeof window === "undefined") {
    return Promise.resolve(false);
  }

  if (window.Razorpay) {
    return Promise.resolve(true);
  }

  if (scriptLoadPromise) {
    return scriptLoadPromise;
  }

  scriptLoadPromise = new Promise((resolve) => {
    const existing = document.querySelector<HTMLScriptElement>(`script[src="${RAZORPAY_SCRIPT_SRC}"]`);
    if (existing) {
      if (window.Razorpay) {
        scriptLoadPromise = null;
        resolve(true);
        return;
      }
      // Remove stale failed tag before retrying
      existing.remove();
    }

    const script = document.createElement("script");
    script.src = RAZORPAY_SCRIPT_SRC;
    script.async = true;
    script.onload = () => {
      scriptLoadPromise = null;
      resolve(Boolean(window.Razorpay));
    };
    script.onerror = () => {
      console.error("Failed to load Razorpay Checkout script.");
      script.remove();
      scriptLoadPromise = null;
      resolve(false);
    };
    document.body.appendChild(script);
  });

  return scriptLoadPromise;
}

/**
 * Opens Razorpay standard checkout modal.
 */
export async function openRazorpayCheckout(options: RazorpayCheckoutOptions): Promise<void> {
  const publishableKey = (options.key || process.env.NEXT_PUBLIC_RAZORPAY_KEY_ID || "").trim();
  if (!publishableKey) {
    const err = new Error("Razorpay public key is missing. Please contact support.");
    if (options.onError) {
      options.onError(err);
    }
    return;
  }

  const isSubscription = Boolean(options.subscriptionId && options.subscriptionId.trim());
  if (!isSubscription && (!options.orderId || !Number.isFinite(options.amount) || (options.amount ?? 0) < 100)) {
    const err = new Error("Invalid payment order parameters.");
    if (options.onError) {
      options.onError(err);
    }
    return;
  }

  const loaded = await loadRazorpayScript();
  if (!loaded || !window.Razorpay) {
    const err = new Error("Unable to initialize Razorpay payment checkout. Please check your internet connection.");
    if (options.onError) {
      options.onError(err);
    } else {
      alert(err.message);
    }
    return;
  }

  let paymentSucceeded = false;
  let paymentFailed = false;

  const rzpOptions: Record<string, unknown> = {
    key: publishableKey,
    name: options.name || "SriLekh Accounting",
    description: options.description || "SriLekh Cloud Subscription",
    prefill: {
      name: options.prefill?.name || "",
      email: options.prefill?.email || "",
      contact: options.prefill?.contact || "",
    },
    notes: options.notes || {},
    theme: {
      color: "#162C5B",
    },
    handler: function (response: RazorpayPaymentSuccessPayload) {
      paymentSucceeded = true;
      options.onSuccess({
        razorpay_order_id: response.razorpay_order_id,
        razorpay_subscription_id: response.razorpay_subscription_id || options.subscriptionId,
        razorpay_payment_id: response.razorpay_payment_id,
        razorpay_signature: response.razorpay_signature,
      });
    },
    modal: {
      ondismiss: function () {
        if (!paymentSucceeded && !paymentFailed && options.onDismiss) {
          options.onDismiss();
        }
      },
    },
  };

  if (isSubscription) {
    rzpOptions.subscription_id = options.subscriptionId;
  } else {
    rzpOptions.amount = Math.round(options.amount || 0);
    rzpOptions.currency = options.currency || "INR";
    rzpOptions.order_id = options.orderId;
  }

  try {
    const razorpayInstance = new window.Razorpay(rzpOptions);
    razorpayInstance.on("payment.failed", function (response: { error?: RazorpayErrorPayload }) {
      paymentFailed = true;
      if (options.onError) {
        options.onError(
          response?.error || { description: "Payment failed inside Razorpay checkout." }
        );
      }
    });

    razorpayInstance.open();
  } catch (err: unknown) {
    if (options.onError) {
      options.onError(err instanceof Error ? err : new Error("Failed to open Razorpay checkout modal."));
    }
  }
}
