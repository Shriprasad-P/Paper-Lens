import { expect, test } from "@playwright/test";

import { readerFixture } from "./fixtures";


test.beforeEach(async ({ page }) => {
  // Keep deterministic reader fixtures focused on reader behavior.
  await page.route("**/api/auth/me", async (route) => route.fulfill({
    status: 200,
    contentType: "application/json",
    body: JSON.stringify({ user: { id: "user_fixture", email: "fixture@example.test", created_at: new Date().toISOString() } }),
  }));
});

test("opening a saved paper reparses it and builds its visual story automatically", async ({ page }) => {
  let reparsed = false;
  let extracted = false;
  let visualized = false;
  await page.route("**/api/papers/ingest", async (route) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ id: "paper_fixture" }) }));
  await page.route("**/api/papers/paper_fixture/reader", async (route) => route.fulfill({
    status: 200,
    contentType: "application/json",
    body: JSON.stringify({
      ...readerFixture,
      document: { ...readerFixture.document, parser_name: "pymupdf", parser_version: reparsed ? "1.28.2+paperlens.2" : "1.28.2" },
      analysis: extracted ? readerFixture.analysis : null,
      interactive_paper: visualized ? readerFixture.interactive_paper : null,
      capabilities: { ai_analysis_enabled: true },
    }),
  }));
  await page.route("**/api/papers/paper_fixture/reparse", async (route) => {
    reparsed = true;
    return route.fulfill({ status: 200, contentType: "application/json", body: '{"ok":true}' });
  });
  await page.route("**/api/papers/paper_fixture/extract", async (route) => {
    expect(reparsed).toBe(true);
    extracted = true;
    return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(readerFixture.analysis) });
  });
  await page.route("**/api/papers/paper_fixture/interactive", async (route) => {
    visualized = true;
    return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(readerFixture.interactive_paper) });
  });
  await page.route("**/api/papers/paper_fixture/source/pages/*", async (route) => route.fulfill({ status: 200, contentType: "image/png", body: Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==", "base64") }));
  await page.route("**/api/papers/paper_fixture/source", async (route) => route.fulfill({ status: 200, contentType: "application/pdf", body: "%PDF-fixture" }));
  await page.goto("/library");
  await page.getByLabel("Paper identifier, citation, or URL").fill("1706.03762");
  await page.getByRole("button", { name: "Open Interactive Paper" }).click();
  await expect(page.locator(".visual-diagram").first()).toBeVisible();
  await expect(page.getByRole("table", { name: "Formulas, functions, and equations in this paper" })).toBeVisible();
  expect(reparsed).toBe(true);
  expect(extracted).toBe(true);
  expect(visualized).toBe(true);
});

test("reader, evidence drawer, PDF navigation, and grounded chat work with deterministic mocks", async ({ page }) => {
  let chatAnswered = false;
  await page.route("**/api/papers/paper_fixture/source/pages/*", async (route) => route.fulfill({ status: 200, contentType: "image/png", body: Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==", "base64") }));
  await page.route("**/api/papers/ingest", async (route) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ id: "paper_fixture" }) }));
  await page.route("**/api/papers/paper_fixture/reader", async (route) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(readerFixture) }));
  await page.route("**/api/papers/paper_fixture/documents/doc_fixture/figures/fig_1", async (route) => route.fulfill({ status: 200, contentType: "image/png", body: Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFgAI/ScLytQAAAABJRU5ErkJggg==", "base64") }));
  await page.route("**/api/papers/paper_fixture/source", async (route) => route.fulfill({ status: 200, contentType: "application/pdf", body: "%PDF-fixture" }));
  await page.route("**/api/papers/paper_fixture/evidence/ev_fixture", async (route) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ id: "ev_fixture", paper_id: "paper_fixture", document_id: "doc_fixture", evidence_type: "PARAGRAPH", source_text: "The fixture method is source grounded.", page: 1, section_id: "sec_001", paragraph_id: "para_001", equation_id: null, source_region: null }) }));
  await page.route("**/api/papers/paper_fixture/verify", async (route) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ paper_id: "paper_fixture", document_id: "doc_fixture", document_hash: "hash", available: true, error: null, summary: { total_claims: 1, supported: 1, partially_supported: 0, unsupported: 0, contradictory: 0, unverified: 0, verified_at: new Date().toISOString() }, results: [] }) }));
  await page.route("**/api/papers/paper_fixture/chat/sessions", async (route) => route.fulfill({ status: 201, contentType: "application/json", body: JSON.stringify({ session_id: "session_fixture", paper_id: "paper_fixture", document_id: "doc_fixture", document_hash: "hash", created_at: new Date().toISOString(), updated_at: new Date().toISOString() }) }));
  await page.route("**/api/papers/paper_fixture/chat/sessions/session_fixture/messages", async (route) => {
    chatAnswered = true;
    return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ message_id: "message_fixture", answer: "The fixture method is source grounded.", status: "ANSWERED", sufficient_evidence: true, citations: [{ evidence_id: "ev_fixture", page: 1, section_id: "sec_001" }] }) });
  });
  await page.route("**/api/papers/paper_fixture/chat/sessions/session_fixture", async (route) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ session: { id: "session_fixture", paper_id: "paper_fixture", document_id: "doc_fixture", document_hash: "hash", created_at: new Date().toISOString(), updated_at: new Date().toISOString() }, messages: chatAnswered ? [{ id: "user_fixture", session_id: "session_fixture", role: "USER", content: "Explain the method.", status: null, citations: [], sufficient_evidence: null, document_id: "doc_fixture", retrieval_query: "explain method", retrieved_evidence_ids: ["ev_fixture"], retrieval_scores: {}, retriever_version: "bm25-v1", provider: "fixture", model: "fixture", created_at: new Date().toISOString() }, { id: "message_fixture", session_id: "session_fixture", role: "ASSISTANT", content: "The fixture method is source grounded.", status: "ANSWERED", citations: [{ evidence_id: "ev_fixture", page: 1, section_id: "sec_001" }], sufficient_evidence: true, document_id: "doc_fixture", retrieval_query: "explain method", retrieved_evidence_ids: ["ev_fixture"], retrieval_scores: {}, retriever_version: "bm25-v1", provider: "fixture", model: "fixture", created_at: new Date().toISOString() }] : [] }) }));
  await page.goto("/library");
  await page.getByLabel("Paper identifier, citation, or URL").fill("1706.03762");
  await page.getByRole("button", { name: "Open Interactive Paper" }).click();
  await expect(page).toHaveURL(/papers\/paper_fixture/);
  await expect(page.getByRole("heading", { name: /Attention Is All You Need/ })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Paper in one minute" })).toBeVisible();
  await page.locator("button.reader-nav-item", { hasText: "How it works" }).click();
  await expect(page.getByRole("heading", { name: "How it works" })).toBeVisible();
  await page.getByRole("button", { name: "Attention" }).click();
  await expect(page.locator(".visual-detail").getByText("Attend over features.")).toBeVisible();
  await page.getByRole("button", { name: /View source evidence for Attention/ }).click();
  await expect(page.getByRole("dialog")).toContainText("fixture method");
  await page.getByRole("button", { name: "Close evidence" }).click();
  await expect(page.getByText("Cross-entropy measures").first()).toBeVisible();
  await expect(page.getByRole("table", { name: "Formulas, functions, and equations in this paper" })).toContainText("Training objective for the model.");
  await expect(page.getByText("Architecture diagram from the paper.").first()).toBeVisible();
  await expect(page.locator(".artifact-image")).toHaveAttribute("src", /^blob:/);
  await expect(page.getByText("Benchmark comparison.").first()).toBeVisible();
  await expect(page.locator(".table-chart")).toBeVisible();
  await expect(page.getByRole("img", { name: /Original paper, page/ })).toBeVisible();
  await expect(page.getByRole("img", { name: /Original paper, page/ })).toHaveAttribute("src", /^blob:/);
  await page.getByRole("button", { name: "Ask PaperLens" }).first().click();
  await expect(page.getByText("Ask this paper", { exact: true })).toBeVisible();
  await page.getByLabel("Question").fill("Explain the method.");
  await page.getByRole("button", { name: "Ask PaperLens" }).last().click();
  await expect(page.getByText("The fixture method is source grounded.")).toBeVisible();
  await page.getByRole("button", { name: "[1]" }).click();
  await expect(page.getByRole("dialog")).toContainText("fixture method");
  await page.getByRole("button", { name: "Close evidence" }).click();
  // With an interactive paper the page shows it instead of the raw "Source analysis" panel.
  await expect(page.getByText("Source analysis")).toHaveCount(0);
});

test("without an interactive paper the Source analysis panel offers verification", async ({ page }) => {
  await page.route("**/api/papers/paper_fixture/reader", async (route) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ ...readerFixture, interactive_paper: null }) }));
  await page.route("**/api/papers/paper_fixture/source/pages/*", async (route) => route.fulfill({ status: 200, contentType: "image/png", body: Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==", "base64") }));
  let verified = false;
  await page.route("**/api/papers/paper_fixture/verify", async (route) => {
    verified = true;
    return route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ paper_id: "paper_fixture", document_id: "doc_fixture", document_hash: "hash", available: true, error: null, summary: { total_claims: 1, supported: 1, partially_supported: 0, unsupported: 0, contradictory: 0, unverified: 0, verified_at: new Date().toISOString() }, results: [] }) });
  });
  await page.goto("/papers/paper_fixture");
  await expect(page.getByText("Source analysis")).toBeVisible();
  await page.getByRole("button", { name: "Verify analysis" }).click();
  await expect.poll(() => verified).toBe(true);
});

test("unified paper outline remains usable at a mobile width", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.route("**/api/papers/ingest", async (route) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ id: "paper_fixture" }) }));
  await page.route("**/api/papers/paper_fixture/reader", async (route) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(readerFixture) }));
  await page.route("**/api/papers/paper_fixture/source", async (route) => route.fulfill({ status: 200, contentType: "application/pdf", body: "%PDF-fixture" }));
  await page.goto("/library");
  await page.getByLabel("Paper identifier, citation, or URL").fill("1706.03762");
  await page.getByRole("button", { name: "Open Interactive Paper" }).click();
  await expect(page.getByRole("heading", { name: "Paper in one minute" })).toBeVisible();
  await page.getByRole("button", { name: "Show outline" }).click();
  await page.locator("button.reader-nav-item", { hasText: "How it works" }).click();
  await expect(page.getByRole("heading", { name: "How it works" })).toBeVisible();
});

test("workspace and research entry points remain navigable without live providers", async ({ page }) => {
  await page.route("**/api/workspaces", async (route) => {
    if (route.request().method() === "POST") {
      return route.fulfill({ status: 201, contentType: "application/json", body: JSON.stringify({ id: "workspace_fixture", name: "Fixture workspace", created_at: new Date().toISOString(), updated_at: new Date().toISOString() }) });
    }
    return route.fulfill({ status: 200, contentType: "application/json", body: "[]" });
  });
  const workspaceFixture = { workspace: { id: "workspace_fixture", name: "Fixture workspace", created_at: new Date().toISOString(), updated_at: new Date().toISOString() }, papers: [] };
  await page.route("**/api/workspaces/workspace_fixture", async (route) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(workspaceFixture) }));
  await page.route("**/api/workspaces/workspace_fixture/papers/*", async (route) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ ...workspaceFixture, papers: [{ paper_id: "paper_a", title: "Paper A", arxiv_id: "1706.03762", analyzed: true, added_at: new Date().toISOString() }, { paper_id: "paper_b", title: "Paper B", arxiv_id: "1706.03763", analyzed: true, added_at: new Date().toISOString() }] }) }));
  await page.route("**/api/workspaces/workspace_fixture/compare", async (route) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ paper_ids: ["paper_a", "paper_b"], dimensions: [{ name: "Method", entries: [], comparability: "NOT_COMPARABLE", note: "Fixture" }] }) }));
  await page.route("**/api/research/runs", async (route) => route.fulfill({ status: 201, contentType: "application/json", body: JSON.stringify({ run: { id: "research_fixture", status: "CREATED" } }) }));
  await page.route("**/api/research/runs/research_fixture", async (route) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ run: { id: "research_fixture", workspace_id: null, research_question: "Which methods improve retrieval?", status: "COMPLETED", execution_state: "COMPLETED", created_at: new Date().toISOString(), updated_at: new Date().toISOString(), completed_at: new Date().toISOString(), max_iterations: 1, max_candidates: 1, max_ingested_papers: 1, planner_provider: "fixture", planner_model: "fixture", prompt_version: "v1", schema_version: "v1" }, plan: null, queries: ["retrieval methods"], candidates: [], events: [{ id: "event_fixture", research_run_id: "research_fixture", event_type: "RUN_COMPLETED", message: "Fixture report completed.", metadata: {}, created_at: new Date().toISOString() }], coverage: { sufficient: true, covered_concepts: ["retrieval"], missing_concepts: [], relevant_paper_ids: ["paper_fixture"], evidence_count: 1, summary: "Fixture coverage." }, report: { research_question: "Which methods improve retrieval?", executive_summary: [{ claim_id: "claim_fixture", statement: "The fixture method is source grounded.", source_papers: ["paper_fixture"], evidence_refs: [{ paper_id: "paper_fixture", document_id: "doc_fixture", evidence_id: "ev_fixture" }], origin: "AUTHOR_EXPLICIT", verification_status: "UNVERIFIED" }], themes: [], methods: [], agreements: [], contradictions: [], research_gaps: [], limitations: [], future_directions: [], papers: [], coverage: { sufficient: true, covered_concepts: ["retrieval"], missing_concepts: [], relevant_paper_ids: ["paper_fixture"], evidence_count: 1, summary: "Fixture coverage." }, discovery_queries: ["retrieval methods"], candidate_count: 1, selected_count: 1 } }) }));
  await page.route("**/api/papers/paper_fixture/evidence/ev_fixture", async (route) => route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ id: "ev_fixture", paper_id: "paper_fixture", document_id: "doc_fixture", evidence_type: "PARAGRAPH", source_text: "The fixture method is source grounded.", page: 1, section_id: "sec_001", paragraph_id: "para_001", equation_id: null, source_region: null }) }));
  await page.goto("/workspaces");
  await page.getByLabel("Create workspace").fill("Fixture workspace");
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(page).toHaveURL(/workspaces\/workspace_fixture/);
  await expect(page.getByRole("heading", { name: "Fixture workspace" })).toBeVisible();
  await page.getByLabel("Add ingested paper ID").fill("paper_a");
  await page.getByRole("button", { name: "Add paper" }).click();
  await page.getByLabel("Select Paper A").check();
  await page.getByLabel("Select Paper B").check();
  await page.getByRole("button", { name: /Compare selected/ }).click();
  await expect(page.getByText("Comparison IR", { exact: true })).toBeVisible();
  await page.goto("/research");
  await page.getByLabel("Research question").fill("Which methods improve retrieval?");
  await page.getByRole("button", { name: "Start evidence search" }).click();
  await expect(page).toHaveURL(/research\/research_fixture/);
  await expect(page.locator(".run-status")).toContainText("COMPLETED");
  await page.getByRole("button", { name: /paper_fixture · ev_fixture/ }).click();
  await expect(page.getByRole("dialog", { name: "Research evidence" })).toContainText("fixture method");
});

test("ingestion failure is visible and does not navigate", async ({ page }) => {
  await page.route("**/api/papers/ingest", async (route) => route.fulfill({ status: 422, contentType: "application/json", body: JSON.stringify({ detail: "Invalid arXiv identifier." }) }));
  await page.goto("/library");
  await page.getByLabel("Paper identifier, citation, or URL").fill("not-an-arxiv-id");
  await page.getByRole("button", { name: "Open Interactive Paper" }).click();
  await expect(page.locator(".error-card")).toContainText("Invalid arXiv identifier.");
  await expect(page).toHaveURL(/\/library$/);
});

test("plain-text ingestion failures retain the upstream reason", async ({ page }) => {
  await page.route("**/api/papers/ingest", async (route) => route.fulfill({ status: 502, contentType: "text/plain", body: "arXiv is temporarily unavailable." }));
  await page.goto("/library");
  await page.getByLabel("Paper identifier, citation, or URL").fill("1706.03762");
  await page.getByRole("button", { name: "Open Interactive Paper" }).click();
  await expect(page.locator(".error-card")).toContainText("arXiv is temporarily unavailable.");
  await expect(page.locator(".error-card")).not.toContainText("Request failed.");
});
