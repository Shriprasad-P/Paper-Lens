export type GlossarySegment = { text: string; term?: string };

const escapeRegExp = (value: string) => value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/**
 * Split plain text into segments, marking the first whole-word occurrence of each glossary term.
 * Pure text in, plain segments out: the caller renders them as React text, never as HTML.
 */
export function splitByGlossary(text: string, terms: string[]): GlossarySegment[] {
  if (!text) return [];
  const byKey = new Map<string, string>();
  for (const raw of terms) {
    const term = raw.trim();
    if (term && !byKey.has(term.toLowerCase())) byKey.set(term.toLowerCase(), term);
  }
  if (byKey.size === 0) return [{ text }];
  const ordered = [...byKey.values()].sort((a, b) => b.length - a.length);
  const pattern = new RegExp(`(?<![\\p{L}\\p{N}_])(?:${ordered.map(escapeRegExp).join("|")})(?![\\p{L}\\p{N}_])`, "giu");
  const segments: GlossarySegment[] = [];
  const seen = new Set<string>();
  let cursor = 0;
  for (const match of text.matchAll(pattern)) {
    const key = match[0].toLowerCase();
    const term = byKey.get(key);
    if (!term || seen.has(key)) continue;
    seen.add(key);
    const start = match.index ?? 0;
    if (start > cursor) segments.push({ text: text.slice(cursor, start) });
    segments.push({ text: match[0], term });
    cursor = start + match[0].length;
  }
  if (cursor < text.length) segments.push({ text: text.slice(cursor) });
  return segments;
}
