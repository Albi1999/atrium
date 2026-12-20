import { expect, test, type Page } from "@playwright/test";

import { SEED_DOCS } from "../playwright.config";

// A single user journey across the whole app. The tests share one backend and run in order.
test.describe.configure({ mode: "serial" });

async function ask(page: Page, question: string) {
  await page.getByLabel("Message").fill(question);
  await page.getByLabel("Message").press("Enter");
  // The send button shows a spinner while the answer streams.
  await expect(page.getByRole("button", { name: "Send" })).toBeDisabled();
  await expect(page.getByLabel("Message")).toBeEnabled();
}

test("settings show the connected Workspace MCP server", async ({ page }) => {
  await page.goto("/settings");
  await expect(page.getByRole("heading", { name: "Settings" })).toBeVisible();
  // The status call starts the MCP server on first use, which can be slow on a cold machine.
  await expect(page.getByText("MCP server (stdio)")).toBeVisible({ timeout: 20_000 });
  await expect(page.getByText(/\d+ tools available/)).toBeVisible();
  await expect(page.getByText("Every day at 07:30 (UTC)")).toBeVisible();
});

test("a folder is indexed into the knowledge base", async ({ page }) => {
  await page.goto("/knowledge");
  await expect(page.getByText("No folders yet")).toBeVisible();

  await page.getByLabel("Folder path").fill("/definitely/not/here");
  await page.getByRole("button", { name: "Add folder" }).click();
  await expect(page.getByRole("alert")).toContainText("Not a directory");

  await page.getByLabel("Folder path").fill(SEED_DOCS);
  await page.getByRole("button", { name: "Add folder" }).click();
  const folders = page.getByRole("list", { name: "Indexed folders" });
  await expect(folders.getByText("ready")).toBeVisible({ timeout: 20_000 });
  await expect(folders).toContainText("5 files");
});

test("chat answers from local files through the files agent", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "How can I help today?" })).toBeVisible();

  await ask(page, "What do my notes say about the ACME rollout?");

  const answer = page.getByTestId("assistant-message").last();
  await expect(answer.getByText("Local files agent")).toBeVisible();
  await expect(answer).toContainText("acme-rollout.md");
  await expect(answer).toContainText("90 days");
  await expect(page).toHaveURL(/\/chat\/[\w-]+$/);

  // The conversation is persisted server-side and restored after a reload.
  await page.reload();
  await expect(page.getByTestId("user-message")).toHaveText("What do my notes say about the ACME rollout?");
  await expect(page.getByTestId("assistant-message")).toContainText("acme-rollout.md");
});

test("chat reads Gmail through the Workspace agent and MCP", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "New chat" }).click();
  await ask(page, "Do I have unread emails?");

  const answer = page.getByTestId("assistant-message").last();
  await expect(answer.getByText("Google Workspace agent")).toBeVisible();
  await expect(answer).toContainText("Priya Shah");
  await expect(answer).toContainText("ACME rollout: go/no-go");
  await expect(answer).not.toContainText("This week in AI"); // read, not unread

  await expect(page.getByRole("region", { name: "Conversations" }).getByRole("listitem")).toHaveCount(2);
});

test("a daily report is generated, rendered and emailed", async ({ page }) => {
  await page.goto("/reports");
  await expect(page.getByText("No reports yet")).toBeVisible();
  await expect(page.getByText(/Next scheduled briefing/)).toBeVisible();

  await page.getByRole("button", { name: "Generate now" }).click();
  await expect(page.getByRole("heading", { name: "Your daily briefing" })).toBeVisible({ timeout: 30_000 });

  const report = page.getByRole("article");
  await expect(report).toContainText("Daily stand-up"); // calendar scout
  await expect(report).toContainText("Q1 budget review moved to Wednesday"); // inbox scout
  await expect(report).toContainText("Update cloud cost forecast"); // tasks scout
  await expect(report.getByText("emailed")).toBeVisible();
  await expect(report.getByText("saved as Markdown")).toBeVisible();
});

test("a conversation can be deleted", async ({ page }) => {
  await page.goto("/");
  const conversations = page.getByRole("region", { name: "Conversations" }).getByRole("listitem");
  await expect(conversations).toHaveCount(2);
  await conversations.first().hover();
  await conversations.first().getByRole("button", { name: /Delete conversation/ }).click();
  await expect(conversations).toHaveCount(1);
});
