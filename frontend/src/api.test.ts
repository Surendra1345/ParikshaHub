import { describe, expect, it } from "vitest";
import { parseStatus } from "./api";

describe("parseStatus", () => {
  it("treats anything unclear as unavailable", () => {
    expect(parseStatus({ exam: "ready", results: "odd" })).toEqual({ exam: "ready", results: "unavailable" });
  });

  it("rejects a response that is not an object", () => {
    expect(() => parseStatus("<html>")).toThrow();
  });
});
