import { expect, test } from "@playwright/test";

test.describe("Twiggy Customer PWA Workflow & UI Audit", () => {
  test("PWA manifest, icons, and service worker are valid", async ({ request }) => {
    const manifestRes = await request.get("/manifest.webmanifest");
    expect(manifestRes.status()).toBe(200);
    const manifest = await manifestRes.json();
    expect(manifest.display).toBe("standalone");
    expect(manifest.theme_color).toBe("#0D6B53");
    expect(manifest.icons.length).toBeGreaterThanOrEqual(2);

    for (const icon of manifest.icons) {
      const iconRes = await request.get(icon.src);
      expect(iconRes.status()).toBe(200);
    }

    const swRes = await request.get("/sw.js");
    expect(swRes.status()).toBe(200);
  });

  test("Full customer flow, role isolation, food-card ingredients, cart, live tracking & Genie", async ({
    page,
    isMobile,
  }) => {
    // 1. Public landing has zero other-role leaks
    await page.goto("/");
    const landingBody = await page.locator("body").innerText();
    expect(landingBody).not.toMatch(/Restaurant workspace|Delivery workspace|\/restaurant\/|\/delivery\//i);

    // 2. Real login via demo customer credentials button
    await page.goto("/login");
    await page.getByTestId("fill-demo-credentials").click();
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page).toHaveURL(/\/restaurants$/);
    await expect(page.getByRole("heading", { name: "Nearby restaurants" })).toBeVisible();

    // 3. UI & Impeccable design checks (palette, overflow, role isolation)
    const brandVar = await page.evaluate(() =>
      getComputedStyle(document.documentElement).getPropertyValue("--brand").trim().toLowerCase(),
    );
    expect(brandVar).toBe("#0d6b53");
    const hasOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth + 1,
    );
    expect(hasOverflow).toBe(false);

    const customerLinks = await page.evaluate(() =>
      Array.from(document.querySelectorAll("a")).map((a) => a.getAttribute("href") ?? ""),
    );
    expect(customerLinks.some((h) => h.startsWith("/restaurant/") || h.startsWith("/delivery/"))).toBe(
      false,
    );
    expect(await page.getByRole("tablist", { name: "Workspace" }).count()).toBe(0);

    // Verify accessibility tree snapshot (Playwright text reading)
    const ariaTree = await page.locator("header").ariaSnapshot();
    expect(ariaTree).toContain("Twiggy");

    // 4. Verify sorting reorders restaurants (distance -> rating -> price_low)
    const sortSelect = page.getByTestId("restaurant-sort-select");
    await sortSelect.selectOption("distance");
    await page.waitForTimeout(350);
    const dists = await page
      .locator("[data-testid^='restaurant-card-']")
      .evaluateAll((els) => els.map((e) => Number(e.getAttribute("data-distance"))));
    expect(dists.length).toBeGreaterThanOrEqual(5);
    expect(dists).toEqual([...dists].sort((a, b) => a - b));

    await sortSelect.selectOption("rating");
    await page.waitForTimeout(350);
    const ratings = await page
      .locator("[data-testid^='restaurant-card-']")
      .evaluateAll((els) => els.map((e) => Number(e.getAttribute("data-rating"))));
    expect(ratings).toEqual([...ratings].sort((a, b) => b - a));

    await sortSelect.selectOption("price_low");
    await page.waitForTimeout(350);
    const costs = await page
      .locator("[data-testid^='restaurant-card-']")
      .evaluateAll((els) => els.map((e) => Number(e.getAttribute("data-cost"))));
    expect(costs).toEqual([...costs].sort((a, b) => a - b));

    // 5. Open Dakshin Heritage Tiffin menu
    await page.getByTestId("restaurant-card-rest-vidyarthi-tiffin").locator("a").first().click();
    await expect(page).toHaveURL(/\/restaurants\/rest-vidyarthi-tiffin$/);
    await expect(page.getByRole("heading", { name: "Dakshin Heritage Tiffin" })).toBeVisible();

    // 6. Food card ingredients: Maximize click on laptop / Long-press on mobile!
    if (isMobile) {
      const card = page.getByTestId("food-card-dish-ghee-podi-dosa");
      const box = await card.boundingBox();
      expect(box).not.toBeNull();
      // Dispatch real pointerdown + hold > 450ms + pointerup
      await card.dispatchEvent("pointerdown", {
        clientX: box!.x + 40,
        clientY: box!.y + 40,
        pointerType: "touch",
      });
      await page.waitForTimeout(550);
      await card.dispatchEvent("pointerup");
    } else {
      await page.getByTestId("food-card-maximize-dish-ghee-podi-dosa").click();
    }

    const modal = page.getByTestId("dish-ingredients-modal");
    await expect(modal).toBeVisible();
    const ingredientCount = await modal.locator("[data-testid='ingredients-list'] li").count();
    expect(ingredientCount).toBeGreaterThanOrEqual(7);
    await modal.getByRole("button", { name: /Add to cart/i }).click();
    await modal.getByRole("button", { name: "Done" }).click();
    await expect(modal).toBeHidden();

    // Add one more dosa to clear TWIGGY50 minimum order (₹199)
    await page.getByRole("button", { name: /Add one more Crispy Ghee Podi Roast Dosa/i }).click();

    // 7. Open Cart, apply coupon, verify bill, place order
    if (isMobile) {
      await page.getByTestId("mobile-cart-bar").click();
    } else {
      await page.getByTestId("header-cart-link").click();
    }
    await expect(page).toHaveURL(/\/cart$/);
    await page.getByTestId("apply-coupon-TWIGGY50").click();
    await expect(page.getByTestId("bill-summary")).toContainText("−₹50");

    await page.getByTestId("place-order-btn").click();
    await expect(page).toHaveURL(/\/orders\/TWG-/);

    // 8. Live WebSocket tracking & single delivery partner privacy check
    await expect(page.getByTestId("order-tracking-map")).toBeVisible();
    await expect(page.getByTestId("rider-coords")).toBeVisible({ timeout: 10000 });
    await expect(page.getByTestId("delivery-partner-name")).toBeVisible();
    const partnerCards = await page.getByTestId("assigned-delivery-partner").count();
    expect(partnerCards).toBe(1);

    // 9. Genie side panel interaction (docked on laptop, opened via button on mobile)
    if (isMobile) {
      await page.getByRole("button", { name: "Open Genie assistant" }).click();
    }
    const genie = page.getByTestId("genie-side-panel");
    await expect(genie).toBeVisible();
    await genie.locator("input").fill("Track my order");
    await genie.getByRole("button", { name: "Send message to Genie" }).click();
    await expect(genie).toContainText("tool: track_order", { timeout: 10000 });
    if (isMobile) {
      await genie.getByRole("button", { name: "Close Genie panel" }).click();
    }

    // 10. Profile tabs & zero overflow
    await page.goto("/profile");
    await expect(page.getByRole("tab", { name: /Dietary & Allergens/i })).toBeVisible();
    await page.getByRole("tab", { name: /Dietary & Allergens/i }).click();
    await expect(page.getByRole("button", { name: "Vegetarian" })).toBeVisible();
    const profileOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth + 1,
    );
    expect(profileOverflow).toBe(false);
  });
});
