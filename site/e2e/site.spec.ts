import { expect, test, type Page } from "@playwright/test";

const PAPER = "/papers/fixture/";

async function sidewaysScroll(page: Page): Promise<number> {
  return page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
}

test("home links to every paper and to the repository", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("link", { name: /Attention Is All You Need/ })).toHaveAttribute("href", PAPER);
  await expect(page.getByRole("link", { name: "Star on GitHub" }).first()).toHaveAttribute("href", "https://github.com/Shriprasad-P/Paper-Lens");
});

test("a claim opens its excerpt, page and arXiv link", async ({ page }) => {
  await page.goto(PAPER);
  await page.getByRole("button", { name: /show source/i }).first().click();
  const panel = page.getByRole("complementary", { name: "Source" });
  await expect(panel).toContainText("Page 3");
  await expect(panel).toContainText("based solely on attention mechanisms");
  await expect(panel.getByRole("link", { name: /arxiv/i })).toHaveAttribute("href", "https://arxiv.org/abs/1706.03762");
});

test("the source panel works by keyboard and returns focus", async ({ page }) => {
  await page.goto(PAPER);
  const button = page.getByRole("button", { name: /show source/i }).first();
  await button.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("button", { name: "Close source" })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("complementary", { name: "Source" })).toHaveCount(0);
  await expect(button).toBeFocused();
});

test("technical text replaces simple text and has its own sources", async ({ page }) => {
  await page.goto(PAPER);
  const chapter = page.getByRole("region", { name: "The big picture" });
  await chapter.getByRole("button", { name: "Technical", exact: true }).click();
  await expect(chapter).toContainText("dispenses with recurrence");
  await expect(chapter).not.toContainText("reads all the words together");
  await expect(chapter.getByRole("button", { name: /show source/i }).first()).toBeVisible();
});

test("diagram steps move forward and back", async ({ page }) => {
  await page.goto(PAPER);
  const chapter = page.getByRole("region", { name: "How it works" });
  await expect(chapter).toContainText("Step 1 of 2");
  await chapter.getByRole("button", { name: "Next step" }).click();
  await expect(chapter).toContainText("Step 2 of 2");
  await expect(chapter.locator('[data-highlighted="true"]')).toContainText("Compare");
  await expect(chapter.getByRole("button", { name: "Next step" })).toBeDisabled();
});

test("diagram boxes are not keyboard stops with editing instructions", async ({ page }) => {
  await page.goto(PAPER);
  await expect(page.locator(".walkthrough-diagram .react-flow__node")).toHaveCount(2);
  await expect(page.locator(".walkthrough-diagram .react-flow__node[tabindex], .walkthrough-diagram .react-flow__edge[tabindex]")).toHaveCount(0);
  await expect(page.locator(".walkthrough-diagram [aria-describedby]")).toHaveCount(0);
});

test("parts the checker does not cover say so", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("contentinfo")).toContainText("Analogies, background definitions, diagrams and interactive panels are reviewed by a person.");
  await page.goto(PAPER);
  const chapter = page.getByRole("region", { name: "How it works" });
  await expect(chapter).toContainText("Reviewed by a person, not by the automatic check.");
  await expect(chapter).toContainText("These panels were entered by hand and reviewed by a person, not by the automatic check.");
});

test("scrolling over a diagram scrolls the page", async ({ page }) => {
  await page.goto(PAPER);
  const diagram = page.locator(".walkthrough-diagram");
  await diagram.scrollIntoViewIfNeeded();
  const box = (await diagram.boundingBox())!;
  await page.mouse.move(box.x + box.width / 2, box.y + 60);
  const before = await page.evaluate(() => window.scrollY);
  await page.mouse.wheel(0, 200);
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(before);
});

test("equation walker opens the source of its term", async ({ page }) => {
  await page.goto(PAPER);
  const walker = page.getByRole("region", { name: "Equation walker" });
  await walker.getByRole("button", { name: "View source evidence" }).click();
  await expect(page.getByRole("complementary", { name: "Source" })).toContainText("extremely small gradients");
});

for (const width of [390, 768]) {
  test(`no sideways scroll at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    for (const path of ["/", PAPER]) {
      await page.goto(path);
      expect(await sidewaysScroll(page)).toBeLessThanOrEqual(0);
    }
    await page.getByRole("button", { name: /show source/i }).first().click();
    expect(await sidewaysScroll(page)).toBeLessThanOrEqual(0);
  });
}

test("simple text is in the HTML without JavaScript", async ({ browser }) => {
  const context = await browser.newContext({ javaScriptEnabled: false });
  const page = await context.newPage();
  await page.goto(`http://127.0.0.1:4173${PAPER}`);
  await expect(page.getByText("reads all the words together")).toBeVisible();
  await expect(page.getByText("Each word is compared with every other word")).toBeVisible();
  await context.close();
});

test("page names both models, the reviewer and how to report a mistake", async ({ page }) => {
  await page.goto(PAPER);
  const footer = page.getByRole("contentinfo");
  await expect(footer).toContainText("Written by fixture-writer, checked by fixture-checker, reviewed by Test Reviewer.");
  const report = await footer.getByRole("link", { name: "Report a mistake" }).getAttribute("href");
  expect(new URL(report!).searchParams.get("title")).toContain("Attention Is All You Need");
});

test("no page errors or failed requests", async ({ page }) => {
  const problems: string[] = [];
  page.on("pageerror", (error) => problems.push(error.message));
  page.on("console", (message) => { if (message.type() === "error") problems.push(message.text()); });
  page.on("response", (response) => { if (response.status() >= 400) problems.push(`${response.status()} ${response.url()}`); });
  await page.goto("/", { waitUntil: "networkidle" });
  await page.goto(PAPER, { waitUntil: "networkidle" });
  expect(problems).toEqual([]);
});
