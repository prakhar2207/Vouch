import { describe, it } from "node:test";
import assert from "node:assert/strict";
import {
  formatIndianDate,
  formatIndianNumber,
  formatINR,
  formatIndianCompact,
} from "./indianFormat";

describe("Indian Date & Currency Formatting", () => {
  it("formats ISO YYYY-MM-DD dates as DD/MM/YYYY", () => {
    assert.equal(formatIndianDate("2026-12-04"), "04/12/2026");
    assert.equal(formatIndianDate("2026-04-01"), "01/04/2026");
    assert.equal(formatIndianDate(""), "—");
    assert.equal(formatIndianDate(null), "—");
  });

  it("formats numbers in Indian Lakh/Crore grouping (en-IN)", () => {
    assert.equal(formatIndianNumber(12345678.9), "1,23,45,678.90");
    assert.equal(formatINR(77236999.04), "₹7,72,36,999.04");
    assert.equal(formatINR(-45000), "-₹45,000.00");
  });

  it("formats compact currency in Crores (Cr) and Lakhs (L), never Millions or Billions", () => {
    assert.equal(formatIndianCompact(77236999.04), "₹7.72 Cr");
    assert.equal(formatIndianCompact(1250000), "₹12.50 L");
    assert.equal(formatIndianCompact(45200), "₹45.2 K");
    assert.equal(formatIndianCompact(-2500000), "-₹25.00 L");
    assert.equal(formatIndianCompact(850), "₹850");
  });
});
