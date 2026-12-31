import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

import type { LaunchPaper } from "../app/explain-models";

const ORDER = ["attention", "lora", "qlora"];

function files(): string[] {
  // The fixture only ever appears in test builds.
  if (process.env.SITE_FIXTURE === "1") return [join(process.cwd(), "e2e", "fixture.json")];
  const folder = join(process.cwd(), "content");
  return readdirSync(folder).filter((name) => name.endsWith(".json")).map((name) => join(folder, name));
}

export function loadPapers(): LaunchPaper[] {
  const papers = files().map((path) => JSON.parse(readFileSync(path, "utf8")) as LaunchPaper);
  if (!papers.length) throw new Error("No papers in site/content. Run `python -m backend.launch export <slug>` first.");
  return papers.sort((a, b) => ORDER.indexOf(a.slug) - ORDER.indexOf(b.slug));
}

export function loadPaper(slug: string): LaunchPaper | undefined {
  return loadPapers().find((paper) => paper.slug === slug);
}

export function previewImage(slug: string): string | undefined {
  return existsSync(join(process.cwd(), "public", "og", `${slug}.png`)) ? `/og/${slug}.png` : undefined;
}
