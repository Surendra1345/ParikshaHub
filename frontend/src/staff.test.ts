import { expect, test } from "vitest";
import { parseKey } from "./staff";

test("an answer key can be typed with spaces, commas or new lines", () => {
  expect(parseKey(" a, AC\n x  d ")).toEqual(["A", "AC", "X", "D"]);
});
