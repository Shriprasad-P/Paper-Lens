import assert from "node:assert/strict";
import { test } from "node:test";

import { foldLigatures } from "../app/widgets/ligatures.ts";

test("foldLigatures replaces PDF ligature glyphs with their letters", () => {
  assert.equal(foldLigatures("ﬁnal ﬂow ﬀ oﬃce baﬄe ﬅ ﬆ"), "final flow ff office baffle st st");
});

test("foldLigatures leaves ordinary text and math untouched", () => {
  const latex = "\\mathrm{softmax}(\\frac{QK^T}{\\sqrt{d_k}})V";
  assert.equal(foldLigatures(latex), latex);
  assert.equal(foldLigatures(""), "");
});
