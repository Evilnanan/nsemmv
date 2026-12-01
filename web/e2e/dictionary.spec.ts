import { test, expect, type Page } from "@playwright/test";
import { readFile } from "node:fs/promises";
import { fixture } from "../tests/fixtures";
import { catalog } from "../src/core/catalog";

async function backToList(page: Page, mobile: boolean) {
  if (mobile) await page.getByRole("button", { name: "返回词条列表" }).click();
}

test("dictionary works without a save, preserves distinct variants and exposes non-pool entries", async ({
  page,
  isMobile,
}, testInfo) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto("/");
  await page.getByRole("button", { name: "词条词典", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "词典", exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "导出存档", exact: true }),
  ).toHaveCount(0);
  const search = page.getByLabel("搜索词典词条");
  const detail = page.getByRole("region", { name: "词典详情" });
  await search.fill("6611202");
  await page.locator('[data-effect-id="6611202"]').click();
  await expect(detail).toContainText("+12%");
  await expect(detail).toContainText("可叠加");
  await page.screenshot({
    path: testInfo.outputPath("dictionary-detail.png"),
    fullPage: true,
  });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBe(true);
  await backToList(page, isMobile);
  await search.fill("强化致命一击＋１");
  await expect(page.locator(".dictionary-row")).toHaveCount(2);
  await page.locator('[data-effect-id="7040201"]').click();
  await expect(detail.locator(".effect-detail-rules")).toContainText(
    "不同等级可叠加",
  );
  await backToList(page, isMobile);
  await page.locator('[data-effect-id="7040202"]').click();
  await expect(detail.locator(".effect-detail-rules dd")).toHaveText("可叠加");
  await backToList(page, isMobile);
  await search.fill("14000");
  await page.locator('[data-effect-id="14000"]').click();
  await expect(detail).toContainText("重演伤害比例");
  await expect(detail).toContainText("40%");
  await expect(detail.locator(".effect-detail-rules dd")).toHaveText("不可叠加");
  await backToList(page, isMobile);
  await search.fill("8652100");
  await page.locator('[data-effect-id="8652100"]').click();
  await expect(detail).toContainText("承伤倍率");
  await expect(detail).toContainText("-14%");
  await expect(detail.locator(".effect-detail-rules dd")).toHaveText("不同等级可叠加");
  await backToList(page, isMobile);
  await search.fill("8330400");
  await page.locator('[data-effect-id="8330400"]').click();
  await expect(detail).toContainText("咏唱用灵巧");
  await expect(detail).toContainText("+30");
  await expect(detail.locator(".effect-detail-rules dd")).toHaveText("可叠加");
  await backToList(page, isMobile);
  await search.fill("8330920");
  await page.locator('[data-effect-id="8330920"]').click();
  await expect(detail).toContainText("-30%");
  await expect(detail).toContainText("减伤窗口结束后仍保留约 0.5 秒");
  await backToList(page, isMobile);
  await search.fill("8330700");
  await page.locator('[data-effect-id="8330700"]').click();
  await expect(detail).toContainText("需可附魔的右手武器");
  await expect(detail).toContainText("此效果持续 45 秒");
  await expect(detail).toContainText("失乡骑士");
  await backToList(page, isMobile);
  await search.fill("降低射击时，伤害随距离递减的影响");
  await page.locator('[data-effect-id="321000"]').click();
  await expect(detail).toContainText("衰减起始距离修正");
  await expect(detail.locator(".effect-detail-rules dd")).toHaveText("不可叠加");
  await backToList(page, isMobile);
  await page.locator('[data-effect-id="8340102"]').click();
  await expect(detail).toContainText("+50%");
  await expect(detail.locator(".effect-detail-rules dd")).toHaveText("可叠加");
  await backToList(page, isMobile);
  await search.fill("绘画余烬的庇佑");
  await page.locator('[data-effect-id="9040602"]').click();
  await expect(detail).toContainText("芙莉德大镰刀");
  await expect(detail).toContainText("+30%");
  await expect(detail).toContainText("此效果持续 30 秒");
  await expect(detail.locator(".effect-detail-rules dd")).toHaveText("不可叠加");
  await backToList(page, isMobile);
  await search.fill("纯血骑士的庇佑");
  await page.locator('[data-effect-id="9040900"]').click();
  await expect(detail).toContainText("黑曜薄刀");
  await expect(detail).toContainText("血焰命中后");
  await expect(detail).toContainText("触发周期 0.1 秒");
  await expect(detail.locator(".effect-detail-rules dd")).toHaveText("可叠加");
  await backToList(page, isMobile);
  await search.fill("黄金律法的庇佑");
  await page.locator('[data-effect-id="9031700"]').click();
  await expect(detail).toContainText("自身与附近队友");
  await expect(detail).toContainText("对死诞者的特攻倍率");
  await expect(detail).toContainText("×2");
  await expect(detail).toContainText("与黄金树立誓、振奋香相互覆盖");
  await backToList(page, isMobile);
  await search.fill("孪生王子的庇佑");
  await page.locator('[data-effect-id="9040603"]').click();
  await expect(detail).toContainText("25 点");
  await expect(detail).toContainText("10 米");
  await expect(detail).toContainText("每轮每个选中目标");
  await expect(detail).toContainText("3 枚");
  await expect(detail).toContainText("约每 5 秒发射一轮");
  await backToList(page, isMobile);
  await search.fill("吞噬黑暗的庇佑");
  await page.locator('[data-effect-id="9040604"]').click();
  await expect(detail).toContainText("维持破碎居合架势");
  await expect(detail).toContainText("25 秒");
  await expect(detail).toContainText("+2%");
  await expect(detail).toContainText("对方格挡精力伤害");
  await expect(detail).toContainText("各层独立计时，倍率相乘");
  await backToList(page, isMobile);
  for (const [name, id, value] of [
    ["无上庇佑", 9031000, "0.5 米"],
    ["女王的庇佑", 9111500, "5 枚"],
    ["黄金一族的庇佑", 9150400, "0.1 → 4.5 米"],
  ] as const) {
    await search.fill(name);
    await page.locator(`[data-effect-id="${id}"]`).click();
    await expect(detail).toContainText("蓄力重攻击时");
    await expect(detail).toContainText("不可叠加");
    await expect(detail).toContainText(value);
    await backToList(page, isMobile);
  }
  await search.fill("8690200");
  await page.locator('[data-effect-id="8690200"]').click();
  await expect(detail).toContainText("自身陷入猩红腐败时");
  await expect(detail).toContainText("300 点");
  await expect(detail).toContainText("40 点");
  await expect(detail).toContainText("6 秒");
  await expect(detail).toContainText("0.6 秒");
  await expect(detail).toContainText("不可叠加");
  await backToList(page, isMobile);
  await search.fill("310000");
  await expect(page.locator('[data-effect-id="310000"]')).toBeVisible();
  await page.getByLabel("词典分类").selectOption("30020");
  await expect(page.getByText("无匹配词条", { exact: true })).toBeVisible();
  await search.fill("6611202");
  await expect(page.locator('[data-effect-id="6611202"]')).toBeVisible();
  await page.getByLabel("词典分类").selectOption("");
  await page.getByRole("button", { name: "清空词典搜索" }).click();
  await expect(page.locator(".dictionary-pagination")).toContainText(
    `${Object.keys(catalog.effects).length - 1} 条`,
  );
  await page.getByRole("button", { name: "词典下一页" }).click();
  const first = await page
    .locator(".dictionary-row")
    .first()
    .getAttribute("data-effect-id");
  await page.locator(".dictionary-row").first().click();
  await backToList(page, isMobile);
  await expect(page.locator(".dictionary-row").first()).toHaveAttribute(
    "data-effect-id",
    first!,
  );
  await expect(page.locator(".dictionary-pagination code")).toHaveText(
    /^2 \/ /,
  );
  await page.screenshot({
    path: testInfo.outputPath("dictionary-list.png"),
    fullPage: true,
  });
  if (isMobile) {
    await page.setViewportSize({ width: 320, height: 700 });
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
    await page.locator(".dictionary-row").first().click();
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBe(true);
  }
  expect(errors).toEqual([]);
});

test("dictionary leaves save bytes and pending relic edits intact", async ({
  page,
}) => {
  const bytes = fixture();
  await page.goto("/");
  await page.getByRole("button", { name: "词典", exact: true }).click();
  await page.getByLabel("打开存档文件").setInputFiles({
    name: "NR0000.dbb",
    mimeType: "application/octet-stream",
    buffer: Buffer.from(bytes),
  });
  await expect(page.getByLabel("Item ID")).toHaveValue("100");
  await page.getByRole("button", { name: "词典", exact: true }).click();
  await page.getByLabel("搜索词典词条").fill("6611202");
  await page.locator('[data-effect-id="6611202"]').click();
  const downloaded = page.waitForEvent("download");
  await page.getByRole("button", { name: "导出存档", exact: true }).click();
  expect(await readFile((await (await downloaded).path())!)).toEqual(
    Buffer.from(bytes),
  );
  await page.getByRole("button", { name: "遗物", exact: true }).click();
  await page.getByLabel("Item ID").fill("101");
  await expect(
    page.getByRole("button", { name: "导出存档", exact: true }),
  ).toBeDisabled();
  const dialogs: string[] = [];
  page.on("dialog", async (dialog) => {
    dialogs.push(dialog.message());
    await dialog.dismiss();
  });
  await page.getByRole("button", { name: "词典", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "词典", exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "遗物", exact: true }).click();
  await expect(page.getByLabel("Item ID")).toHaveValue("101");
  await expect(
    page.getByRole("button", { name: "导出存档", exact: true }),
  ).toBeDisabled();
  expect(dialogs).toEqual([]);
});

test("dictionary list and long details scroll within their panes", async ({
  page,
  isMobile,
}) => {
  await page.setViewportSize({ width: isMobile ? 393 : 1440, height: 700 });
  await page.goto("/");
  await page.getByRole("button", { name: "词典", exact: true }).click();
  const list = page.locator(".dictionary-list");
  const pagination = page.locator(".dictionary-pagination");
  await expect(pagination).toBeInViewport();
  expect(await list.evaluate((el) => el.scrollHeight > el.clientHeight)).toBe(
    true,
  );

  async function scrollPane(pane: import("@playwright/test").Locator) {
    if (!isMobile) {
      await pane.hover();
      await page.mouse.wheel(0, 10000);
    } else {
      const box = (await pane.boundingBox())!;
      const client = await page.context().newCDPSession(page);
      const x = box.x + box.width / 2;
      const y = box.y + box.height - 30;
      await client.send("Input.dispatchTouchEvent", {
        type: "touchStart",
        touchPoints: [{ x, y }],
      });
      for (let step = 1; step <= 6; step++) {
        await client.send("Input.dispatchTouchEvent", {
          type: "touchMove",
          touchPoints: [{ x, y: y - (step * (box.height - 60)) / 6 }],
        });
      }
      await client.send("Input.dispatchTouchEvent", {
        type: "touchEnd",
        touchPoints: [],
      });
      await client.detach();
    }
    await expect
      .poll(() => pane.evaluate((el) => el.scrollTop))
      .toBeGreaterThan(0);
  }

  await scrollPane(list);
  await expect(pagination).toBeInViewport();
  // Keyboard users must also be able to reach the last entry without moving the footer.
  await list.locator("button").last().focus();
  await expect(list.locator("button").last()).toBeInViewport();
  await expect(pagination).toBeInViewport();
  await page.getByRole("button", { name: "词典下一页" }).click();
  await expect.poll(() => list.evaluate((el) => el.scrollTop)).toBe(0);

  await page.getByLabel("搜索词典词条").fill("7010200");
  await page.locator('[data-effect-id="7010200"]').click();
  const detail = page.getByRole("region", { name: "词典详情" });
  expect(await detail.evaluate((el) => el.scrollHeight > el.clientHeight)).toBe(
    true,
  );
  await scrollPane(detail);
  if (!isMobile) await expect(pagination).toBeInViewport();
});
