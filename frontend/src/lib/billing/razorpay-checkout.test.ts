import assert from "node:assert/strict";
import { describe, it, afterEach } from "node:test";
import {
  openRazorpayCheckout,
  RazorpayErrorPayload,
  RazorpayPaymentSuccessPayload,
} from "./razorpay-checkout";

type MockRazorpayHandlerMap = Record<string, (payload: { error?: RazorpayErrorPayload }) => void>;

interface MockModalOptions {
  key: string;
  amount: number;
  currency: string;
  order_id: string;
  handler: (payload: RazorpayPaymentSuccessPayload) => void;
  modal: { ondismiss: () => void };
}

describe("Razorpay Standard Checkout Wrapper", () => {
  const globalStore = globalThis as { window?: unknown };
  const originalWindow = globalStore.window;
  const originalEnvKey = process.env.NEXT_PUBLIC_RAZORPAY_KEY_ID;

  afterEach(() => {
    if (originalWindow === undefined) {
      delete globalStore.window;
    } else {
      globalStore.window = originalWindow;
    }
    if (originalEnvKey === undefined) {
      delete process.env.NEXT_PUBLIC_RAZORPAY_KEY_ID;
    } else {
      process.env.NEXT_PUBLIC_RAZORPAY_KEY_ID = originalEnvKey;
    }
  });

  it("rejects orders missing Razorpay key or below 100 paise minimum", async () => {
    delete process.env.NEXT_PUBLIC_RAZORPAY_KEY_ID;
    let capturedError: RazorpayErrorPayload | Error | null = null;
    await openRazorpayCheckout({
      key: "",
      amount: 70682,
      currency: "INR",
      orderId: "order_test_123",
      onSuccess: () => {},
      onError: (err) => {
        capturedError = err;
      },
    });
    assert.ok(capturedError instanceof Error);
    assert.match(capturedError.message, /public key is missing/i);

    let amountError: RazorpayErrorPayload | Error | null = null;
    await openRazorpayCheckout({
      key: "rzp_test_unit_only",
      amount: 99,
      currency: "INR",
      orderId: "order_test_123",
      onSuccess: () => {},
      onError: (err) => {
        amountError = err;
      },
    });
    assert.ok(amountError instanceof Error);
    assert.match(amountError.message, /Invalid payment order parameters/i);
  });

  it("opens Razorpay modal, forwards payment verification payload, and isolates payment.failed from dismiss", async () => {
    const handlers: MockRazorpayHandlerMap = {};
    let capturedOptions: MockModalOptions | null = null;

    class MockRazorpay {
      constructor(opts: Record<string, unknown>) {
        capturedOptions = opts as unknown as MockModalOptions;
      }
      on(event: string, cb: (payload: { error?: RazorpayErrorPayload }) => void) {
        handlers[event] = cb;
      }
      open() {}
    }

    globalStore.window = { Razorpay: MockRazorpay };

    let verifiedPayload: RazorpayPaymentSuccessPayload | null = null;
    let dismissedCount = 0;
    let failedPayload: RazorpayErrorPayload | Error | null = null;

    await openRazorpayCheckout({
      key: "rzp_test_unit_only",
      amount: 176882,
      currency: "INR",
      orderId: "order_growth_123",
      onSuccess: (res) => {
        verifiedPayload = res;
      },
      onDismiss: () => {
        dismissedCount += 1;
      },
      onError: (err) => {
        failedPayload = err;
      },
    });

    assert.ok(capturedOptions);
    assert.equal(capturedOptions.key, "rzp_test_unit_only");
    assert.equal(capturedOptions.order_id, "order_growth_123");
    assert.equal(capturedOptions.amount, 176882);

    // 1. Trigger user dismiss prior to payment
    capturedOptions.modal.ondismiss();
    assert.equal(dismissedCount, 1);

    // 2. Trigger payment.failed followed by modal close: onDismiss must NOT erase the failure
    handlers["payment.failed"]({ error: { description: "Card declined" } });
    capturedOptions.modal.ondismiss();
    assert.deepEqual(failedPayload, { description: "Card declined" });
    assert.equal(dismissedCount, 1);

    // 3. Trigger handler success
    capturedOptions.handler({
      razorpay_order_id: "order_growth_123",
      razorpay_payment_id: "pay_growth_456",
      razorpay_signature: "sig_789",
    });
    assert.deepEqual(verifiedPayload, {
      razorpay_order_id: "order_growth_123",
      razorpay_payment_id: "pay_growth_456",
      razorpay_signature: "sig_789",
    });
  });
});
