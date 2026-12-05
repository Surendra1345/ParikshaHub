import { describe, expect, it } from "vitest";
import { lookupProblem, questionRows } from "./results";

describe("result lookup", () => {
  it("does not say whether a registration number exists", () => {
    expect(lookupProblem(404)).toContain("No published result matches");
    expect(lookupProblem(429)).toContain("Too many attempts");
    expect(lookupProblem(502)).toContain("try again");
  });
});

describe("answers shown to the candidate", () => {
  it("marks each question as the scoring service does", () => {
    const rows = questionRows("AB-*DC", "A AC B C X D");
    expect(rows.map((r) => r.marks)).toEqual([1, -0.25, 0, -0.25, 1, -0.25]);
    expect(rows[1].accepted).toBe("A or C");
    expect([rows[2].yours, rows[3].yours, rows[4].accepted]).toEqual(["Blank", "More than one", "Dropped"]);
  });
});
