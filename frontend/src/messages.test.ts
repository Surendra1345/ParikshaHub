import { describe, expect, it } from "vitest";
import { channelSummary } from "./messages";

describe("messages", () => {
  it("says in words how each channel did", () => {
    expect(channelSummary({ mail: "MAILED", whatsapp: "UNCONFIRMED" })).toBe("Mail: sent · WhatsApp: not confirmed");
  });
});
