import { expect, test } from "@playwright/test";
import { createHash, randomUUID } from "node:crypto";

const token = "stuffmap-disposable-e2e-secret";
const authorization = { Authorization: `Bearer ${token}` };
const png = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAwAAAAICAIAAABChommAAAAFUlEQVR4nGNkYPjPQAgwEVQx7BUBAC5SAQ9y7SbzAAAAAElFTkSuQmCC", "base64");

test("edit, move, photograph, resolve a stale form and restore ZIP on the LAN origin", async ({ page, request, baseURL }, info) => {
  const external: string[] = [];
  page.on("request", req => { if (req.url().startsWith("http") && new URL(req.url()).origin !== baseURL) external.push(req.url()); });
  const suffix = info.project.name;
  const house = `Workshop ${suffix}`;
  const item = `Cordless drill ${suffix}`;
  const getData = async () => {
    const response = await request.get("/api/v1/snapshot?include_deleted=true", { headers: authorization });
    expect(response.ok()).toBeTruthy();
    return response.json();
  };

  await page.goto("/");
  const localIP = !["127.0.0.1", "localhost"].includes(new URL(baseURL!).hostname);
  if (localIP) expect(await page.evaluate(() => isSecureContext)).toBe(false);
  await page.getByLabel("Access token").fill(token);
  await page.getByRole("button", { name: "Connect", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Inventory" })).toBeVisible();
  await page.getByLabel("Language").selectOption("ru");
  await expect(page.getByRole("heading", { name: "Инвентарь" })).toBeVisible();
  await page.getByLabel("Язык").selectOption("en");
  await page.getByRole("button", { name: "Switch to dark theme" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");

  await page.getByRole("link", { name: /New location/ }).click();
  await page.getByLabel("Name", { exact: true }).fill(house);
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByRole("status").filter({ hasText: "Saved" })).toBeVisible();
  await page.getByRole("link", { name: "+ Zones" }).click();
  await page.getByLabel("Name", { exact: true }).fill(`Bench ${suffix}`);
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await page.getByRole("link", { name: "+ Containers" }).click();
  await page.getByLabel("Name", { exact: true }).fill(`Box ${suffix}`);
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await page.getByRole("link", { name: "+ Containers" }).click();
  await page.getByLabel("Name", { exact: true }).fill(`Drawer ${suffix}`);
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page).toHaveURL(/#\/inventory\/containers\/[0-9a-f-]{36}$/);
  const tree = page.getByRole("complementary");
  const houseLink = tree.getByRole("link", { name: house });
  const save = page.getByRole("button", { name: "Save", exact: true });
  await houseLink.click();
  await page.getByRole("link", { name: "+ Items" }).click();
  await page.getByLabel("Name", { exact: true }).fill(item);
  await page.getByLabel("Barcode", { exact: true }).fill("0123456789");
  const favorite = page.locator(".editor-favorite-toggle");
  await expect(favorite).toBeVisible();
  await expect(favorite).toHaveAttribute("aria-label", "Add to favorites");
  await expect(favorite).toHaveAttribute("title", "Add to favorites");
  await expect(favorite).toHaveAttribute("aria-pressed", "false");
  await favorite.click();
  await expect(favorite).toHaveAttribute("aria-pressed", "true");
  await expect(favorite).toHaveAttribute("aria-label", "Remove from favorites");
  await save.click();
  await expect(page).toHaveURL(/#\/inventory\/items\/[0-9a-f-]{36}$/);
  await expect(page.getByRole("status").filter({ hasText: "Saved" })).toBeVisible();
  const created = await getData();
  expect(created.tables.items.find((row: { name: string }) => row.name === item).is_favorite).toBe(1);
  await houseLink.click();
  await page.getByRole("region", { name: /^Items/ }).getByRole("link", { name: item, exact: true }).click();
  await page.getByRole("combobox", { name: "Container", exact: true }).selectOption({ label: `Drawer ${suffix}` });
  await save.press("Enter");
  await expect(page).toHaveURL(/#\/inventory\/items\/[0-9a-f-]{36}$/);
  await expect(page.getByRole("status").filter({ hasText: "Saved" })).toBeVisible();

  await page.getByLabel("Upload photo").setInputFiles({ name: "shelf.png", mimeType: "image/png", buffer: png });
  const image = page.getByRole("img", { name: "Inventory photo" });
  await expect(image).toBeVisible();
  await expect.poll(() => image.evaluate(el => (el as HTMLImageElement).naturalWidth)).toBeGreaterThan(0);
  await page.getByRole("button", { name: "New polygon" }).click();
  const canvas = page.locator(".photo-canvas svg");
  // Enlarge this tiny fixture while testing pointer coordinates.
  await page.addStyleTag({ content: ".photo-canvas img{width:280px}" });
  await canvas.click({ position: { x: 35, y: 35 } });
  await canvas.click({ position: { x: 190, y: 58 } });
  await canvas.click({ position: { x: 130, y: 140 } });
  await page.getByRole("button", { name: "Save polygon" }).click();
  await expect(canvas.locator("polygon:not(.editing)")).toHaveCount(1);
  const staged = await getData();
  const localItem = staged.tables.items.find((row: { name: string }) => row.name === item);
  const poly = staged.tables.regions.find((row: { photo_id: string }) => staged.tables.photos.some((p: { id: string; entity_id: string }) => p.id === row.photo_id && p.entity_id === localItem.id));
  expect(JSON.parse(poly.points)).toHaveLength(3);

  await page.getByLabel("Name", { exact: true }).fill(`${item} (browser edit)`);
  const other = await request.post("/api/v1/sync/push", {
    headers: { ...authorization, "X-StuffMap-Protocol": "1", "X-StuffMap-Database": staged.database_id, "X-StuffMap-Generation": staged.generation },
    data: { device_id: "second-device", changes: [{ table: "items", operation_id: randomUUID(), base_revision: localItem.rev, data: { id: localItem.id, name: `${item} (phone edit)` } }] },
  });
  expect(other.ok()).toBeTruthy();
  await page.getByRole("button", { name: "Refresh" }).click();
  await expect(page.getByText("The server changed this record.", { exact: false })).toBeVisible();
  await expect(page.getByLabel("Name", { exact: true })).toHaveValue(`${item} (browser edit)`);
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Conflicts" })).toBeVisible();
  await page.reload();
  await expect(page.locator("pre").filter({ hasText: `${item} (browser edit)` })).toBeVisible();
  await expect(page.locator("pre").filter({ hasText: `${item} (phone edit)` })).toBeVisible();
  await page.getByRole("button", { name: "Use mine" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Use mine" }).click();
  await expect(page.getByText("Nothing here yet.")).toBeVisible();

  await page.getByRole("link", { name: "Search", exact: true }).click();
  await page.getByRole("searchbox").fill("0123456789");
  await page.getByRole("checkbox", { name: `${item} (browser edit)` }).check();
  await page.getByRole("button", { name: "Delete", exact: true }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Delete" }).click();
  await expect(page.getByRole("checkbox", { name: `${item} (browser edit)` })).toHaveCount(0);
  await page.getByRole("link", { name: "Trash", exact: true }).click();
  await page.getByRole("checkbox", { name: `${item} (browser edit)` }).check();
  await page.getByRole("button", { name: "Restore", exact: true }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Restore" }).click();
  await expect(page.getByRole("checkbox", { name: `${item} (browser edit)` })).toHaveCount(0);

  await page.getByRole("link", { name: "Backups", exact: true }).click();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download full ZIP" }).click();
  const file = await download;
  expect(file.suggestedFilename()).toMatch(/\.zip$/);
  await page.getByLabel("File", { exact: true }).setInputFiles((await file.path())!);
  await page.getByRole("button", { name: "Restore ZIP" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Restore ZIP" }).click();
  await expect(page.getByText("Database restored; reconnect other devices.", { exact: false })).toBeVisible();
  const restored = await getData();
  expect(restored.generation).not.toBe(staged.generation);
  expect(restored.tables.regions.find((r: { id: string }) => r.id === poly.id).points).toBe(poly.points);
  const photo = restored.tables.photos.find((p: { id: string }) => p.id === poly.photo_id);
  const bytes = await (await request.get(`/api/v1/photos/${photo.id}`, { headers: authorization })).body();
  expect(createHash("sha256").update(bytes).digest("hex")).toBe(createHash("sha256").update(png).digest("hex"));
  expect(external).toEqual([]);
});
