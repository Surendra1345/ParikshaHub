import { describe, expect, it } from "vitest";
import { safeNext, signInFirst } from "./account";
import { readForm, stepProblem } from "./applications";

describe("returning after signing in", () => {
  it("goes only to a page of this site", () => {
    expect(safeNext("/apply?post=D01-OF")).toBe("/apply?post=D01-OF");
    for (const bad of [null, "", "https://example.com", "//example.com", "/\\example.com", "javascript:alert(1)"]) {
      expect(safeNext(bad)).toBe("/dashboard");
    }
    expect(signInFirst("/apply?post=D01-OF")).toBe("/login?next=%2Fapply%3Fpost%3DD01-OF");
  });
});

describe("application steps", () => {
  it("holds the districts step until three different districts are chosen", () => {
    const form = new FormData();
    [1, 2, 3].forEach((i) => form.set(`preference${i}`, "Same"));
    expect(stepProblem(2, readForm(form))).not.toBe("");
    [1, 2, 3].forEach((i) => form.set(`preference${i}`, `D${i}`));
    expect(stepProblem(2, readForm(form))).toBe("");
  });
});
