/**
 * Authoritative Indian Date & Numbering System Formatters
 * - Dates: DD/MM/YYYY (en-IN)
 * - Numbers / Currency: Indian numbering system (Lakhs & Crores, en-IN), never Millions/Billions
 */

export function formatIndianDate(value: string | Date | null | undefined, fallback = "—"): string {
  if (!value) return fallback;
  if (value instanceof Date) {
    if (Number.isNaN(value.getTime())) return fallback;
    return value.toLocaleDateString("en-IN", {
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
    });
  }
  const str = String(value).trim();
  if (!str) return fallback;

  // Fast deterministic parse for YYYY-MM-DD (avoids timezone off-by-one shifts)
  const isoDateMatch = /^(\d{4})-(\d{2})-(\d{2})$/.exec(str);
  if (isoDateMatch) {
    const [, yyyy, mm, dd] = isoDateMatch;
    return `${dd}/${mm}/${yyyy}`;
  }

  const parsed = new Date(str);
  if (Number.isNaN(parsed.getTime())) return str;
  return parsed.toLocaleDateString("en-IN", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
  });
}

export function formatIndianDateTime(value: string | Date | null | undefined, fallback = "—"): string {
  if (!value) return fallback;
  const parsed = value instanceof Date ? value : new Date(String(value));
  if (Number.isNaN(parsed.getTime())) return fallback;
  return parsed.toLocaleString("en-IN", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: true,
  });
}

export function formatIndianNumber(value: number | string | null | undefined, decimals = 2): string {
  const num = Number(value ?? 0);
  if (!Number.isFinite(num)) return "0";
  return num.toLocaleString("en-IN", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

export function formatINR(value: number | string | null | undefined, decimals = 2): string {
  const num = Number(value ?? 0);
  if (!Number.isFinite(num)) return "₹0.00";
  const sign = num < 0 ? "-" : "";
  return `${sign}₹${Math.abs(num).toLocaleString("en-IN", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  })}`;
}

export function formatIndianCompact(value: number | string | null | undefined, decimals = 2): string {
  const num = Number(value ?? 0);
  if (!Number.isFinite(num)) return "₹0";
  const abs = Math.abs(num);
  const sign = num < 0 ? "-" : "";

  if (abs >= 1_00_00_000) {
    return `${sign}₹${(abs / 1_00_00_000).toFixed(decimals)} Cr`;
  }
  if (abs >= 1_00_000) {
    return `${sign}₹${(abs / 1_00_000).toFixed(decimals)} L`;
  }
  if (abs >= 1_000) {
    return `${sign}₹${(abs / 1_000).toFixed(1)} K`;
  }
  return `${sign}₹${Math.round(abs).toLocaleString("en-IN")}`;
}
