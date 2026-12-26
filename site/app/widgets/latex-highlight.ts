export const TERM_HIT_CLASS = "walkthrough-term-hit";

type Token = { text: string; start: number; end: number };

function tokenize(source: string): Token[] {
  const tokens: Token[] = [];
  const pattern = /\\[A-Za-z]+|\\.|\s+|[\s\S]/g;
  for (const match of source.matchAll(pattern)) {
    const start = match.index ?? 0;
    if (/^\s+$/.test(match[0])) continue;
    tokens.push({ text: match[0], start, end: start + match[0].length });
  }
  return tokens;
}

const TEXT_COMMANDS = new Set(["\\text", "\\textrm", "\\mathrm", "\\operatorname", "\\mbox"]);
const FUNCTION_NAMES = ["softmax", "argmax", "argmin", "sigmoid", "tanh", "relu", "max", "min", "exp", "log", "sin", "cos", "tan", "sum", "ln"];

/** Token positions that belong to words, not variables: the argument of \\text or \\mathrm, and bare names like softmax. */
function wordPositions(tokens: Token[]): Set<number> {
  const skipped = new Set<number>();
  for (let index = 0; index < tokens.length; index += 1) {
    if (TEXT_COMMANDS.has(tokens[index].text) && tokens[index + 1]?.text === "{") {
      let depth = 0;
      let end = index + 1;
      for (; end < tokens.length; end += 1) {
        depth += tokens[end].text === "{" ? 1 : tokens[end].text === "}" ? -1 : 0;
        if (depth === 0) break;
      }
      for (let position = index; position <= Math.min(end, tokens.length - 1); position += 1) skipped.add(position);
      index = end;
    }
  }
  const isLetter = (token: Token | undefined) => token !== undefined && /^[A-Za-z]$/.test(token.text);
  let runStart = 0;
  while (runStart < tokens.length) {
    if (!isLetter(tokens[runStart])) {
      runStart += 1;
      continue;
    }
    let runEnd = runStart;
    while (isLetter(tokens[runEnd])) runEnd += 1;
    const letters = tokens.slice(runStart, runEnd).map((token) => token.text).join("").toLowerCase();
    for (let offset = 0; offset < letters.length; offset += 1) {
      const name = FUNCTION_NAMES.find((candidate) => letters.startsWith(candidate, offset));
      if (name) for (let position = 0; position < name.length; position += 1) skipped.add(runStart + offset + position);
    }
    runStart = runEnd;
  }
  return skipped;
}

/**
 * Wrap the first occurrence of `symbol` in a KaTeX \htmlClass so it can be highlighted.
 * Matching is by LaTeX token, so `Q` is found inside `QK^T` but not inside `\Quad`.
 * Returns null when the symbol is not in the formula.
 */
export function highlightSymbol(latex: string, symbol: string): string | null {
  const wanted = tokenize(symbol).map((token) => token.text);
  if (!wanted.length) return null;
  const tokens = tokenize(latex);
  const words = wordPositions(tokens);
  for (let index = 0; index + wanted.length <= tokens.length; index += 1) {
    if (wanted.every((text, offset) => tokens[index + offset].text === text && !words.has(index + offset))) {
      const start = tokens[index].start;
      const end = tokens[index + wanted.length - 1].end;
      return `${latex.slice(0, start)}\\htmlClass{${TERM_HIT_CLASS}}{${latex.slice(start, end)}}${latex.slice(end)}`;
    }
  }
  return null;
}

/** KaTeX `trust` handler: only our own highlight class, nothing else (no links, styles, ids or images). */
export function katexTrust(context: { command: string; class?: string }): boolean {
  return context.command === "\\htmlClass" && context.class === TERM_HIT_CLASS;
}
