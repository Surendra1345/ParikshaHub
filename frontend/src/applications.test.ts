import { describe, expect, it } from "vitest";
import { feeState, latestBirthDate, readForm, summary, type Application } from "./applications";

const application = (status: string, ...payments: string[]): Application => ({
  ...readForm(new FormData()),
  applied_at: "2026-12-05T00:00:00Z",
  status,
  payments: payments.map((p, i) => ({ order_id: String(i), status: p, amount_paise: 50000 })),
  refunds: [],
});

describe("feeState", () => {
  it("asks for payment only when nothing is paid or in progress", () => {
    expect(feeState(application("PENDING_FEE"))).toBe("unpaid");
    expect(feeState(application("PENDING_FEE", "FAILED"))).toBe("unpaid");
    expect(feeState(application("PENDING_FEE", "FAILED", "PENDING"))).toBe("waiting");
    expect(feeState(application("CONFIRMED", "CAPTURED", "DUPLICATE_CAPTURE"))).toBe("paid");
  });
});

describe("application form", () => {
  it("reads the fields and shows needs and preferences in words", () => {
    const form = new FormData();
    form.set("name", "  Demo Candidate ");
    form.set("needs_scribe", "on");
    [1, 2, 3].forEach((i) => form.set(`preference${i}`, `D${i}`));
    const details = readForm(form);
    expect(details.name).toBe("Demo Candidate");
    expect(details.declaration).toBe(false);
    const shown = Object.fromEntries(summary(details));
    expect(shown["Accessibility needs"]).toBe("Scribe");
    expect(shown["Exam district preferences"]).toBe("1. D1  2. D2  3. D3");
  });

  it("allows only people who are at least 18", () => {
    expect(latestBirthDate(new Date(2026, 11, 5))).toBe("2008-12-05");
  });
});
