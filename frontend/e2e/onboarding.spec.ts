import { expect, test } from "@playwright/test";

test("registration opens the library without provider setup", async ({ page }) => {
  let authenticated = false;
  const user = { id: "user_onboarding", email: "onboarding@example.test", created_at: new Date().toISOString() };

  await page.route("**/api/auth/me", async (route) => route.fulfill(authenticated
    ? { status: 200, contentType: "application/json", body: JSON.stringify({ user }) }
    : { status: 401, contentType: "application/json", body: JSON.stringify({ detail: "Authentication required." }) }));
  await page.route("**/api/auth/register", async (route) => {
    authenticated = true;
    return route.fulfill({ status: 201, contentType: "application/json", body: JSON.stringify({ user }) });
  });
  await page.route("**/api/papers", async (route) => route.fulfill({ status: 200, contentType: "application/json", body: "[]" }));

  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Sign in to PaperLens" })).toBeVisible();
  await page.getByRole("button", { name: "Need an account? Create one" }).click();
  await page.getByLabel("Email").fill(user.email);
  await page.getByLabel("Password").fill("password123");
  await page.getByRole("button", { name: "Create account", exact: true }).click();
  await expect(page).toHaveURL(/\/library/);
  await expect(page.getByText("Add research paper")).toBeVisible();
  await expect(page.getByText("Provider settings")).toHaveCount(0);
});
