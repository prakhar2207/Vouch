import { getStateByCode } from "@/utils/gstStates";

export const FORM_MAX_LENGTHS = {
  name: 255,
  gstin: 15,
  pan: 10,
  phone: 20,
  email: 254,
  address: 1000,
  ifsc: 11,
  bankAccount: 20,
  upiId: 100,
  pincode: 6,
  hsn: 8,
  website: 255,
  utr: 64,
  docNumber: 64,
} as const;

const GSTIN_REGEX = /^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$/;
const PAN_REGEX = /^[A-Z]{5}[0-9]{4}[A-Z]$/;
const IFSC_REGEX = /^[A-Z]{4}0[A-Z0-9]{6}$/;
const UPI_REGEX = /^[a-zA-Z0-9._-]{2,256}@[a-zA-Z0-9.-]{2,64}$/;
const EMAIL_REGEX = /^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/;
const PINCODE_REGEX = /^[1-9][0-9]{5}$/;
const HSN_REGEX = /^\d{4,8}$/;
const BANK_ACCOUNT_REGEX = /^\d{6,20}$/;

const INDIAN_MOBILE_REGEX = /^(?:\+?91|0)?[6-9]\d{9}$/;
const INDIAN_LANDLINE_REGEX = /^0[1-9]\d{8,9}$/;
const INDIAN_TOLL_FREE_REGEX = /^18[06]0\d{6,7}$/;
const INTL_E164_REGEX = /^\+(?!91)[1-9]\d{7,14}$/;

export function sanitizeGstinInput(value: string): string {
  return (value || "").toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, FORM_MAX_LENGTHS.gstin);
}

export function sanitizePanInput(value: string): string {
  return (value || "").toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, FORM_MAX_LENGTHS.pan);
}

export function sanitizeIfscInput(value: string): string {
  return (value || "").toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, FORM_MAX_LENGTHS.ifsc);
}

export function sanitizeDigitsInput(value: string, maxLength: number): string {
  return (value || "").replace(/\D/g, "").slice(0, maxLength);
}

export function sanitizePhoneInput(value: string): string {
  const raw = value || "";
  let out = "";
  let digits = 0;

  for (let i = 0; i < raw.length; i += 1) {
    const ch = raw[i];
    if (ch >= "0" && ch <= "9") {
      if (digits >= 15) continue;
      digits += 1;
      out += ch;
    } else if (ch === "+" && out.length === 0) {
      out += ch;
    } else if (ch === " " || ch === "-" || ch === "(" || ch === ")") {
      out += ch;
    }
    if (out.length >= FORM_MAX_LENGTHS.phone) break;
  }

  return out;
}

export function validateTextField(
  value: string,
  label: string,
  opts: { required?: boolean; minLength?: number; maxLength?: number } = {}
): string | undefined {
  const clean = (value || "").trim();
  const maxLength = opts.maxLength ?? FORM_MAX_LENGTHS.name;

  if (!clean) {
    return opts.required ? `${label} is required.` : undefined;
  }
  if (opts.minLength && clean.length < opts.minLength) {
    return `${label} must be at least ${opts.minLength} characters.`;
  }
  if (clean.length > maxLength) {
    return `${label} must be ${maxLength} characters or fewer.`;
  }
  return undefined;
}

export function validateEmail(
  value: string,
  opts: { required?: boolean } = {}
): string | undefined {
  const clean = (value || "").trim();
  if (!clean) {
    return opts.required ? "Email address is required." : undefined;
  }
  if (clean.length > FORM_MAX_LENGTHS.email) {
    return `Email address must be ${FORM_MAX_LENGTHS.email} characters or fewer.`;
  }
  if (!EMAIL_REGEX.test(clean) || clean.includes("..")) {
    return "Enter a valid email address (e.g. name@company.com).";
  }
  const [localPart, domainPart] = clean.split("@");
  if (!localPart || !domainPart || localPart.length > 64 || localPart.startsWith(".") || localPart.endsWith(".")) {
    return "Enter a valid email address (e.g. name@company.com).";
  }
  const domainLabels = domainPart.split(".");
  if (domainLabels.some((lbl) => !lbl || lbl.startsWith("-") || lbl.endsWith("-"))) {
    return "Enter a valid email address (e.g. name@company.com).";
  }
  return undefined;
}

export function validatePhone(
  value: string,
  opts: { required?: boolean } = {}
): string | undefined {
  const clean = (value || "").trim();
  if (!clean) {
    return opts.required ? "Phone number is required." : undefined;
  }
  if (clean.length > FORM_MAX_LENGTHS.phone) {
    return `Phone number must be ${FORM_MAX_LENGTHS.phone} characters or fewer.`;
  }
  if (/[^0-9+\-\s()]/.test(clean)) {
    return "Phone number may only contain digits, spaces, hyphens, parentheses, and a leading +.";
  }
  if (clean.indexOf("+", 1) !== -1) {
    return "Enter a valid phone number (+ may appear only at the beginning).";
  }

  const compact = clean.replace(/[\s()-]/g, "");
  const digitsOnly = compact.replace(/\D/g, "");
  if (!digitsOnly || /^0+$/.test(digitsOnly)) {
    return "Enter a valid 10-digit Indian mobile or STD landline number.";
  }
  if (digitsOnly.length > 15) {
    return "Phone number cannot exceed 15 digits.";
  }

  const isValid =
    INDIAN_MOBILE_REGEX.test(compact) ||
    INDIAN_LANDLINE_REGEX.test(compact) ||
    INDIAN_TOLL_FREE_REGEX.test(compact) ||
    INTL_E164_REGEX.test(compact);

  if (!isValid) {
    return "Enter a valid 10-digit mobile (e.g. 9876543210), +91 mobile, or STD landline (e.g. 011-23456789).";
  }
  return undefined;
}

export function validateStateCode(
  value: string,
  opts: { required?: boolean } = {}
): string | undefined {
  const clean = (value || "").trim();
  if (!clean) {
    return opts.required ? "Please select a valid State / Union Territory." : undefined;
  }
  if (!getStateByCode(clean)) {
    return `Invalid GST state code "${clean}".`;
  }
  return undefined;
}

export function validateGSTIN(
  value: string,
  opts: { required?: boolean; stateCode?: string } = {}
): string | undefined {
  const clean = (value || "").trim().toUpperCase();
  if (!clean) {
    return opts.required ? "15-digit GSTIN is required." : undefined;
  }
  if (clean.length !== FORM_MAX_LENGTHS.gstin) {
    return "GSTIN must be exactly 15 characters (e.g. 27AADCB2230M1ZT).";
  }
  if (!GSTIN_REGEX.test(clean)) {
    return "Invalid GSTIN format. Expected 2-digit state + 10-char PAN + entity + Z + check digit.";
  }

  const gstStateCode = clean.slice(0, 2);
  const gstState = getStateByCode(gstStateCode);
  if (!gstState) {
    return `GSTIN state code "${gstStateCode}" is not a recognized Indian GST state code.`;
  }

  const selectedState = (opts.stateCode || "").trim();
  if (selectedState && selectedState.padStart(2, "0") !== gstStateCode) {
    const selected = getStateByCode(selectedState);
    return `GSTIN starts with ${gstStateCode} (${gstState.name}), which does not match selected state ${selected ? `${selected.code} (${selected.name})` : selectedState}.`;
  }

  return undefined;
}

export function validatePAN(
  value: string,
  opts: { required?: boolean } = {}
): string | undefined {
  const clean = (value || "").trim().toUpperCase();
  if (!clean) {
    return opts.required ? "10-character PAN is required." : undefined;
  }
  if (!PAN_REGEX.test(clean)) {
    return "Enter a valid 10-character PAN (e.g. AADCB2230M).";
  }
  return undefined;
}

export function validateIFSC(
  value: string,
  opts: { required?: boolean } = {}
): string | undefined {
  const clean = (value || "").trim().toUpperCase();
  if (!clean) {
    return opts.required ? "IFSC code is required." : undefined;
  }
  if (!IFSC_REGEX.test(clean)) {
    return "Enter a valid 11-character IFSC (e.g. HDFC0001234, 5th character must be 0).";
  }
  return undefined;
}

export function validateUPI(
  value: string,
  opts: { required?: boolean } = {}
): string | undefined {
  const clean = (value || "").trim();
  if (!clean) {
    return opts.required ? "UPI ID / VPA is required." : undefined;
  }
  if (clean.length > FORM_MAX_LENGTHS.upiId) {
    return `UPI ID must be ${FORM_MAX_LENGTHS.upiId} characters or fewer.`;
  }
  if (!UPI_REGEX.test(clean)) {
    return "Enter a valid UPI ID / VPA (e.g. business@okhdfcbank).";
  }
  return undefined;
}

export function validateBankAccountNumber(
  value: string,
  opts: { required?: boolean } = {}
): string | undefined {
  const clean = (value || "").replace(/\s+/g, "");
  if (!clean) {
    return opts.required ? "Bank account number is required." : undefined;
  }
  if (!BANK_ACCOUNT_REGEX.test(clean)) {
    return "Bank account number must contain 6 to 20 digits only.";
  }
  return undefined;
}

export function validatePincode(
  value: string,
  opts: { required?: boolean } = {}
): string | undefined {
  const clean = (value || "").trim();
  if (!clean) {
    return opts.required ? "PIN code is required." : undefined;
  }
  if (!PINCODE_REGEX.test(clean)) {
    return "Enter a valid 6-digit Indian PIN code (cannot start with 0).";
  }
  return undefined;
}

export function validateHSN(
  value: string,
  opts: { required?: boolean } = {}
): string | undefined {
  const clean = (value || "").trim();
  if (!clean) {
    return opts.required ? "HSN / SAC code is required." : undefined;
  }
  if (!HSN_REGEX.test(clean)) {
    return "HSN / SAC code must be 4 to 8 digits (e.g. 8482 or 84821010).";
  }
  return undefined;
}

export function validateNumberRange(
  value: string | number,
  label: string,
  opts: { required?: boolean; min?: number; max?: number; positiveOnly?: boolean; integer?: boolean } = {}
): string | undefined {
  const raw = value === null || value === undefined ? "" : String(value).trim();
  if (!raw) {
    return opts.required ? `${label} is required.` : undefined;
  }
  const num = Number(raw);
  if (!Number.isFinite(num)) {
    return `${label} must be a valid number.`;
  }
  if (opts.integer && !Number.isInteger(num)) {
    return `${label} must be a whole number.`;
  }
  if (opts.positiveOnly && num <= 0) {
    return `${label} must be greater than zero.`;
  }
  if (opts.min !== undefined && num < opts.min) {
    return `${label} cannot be less than ${opts.min}.`;
  }
  if (opts.max !== undefined && num > opts.max) {
    return `${label} cannot exceed ${opts.max}.`;
  }
  return undefined;
}

export function validatePercentage(
  value: string | number,
  label: string,
  opts: { required?: boolean; min?: number; max?: number } = {}
): string | undefined {
  return validateNumberRange(value, label, {
    required: opts.required,
    min: opts.min ?? 0,
    max: opts.max ?? 100,
  });
}

export function validateWebsiteUrl(
  value: string,
  opts: { required?: boolean } = {}
): string | undefined {
  const clean = (value || "").trim();
  if (!clean) {
    return opts.required ? "Website URL is required." : undefined;
  }
  if (clean.length > FORM_MAX_LENGTHS.website) {
    return `Website URL must be ${FORM_MAX_LENGTHS.website} characters or fewer.`;
  }
  const normalized = /^https?:\/\//i.test(clean) ? clean : `https://${clean}`;
  try {
    const parsed = new URL(normalized);
    if (!parsed.hostname || !parsed.hostname.includes(".")) {
      return "Enter a valid website URL (e.g. https://www.company.com).";
    }
    return undefined;
  } catch {
    return "Enter a valid website URL (e.g. https://www.company.com).";
  }
}

export function validatePassword(
  value: string,
  opts: { required?: boolean; minLength?: number } = {}
): string | undefined {
  const minLength = opts.minLength ?? 8;
  if (!value) {
    return opts.required ? "Password is required." : undefined;
  }
  if (value.length < minLength) {
    return `Password must be at least ${minLength} characters.`;
  }
  return undefined;
}

export interface PendingOpeningRowInput {
  docNumber: string;
  voucher_date: string;
  due_date: string;
  amount: string;
}

export interface PartyFormInput {
  name: string;
  nameLabel?: string;
  gstin: string;
  state_code: string;
  phone: string;
  email: string;
  address?: string;
  discount_percent?: string;
  credit_limit?: string;
  credit_period_days?: string;
  opening_balance?: string;
  has_opening_balance?: boolean;
  tracking_mode?: "TOTAL" | "INVOICES" | "BILLS";
  pending_rows?: PendingOpeningRowInput[];
  rowLabel?: string;
}

export type PartyFormErrors = Partial<
  Record<
    | "name"
    | "gstin"
    | "state_code"
    | "phone"
    | "email"
    | "address"
    | "discount_percent"
    | "credit_limit"
    | "credit_period_days"
    | "opening_balance"
    | "pending_rows",
    string
  >
>;

export function validatePartyForm(input: PartyFormInput): PartyFormErrors {
  const errors: PartyFormErrors = {};
  const nameErr = validateTextField(input.name, input.nameLabel || "Party name", {
    required: true,
    maxLength: FORM_MAX_LENGTHS.name,
  });
  if (nameErr) errors.name = nameErr;

  const gstinErr = validateGSTIN(input.gstin, { stateCode: input.state_code });
  if (gstinErr) errors.gstin = gstinErr;

  const stateErr = validateStateCode(input.state_code);
  if (stateErr) errors.state_code = stateErr;

  const phoneErr = validatePhone(input.phone);
  if (phoneErr) errors.phone = phoneErr;

  const emailErr = validateEmail(input.email);
  if (emailErr) errors.email = emailErr;

  if (input.address !== undefined) {
    const addrErr = validateTextField(input.address, "Billing address", {
      maxLength: FORM_MAX_LENGTHS.address,
    });
    if (addrErr) errors.address = addrErr;
  }

  if (input.discount_percent !== undefined) {
    const discErr = validatePercentage(input.discount_percent, "Default discount (%)");
    if (discErr) errors.discount_percent = discErr;
  }

  if (input.credit_limit !== undefined) {
    const limitErr = validateNumberRange(input.credit_limit, "Credit limit", { min: 0 });
    if (limitErr) errors.credit_limit = limitErr;
  }

  if (input.credit_period_days !== undefined) {
    const daysErr = validateNumberRange(input.credit_period_days, "Credit period (days)", {
      min: 0,
      max: 3650,
      integer: true,
    });
    if (daysErr) errors.credit_period_days = daysErr;
  }

  if (input.opening_balance !== undefined) {
    const requirePositiveOpening = Boolean(input.has_opening_balance);
    const opErr = validateNumberRange(input.opening_balance, "Opening balance", {
      required: requirePositiveOpening,
      positiveOnly: requirePositiveOpening,
      min: 0,
    });
    if (opErr) errors.opening_balance = opErr;
  }

  if (
    input.has_opening_balance &&
    (input.tracking_mode === "INVOICES" || input.tracking_mode === "BILLS") &&
    input.pending_rows
  ) {
    const rowLabel = input.rowLabel || "Invoice";
    const activeRows = input.pending_rows.filter(
      (r) => r.docNumber.trim() || (parseFloat(r.amount) || 0) > 0
    );
    if (activeRows.length === 0) {
      errors.pending_rows = `Enter at least one pending ${rowLabel.toLowerCase()} with an amount.`;
    } else {
      for (let i = 0; i < activeRows.length; i += 1) {
        const row = activeRows[i];
        const amt = parseFloat(row.amount);
        if (!row.docNumber.trim()) {
          errors.pending_rows = `Row ${i + 1}: ${rowLabel} number is required.`;
          break;
        }
        if (!Number.isFinite(amt) || amt <= 0) {
          errors.pending_rows = `Row ${i + 1}: ${rowLabel} amount must be greater than zero.`;
          break;
        }
        if (row.voucher_date && row.due_date && row.due_date < row.voucher_date) {
          errors.pending_rows = `Row ${i + 1}: Due date cannot be earlier than ${rowLabel.toLowerCase()} date.`;
          break;
        }
      }
      if (!errors.pending_rows) {
        const opAmt = parseFloat(input.opening_balance || "0") || 0;
        const rowsSum = activeRows.reduce((sum, r) => sum + (parseFloat(r.amount) || 0), 0);
        if (opAmt > 0 && Math.abs(opAmt - rowsSum) >= 0.01) {
          errors.pending_rows = `${rowLabel}s total (₹${rowsSum.toFixed(2)}) must match opening balance (₹${opAmt.toFixed(2)}).`;
        }
      }
    }
  }

  return errors;
}

export function getFirstValidationError(errors: Record<string, string | undefined>): string | undefined {
  for (const val of Object.values(errors)) {
    if (val) return val;
  }
  return undefined;
}
