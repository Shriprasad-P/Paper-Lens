import { expect, test, type Page } from "@playwright/test";

const setup = { service: "gemini", writer_model: "writer-x", checker_model: "checker-y", base_url: "https://models.example/v1", key_hint: "ending abcd", local: false };
const chapter = {
  id: "chapter_00_big_picture", kind: "BIG_PICTURE", title: "The big picture", analogy: null, diagram: null, steps: [], glossary: [], widgets: [], keyPoints: [], technical: [],
  simple: [{ text: "It has six layers.", sourceIds: ["s1"] }, { text: "It cooks dinner.", sourceIds: [], status: "UNSUPPORTED", rationale: "The paper never mentions cooking." }],
  takeaway: { text: "Six layers are enough.", sourceIds: ["s1"] },
};
const base = { paperId: "p1", title: "A small paper", authors: ["Ada"], arxivUrl: null, characters: 9000, totalChapters: 7, requests: { usual: 14, most: 42 }, message: "", counts: {}, chapters: [], sources: {} };
const ready = { ...base, state: "READY", writerModel: "writer-x", checkerModel: "checker-y", chapters: [chapter], sources: { s1: { page: 3, excerpt: "a stack of N = 6 identical layers" } }, counts: { SUPPORTED: 2, UNSUPPORTED: 1 } };

async function mock(page: Page, saved: typeof setup | null) {
  let current = saved;
  let state: object = { ...base, state: "NOT_STARTED" };
  const json = (body: unknown) => ({ status: 200, contentType: "application/json", body: JSON.stringify(body) });
  await page.route("**/api/auth/me", (route) => route.fulfill(json({ user: { id: "u", email: "local@paperlens.invalid", created_at: "2026-01-01T00:00:00Z" } })));
  await page.route("**/api/papers", (route) => route.fulfill(json([])));
  await page.route("**/api/papers/ingest", (route) => route.fulfill(json({ id: "p1" })));
  await page.route("**/api/explain/setup", (route) => {
    if (route.request().method() === "PUT") current = setup;
    return route.fulfill(json({ setup: current }));
  });
  await page.route("**/api/explain/setup/test", (route) => route.fulfill(json({ ok: true, message: "writer-x and checker-y answered." })));
  await page.route("**/api/papers/p1/explanation", (route) => {
    if (route.request().method() === "POST") state = ready;
    return route.fulfill(json(state));
  });
  await page.route("**/api/papers/p1/claims", (route) => route.fulfill(json(route.request().method() === "GET" ? [] : [
    { text: "It has six layers.", status: "SUPPORTED", rationale: "Stated on page 3.", sources: [ready.sources.s1], checked_by: "checker-y", checked_at: "2026-01-01T00:00:00Z" },
    { text: "It has nine layers.", status: "CONTRADICTORY", rationale: "The paper says six.", sources: [ready.sources.s1], checked_by: "checker-y", checked_at: "2026-01-01T00:00:00Z" },
  ])));
}

test("a reader adds a paper, sees the cost first, and gets a page with its failed sentence marked", async ({ page }) => {
  await mock(page, null);
  await page.goto("/");
  await expect(page).toHaveURL(/\/explain$/);
  await page.getByLabel("Link, arXiv number or DOI").fill("https://arxiv.org/abs/2106.09685");
  await page.getByRole("button", { name: "Add from link" }).click();
  await expect(page).toHaveURL(/\/explain\/p1$/);
  await expect(page.getByRole("button", { name: "Start", exact: true })).toBeDisabled();

  await page.getByLabel("Service").selectOption("gemini");
  await page.getByLabel("Model that writes").fill("writer-x");
  await page.getByLabel("API key").fill("made-up");
  await page.getByRole("button", { name: "Save and test" }).click();
  await expect(page.getByText("writer-x and checker-y answered.")).toBeVisible();
  await expect(page.getByText(/about 14 requests to your model and 42 at most\. The paper's text is sent to models\.example/)).toBeVisible();

  await page.getByRole("button", { name: "Start", exact: true }).click();
  await expect(page.getByText("Checked by AI, not reviewed by a person.")).toBeVisible();
  await expect(page.getByText("1 sentence did not pass the check")).toBeVisible();
  await page.getByRole("button", { name: /Not in the paper\. Show why: It cooks dinner/ }).click();
  await expect(page.getByRole("complementary", { name: "Source" })).toContainText("The paper never mentions cooking.");
});

test("a reader checks their own claims", async ({ page }) => {
  await mock(page, setup);
  await page.goto("/explain/p1");
  await page.getByLabel("Claims, one or more sentences").fill("It has six layers. It has nine layers.");
  await page.getByRole("button", { name: "Check against the paper" }).click();
  await expect(page.locator(".explain-claims li")).toHaveCount(2);
  await expect(page.locator(".explain-claims")).toContainText("The paper says otherwise");
  await page.getByText("What the paper says").first().click();
  await expect(page.locator(".explain-claims figure").first()).toContainText("Page 3");
});
