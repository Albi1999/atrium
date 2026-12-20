// Captures the README screenshots from the offline demo (`make demo` must be running).
//   node scripts/screenshots.mjs [baseUrl]
import { chromium } from "@playwright/test";
import { resolve } from "node:path";

const base = process.argv[2] ?? "http://127.0.0.1:8765";
const out = resolve(import.meta.dirname, "../../docs/images");
const docs = resolve(import.meta.dirname, "../../backend/testkit/seed/docs");

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
const shot = (name) => page.screenshot({ path: `${out}/${name}.png` });

await page.goto(`${base}/knowledge`);
await page.getByLabel("Folder path").fill(docs);
await page.getByRole("button", { name: "Add folder" }).click();
await page.getByText("ready").waitFor();
await shot("knowledge");

await page.goto(`${base}/chat`);
await page.getByRole("heading", { name: "How can I help today?" }).waitFor();
await shot("chat-empty");

const ask = async (q) => {
  await page.getByLabel("Message").fill(q);
  await page.getByLabel("Message").press("Enter");
  await page.waitForTimeout(400);
  await page.getByRole("button", { name: "Send" }).waitFor();
  await page.waitForFunction(() => !document.querySelector(".cursor-blink"));
};
await ask("Do I have unread emails?");
await ask("What do my notes say about the ACME rollout?");
await shot("chat");

await page.goto(`${base}/reports`);
await page.getByRole("button", { name: "Generate now" }).click();
await page.getByRole("heading", { name: "Your daily briefing" }).waitFor({ timeout: 30_000 });
await shot("reports");

await page.goto(`${base}/settings`);
await page.getByText(/tools available/).waitFor();
await shot("settings");

await browser.close();
console.log(`Screenshots written to ${out}`);
