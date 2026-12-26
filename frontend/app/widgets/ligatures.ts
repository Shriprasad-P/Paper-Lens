// PDF text extraction keeps typographic ligature glyphs (ﬁ, ﬂ, ...). KaTeX does not
// know them and warns on every render, so fold them back into plain letters first.
const LIGATURES: Record<string, string> = {
  "ﬀ": "ff",
  "ﬁ": "fi",
  "ﬂ": "fl",
  "ﬃ": "ffi",
  "ﬄ": "ffl",
  "ﬅ": "st",
  "ﬆ": "st",
};

export function foldLigatures(text: string): string {
  return text.replace(/[ﬀ-ﬆ]/g, (glyph) => LIGATURES[glyph] ?? glyph);
}
