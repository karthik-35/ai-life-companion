import { test, expect } from "@playwright/test";

test("authenticated persistent chat, progressive output, cancellation, retry and CRUD", async ({
  page,
}, info) => {
  const failures: string[] = [];
  page.on("pageerror", (error) => failures.push(error.message));
  await page.goto("/register");
  await page
    .getByLabel("Email", { exact: true })
    .fill(`browser-${crypto.randomUUID()}@example.com`);
  await page
    .getByLabel("Password", { exact: true })
    .fill("a browser test passphrase 42");
  await page
    .getByRole("button", { name: "Create account", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "What’s on your mind?" }),
  ).toBeVisible();
  await page
    .getByLabel("AI provider and model")
    .selectOption("mock|deterministic");
  const input = page.getByLabel("Message your companion");
  const first =
    "A thought for this evening. " + "I am taking time to reflect. ".repeat(8);
  await input.fill(first);
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await expect(page.getByRole("button", { name: "Stop reply" })).toBeVisible();
  const assistant = page.locator(".chat-message.assistant p");
  await expect(assistant).toContainText("I'm here");
  // The answer is visible while generation is still active.
  await expect(page.getByRole("button", { name: "Stop reply" })).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Send", exact: true }),
  ).toBeVisible();
  await expect(assistant).toHaveText(`I'm here with you. You said: ${first}`);
  await expect(page.locator(".chat-message")).toHaveCount(2);
  const title = first.slice(0, 120).trim();
  await page.reload();
  await page
    .getByRole("button", { name: `Open ${title}`, exact: true })
    .click();
  await expect(page.locator(".chat-message")).toHaveCount(2);
  await expect(assistant).toContainText("I'm here with you");
  await page.screenshot({ path: info.outputPath("chat.png"), fullPage: true });
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth,
  );
  expect(overflow).toBe(false);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
  await input.fill("A message to stop and retry. " + "slowly ".repeat(60));
  await page.getByRole("button", { name: "Send", exact: true }).click();
  await expect(page.getByRole("button", { name: "Stop reply" })).toBeVisible();
  await page.getByRole("button", { name: "Stop reply" }).click();
  await expect(page.getByRole("alert")).toContainText("Reply stopped");
  await page.getByRole("button", { name: "Retry message" }).click();
  await expect(
    page.getByRole("button", { name: "Send", exact: true }),
  ).toBeVisible({ timeout: 15000 });
  await expect(page.locator(".chat-message")).toHaveCount(4);
  await page.reload();
  await page
    .getByRole("button", { name: `Open ${title}`, exact: true })
    .click();
  await expect(page.locator(".chat-message")).toHaveCount(4);
  await page
    .getByRole("button", { name: `Rename ${title}`, exact: true })
    .click();
  await page.getByLabel("Conversation title").fill("A fresh perspective");
  await page.getByRole("button", { name: "Save title" }).click();
  await expect(
    page.getByRole("heading", { name: "A fresh perspective", exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "＋ New Chat", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "What’s on your mind?" }),
  ).toBeVisible();
  await page
    .getByRole("button", { name: "Open A fresh perspective", exact: true })
    .click();
  await expect(page.locator(".chat-message")).toHaveCount(4);
  await page
    .getByRole("button", { name: "Delete A fresh perspective", exact: true })
    .click();
  await page
    .getByRole("button", { name: "Delete conversation", exact: true })
    .click();
  await expect(
    page.getByRole("button", { name: "Open A fresh perspective", exact: true }),
  ).toHaveCount(0);
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Welcome back", exact: true }),
  ).toBeVisible();
  expect(failures).toEqual([]);
});
