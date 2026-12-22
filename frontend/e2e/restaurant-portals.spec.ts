import { expect, test } from "@playwright/test";

test.describe("Twiggy Restaurant Owner & Handler Portals", () => {
  test("Single /login auto-routes Handler, toggles with Customer view, and enforces QR lifecycle", async ({
    page,
    request,
  }, testInfo) => {
    // Place a fresh isolated customer order so concurrent projects don't collide
    const custEmail = `rest-flow-${testInfo.project.name}-${Date.now()}@twiggy.local`;
    const reg = await request.post("/api/auth/register", {
      data: { email: custEmail, password: "SafePass123!", full_name: "Priya E2E" },
    });
    expect(reg.status()).toBe(201);
    const custTok = (await reg.json()).access_token as string;
    const custHdr = { Authorization: `Bearer ${custTok}` };

    await request.put("/api/customer/cart/items", {
      headers: custHdr,
      data: { menu_item_id: "dish-ghee-podi-dosa", quantity: 2 },
    });
    const addrs = await (await request.get("/api/customer/addresses", { headers: custHdr })).json();
    const orderRes = await request.post("/api/customer/orders", {
      headers: custHdr,
      data: { address_id: addrs[0].id, payment_method: "UPI" },
    });
    expect(orderRes.status()).toBe(201);
    const orderId = (await orderRes.json()).id as string;

    // /restaurant-login redirects cleanly to the single /login page
    await page.goto("/restaurant-login");
    await expect(page).toHaveURL(/\/login$/);

    // Sign in as Handler via single /login -> defaults directly to /restaurant/handler
    await page.getByLabel("Email").fill("handler.kiran@twiggy.local");
    await page.getByLabel("Password").fill("TwiggyPass123!");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page).toHaveURL(/\/restaurant\/handler$/);
    await expect(page.getByTestId("handler-queue-page")).toBeVisible();

    // Workspace toggle is visible for Handler with role-aware label
    const switcher = page.getByTestId("workspace-switcher");
    await expect(switcher).toBeVisible();
    await expect(switcher.getByTestId("workspace-tab-CUSTOMER")).toHaveText("Customer");
    await expect(switcher.getByTestId("workspace-tab-RESTAURANT")).toHaveText("Handler Portal");

    // Toggle to Customer view -> switcher remains visible on /restaurants with Customer active
    await switcher.getByTestId("workspace-tab-CUSTOMER").click();
    await expect(page).toHaveURL(/\/restaurants$/);
    await expect(page.getByTestId("workspace-switcher")).toBeVisible();
    await expect(page.getByTestId("workspace-tab-CUSTOMER")).toHaveAttribute("aria-selected", "true");
    const customerToggleOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth + 1,
    );
    expect(customerToggleOverflow).toBe(false);

    // Toggle back to Handler Portal
    await page.getByTestId("workspace-tab-RESTAURANT").click();
    await expect(page).toHaveURL(/\/restaurant\/handler$/);

    // Financial isolation check: handler UI shows ZERO turnover / profit margin / settlements text
    const handlerText = await page.locator("body").innerText();
    expect(handlerText).not.toMatch(/Gross Turnover|Profit Margin|Credited Balance|Settlements/i);

    // Zero horizontal overflow
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth + 1,
    );
    expect(overflow).toBe(false);

    // Handler attempting to open Owner console is blocked
    await page.goto("/restaurant/owner");
    await expect(page.getByTestId("owner-role-denied")).toBeVisible();

    // Return to Handler queue and process the order end-to-end
    await page.goto("/restaurant/handler");
    const ticket = page.getByTestId(`handler-ticket-${orderId}`);
    await expect(ticket).toBeVisible();

    await ticket.getByRole("button", { name: "Start Cooking" }).click();
    await expect(ticket).toContainText("PREPARING");

    await ticket.getByTestId(`open-qr-btn-${orderId}`).click();
    const modal = page.getByTestId("packing-qr-modal");
    await expect(modal).toBeVisible();
    const qrKey = (await modal.getByTestId("pickup-qr-key").innerText()).trim();
    expect(qrKey).toMatch(/^[A-Z0-9]{6}$/);

    // Paste label & mark Order Ready -> notifies delivery partners
    await modal.getByTestId("confirm-label-mark-ready-btn").click();
    await expect(modal).toBeHidden();
    await expect(ticket).toContainText("ORDER READY");

    // Verify scanned 6-char QR key at counter -> PICKED_UP
    await ticket.getByTestId(`open-qr-btn-${orderId}`).click();
    await expect(modal).toBeVisible();
    await modal.getByTestId("verify-qr-input").fill(qrKey);
    await modal.getByTestId("verify-qr-submit-btn").click();
    await expect(modal).toBeHidden();
    await expect(ticket).toContainText("PICKED UP");

    // Complete delivery -> deletes active QR key
    await ticket.getByTestId(`deliver-handoff-btn-${orderId}`).click();
    await expect(page.getByText(/QR key deleted/i)).toBeVisible();
  });

  test("Single /login auto-routes Owner, toggles with Customer view, and shows analytics", async ({
    page,
  }, testInfo) => {
    await page.goto("/login");
    await page.getByLabel("Email").fill("owner.dakshin@twiggy.local");
    await page.getByLabel("Password").fill("TwiggyPass123!");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page).toHaveURL(/\/restaurant\/owner$/);
    await expect(page.getByTestId("owner-dashboard-page")).toBeVisible();
    await expect(page.getByTestId("sales-trend-chart")).toBeVisible();
    await expect(page.getByTestId("reviews-analytics-card")).toBeVisible();

    // Workspace toggle is visible for Owner with role-aware label
    const switcher = page.getByTestId("workspace-switcher");
    await expect(switcher).toBeVisible();
    await expect(switcher.getByTestId("workspace-tab-CUSTOMER")).toHaveText("Customer");
    await expect(switcher.getByTestId("workspace-tab-RESTAURANT")).toHaveText("Owner Portal");

    // Switch to Customer view and verify toggle remains visible on /restaurants
    await switcher.getByTestId("workspace-tab-CUSTOMER").click();
    await expect(page).toHaveURL(/\/restaurants$/);
    await expect(page.getByTestId("workspace-switcher")).toBeVisible();
    await expect(page.getByTestId("workspace-tab-CUSTOMER")).toHaveAttribute("aria-selected", "true");
    const customerOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth + 1,
    );
    expect(customerOverflow).toBe(false);

    // Switch back to Owner Portal
    await page.getByTestId("workspace-tab-RESTAURANT").click();
    await expect(page).toHaveURL(/\/restaurant\/owner$/);

    // Switch chart metric pill interactively
    await page.getByRole("button", { name: "Profit Margin %" }).click();
    await expect(page.getByTestId("chart-inspector")).toContainText("Margin");

    // Create a new handler account
    const uniqueHandlerEmail = `e2e-handler-${testInfo.project.name}-${Date.now()}@twiggy.local`;
    await page.goto("/restaurant/owner/handlers");
    await page.getByLabel("Full Name").fill("Suresh E2E");
    await page.getByLabel("Email").fill(uniqueHandlerEmail);
    await page.getByLabel("Temporary Password").fill("HandlerPass123!");
    await page.getByTestId("create-handler-btn").click();
    await expect(page.getByText(/Created handler account for Suresh E2E/i)).toBeVisible();

    // Switch to Settlements page and inspect cached credits & 2-claim meter
    await page.goto("/restaurant/owner/settlements");
    await expect(page.getByTestId("owner-settlements-page")).toBeVisible();
    await expect(page.getByTestId("early-claims-meter")).toContainText("/ 2");

    // Zero horizontal overflow
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth + 1,
    );
    expect(overflow).toBe(false);
  });

  test("Owner adds dish via popup with AI dietary calculation, manages stock & manual OOS", async ({
    page,
  }, testInfo) => {
    const dishName = `Palak Paneer ${testInfo.project.name} ${Date.now().toString().slice(-4)}`;
    await page.goto("/login");
    await page.getByLabel("Email").fill("owner.dakshin@twiggy.local");
    await page.getByLabel("Password").fill("TwiggyPass123!");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page).toHaveURL(/\/restaurant\/owner$/);

    await page.goto("/restaurant/owner/menu");
    await expect(page.getByTestId("owner-menu-page")).toBeVisible();

    // Open Add New Dish popup
    await page.getByTestId("open-add-dish-modal-btn").click();
    const modal = page.getByTestId("owner-dish-composer-modal");
    await expect(modal).toBeVisible();

    await modal.getByLabel("Dish Name").fill(dishName);
    await modal.getByLabel("Selling Price (₹)").fill("249");
    await modal.getByLabel("Food Cost %").fill("36");
    await modal.getByLabel("Initial Stock (Servings)").fill("3");

    // Enter measured ingredients directly in the popup
    await modal.getByTestId("ing-name-0").fill("Paneer");
    await modal.getByTestId("ing-qty-0").fill("140 g");
    await modal.getByTestId("ing-name-1").fill("Spinach");
    await modal.getByTestId("ing-qty-1").fill("100 g");
    await modal.getByTestId("add-ingredient-row-btn").click();
    await modal.getByTestId("ing-name-2").fill("Cultured Cow Ghee");
    await modal.getByTestId("ing-qty-2").fill("15 g");

    // Calculate AI dietary & nutrition info (allow extra time for cold online nutrition lookup)
    await modal.getByTestId("analyze-nutrition-btn").click();
    const preview = modal.getByTestId("ai-nutrition-preview");
    await expect(preview).toBeVisible({ timeout: 15000 });
    await expect(preview).toContainText("Vegetarian");
    await expect(preview).toContainText("High-Protein");
    await expect(preview).toContainText("Gluten-Free");
    await expect(preview).toContainText("Dairy");
    await expect(preview).toContainText("kcal");

    // Save dish
    await modal.getByTestId("save-dish-btn").click();
    await expect(modal).toBeHidden();

    const row = page.locator("tr", { hasText: dishName });
    await expect(row).toBeVisible();
    await expect(row).toContainText("Low: 3 left");
    await expect(row).toContainText("High-Protein");

    // Add +5 stock anytime (3 -> 8)
    await row.locator("input[type='number']").fill("5");
    await row.getByRole("button", { name: "+ Add" }).click();
    await expect(row).toContainText("8 in stock");

    // Manual Out-of-Stock toggle preserves shelf stock
    await row.getByRole("button", { name: "Mark Out of Stock" }).click();
    await expect(row).toContainText("Manual OOS (8 on shelf)");
    await row.getByRole("button", { name: "Resume In Stock" }).click();
    await expect(row).toContainText("8 in stock");

    // Morning Opening Stock modal opens cleanly
    await page.getByTestId("open-morning-stock-btn").click();
    const morningModal = page.getByTestId("morning-stock-modal");
    await expect(morningModal).toBeVisible();
    await morningModal.getByRole("button", { name: "Cancel" }).click();
    await expect(morningModal).toBeHidden();

    // Zero horizontal overflow
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth + 1,
    );
    expect(overflow).toBe(false);
  });
});
