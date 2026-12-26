import { expect, test, type Page } from "@playwright/test";

import { readerFixture } from "./fixtures";

type Chapter = Record<string, unknown>;

function chapter(overrides: Chapter): Chapter {
  return {
    id: "chapter_00_big_picture",
    kind: "BIG_PICTURE",
    title: "The big picture",
    simple_text: "",
    technical_text: "",
    analogy: null,
    diagram: null,
    diagram_source: "none",
    steps: [],
    takeaway: "",
    key_points: [],
    glossary: [],
    evidence_ids: ["ev_fixture"],
    source_block_ids: [],
    status: "READY",
    validator_status: "PASSED",
    check: null,
    widgets: [],
    error: null,
    ...overrides,
  };
}

const bigPicture = chapter({
  simple_text: "The encoder reads the input and costs O(n^2) time.",
  technical_text: "An encoder-decoder maps token sequences to token sequences.",
  analogy: "Like a translator who reads the whole page before speaking.",
  takeaway: "Read first, then write.",
  glossary: [
    { term: "encoder", definition: "The part that reads the input.", origin: "PAPER", evidence_ids: ["ev_fixture"] },
    { term: "O(n^2)", definition: "<b>bold</b> growth in cost", origin: "GENERAL_KNOWLEDGE", evidence_ids: [] },
  ],
  check: { status: "SUPPORTED", rationale: "Matches the text." },
});

const howItWorks = chapter({
  id: "chapter_01_how_it_works",
  kind: "HOW_IT_WORKS",
  title: "How it works",
  simple_text: "Two parts cooperate to turn input into output.",
  technical_text: "Self-attention feeds the decoder.",
  diagram_source: "block",
  diagram: {
    type: "flow",
    title: "Method",
    reconstructed: true,
    nodes: [
      { id: "encoder", label: "Encoder", description: null, role: null, evidence_ids: ["ev_fixture"], inferred: false, related_equation_ids: [], related_figure_ids: [] },
      { id: "attention", label: "Attention", description: null, role: null, evidence_ids: ["ev_fixture"], inferred: false, related_equation_ids: [], related_figure_ids: [] },
    ],
    edges: [{ id: "e1", source: "encoder", target: "attention", label: null, evidence_ids: ["ev_fixture"], inferred: false }],
  },
  steps: [
    { index: 0, caption: "The encoder reads the whole input.", highlight_node_ids: ["encoder"], highlight_edge_ids: [], evidence_ids: ["ev_fixture"] },
    { index: 1, caption: "Attention picks what matters most.", highlight_node_ids: ["attention"], highlight_edge_ids: ["e1"], evidence_ids: ["ev_fixture"] },
  ],
  takeaway: "Two cooperating parts.",
  check: { status: "PARTIALLY_SUPPORTED", rationale: "Mostly matches." },
});

const failedProblem = chapter({
  id: "chapter_02_problem",
  kind: "PROBLEM",
  title: "The problem",
  status: "FAILED",
  validator_status: null,
  error: "The AI provider request timed out.",
});

function walkthrough(status: string, chapters: Chapter[]) {
  return {
    schema_version: "walkthrough-v3",
    prompt_version: "v1",
    paper_id: "paper_fixture",
    document_id: "doc_fixture",
    document_hash: "hash",
    interactive_cache_key: "ick",
    cache_key: "ck",
    provider: "fixture",
    model: "fixture",
    status,
    widgets_enabled: true,
    chapters,
    generated_at: new Date().toISOString(),
    updated_at: new Date().toISOString(),
  };
}

async function mockApi(page: Page, initial: unknown, afterStart: unknown) {
  const state = { current: initial, posts: 0 };
  await page.route("**/api/auth/me", async (route) => route.fulfill({
    status: 200,
    contentType: "application/json",
    body: JSON.stringify({ user: { id: "user_fixture", email: "fixture@example.test", created_at: new Date().toISOString() } }),
  }));
  await page.route("**/api/papers/paper_fixture/reader", async (route) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(readerFixture) }));
  await page.route("**/api/papers/paper_fixture/walkthrough", async (route) => {
    if (route.request().method() === "POST") {
      state.posts += 1;
      const running = walkthrough("RUNNING", [chapter({ status: "PLANNED", title: "The big picture" })]);
      const reply = state.current === initial && initial === null ? running : (afterStart ?? running);
      state.current = afterStart;
      return route.fulfill({ status: 202, contentType: "application/json", body: JSON.stringify(reply) });
    }
    return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(state.current) });
  });
  return state;
}

async function openWalkthrough(page: Page) {
  const stored = page.waitForResponse((response) => response.url().endsWith("/api/papers/paper_fixture/walkthrough") && response.request().method() === "GET");
  await page.goto("/papers/paper_fixture");
  await stored;
  const heading = page.getByRole("heading", { name: "Guided walkthrough" });
  const explain = page.getByRole("button", { name: "Explain simply" });
  // A paper that already has a walkthrough opens on it; otherwise the reader starts one.
  const alreadyOpen = await heading.waitFor({ timeout: 2000 }).then(() => true, () => false);
  if (!alreadyOpen) await explain.click();
  await expect(heading).toBeVisible();
}

test("Explain simply starts a walkthrough and shows its chapters", async ({ page }) => {
  const done = walkthrough("COMPLETED", [bigPicture, howItWorks]);
  const state = await mockApi(page, null, done);
  await openWalkthrough(page);
  await expect(page.getByRole("navigation", { name: "Chapters" }).getByRole("button", { name: /How it works/ })).toBeVisible({ timeout: 15_000 });
  expect(state.posts).toBe(1);
  await expect(page.getByText("Read first, then write.")).toBeVisible();
});

test("step controls highlight the diagram and advance the caption", async ({ page }) => {
  await mockApi(page, walkthrough("COMPLETED", [bigPicture, howItWorks]), null);
  await openWalkthrough(page);
  await page.getByRole("navigation", { name: "Chapters" }).getByRole("button", { name: /How it works/ }).click();
  await expect(page.getByText("The encoder reads the whole input.")).toBeVisible();
  await expect(page.locator('[data-highlighted="true"]')).toContainText("Encoder");
  await page.getByRole("button", { name: "Next step" }).click();
  await expect(page.getByText("Attention picks what matters most.")).toBeVisible();
  await expect(page.locator('[data-highlighted="true"]')).toContainText("Attention");
  await expect(page.getByRole("button", { name: "Next step" })).toBeDisabled();
});

test("the Simple and Technical toggle swaps the text", async ({ page }) => {
  await mockApi(page, walkthrough("COMPLETED", [bigPicture, howItWorks]), null);
  await openWalkthrough(page);
  await expect(page.getByRole("button", { name: "Simple" })).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator(".walkthrough-text")).toContainText("reads the input and costs");
  await page.getByRole("button", { name: "Technical" }).click();
  await expect(page.locator(".walkthrough-text")).toContainText("maps token sequences to token sequences");
});

test("a glossary term shows its definition and where it comes from", async ({ page }) => {
  await mockApi(page, walkthrough("COMPLETED", [bigPicture, howItWorks]), null);
  await openWalkthrough(page);
  await page.locator(".walkthrough-text").getByRole("button", { name: "encoder" }).click();
  await expect(page.getByRole("note")).toContainText("The part that reads the input.");
  await expect(page.getByRole("note")).toContainText("From the paper");
});

test("glossary terms with regex characters and markup render as literal text", async ({ page }) => {
  await mockApi(page, walkthrough("COMPLETED", [bigPicture, howItWorks]), null);
  await openWalkthrough(page);
  await page.locator(".walkthrough-text").getByRole("button", { name: "O(n^2)" }).click();
  await expect(page.getByRole("note")).toContainText("<b>bold</b> growth in cost");
  await expect(page.getByRole("note")).toContainText("General knowledge");
  await expect(page.locator(".walkthrough-term-definition b")).toHaveCount(0);
});

test("a failed chapter explains itself and offers a retry", async ({ page }) => {
  const state = await mockApi(page, walkthrough("PARTIAL", [bigPicture, howItWorks, failedProblem]), walkthrough("COMPLETED", [bigPicture, howItWorks, chapter({ id: "chapter_02_problem", kind: "PROBLEM", title: "The problem", simple_text: "Now it works.", takeaway: "Retried." })]));
  await openWalkthrough(page);
  await page.getByRole("navigation", { name: "Chapters" }).getByRole("button", { name: /The problem/ }).click();
  await expect(page.getByText("This chapter could not be generated.")).toBeVisible();
  await page.getByRole("button", { name: "Try again" }).first().click();
  await expect(page.getByText("Now it works.")).toBeVisible({ timeout: 15_000 });
  expect(state.posts).toBe(1);
});

test("a partial walkthrough tells the reader some chapters are missing", async ({ page }) => {
  await mockApi(page, walkthrough("PARTIAL", [bigPicture, howItWorks, failedProblem]), null);
  await openWalkthrough(page);
  await expect(page.locator(".walkthrough-notice")).toContainText("Some chapters could not be written");
});

test("analogies and verification badges are labelled", async ({ page }) => {
  await mockApi(page, walkthrough("COMPLETED", [bigPicture, howItWorks]), null);
  await openWalkthrough(page);
  await expect(page.getByText("Analogy", { exact: true })).toBeVisible();
  await expect(page.getByText("Like a translator who reads the whole page before speaking.")).toBeVisible();
  await expect(page.locator(".walkthrough-badge")).toContainText("Checked against the paper");
  await page.getByRole("navigation", { name: "Chapters" }).getByRole("button", { name: /How it works/ }).click();
  await expect(page.locator(".walkthrough-badge")).toContainText("Partly supported by the paper");
});

const ATTENTION_LATEX = "\\mathrm{Attention}(Q,K,V) = \\mathrm{softmax}\\left(\\frac{QK^T}{\\sqrt{d_k}}\\right)V";

const widgetChapter = chapter({
  id: "chapter_01_how_it_works",
  kind: "HOW_IT_WORKS",
  title: "How it works",
  simple_text: "Attention lets each word look at the others.",
  technical_text: "Scaled dot-product attention.",
  widgets: [
    {
      kind: "equation_walker",
      equation_id: "eq1",
      latex: ATTENTION_LATEX,
      terms: [
        { symbol: "Q", meaning: "The queries: what each word is looking for.", evidence_ids: ["ev_fixture"] },
        { symbol: "d_k", meaning: "The size of the key vectors.", evidence_ids: ["ev_fixture"] },
      ],
      explanation: "Scores how well each query matches each key, then mixes the values.",
      purpose: "Lets every word decide which other words matter.",
      evidence_ids: ["ev_fixture"],
    },
    { kind: "attention_demo", equation_id: "eq1", evidence_ids: ["ev_fixture"] },
    { kind: "figure_viewer", figure_id: "fig1", label: "Figure 1", caption: "The model architecture.", explanation: "Words go in, pass through attention, and come out as an answer.", evidence_ids: ["ev_fixture"] },
  ],
  why_this_design: "The authors dropped recurrence so every word can be processed at the same time.",
  why_evidence_ids: ["ev_fixture"],
  why_checked: true,
});

const resultsChapter = chapter({
  id: "chapter_02_evidence",
  kind: "EVIDENCE",
  title: "What they found",
  simple_text: "The new model scored higher.",
  technical_text: "BLEU and cost compared.",
  widgets: [
    {
      kind: "results_explorer",
      table_id: "tbl_1",
      caption: "Benchmark comparison.",
      headers: ["Model", "BLEU", "Cost"],
      rows: [["Ours", "28.4", "2.3"], ["Baseline", "25.2", "9.9"], ["Older", "21.0", "1.1"]],
      numeric_columns: [1, 2],
      evidence_ids: ["ev_fixture"],
    },
  ],
});

test("equation walker steps through terms", async ({ page }) => {
  await mockApi(page, walkthrough("COMPLETED", [bigPicture, widgetChapter]), null);
  await openWalkthrough(page);
  await page.getByRole("navigation", { name: "Chapters" }).getByRole("button", { name: /How it works/ }).click();
  const walker = page.getByRole("region", { name: "Equation walker" });
  await expect(walker.getByText("The queries: what each word is looking for.")).toBeVisible();
  await expect(walker.locator(".walkthrough-term-hit")).toHaveCount(1);
  await walker.getByRole("button", { name: "Next term" }).click();
  await expect(walker.getByText("The size of the key vectors.")).toBeVisible();
  await expect(walker.getByRole("button", { name: "Next term" })).toBeDisabled();
});

test("results explorer changes metric and sort without reordering the table", async ({ page }) => {
  await mockApi(page, walkthrough("COMPLETED", [bigPicture, resultsChapter]), null);
  await openWalkthrough(page);
  await page.getByRole("navigation", { name: "Chapters" }).getByRole("button", { name: /What they found/ }).click();
  const explorer = page.getByRole("region", { name: "Results explorer" });
  await explorer.getByLabel("Metric").selectOption({ label: "Cost" });
  await explorer.getByLabel("Sort").selectOption({ label: "Lowest first" });
  await expect(explorer.getByRole("img", { name: /Chart of Cost/ })).toBeVisible();
  const firstRow = explorer.locator("tbody tr").first();
  await expect(firstRow).toContainText("Ours");
  await expect(explorer.getByText("Higher or lower may be better")).toBeVisible();
});

test("attention demo is labelled illustrative and reacts to typing", async ({ page }) => {
  await mockApi(page, walkthrough("COMPLETED", [bigPicture, widgetChapter]), null);
  await openWalkthrough(page);
  await page.getByRole("navigation", { name: "Chapters" }).getByRole("button", { name: /How it works/ }).click();
  const demo = page.getByRole("region", { name: "Attention demo" });
  await expect(demo.getByText("Illustrative demo — made-up vectors, not the paper's data")).toBeVisible();
  await expect(demo.locator("tbody td")).toHaveCount(36);
  await demo.getByLabel("Your sentence").fill("hello world");
  await expect(demo.locator("tbody td")).toHaveCount(4);
  await demo.getByLabel("Your sentence").fill("");
  await expect(demo.getByText("Type a few words to see the weights.")).toBeVisible();
});

test("chapters without widgets show none", async ({ page }) => {
  await mockApi(page, walkthrough("COMPLETED", [bigPicture, howItWorks]), null);
  await openWalkthrough(page);
  await expect(page.getByRole("region", { name: "Equation walker" })).toHaveCount(0);
  await expect(page.getByRole("region", { name: "Results explorer" })).toHaveCount(0);
  await expect(page.getByRole("region", { name: "Attention demo" })).toHaveCount(0);
});

const PIXEL_PNG = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==", "base64");

async function openHowItWorks(page: Page) {
  await openWalkthrough(page);
  await page.getByRole("navigation", { name: "Chapters" }).getByRole("button", { name: /How it works/ }).click();
}

test("equation walker shows what the equation does and why it is there", async ({ page }) => {
  await mockApi(page, walkthrough("COMPLETED", [bigPicture, widgetChapter]), null);
  await openHowItWorks(page);
  const walker = page.getByRole("region", { name: "Equation walker" });
  await expect(walker.getByText("Scores how well each query matches each key, then mixes the values.")).toBeVisible();
  await expect(walker.getByText("Lets every word decide which other words matter.")).toBeVisible();
});

test("figure viewer shows the paper's figure with its caption and a simple explanation", async ({ page }) => {
  await page.route("**/api/papers/paper_fixture/documents/doc_fixture/figures/fig1", (route) => route.fulfill({ status: 200, contentType: "image/png", body: PIXEL_PNG }));
  await mockApi(page, walkthrough("COMPLETED", [bigPicture, widgetChapter]), null);
  await openHowItWorks(page);
  const figure = page.getByRole("region", { name: "Figure from the paper" });
  await expect(figure.getByRole("img", { name: "The model architecture." })).toBeVisible();
  await expect(figure.getByText("Words go in, pass through attention, and come out as an answer.")).toBeVisible();
});

test("a figure that cannot load still shows its caption and explanation, with no broken image", async ({ page }) => {
  await page.route("**/api/papers/paper_fixture/documents/doc_fixture/figures/fig1", (route) => route.fulfill({ status: 404, contentType: "application/json", body: "{}" }));
  await mockApi(page, walkthrough("COMPLETED", [bigPicture, widgetChapter]), null);
  await openHowItWorks(page);
  const figure = page.getByRole("region", { name: "Figure from the paper" });
  await expect(figure.getByText("The figure image could not be loaded.")).toBeVisible();
  await expect(figure.getByRole("img")).toHaveCount(0);
  await expect(figure.getByText("The model architecture.")).toBeVisible();
  await expect(figure.getByText("Words go in, pass through attention, and come out as an answer.")).toBeVisible();
});

test("the why-they-built-it note appears only when the chapter has one", async ({ page }) => {
  await mockApi(page, walkthrough("COMPLETED", [bigPicture, widgetChapter]), null);
  await openHowItWorks(page);
  await expect(page.getByText("Why they built it this way")).toBeVisible();
  await expect(page.getByText("The authors dropped recurrence so every word can be processed at the same time.")).toBeVisible();
  await expect(page.getByText("Checked against the paper.")).toBeVisible();
  await page.getByRole("navigation", { name: "Chapters" }).getByRole("button", { name: /The big picture/ }).click();
  await expect(page.getByText("Why they built it this way")).toHaveCount(0);
});

test("a why note that was not checked says so", async ({ page }) => {
  const unchecked = { ...widgetChapter, why_checked: false };
  await mockApi(page, walkthrough("COMPLETED", [bigPicture, unchecked]), null);
  await openHowItWorks(page);
  await expect(page.getByText("Summarised by PaperLens from the paper; not checked.")).toBeVisible();
});

test("a paper that already has a walkthrough opens on it, and Reader switches back", async ({ page }) => {
  await mockApi(page, walkthrough("COMPLETED", [bigPicture, howItWorks]), null);
  await page.goto("/papers/paper_fixture");
  await expect(page.getByRole("heading", { name: "Guided walkthrough" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Guided walkthrough" })).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: "Reader", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Guided walkthrough" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Reader", exact: true })).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: "Guided walkthrough" }).click();
  await expect(page.getByRole("heading", { name: "Guided walkthrough" })).toBeVisible();
});

test("a paper without a walkthrough opens on the reader", async ({ page }) => {
  await mockApi(page, null, null);
  await page.goto("/papers/paper_fixture");
  await expect(page.getByRole("button", { name: "Reader", exact: true })).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("heading", { name: "Guided walkthrough" })).toHaveCount(0);
});

test("the original panel does not cover the header buttons and Escape closes it", async ({ page }) => {
  await mockApi(page, walkthrough("COMPLETED", [bigPicture, howItWorks]), null);
  await page.route("**/api/papers/paper_fixture/source/pages/**", (route) => route.fulfill({ status: 200, contentType: "image/png", body: Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==", "base64") }));
  for (const width of [1400, 820]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/papers/paper_fixture");
    const show = page.getByRole("button", { name: "Show original" });
    await expect(show.or(page.getByRole("button", { name: "Hide original", exact: true }))).toBeVisible();
    if (await show.isVisible()) await show.click(); // wide windows open it by default
    const panel = page.getByRole("complementary", { name: "Original paper" });
    await expect(panel).toBeVisible();
    const hide = page.getByRole("button", { name: "Hide original", exact: true });
    const hideBox = await hide.boundingBox();
    const panelBox = await panel.boundingBox();
    expect(hideBox && panelBox).toBeTruthy();
    const overlaps = hideBox!.x < panelBox!.x + panelBox!.width && hideBox!.x + hideBox!.width > panelBox!.x && hideBox!.y < panelBox!.y + panelBox!.height && hideBox!.y + hideBox!.height > panelBox!.y;
    expect(overlaps, `header button hidden under the panel at ${width}px`).toBe(false);
    await page.keyboard.press("Escape");
    await expect(panel).toHaveCount(0);
  }
});

const algorithmChapter = {
  ...widgetChapter,
  widgets: [
    {
      kind: "algorithm_card",
      label: "Algorithm 1",
      title: "Training loop",
      steps: [
        { number: "1", text: "Input: dataset D", evidence_ids: ["ev_fixture"] },
        { number: "2", text: "for each batch b in D do", evidence_ids: ["ev_fixture"] },
      ],
      evidence_ids: ["ev_fixture"],
    },
    {
      kind: "worked_example",
      equation_id: null,
      family: "softmax",
      generic_latex: "\\mathrm{softmax}(z)_i = \\frac{e^{z_i}}{\\sum_j e^{z_j}}",
      inputs: [{ name: "z", value: "[2, 1, 0.1]" }],
      steps: [
        { label: "Exponentiate each score", expression: "e^z", result: "[7.3891, 2.7183, 1.1052]" },
        { label: "Add them up", expression: "sum of e^z", result: "11.2126" },
      ],
      evidence_ids: [],
    },
  ],
};

test("algorithm card steps through the paper's lines and the worked example reveals steps", async ({ page }) => {
  await mockApi(page, walkthrough("COMPLETED", [bigPicture, algorithmChapter]), null);
  await openHowItWorks(page);
  const card = page.getByRole("region", { name: "Algorithm 1 step by step" });
  await expect(card.getByText("for each batch b in D do")).toBeVisible();
  await card.getByRole("button", { name: "Next line" }).click();
  await expect(card.getByText("Line 2 of 2")).toBeVisible();
  const example = page.getByRole("region", { name: "Worked example: softmax" });
  await expect(example.getByText("Illustrative numbers computed by PaperLens. They are not from the paper.")).toBeVisible();
  await expect(example.getByText("[7.3891, 2.7183, 1.1052]")).toBeVisible();
  await expect(example.getByText("11.2126")).toHaveCount(0);
  await example.getByRole("button", { name: "Next step" }).click();
  await expect(example.getByText("11.2126")).toBeVisible();
});
