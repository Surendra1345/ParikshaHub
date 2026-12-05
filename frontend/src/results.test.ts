import { describe, expect, it } from "vitest";
import { lookupProblem } from "./results";

describe("result lookup", () => {
  it("does not say whether a registration number exists", () => {
    expect(lookupProblem(404)).toContain("No published result matches");
    expect(lookupProblem(429)).toContain("Too many attempts");
    expect(lookupProblem(502)).toContain("try again");
  });
});
