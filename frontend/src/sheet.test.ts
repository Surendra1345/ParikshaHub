import { describe, expect, it } from "vitest";
import { cellShades } from "./sheet";

/** Two questions, one pixel per cell. */
function file(pixels: number[], header = "P5\n# S-1\n4 2\n255\n") {
  return new Uint8Array([...new TextEncoder().encode(header), ...pixels]);
}

describe("answer sheet image", () => {
  it("gives the brightness of every cell, even when pixel bytes look like line breaks", () => {
    expect(cellShades(file([20, 255, 255, 255, 255, 10, 150, 255]), 2)).toEqual([[20, 255, 255, 255], [255, 10, 150, 255]]);
  });

  it("refuses a cut-off or foreign file", () => {
    expect(() => cellShades(file([20, 255]), 2)).toThrow();
    expect(() => cellShades(new TextEncoder().encode("hello"), 2)).toThrow();
  });
});
