import { expect, test } from "@playwright/test";

test("начальник открывает карту, склад видит только рабочие разделы", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Начальник производства" }).click();
  await expect(page.getByRole("heading", { name: "Обзор производства" })).toBeVisible();
  await page.getByRole("button", { name: "TPA-02 Крышка" }).click();
  await expect(page.getByRole("link", { name: "Разбор →" })).toHaveAttribute("href", "/shift/TPA-02/S02");
  const date = page.getByRole("combobox", { name: "Дата смены" });
  await date.selectOption("2026-11-02");
  await expect(page.getByText("Факт годных", { exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Выйти" }).click();
  await page.getByRole("button", { name: "Кладовщик" }).click();
  await expect(page.getByRole("heading", { name: "Склад сырья" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Аналитика цеха" })).toHaveCount(0);
  expect((await page.request.get("/api/analytics/plan")).status()).toBe(403);
  await page.goto("/analytics?tab=plan");
  await expect(page.getByRole("heading", { name: "Раздел недоступен" })).toBeVisible();
  await page.getByRole("link", { name: "Открыть рабочий раздел" }).click();
  await page.getByRole("spinbutton", { name: "Остаток, кг" }).fill("8");
  await page.getByRole("spinbutton", { name: "Расход, кг/мин" }).fill("2");
  await page.getByRole("spinbutton", { name: "Доставка, мин" }).fill("6");
  await expect(page.getByRole("status")).toContainText("Запросите пополнение сейчас");

  // Prototype: the role is switched in the header, without logging out.
  await page.getByRole("combobox", { name: "Роль" }).selectOption("master");
  await expect(page.getByRole("link", { name: "Разбор смены" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Склад сырья" })).toBeVisible();
});

test("на телефоне карта и служебные разделы доступны через меню", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page.getByRole("button", { name: "Начальник производства" }).click();
  await expect(page.getByRole("heading", { name: "Обзор производства" })).toBeVisible();
  await expect(page.getByRole("button", { name: /TPA-01/ })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.getByRole("button", { name: "Меню" }).click();
  await page.getByRole("link", { name: "Диспетчерская", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Диспетчерская" })).toBeVisible();
  await page.locator("summary").filter({ hasText: "09:40–09:58" }).click();
  await expect(page.getByText("Зафиксировано падение давления в контуре", { exact: false })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

test("технолог открывает паспорт и считывает код формы из изображения", async ({ page }) => {
  const { BarcodeFormat, QRCodeWriter } = await import("@zxing/library");
  const code = "PLAYWRIGHT-MOLD";
  const matrix = new QRCodeWriter().encode("KDR:MOLD:" + code, BarcodeFormat.QR_CODE, 180, 180, new Map());
  const marks = [];
  for (let y = 0; y < 180; y++) {
    for (let x = 0; x < 180; x++) {
      if (matrix.get(x, y)) marks.push(`M${x} ${y}h1v1h-1z`);
    }
  }
  const qr = Buffer.from(`<svg xmlns="http://www.w3.org/2000/svg" width="180" height="180"><rect width="180" height="180" fill="white"/><path d="${marks.join("")}" fill="black"/></svg>`);

  await page.goto("/tooling?shift=TPA-02%2FS02");
  await page.getByRole("button", { name: "Технолог", exact: true }).click();
  const register = page.locator("details").filter({ hasText: "Зарегистрировать форму" });
  await register.locator("summary").click();
  await register.getByLabel("Код формы", { exact: true }).fill(code);
  await page.getByRole("button", { name: "Создать паспорт" }).click();
  await expect(page.getByText(code + " · 4 гнёзд")).toBeVisible();

  const setup = page.locator("details").filter({ hasText: "Подтвердить установку" });
  await setup.locator("summary").click();
  await setup.getByLabel("Считать QR с фото").setInputFiles({ name: "mold.svg", mimeType: "image/svg+xml", buffer: qr });
  await expect(setup.getByLabel("Код формы", { exact: true })).toHaveValue(code);
  await setup.getByLabel("Источник проверки").fill("Контроль рабочего места");
  await setup.getByRole("button", { name: "Подтвердить конфигурацию" }).click();
  await expect(page.getByRole("row").filter({ hasText: code })).toContainText("Контроль рабочего места");
});
