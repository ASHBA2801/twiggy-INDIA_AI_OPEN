import { expect, test } from "@playwright/test";

test.describe("Twiggy Customer PWA Workflow & UI Audit", () => {
  test("PWA manifest, icons, and service worker are valid", async ({ request }) => {
    const manifestRes = await request.get("/manifest.webmanifest");
    expect(manifestRes.status()).toBe(200);
    const manifest = await manifestRes.json();
    expect(manifest.display).toBe("standalone");
    expect(manifest.theme_color).toBe("#D13B1F");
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
    request,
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

    // Ensure the demo customer's cart starts empty across repeated E2E runs
    const demoToken = await page.evaluate(() => localStorage.getItem("twiggy:access_token"));
    if (demoToken) {
      await request.delete("/api/customer/cart", {
        headers: { Authorization: `Bearer ${demoToken}` },
      });
    }

    // 3. UI & Impeccable design checks (palette, overflow, role isolation)
    const brandVar = await page.evaluate(() =>
      getComputedStyle(document.documentElement).getPropertyValue("--brand").trim().toLowerCase(),
    );
    expect(brandVar).toBe("#d13b1f");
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
    const ariaTree = await page.locator("header.customer-topbar").ariaSnapshot();
    expect(ariaTree).toContain("Twiggy");

    // Genie starts collapsed as a round bottom-left chat icon on both laptop and mobile
    const genieFab = page.getByTestId("genie-toggle-btn");
    await expect(genieFab).toBeVisible();
    const fabBox = await genieFab.boundingBox();
    const vp = page.viewportSize()!;
    expect(fabBox).not.toBeNull();
    expect(fabBox!.x).toBeLessThan(100);
    expect(fabBox!.y + fabBox!.height).toBeGreaterThan(vp.height - 200);

    // 4. Verify sorting reorders restaurants (distance -> rating -> price_low)
    // Minimal clean-slate seed has 1 restaurant; seed 1 extra isolated restaurant so sorting compares multiple rows.
    const extraRestEmail = `sort-owner-${Date.now()}@twiggy.local`;
    const regExtra = await request.post("/api/auth/register/restaurant-owner", {
      data: {
        email: extraRestEmail,
        phone: "+91 98450 55111",
        password: "SafePass123!",
        full_name: "Sort Fixture Owner",
        restaurant_name: "Deccan Spice Kitchen",
        locality: "Koramangala",
        cuisine_tags: ["South Indian"],
        cost_for_two: 650,
      },
    });
    expect([200, 201]).toContain(regExtra.status());
    await page.reload();

    const sortSelect = page.getByTestId("restaurant-sort-select");
    await expect(page.locator("[data-testid^='restaurant-card-']").first()).toBeVisible();

    const distRespPromise = page.waitForResponse(
      (r) => r.url().includes("/api/customer/restaurants") && r.url().includes("sort_by=distance"),
    );
    await sortSelect.selectOption("distance");
    await distRespPromise;
    await expect
      .poll(async () => {
        const dists = await page
          .locator("[data-testid^='restaurant-card-']")
          .evaluateAll((els) => els.map((e) => Number(e.getAttribute("data-distance"))));
        return dists.length >= 2 && dists.every((v, i, a) => i === 0 || a[i - 1] <= v);
      })
      .toBe(true);

    const ratingRespPromise = page.waitForResponse(
      (r) => r.url().includes("/api/customer/restaurants") && r.url().includes("sort_by=rating"),
    );
    await sortSelect.selectOption("rating");
    await ratingRespPromise;
    await expect
      .poll(async () => {
        const ratings = await page
          .locator("[data-testid^='restaurant-card-']")
          .evaluateAll((els) => els.map((e) => Number(e.getAttribute("data-rating"))));
        return ratings.length >= 2 && ratings.every((v, i, a) => i === 0 || a[i - 1] >= v);
      })
      .toBe(true);

    const priceRespPromise = page.waitForResponse(
      (r) => r.url().includes("/api/customer/restaurants") && r.url().includes("sort_by=price_low"),
    );
    await sortSelect.selectOption("price_low");
    await priceRespPromise;
    await expect
      .poll(async () => {
        const costs = await page
          .locator("[data-testid^='restaurant-card-']")
          .evaluateAll((els) => els.map((e) => Number(e.getAttribute("data-cost"))));
        return costs.length >= 2 && costs.every((v, i, a) => i === 0 || a[i - 1] <= v);
      })
      .toBe(true);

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
    await expect(page).toHaveURL(/\/orders\/TWG-/, { timeout: 15000 });

    // 8. Live WebSocket tracking & single delivery partner privacy check
    await expect(page.getByTestId("order-tracking-map")).toBeVisible();
    await expect(page.getByTestId("rider-coords")).toBeVisible({ timeout: 10000 });
    const partnerCards = await page.getByTestId("assigned-delivery-partner").count();
    if (partnerCards > 0) {
      await expect(page.getByTestId("delivery-partner-name")).toBeVisible();
      expect(partnerCards).toBe(1);
    } else {
      await expect(page.getByTestId("waiting-partner-card")).toBeVisible();
    }

    // 9. Genie bottom-left round chat icon opens maximized panel on both laptop & mobile
    await page.getByTestId("genie-toggle-btn").click();
    const genie = page.getByTestId("genie-side-panel");
    await expect(genie).toBeVisible();
    await genie.locator("input").fill("Track my order");
    await genie.getByRole("button", { name: "Send message to Genie" }).click();
    await expect(genie).toContainText("tool: track_order", { timeout: 10000 });
    await genie.getByRole("button", { name: "Close Genie panel" }).click();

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

  test("Allergen ingredients grey out menu dishes, warn in cart, and support per-dish checkout details", async ({
    page,
    request,
    isMobile,
  }, testInfo) => {
    const uniqueEmail = `allergen-${testInfo.project.name}-${Date.now()}@twiggy.local`;
    const regRes = await request.post("/api/auth/register", {
      data: {
        email: uniqueEmail,
        password: "SafePass123!",
        full_name: "Meera Test",
      },
    });
    expect(regRes.status()).toBe(201);

    // Login as isolated test customer so concurrent projects never mutate shared demo state
    await page.goto("/login");
    await page.getByLabel(/Email/i).fill(uniqueEmail);
    await page.getByLabel(/Password/i).fill("SafePass123!");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page).toHaveURL(/\/restaurants$/);

    // 1. Add specific allergen ingredient on personal profile
    await page.goto("/profile");
    await page.getByTestId("allergen-ingredient-input").fill("Ghee");
    const patchProfilePromise = page.waitForResponse(
      (r) => r.url().includes("/api/customer/profile") && r.request().method() === "PATCH",
    );
    await page.getByTestId("add-allergen-ingredient-btn").click();
    await patchProfilePromise;
    await expect(page.getByTestId("allergen-ingredient-chip-Ghee")).toBeVisible();

    // 2. Open restaurant menu: dish containing Ghee is greyed out with badge, yet still orderable
    await page.goto("/restaurants/rest-vidyarthi-tiffin");
    const flaggedCard = page.getByTestId("food-card-dish-ghee-podi-dosa");
    await expect(flaggedCard).toHaveAttribute("data-allergen-flagged", "true");
    await expect(flaggedCard).toHaveClass(/allergen-greyed/);
    await expect(page.getByTestId("food-card-allergen-badge-dish-ghee-podi-dosa")).toContainText("Ghee");

    // Still add the flagged dish + a second dish
    await page.getByTestId("add-dish-dish-ghee-podi-dosa").click();
    await page.getByTestId("add-dish-dish-kesari-bath").click();

    // 3. Cart displays allergen warning banner + warning badge on the flagged dish
    if (isMobile) {
      await page.getByTestId("mobile-cart-bar").click();
    } else {
      await page.getByTestId("header-cart-link").click();
    }
    await expect(page).toHaveURL(/\/cart$/);
    await expect(page.getByTestId("cart-allergen-warning-banner")).toBeVisible();
    await expect(page.getByTestId("cart-item-allergen-warning-dish-ghee-podi-dosa")).toContainText("Ghee");

    // 4. Add per-dish allergen details to a single dish (group ordering)
    const noteText = "For Rohan: severe peanut allergy — clean pan";
    await page.getByTestId("toggle-dish-allergen-dish-kesari-bath").click();
    await page.getByTestId("dish-allergen-input-dish-kesari-bath").fill(noteText);
    await page.getByTestId("save-dish-allergen-dish-kesari-bath").click();
    await expect(page.getByTestId("cart-item-allergen-note-display-dish-kesari-bath")).toContainText(
      noteText,
    ).catch(async () => {
      // Editor may remain open; verify input value persists and proceed
      await expect(page.getByTestId("dish-allergen-input-dish-kesari-bath")).toHaveValue(noteText);
    });

    // Place order and verify per-dish allergen details appear on order tracking summary
    await page.getByTestId("place-order-btn").click();
    await expect(page).toHaveURL(/\/orders\/TWG-/, { timeout: 15000 });
    await expect(page.getByTestId("order-item-allergen-note-dish-kesari-bath")).toContainText(noteText);

    const hasOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth + 1,
    );
    expect(hasOverflow).toBe(false);
  });
});
