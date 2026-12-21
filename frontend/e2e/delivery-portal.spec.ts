import { expect, test } from "@playwright/test";

test.describe("Twiggy Delivery Partner Portal", () => {
  test("Single /login auto-routes Delivery Partner, toggles with Customer view, shows KPIs & live status", async ({
    page,
  }) => {
    await page.goto("/login");
    await page.getByLabel("Email").fill("partner.karthik@twiggy.local");
    await page.getByLabel("Password").fill("TwiggyPass123!");
    await page.getByRole("button", { name: "Sign in" }).click();

    await expect(page).toHaveURL(/\/delivery\/dashboard$/);
    await expect(page.getByTestId("delivery-dashboard-page")).toBeVisible();
    await expect(page.getByTestId("kpi-deliveries-done")).toBeVisible();
    await expect(page.getByTestId("kpi-amount-received")).toBeVisible();
    await expect(page.getByTestId("kpi-tips-count")).toBeVisible();

    // Status selector allows Available <-> Not available; Busy is system-managed
    await expect(page.getByTestId("status-btn-AVAILABLE")).toBeVisible();
    await expect(page.getByTestId("status-btn-NOT_AVAILABLE")).toBeVisible();
    await expect(page.getByTestId("status-pill-BUSY")).toBeVisible();

    // Bidirectional workspace toggle with Customer view
    const switcher = page.getByTestId("workspace-switcher");
    await expect(switcher).toBeVisible();
    await expect(switcher.getByTestId("workspace-tab-CUSTOMER")).toHaveText("Customer");
    await expect(switcher.getByTestId("workspace-tab-DELIVERY")).toHaveText("Delivery Partner");

    await switcher.getByTestId("workspace-tab-CUSTOMER").click();
    await expect(page).toHaveURL(/\/restaurants$/);
    await expect(page.getByTestId("workspace-switcher")).toBeVisible();
    await page.getByTestId("workspace-tab-DELIVERY").click();
    await expect(page).toHaveURL(/\/delivery\/dashboard$/);

    // Check assignments, active delivery, earnings & history pages load cleanly
    await page.goto("/delivery/assignments");
    await expect(page.getByTestId("delivery-assignments-page")).toBeVisible();

    await page.goto("/delivery/active-delivery");
    await expect(page.getByTestId("active-delivery-page")).toBeVisible();
    await expect(page.getByTestId("delivery-route-map")).toBeVisible();

    await page.goto("/delivery/earnings");
    await expect(page.getByTestId("delivery-earnings-page")).toBeVisible();

    await page.goto("/delivery/history");
    await expect(page.getByTestId("delivery-history-page")).toBeVisible();

    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth + 1,
    );
    expect(overflow).toBe(false);
  });
});
