import { expect, test, type Page } from "@playwright/test";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

// The jury script (case booklet p. 14) end to end. Tests run in order on one database.
test.describe.configure({ mode: "serial" });

test.beforeEach(async ({ context }) => {
  const login = await context.request.post("/api/auth/demo", { headers: { "X-KDR-Request": "1" }, data: { role: "director" } });
  expect(login.ok()).toBeTruthy();
});

const DATA = join(fileURLToPath(new URL(".", import.meta.url)), "..", "..", "KDR_OEE_Teams");
/** "1 500" also matches "1 500" / "1 500" — ru-RU number formatting uses (narrow) no-break spaces. */
const n = (s: string) => new RegExp(s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/ /g, "\\s?"));

async function openS01(page: Page, query = "") {
  await page.goto(`/shift/TPA-01/S01${query}`);
  await expect(page.getByRole("heading", { name: "Разбор смены S01 · TPA-01" })).toBeVisible();
}

test("0:00 — отчёт S01: план, факт, недовыпуск, брак, OEE 76 %", async ({ page }) => {
  await openS01(page);
  const kpi = page.locator('[data-tour="kpi"]');
  await expect(kpi).toContainText(n("1 500"));
  await expect(kpi).toContainText(n("1 368"));
  await expect(kpi).toContainText("132");
  await expect(kpi).toContainText("72");
  await expect(kpi).toContainText(n("76,0 %"));
  const calc = page.locator('[data-tour="oee-calc"]');
  await expect(calc).toContainText("400 мин работы / 450 плановых мин");
  await expect(calc).toContainText(n("88,89 %"));
  await expect(calc).toContainText(n("21 600 с / 24 000 с"));
  await expect(calc).toContainText(n("1 368 годных / 1 440 выпущенных"));
});

test("0:30 — остановка 09:40: модель → «поломка», мастер меняет на «иное», F5", async ({ page }) => {
  await openS01(page);
  await page.getByRole("listitem", { name: "Остановка 09:40–10:10 · 30 мин" }).click();
  const card = page.locator('[data-tour="stop-card"]');
  await expect(card).toContainText("Зафиксировано падение давления в контуре");
  await expect(card).toContainText("Устранили течь, после проверки запустились.");
  await expect(card.locator('[data-tour="ai-output"]')).toContainText("поломка");

  await card.getByRole("button", { name: "Исправить" }).click();
  await card.getByRole("radio", { name: "иное" }).check();
  await card.getByRole("button", { name: "Сохранить категорию" }).click();
  await expect(card).toContainText("Исправлено мастером");

  await page.reload();
  const reasons = page.locator('[data-tour="reasons"]');
  await expect(reasons.getByRole("row", { name: /иное/ })).toContainText("30");
  await expect(reasons.getByRole("row", { name: /ожидание сырья/ })).toContainText("20");
  await expect(reasons.getByRole("row", { name: /Итого простой/ })).toContainText("50");
  await expect(reasons).toContainText(n("OEE 76,0 %"));
  await expect(page.locator('[data-tour="stop-card"]')).toContainText("модель предлагала: поломка");
});

test("конфликт причин S04 и неполная смена S10", async ({ page }) => {
  await page.goto("/shift/TPA-02/S04?stop=S04-D2");
  const card = page.locator('[data-tour="stop-card"]');
  await expect(card).toContainText("Требует уточнения");
  await expect(card).toContainText("Что задержало пуск станка");

  await page.goto("/shift/TPA-02/S10");
  const banner = page.locator('[data-tour="coverage"]');
  await expect(banner).toContainText("Предварительно");
  await expect(banner).toContainText(n("77,8 %"));
  await expect(banner).toContainText(n("3 757"));
});

test("1:05 — живая смена: переход к 14:05, сдвиг пуска 14:10 → 14:20 = −40", async ({ page }) => {
  await page.goto("/live");
  await expect(page.getByText("SSE: поток подключён")).toBeVisible();
  // While playing, the default restart point slides with time — no "Δ к пуску" may appear without user input.
  await page.getByRole("button", { name: "120×" }).click();
  await page.getByRole("button", { name: /Пуск/ }).click();
  await expect(page.locator(".live-clock__time")).not.toHaveText(/^08:0[0-2]/, { timeout: 5_000 });
  await expect(page.locator('[data-tour="forecast"]')).not.toContainText("к пуску в");
  await page.getByRole("button", { name: /Перейти к 14:05/ }).click();
  await expect(page.locator(".live-clock__time")).toHaveText("14:05:00");
  await expect(page.locator('[data-tour="live-controls"]')).toContainText("Остановка с 14:00");
  const forecast = page.locator('[data-tour="forecast"]');
  await expect(forecast).toContainText(n("выпущено 1 080 шт."));
  await expect(forecast).toContainText("не позже 14:15");
  await expect(forecast.locator(".forecast-figures")).toContainText(n("1 520 шт."));

  await forecast.getByRole("slider", { name: "Время пуска" }).fill("15"); // 14:05 + 15 min = 14:20
  await expect(forecast.locator(".forecast-figures")).toContainText(n("1 480 шт."));
  await expect(forecast).toContainText("−40 шт. к пуску в 14:10");
  await expect(forecast).toContainText("не хватит минимум 20 шт.");

  await page.getByRole("button", { name: /Создать заявку/ }).click();
  await expect(page.locator('[data-tour="material-request"]')).toContainText("Заявка отправлена");

  await page.getByRole("button", { name: "120×" }).click();
  await page.getByRole("button", { name: /Пуск/ }).click();
  await expect(page.locator(".live-clock__time")).not.toHaveText("14:05:00", { timeout: 5_000 });
});

test("1:55 — повторяющаяся потеря «пересчёт тары» и скрытый дефицит по изделию", async ({ page }) => {
  await page.goto("/analytics?tab=losses");
  const cluster = page.locator('[data-tour="cluster-recount"]');
  await expect(cluster).toContainText("Пересчитывали тару по просьбе ОТК");
  await expect(cluster).toContainText("90 мин");
  await expect(cluster).toContainText(n("47,6 %"));
  await cluster.getByRole("button", { name: "Подтвердить" }).click();
  await expect(cluster).toContainText("подтверждено мастером 4 из 4");

  await page.goto("/analytics?tab=plan");
  const plan = page.locator('[data-tour="plan-by-day"]');
  await expect(plan).toContainText("скрытый дефицит: Корпус");
  await expect(plan.getByRole("row", { name: /02\.11\.2026/ })).toContainText("+29");
  await expect(plan.getByRole("row", { name: /TPA-01 · S03/ })).toContainText("−53");
  await expect(plan.getByRole("row", { name: /TPA-02 · S04/ })).toContainText("+82");
});

test("идеи 05 и 08: история ремонтов и сравнение S01 и S05", async ({ page }) => {
  await page.goto("/analytics?tab=repairs");
  await expect(page.locator('[data-tour="repair-leak"]')).toContainText("87 мин");

  await page.goto("/analytics?tab=compare");
  const result = page.locator('[data-tour="compare-result"]');
  await expect(result).toContainText("(+2 шт.)");
  await expect(result.getByRole("row", { name: /Из-за остановок/ })).toContainText("−48");
  await expect(result.getByRole("row", { name: /медленных циклов/ })).toContainText("+26");
  await expect(result.getByRole("row", { name: /Из-за брака/ })).toContainText("+24");
});

test("загрузка CSV: проверка без записи и отклонение сломанного файла", async ({ page }) => {
  await page.goto("/import");
  const input = page.locator("input[type=file][accept]");
  await input.setInputFiles(join(DATA, "basic", "S01", "notes.csv"));
  await page.getByRole("button", { name: "Проверить без записи" }).click();
  const report = page.locator('[data-tour="import-report"]');
  await expect(report).toContainText("Проверка пройдена");
  await expect(report).toContainText("Решения мастера сохранены: 1"); // the 09:40 correction above

  await page.getByRole("button", { name: "Очистить список" }).click();
  await input.setInputFiles({
    name: "states.csv",
    mimeType: "text/csv",
    buffer: Buffer.from(
      "machine_id,shift_id,record_id,start,end,state\n" +
        "TPA-01,S01,S01-R0,2026-11-01T08:00:00+05:00,2026-11-01T09:40:00+05:00,RUNNING\n",
    ),
  });
  await page.getByRole("button", { name: "Загрузить в систему" }).click();
  await expect(report).toContainText("Загрузка отклонена");
  await expect(report).toContainText("неизвестное состояние 'RUNNING'");
});

test("2:40 — пилот: схема внедрения и метрики", async ({ page }) => {
  await page.goto("/pilot");
  await expect(page.locator('[data-tour="pilot-diagram"]')).toContainText("EUROMAP 77");
  await page.getByRole("button", { name: /1С:ERP/ }).click();
  await expect(page.locator(".flow__detail")).toContainText("Сменное задание");
  const metrics = page.locator('[data-tour="pilot-metrics"]');
  await expect(metrics.getByRole("row", { name: /OEE TPA-01/ })).toContainText(n("78,4 %"));
  await expect(metrics.getByRole("row", { name: /принятые мастером/ })).toContainText("%");
});

test("тур для жюри проходит все 14 шагов и подсвечивает каждый блок", async ({ page }) => {
  await openS01(page);
  await page.getByRole("button", { name: /Тур для жюри/ }).click();
  const card = page.locator(".tour__card");
  for (let step = 1; step <= 14; step++) {
    await expect(card).toContainText(`${step} / 14`);
    await expect(page.locator(".tour__spot")).toBeVisible();
    if (step < 14) await page.keyboard.press("ArrowRight");
  }
  await expect(card.getByRole("heading")).toHaveText("Для вопросов: конфликт причин S04");
  await page.keyboard.press("Escape");
  await expect(card).toBeHidden();
});
