import test from "node:test";
import assert from "node:assert/strict";
import {
  sanitizePhoneInput,
  sanitizeGstinInput,
  sanitizeIfscInput,
  sanitizeDigitsInput,
  validateEmail,
  validatePhone,
  validateGSTIN,
  validatePAN,
  validateIFSC,
  validateUPI,
  validateBankAccountNumber,
  validatePincode,
  validateHSN,
  validatePercentage,
  validateNumberRange,
  validateWebsiteUrl,
  validatePassword,
  validatePartyForm,
} from "./form-validators";

test("Input sanitizers enforce safe formatting and length limits", () => {
  // Rejects letters and truncates excessive digits like 23-digit phone input
  assert.equal(sanitizePhoneInput("11121313121321231132132"), "111213131213212");
  assert.equal(sanitizePhoneInput("+91 98765-43210abc"), "+91 98765-43210");
  assert.equal(sanitizePhoneInput("987+654"), "987654");

  assert.equal(sanitizeGstinInput("27aadcb2230m1zt-extra"), "27AADCB2230M1ZT");
  assert.equal(sanitizeIfscInput("hdfc0001234extra"), "HDFC0001234");
  assert.equal(sanitizeDigitsInput("201301abc", 6), "201301");
});

test("Phone validation accepts valid Indian/E.164 formats and rejects garbage", () => {
  assert.equal(validatePhone(""), undefined);
  assert.ok(validatePhone("", { required: true }));

  // Valid numbers
  assert.equal(validatePhone("9876543210"), undefined);
  assert.equal(validatePhone("+91 98765 43210"), undefined);
  assert.equal(validatePhone("09876543210"), undefined);
  assert.equal(validatePhone("011-23456789"), undefined);
  assert.equal(validatePhone("0522-2234567"), undefined);
  assert.equal(validatePhone("18001234567"), undefined);
  assert.equal(validatePhone("+1 415 555 2671"), undefined);

  // Invalid numbers (including exact bug from screenshot)
  assert.ok(validatePhone("11121313121321231132132"));
  assert.ok(validatePhone("12345"));
  assert.ok(validatePhone("5123456789"));
  assert.ok(validatePhone("0000000000"));
  assert.ok(validatePhone("98765abcde"));
});

test("Email validation rejects malformed values like mmmmmmmmm", () => {
  assert.equal(validateEmail(""), undefined);
  assert.ok(validateEmail("", { required: true }));

  assert.equal(validateEmail("billing@acme.co.in"), undefined);
  assert.equal(validateEmail("user+gst@srilekh-sandbox.local"), undefined);

  assert.ok(validateEmail("mmmmmmmmm"));
  assert.ok(validateEmail("invalid@"));
  assert.ok(validateEmail("invalid@domain"));
  assert.ok(validateEmail("bad..dots@domain.com"));
  assert.ok(validateEmail("bad@domain.c"));
});

test("GSTIN, PAN, IFSC, UPI, Bank Account, HSN, PIN, URL, Password validators", () => {
  assert.equal(validateGSTIN("27AADCB2230M1ZT", { stateCode: "27" }), undefined);
  assert.ok(validateGSTIN("27AADCB2230M1Z"));
  assert.ok(validateGSTIN("00AADCB2230M1ZT"));
  assert.ok(validateGSTIN("27AADCB2230M1ZT", { stateCode: "09" }));

  assert.equal(validatePAN("AADCB2230M"), undefined);
  assert.ok(validatePAN("AADCB223"));

  assert.equal(validateIFSC("HDFC0001234"), undefined);
  assert.ok(validateIFSC("HDFC1001234"));

  assert.equal(validateUPI("merchant@okhdfcbank"), undefined);
  assert.ok(validateUPI("not-a-upi-id"));

  assert.equal(validateBankAccountNumber("50200012345678"), undefined);
  assert.ok(validateBankAccountNumber("123"));
  assert.ok(validateBankAccountNumber("ACC1234567"));

  assert.equal(validatePincode("201301"), undefined);
  assert.ok(validatePincode("012345"));

  assert.equal(validateHSN("8482"), undefined);
  assert.equal(validateHSN("84821010"), undefined);
  assert.ok(validateHSN("84"));

  assert.equal(validatePercentage("12.5", "Discount"), undefined);
  assert.ok(validatePercentage("-1", "Discount"));
  assert.ok(validatePercentage("101", "Discount"));

  assert.equal(validateNumberRange("1000", "Credit limit", { min: 0 }), undefined);
  assert.ok(validateNumberRange("-50", "Credit limit", { min: 0 }));

  assert.equal(validateWebsiteUrl("https://www.srilekh.com"), undefined);
  assert.ok(validateWebsiteUrl("not a url"));

  assert.equal(validatePassword("StrongPass1"), undefined);
  assert.ok(validatePassword("short"));
});

test("Party form validation catches mismatched states, bad contacts, and broken opening rows", () => {
  const badErrors = validatePartyForm({
    name: " ",
    gstin: "27AADCB2230M1ZT",
    state_code: "09",
    phone: "11121313121321231132132",
    email: "mmmmmmmmm",
    discount_percent: "150",
    credit_limit: "-100",
    opening_balance: "500",
    has_opening_balance: true,
    tracking_mode: "INVOICES",
    pending_rows: [
      { docNumber: "INV-1", voucher_date: "2026-05-10", due_date: "2026-05-01", amount: "500" },
    ],
  });

  assert.ok(badErrors.name);
  assert.ok(badErrors.gstin);
  assert.ok(badErrors.phone);
  assert.ok(badErrors.email);
  assert.ok(badErrors.discount_percent);
  assert.ok(badErrors.credit_limit);
  assert.ok(badErrors.pending_rows);

  const cleanErrors = validatePartyForm({
    name: "Annapurna Industrial Supplies",
    gstin: "09AADCB2230M1Z7",
    state_code: "09",
    phone: "9876543210",
    email: "accounts@annapurna.in",
    discount_percent: "5",
    credit_limit: "100000",
    credit_period_days: "30",
    opening_balance: "500",
    has_opening_balance: true,
    tracking_mode: "INVOICES",
    pending_rows: [
      { docNumber: "INV-1", voucher_date: "2026-04-01", due_date: "2026-04-30", amount: "500" },
    ],
  });

  assert.deepEqual(cleanErrors, {});
});
