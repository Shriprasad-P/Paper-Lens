export const MAX_DEMO_WORDS = 8;
export const DEMO_DIM = 4;

/** Up to eight lowercase words with surrounding punctuation removed. Letters from any script are kept. */
export function tokenizeDemoText(text: string): string[] {
  return text
    .toLowerCase()
    .split(/\s+/)
    .map((word) => word.replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, ""))
    .filter(Boolean)
    .slice(0, MAX_DEMO_WORDS);
}

function fnv1a(text: string): number {
  let hash = 0x811c9dc5;
  for (let index = 0; index < text.length; index += 1) {
    hash ^= text.charCodeAt(index);
    hash = Math.imul(hash, 0x01000193) >>> 0;
  }
  return hash >>> 0;
}

/** Made-up but deterministic vector for a word: not learned, not from any paper. */
function toyVector(key: string): number[] {
  return Array.from({ length: DEMO_DIM }, (_, index) => (fnv1a(`${key}:${index}`) / 0xffffffff) * 2 - 1);
}

/** softmax(Q Kᵀ / sqrt(d)) over toy vectors; every row is a probability distribution. */
export function attentionWeights(words: string[]): number[][] {
  const queries = words.map((word) => toyVector(`${word}#q`));
  const keys = words.map((word) => toyVector(`${word}#k`));
  return queries.map((query) => {
    const scores = keys.map((key) => query.reduce((sum, value, index) => sum + value * key[index], 0) / Math.sqrt(DEMO_DIM));
    const top = Math.max(...scores);
    const exps = scores.map((score) => Math.exp(score - top));
    const total = exps.reduce((sum, value) => sum + value, 0);
    return exps.map((value) => value / total);
  });
}
