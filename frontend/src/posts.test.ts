import { describe, expect, it } from "vitest";
import { applyFor, payRange, qualifies, type Post } from "./posts";

const post = { qualification: "graduate", monthly_pay: [42000, 115000] } as Post;

describe("posts", () => {
  it("offers a post only to someone qualified enough", () => {
    expect(qualifies("diploma", post)).toBe(false);
    expect(qualifies("graduate", post)).toBe(true);
    expect(qualifies("postgraduate", post)).toBe(true);
    expect(qualifies("", post)).toBe(false);
  });

  it("links a post to the application form", () => {
    expect(applyFor("D01-OF")).toBe("/apply?post=D01-OF");
  });

  it("writes pay in Indian grouping", () => {
    expect(payRange(post)).toBe("₹42,000 – ₹1,15,000 a month");
  });
});
