import { expect, test } from "vitest";
import { parseKey, reason } from "./staff";

test("an answer key can be typed with spaces, commas or new lines", () => {
  expect(parseKey(" a, AC\n x  d ")).toEqual(["A", "AC", "X", "D"]);
});

test("a form complaint from the service is shown in words", () => {
  expect(reason("no such sheet")).toBe("no such sheet");
  expect(reason([{ loc: ["body", "answers"], msg: "List should have at least 75 items" }])).toBe(
    "answers: List should have at least 75 items",
  );
  expect(reason(undefined)).toBeNull();
});
