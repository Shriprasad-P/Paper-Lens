import assert from "node:assert/strict";
import { test } from "node:test";

import { chartRows, labelColumnOf, parseTableNumber } from "../app/widgets/table-numbers.ts";

test("parseTableNumber accepts plain numbers, thousands commas and percents", () => {
  assert.equal(parseTableNumber("12.5"), 12.5);
  assert.equal(parseTableNumber(" 1,234 "), 1234);
  assert.equal(parseTableNumber("28.4%"), 28.4);
  assert.equal(parseTableNumber("-3"), -3);
});

test("parseTableNumber rejects everything else", () => {
  for (const bad of ["—", "n/a", "28.4 ± 0.3", "", "1e5", "NaN", "inf", undefined, null]) {
    assert.equal(parseTableNumber(bad), null, String(bad));
  }
});

test("a comma is only a thousands separator", () => {
  for (const bad of ["0,85", "1,2,3", "1,23", "3,4", "1,2345", ",5", "12,"]) {
    assert.equal(parseTableNumber(bad), null, bad);
  }
  assert.equal(parseTableNumber("1,234,567"), 1234567);
  assert.equal(parseTableNumber("1,234.5"), 1234.5);
});

test("labelColumnOf is the first non-numeric column, else 0", () => {
  assert.equal(labelColumnOf([1, 2], 3), 0);
  assert.equal(labelColumnOf([0, 1], 3), 2);
  assert.equal(labelColumnOf([0, 1], 2), 0);
});

const rows = [["A", "1.0"], ["B", "—"], ["C", "3.0"], ["D", "2.0"], ["E", "3.0"]];

test("chartRows keeps paper order and skips unparsable cells", () => {
  assert.deepEqual(chartRows(rows, 0, 1, "paper").map((row) => row.label), ["A", "C", "D", "E"]);
});

test("chartRows sorts high-to-low and low-to-high, stable on ties", () => {
  assert.deepEqual(chartRows(rows, 0, 1, "high").map((row) => row.label), ["C", "E", "D", "A"]);
  assert.deepEqual(chartRows(rows, 0, 1, "low").map((row) => row.label), ["A", "D", "C", "E"]);
});

test("chartRows never emits NaN and tolerates ragged rows", () => {
  const result = chartRows([["A"], ["B", "x"], ["C", "5"]], 0, 1, "paper");
  assert.deepEqual(result, [{ label: "C", value: 5 }]);
  assert.ok(result.every((row) => Number.isFinite(row.value)));
});

test("chartRows falls back to a row label when the label cell is blank", () => {
  assert.equal(chartRows([["", "1"], ["B", "2"]], 0, 1, "paper")[0].label, "Row 1");
});
