import { expect, test, type Page } from "@playwright/test";

import { readerFixture } from "./fixtures";

const ev = ["ev_fixture"];
const base = { description: null, role: null, evidence_ids: ev, inferred: false, related_equation_ids: [], related_figure_ids: [], children: null, children_note: null };
const node = (id: string, kind: string, label: string, number: string | null, extra: Record<string, unknown> = {}) => ({ id, kind, label, number, ...base, ...extra });
const edge = (id: string, source: string, target: string, label: string, inferred = false) => ({ id, source, target, label, evidence_ids: inferred ? [] : ev, inferred });

const level2 = {
  type: "data_flow", title: "Data flow, level 2", reconstructed: true, level: 2, note: null,
  nodes: [node("c_in", "external_entity", "Token vectors source", null), node("c_out", "external_entity", "Next layer", null), node("score", "process", "Score query-key pairs", "2.1"), node("mix", "process", "Mix value vectors", "2.2")],
  edges: [edge("c1", "c_in", "score", "token vectors"), edge("c2", "score", "mix", "attention scores"), edge("c3", "mix", "c_out", "attended vectors")],
};
const dfd = {
  type: "data_flow", title: "Data flow", reconstructed: true, level: 1, note: null,
  nodes: [
    node("src", "external_entity", "Source sequence", null),
    node("embed", "process", "Embed tokens", "1"),
    node("weights", "data_store", "Learned weights", "D1"),
    node("attend", "process", "Apply self-attention", "2", { children: level2, description: "Each word looks at every other word." }),
    node("decode", "process", "Decode output tokens", "3", { inferred: true, evidence_ids: [], children_note: "The paper does not give enough detail to break this process down further." }),
    node("out", "external_entity", "Translated sequence", null),
  ],
  edges: [
    edge("f1", "src", "embed", "source token ids"),
    edge("f2", "embed", "attend", "token vectors"),
    edge("f3", "weights", "attend", "attention weight matrices"),
    edge("f4", "attend", "decode", "attended vectors"),
    edge("f5", "decode", "out", "output token probabilities", true),
  ],
};

async function mock(page: Page) {
  await page.route("**/api/auth/me", (route) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ user: { id: "u", email: "fixture@example.test", created_at: new Date().toISOString() } }) }));
  const paper = JSON.parse(JSON.stringify(readerFixture.interactive_paper));
  paper.blocks = paper.blocks.map((block: { type: string }) => (block.type === "method" ? { ...block, visual: dfd, archify_ir: null } : block));
  await page.route("**/api/papers/paper_fixture/reader", (route) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ ...readerFixture, interactive_paper: paper, capabilities: { ai_analysis_enabled: true } }) }));
  await page.route("**/api/papers/paper_fixture/walkthrough", (route) => route.fulfill({ status: 200, contentType: "application/json", body: "null" }));
  await page.route("**/api/papers/paper_fixture/source/pages/*", (route) => route.fulfill({ status: 200, contentType: "image/png", body: Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==", "base64") }));
  await page.route("**/api/papers/paper_fixture/evidence/ev_fixture", (route) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ id: "ev_fixture", paper_id: "paper_fixture", document_id: "doc_fixture", evidence_type: "PARAGRAPH", source_text: "The encoder feeds the attention layers.", page: 1, section_id: "sec_001", paragraph_id: "p1", equation_id: null, source_region: null }) }));
}

// Select an element the way a keyboard user does: focus it (the diagram pans it into view) and press Enter.
async function choose(page: Page, region: ReturnType<Page["getByRole"]>, namePrefix: string) {
  const target = region.locator(`[aria-label^="${namePrefix}"]`).first();
  await target.focus();
  await page.keyboard.press("Enter");
}

async function openDfd(page: Page) {
  await mock(page);
  await page.goto("/papers/paper_fixture");
  await page.waitForLoadState("networkidle"); // let React hydrate before clicking the phone outline toggle
  const outlineToggle = page.getByRole("button", { name: "Show outline" });
  if (await outlineToggle.isVisible()) await outlineToggle.click(); // phone: the outline is collapsed
  await page.locator("button.reader-nav-item", { hasText: "How it works" }).click();
  const region = page.getByRole("region", { name: "Data flow diagram" });
  await expect(region).toBeVisible();
  return region;
}

test("Level 1 shows numbered processes, a store, entities and a label on every flow", async ({ page }) => {
  const region = await openDfd(page);
  await expect(region.getByRole("button", { name: "Level 1" })).toHaveAttribute("aria-pressed", "true");
  for (const label of ["Process 1: Embed tokens", "Process 2: Apply self-attention", "Process 3: Decode output tokens", "Data store D1: Learned weights", "External entity: Source sequence"]) {
    await expect(region.locator(`[aria-label^="${label}"]`).first()).toBeAttached();
  }
  for (const label of ["source token ids", "token vectors", "attention weight matrices", "attended vectors", "output token probabilities"]) {
    await expect(region.locator(".dfd-edge-label", { hasText: label })).toBeVisible();
  }
  await expect(region.locator(".dfd-process-number").first()).toHaveText("1");
  await expect(region.locator(".dfd-inferred").first()).toBeVisible(); // the inferred process and flow are drawn dashed
});

test("Level 0 is the context diagram: one process, its entities, labelled flows", async ({ page }) => {
  const region = await openDfd(page);
  await region.getByRole("button", { name: "Level 0" }).click();
  await expect(region.getByRole("navigation", { name: "Diagram level" }).getByText("Level 0: the whole method")).toBeVisible();
  await expect(region.locator(".dfd-process")).toHaveCount(1);
  await expect(region.locator(".dfd-entity")).toHaveCount(2);
  await expect(region.locator(".dfd-store")).toHaveCount(0);
  await expect(region.locator(".dfd-edge-label", { hasText: "source token ids" })).toBeVisible();
});

test("clicking a process opens its explanation and the evidence", async ({ page }) => {
  const region = await openDfd(page);
  await choose(page, region, "Process 2: Apply self-attention");
  await expect(region.getByRole("heading", { name: "Process 2: Apply self-attention" })).toBeVisible();
  await expect(region.getByText("Each word looks at every other word.")).toBeVisible();
  await region.getByRole("button", { name: /View source evidence for Process 2/ }).click();
  await expect(page.getByRole("dialog")).toContainText("The encoder feeds the attention layers.");
  await page.getByRole("button", { name: "Close evidence" }).click();
});

test("an inferred element says so and explains why", async ({ page }) => {
  const region = await openDfd(page);
  await choose(page, region, "Process 3: Decode output tokens");
  await expect(region.getByText("The paper does not state this outright.")).toBeVisible();
  await expect(region.getByText("The paper does not give enough detail to break this process down further.")).toBeVisible();
});

test("Level 2 opens from a process and keeps the hierarchy in the breadcrumb", async ({ page }) => {
  const region = await openDfd(page);
  await choose(page, region, "Process 2: Apply self-attention");
  await region.getByRole("button", { name: "Open Level 2 for 2" }).click();
  await expect(region.getByRole("navigation", { name: "Diagram level" }).getByText("Process 2: Apply self-attention")).toBeVisible();
  await expect(region.locator(".dfd-process-number")).toHaveText(["2.1", "2.2"]);
});

test("Follow the data steps through the flows from input to output", async ({ page }) => {
  const region = await openDfd(page);
  await region.getByRole("button", { name: "Follow the data" }).click();
  await expect(region.getByText("Step 1 of 5.")).toBeVisible();
  await expect(region.getByText("Source sequence sends source token ids to 1 Embed tokens.")).toBeVisible();
  await region.getByRole("button", { name: "Next flow" }).click();
  await expect(region.getByText("Step 2 of 5.")).toBeVisible();
  await expect(region.locator(".dfd-edge-label.dfd-active")).toHaveText("token vectors");
  for (let i = 0; i < 3; i += 1) await region.getByRole("button", { name: "Next flow" }).click();
  await expect(region.locator(".dfd-follow").getByText(/\(inferred\)/)).toBeVisible();
  await region.getByRole("button", { name: "Stop" }).click();
  await expect(region.getByText(/Step \d of 5\./)).toHaveCount(0);
});

test("keyboard: nodes are focusable with a visible ring, and the text version lists inputs and outputs", async ({ page }) => {
  const region = await openDfd(page);
  const node = region.locator('[aria-label^="Process 2: Apply self-attention"]').first();
  for (let presses = 0; presses < 80 && !(await node.evaluate((element) => element === document.activeElement)); presses += 1) await page.keyboard.press("Tab");
  await expect(node).toBeFocused(); // reached with the keyboard alone
  const outline = await node.evaluate((element) => getComputedStyle(element).outlineStyle);
  expect(outline).not.toBe("none");
  await page.keyboard.press("Enter");
  await expect(region.getByRole("heading", { name: "Process 2: Apply self-attention" })).toBeVisible();
  await region.getByText("Text version: processes with their inputs and outputs").click();
  await expect(region.getByText("Process 2: Apply self-attention. Inputs: token vectors, attention weight matrices. Outputs: attended vectors.")).toBeVisible();
});

test("at phone width the page does not overflow and labels are not clipped", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const region = await openDfd(page);
  await expect(region.locator(".dfd-canvas")).toBeVisible();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  const offenders = await page.evaluate(() => [...document.querySelectorAll("body *")].filter((element) => element.getBoundingClientRect().right > window.innerWidth + 1 && !element.closest(".react-flow")).slice(0, 5).map((element) => `${element.tagName}.${String(element.className).slice(0, 40)}`));
  expect(overflow, `elements wider than the phone: ${JSON.stringify(offenders)}`).toBeLessThanOrEqual(1);
  const label = region.locator(".dfd-edge-label", { hasText: "attention weight matrices" });
  await expect(label).toBeVisible();
  const clipped = await label.evaluate((element) => element.scrollWidth > element.clientWidth + 1);
  expect(clipped).toBe(false);
});
