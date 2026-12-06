import { describe, expect, it } from "vitest";
import { badge, canActivate, type Run } from "./allocation";

describe("allocation runs", () => {
  it("only offers activation for a complete run", () => {
    const run = (status: string) => ({ status }) as Run;
    expect(["REQUESTED", "COMPLETE", "INCOMPLETE", "ACTIVE", "SUPERSEDED"].filter((s) => canActivate(run(s)))).toEqual([
      "COMPLETE",
    ]);
    expect(badge("INCOMPLETE")).toBe("unavailable");
  });
});
