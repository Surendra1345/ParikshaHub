import { describe, expect, it } from "vitest";
import { feeState, type Application } from "./applications";

const application = (status: string, ...payments: string[]): Application => ({
  name: "Demo",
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
