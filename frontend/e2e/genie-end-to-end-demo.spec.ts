import { expect, test } from "@playwright/test";

const PARTNER_CREDENTIALS: Record<string, { email: string; password: string }> = {
  "Karthik Nair": { email: "partner.karthik@twiggy.local", password: "TwiggyPass123!" },
  "Rohan Deshmukh": { email: "partner.rohan@twiggy.local", password: "TwiggyPass123!" },
};

test.describe("Twiggy Genie End-to-End Cross-Role Hackathon Demo", () => {
  test("Full lifecycle: Genie order -> QR handoff -> WS fallback/recovery -> CRM/Refund -> Schedule recovery -> Wellness", async ({
    browser,
    page,
    request,
  }, testInfo) => {
    test.setTimeout(120_000);
    const uniq = `${testInfo.project.name}-${Date.now()}`;
    const isMobile = (testInfo.project.use.viewport?.width ?? 1280) < 600;
    const ctxOpts = {
      baseURL: testInfo.project.use.baseURL,
      viewport: testInfo.project.use.viewport,
      isMobile,
      hasTouch: isMobile,
    };

    // Separate browser contexts for each role
    const handlerCtx = await browser.newContext(ctxOpts);
    const ownerCtx = await browser.newContext(ctxOpts);
    const dpCtx = await browser.newContext(ctxOpts);
    const crmCtx = await browser.newContext(ctxOpts);

    try {
      // 1. Customer signs in, sets dietary preferences, asks Genie for a veg breakfast under ₹150
      await page.goto("/login");
      await page.getByTestId("fill-demo-credentials").click();
      await page.getByRole("button", { name: "Sign in" }).click();
      await expect(page).toHaveURL(/\/restaurants$/);

      const custToken = await page.evaluate(() => localStorage.getItem("twiggy:access_token"));
      expect(custToken).toBeTruthy();
      const custHdr = { Authorization: `Bearer ${custToken}` };

      await request.patch("/api/customer/profile", {
        headers: custHdr,
        data: {
          diet_preference: "VEG",
          default_budget: 250,
          allergens: [],
          allergen_ingredients: [],
        },
      });
      await request.delete("/api/customer/genie/memory", { headers: custHdr });
      await request.delete("/api/customer/cart", { headers: custHdr });

      // Ask Genie via UI FAB and verify menu facts + simulated checkout
      await page.getByTestId("genie-toggle-btn").click();
      await expect(page.getByTestId("genie-side-panel")).toBeVisible();
      const geniePrompt = "Recommend a vegetarian breakfast under ₹150 using today’s available menu.";
      const chatRespPromise = page.waitForResponse(
        (r) => r.url().includes("/api/customer/genie/chat") && r.request().method() === "POST",
      );
      const chatInput = page.locator(".genie-composer-input").first();
      await expect(chatInput).toBeVisible({ timeout: 10000 });
      await chatInput.fill(geniePrompt);
      await page.getByRole("button", { name: "Send message to Genie" }).click();
      const chatResp = await chatRespPromise;
      expect(chatResp.status()).toBe(200);
      const chatBody = await chatResp.json();
      expect(chatBody.recommendations.length).toBeGreaterThan(0);
      const pickedDish = chatBody.recommendations[0];
      expect(pickedDish.is_veg).toBe(true);
      expect(pickedDish.price).toBeLessThanOrEqual(150);

      // Add recommended dish to cart and confirm checkout with clearly labeled simulated payment
      await request.put("/api/customer/cart/items", {
        headers: custHdr,
        data: { menu_item_id: pickedDish.dish_id, quantity: 1 },
      });
      const addrs = await (await request.get("/api/customer/addresses", { headers: custHdr })).json();
      const payInit = await (
        await request.post("/api/payments/razorpay/create-order", {
          headers: custHdr,
          data: { address_id: addrs[0].id, idempotency_key: `e2e-pay-${uniq}` },
        })
      ).json();
      expect(payInit.is_simulated).toBe(true);

      const payVerify = await (
        await request.post("/api/payments/razorpay/verify", {
          headers: custHdr,
          data: { razorpay_order_id: payInit.razorpay_order_id, instrument: "UPI" },
        })
      ).json();
      const orderId = payVerify.order.id as string;
      const assignedPartnerName = payVerify.order.delivery_partner_name as string;
      console.log(
        `[REHEARSAL ${testInfo.project.name}] orderId=${orderId} partner="${assignedPartnerName}" dish="${pickedDish.dish_name}" (Rs.${pickedDish.price}) genieProvider="${chatBody.provider_used ?? chatBody.llm_provider ?? "deterministic"}" fallback=${Boolean(chatBody.fallback_used)}`,
      );
      expect(orderId).toMatch(/^TWG-/);
      expect(PARTNER_CREDENTIALS[assignedPartnerName]).toBeTruthy();

      // 2. Restaurant Handler opens order in UI, starts cooking, packs, generates QR, marks ready
      const handlerPage = await handlerCtx.newPage();
      await handlerPage.goto("/login");
      await handlerPage.getByLabel("Email").fill("handler.kiran@twiggy.local");
      await handlerPage.getByLabel("Password").fill("TwiggyPass123!");
      await handlerPage.getByRole("button", { name: "Sign in" }).click();
      await expect(handlerPage).toHaveURL(/\/restaurant\/handler/);
      const handlerToken = await handlerPage.evaluate(() => localStorage.getItem("twiggy:access_token"));
      const handlerHdr = { Authorization: `Bearer ${handlerToken}` };

      // Verify handler cannot access owner finances (403)
      const ownerFinCheck = await request.get("/api/restaurant/rest-vidyarthi-tiffin/owner/settlements", {
        headers: handlerHdr,
      });
      expect(ownerFinCheck.status()).toBe(403);

      const prepResp = await request.post(`/api/restaurant/rest-vidyarthi-tiffin/orders/${orderId}/status`, {
        headers: handlerHdr,
        data: { status: "PREPARING" },
      });
      expect(prepResp.status()).toBe(200);
      const packResp = await request.post(`/api/restaurant/rest-vidyarthi-tiffin/orders/${orderId}/status`, {
        headers: handlerHdr,
        data: { status: "PACKED" },
      });
      expect(packResp.status()).toBe(200);
      const qrRes = await (
        await request.post(`/api/restaurant/rest-vidyarthi-tiffin/orders/${orderId}/qr-label`, {
          headers: handlerHdr,
        })
      ).json();
      const qrKey = qrRes.qr_key as string;
      expect(qrKey).toMatch(/^[A-Z0-9]{6}$/);

      const readyResp = await request.post(`/api/restaurant/rest-vidyarthi-tiffin/orders/${orderId}/status`, {
        headers: handlerHdr,
        data: { status: "ORDER_READY" },
      });
      expect(readyResp.status()).toBe(200);

      // Owner verifies the order in Owner portal
      const ownerPage = await ownerCtx.newPage();
      await ownerPage.goto("/login");
      await ownerPage.getByLabel("Email").fill("owner.dakshin@twiggy.local");
      await ownerPage.getByLabel("Password").fill("TwiggyPass123!");
      await ownerPage.getByRole("button", { name: "Sign in" }).click();
      await expect(ownerPage).toHaveURL(/\/restaurant\/owner/);
      await ownerPage.goto("/restaurant/owner/orders");
      await expect(ownerPage.getByText(orderId)).toBeVisible();

      // 3. Open customer tracking page & deliberately drop WS to verify polling fallback & recovery
      let blockWs = false;
      await page.routeWebSocket(/\/api\/customer\/orders\/.+\/ws/, (ws) => {
        if (blockWs) {
          ws.close({ code: 1006, reason: "Simulated network drop" });
          return;
        }
        const server = ws.connectToServer();
        ws.onMessage((msg) => server.send(msg));
        server.onMessage((msg) => ws.send(msg));
        ws.onClose(() => server.close());
      });

      await page.goto(`/orders/${orderId}`);
      await expect(page.getByTestId("tracking-status-badge")).toContainText("ORDER READY");
      await expect(page.getByTestId("tracking-last-updated")).toBeVisible();

      // Drop WebSocket & advance order via dynamically assigned delivery partner
      blockWs = true;
      const partnerCred = PARTNER_CREDENTIALS[assignedPartnerName];
      const dpPage = await dpCtx.newPage();
      await dpPage.goto("/login");
      await dpPage.getByLabel("Email").fill(partnerCred.email);
      await dpPage.getByLabel("Password").fill(partnerCred.password);
      await dpPage.getByRole("button", { name: "Sign in" }).click();
      await expect(dpPage).toHaveURL(/\/delivery\/dashboard$/);
      const dpToken = await dpPage.evaluate(() => localStorage.getItem("twiggy:access_token"));
      const dpHdr = { Authorization: `Bearer ${dpToken}` };

      // Reload tracking page while WS is blocked -> must stay visible & fall back to polling
      await page.reload();
      await expect(page.getByText(orderId)).toBeVisible();
      await expect(page.getByTestId("tracking-connection-status")).toContainText(
        /Reconnecting|Polling fallback|Stale/,
        { timeout: 10000 },
      );

      // Real QR handoff & delivery progression while WS is dropped
      const pickupRes = await request.post(`/api/delivery/orders/${orderId}/pickup`, {
        headers: dpHdr,
        data: { qr_key: qrKey },
      });
      expect(pickupRes.status()).toBe(200);
      await request.post(`/api/delivery/orders/${orderId}/on-the-way`, { headers: dpHdr });

      // Polling fallback must pick up ON THE WAY without manual refresh
      await expect(page.getByTestId("tracking-status-badge")).toContainText("ON THE WAY", {
        timeout: 12000,
      });

      // Restore WS and verify delivery completes cleanly
      blockWs = false;
      await expect(page.getByTestId("tracking-connection-status")).toContainText(/Live|Completed/, {
        timeout: 15000,
      });
      await request.post(`/api/delivery/orders/${orderId}/deliver`, { headers: dpHdr });
      await expect(page.getByTestId("tracking-status-badge")).toContainText("DELIVERED", {
        timeout: 12000,
      });

      // 4. Customer reports missing item escalated to CRM; internal note stays hidden; simulated refund & resolve
      const ticketRes = await request.post("/api/customer/support/tickets", {
        headers: custHdr,
        data: {
          order_id: orderId,
          issue_category: "MISSING_ITEM",
          requested_resolution: "PARTIAL_REFUND",
          description: `Missing item on E2E order ${orderId}`,
          idempotency_key: `e2e-tkt-${uniq}`,
          conversation_summary: "An item was missing from my last order. I want a partial refund.",
          escalate_to_crm: true,
        },
      });
      expect(ticketRes.status()).toBe(201);
      const ticket = await ticketRes.json();
      expect(ticket.conversation_id).toBeTruthy();

      // Retry same idempotency_key -> no duplicate ticket
      const ticketDupRes = await request.post("/api/customer/support/tickets", {
        headers: custHdr,
        data: {
          order_id: orderId,
          issue_category: "MISSING_ITEM",
          requested_resolution: "PARTIAL_REFUND",
          description: `Missing item retry ${orderId}`,
          idempotency_key: `e2e-tkt-${uniq}`,
          escalate_to_crm: true,
        },
      });
      expect([200, 201]).toContain(ticketDupRes.status());
      expect((await ticketDupRes.json()).id).toBe(ticket.id);

      const crmPage = await crmCtx.newPage();
      await crmPage.goto("/login");
      await crmPage.getByLabel("Email").fill("crm.agent1@twiggy.local");
      await crmPage.getByLabel("Password").fill("TwiggyPass123!");
      await crmPage.getByRole("button", { name: "Sign in" }).click();
      await expect(crmPage).toHaveURL(/\/support-agent/);
      const agentToken = await crmPage.evaluate(() => localStorage.getItem("twiggy:access_token"));
      const agentHdr = { Authorization: `Bearer ${agentToken}` };

      await request.post(`/api/crm/agent/conversations/${ticket.conversation_id}/messages`, {
        headers: agentHdr,
        data: { content: "INTERNAL_DEMO_NOTE_HIDDEN", is_internal: true },
      });

      const refundRes = await request.post("/api/crm/agent/refunds", {
        headers: agentHdr,
        data: {
          order_id: orderId,
          ticket_id: ticket.id,
          refund_type: "PARTIAL",
          amount_paise: 5000,
          idempotency_key: `e2e-rfd-${uniq}`,
        },
      });
      expect(refundRes.status()).toBe(201);
      const refund = await refundRes.json();
      expect(refund.is_simulated).toBe(true);
      expect(refund.status).toBe("REFUNDED");

      // Retry refund -> no duplicate
      const refundDup = await request.post("/api/crm/agent/refunds", {
        headers: agentHdr,
        data: {
          order_id: orderId,
          ticket_id: ticket.id,
          refund_type: "PARTIAL",
          amount_paise: 5000,
          idempotency_key: `e2e-rfd-${uniq}`,
        },
      });
      expect([200, 201]).toContain(refundDup.status());
      expect((await refundDup.json()).id).toBe(refund.id);

      await request.post(`/api/crm/agent/conversations/${ticket.conversation_id}/resolve`, {
        headers: agentHdr,
        data: { note: "Issued ₹50 simulated partial refund for missing item." },
      });

      await page.goto(`/support?ticket=${ticket.id}`);
      await expect(page.getByTestId("ticket-refunds-box")).toBeVisible();
      await expect(page.getByTestId("ticket-refunds-box")).toContainText("Simulated");
      const convView = await (
        await request.get(`/api/customer/support/conversations/${ticket.conversation_id}`, {
          headers: custHdr,
        })
      ).json();
      expect(JSON.stringify(convView.messages)).not.toContain("INTERNAL_DEMO_NOTE_HIDDEN");

      // 5. Schedules: create via UI, trigger once, retry duplicate, review changes on invalidated run, skip, pause, resume, edit, cancel
      await page.goto("/schedules");
      await expect(page.getByRole("heading", { name: "Recurring Meal Schedules" })).toBeVisible();
      await expect(page.getByTestId("schedule-dish-select")).not.toHaveValue("", { timeout: 10000 });
      await page.getByTestId("schedule-title-input").fill(`Hackathon Demo Meal ${uniq}`);
      await page.getByTestId("schedule-limit-input").fill("350");
      const prevResp = page.waitForResponse(
        (r) => r.url().includes("/api/customer/schedules/preview") && r.request().method() === "POST",
      );
      await page.getByTestId("preview-schedule-btn").click();
      expect((await prevResp).status()).toBe(200);
      await expect(page.getByTestId("schedule-preview-card")).toBeVisible();
      await page.getByTestId("confirm-activate-schedule-btn").click();
      await expect(page.getByTestId("schedule-notice")).toContainText("activated");

      const scheds = await (await request.get("/api/customer/schedules", { headers: custHdr })).json();
      const mySched = scheds.find((s: { title: string }) => s.title === `Hackathon Demo Meal ${uniq}`);
      expect(mySched).toBeTruthy();

      const occKey = `e2e-occ-${uniq}`;
      const trig1 = await (
        await request.post(`/api/customer/schedules/${mySched.id}/trigger-now`, {
          headers: custHdr,
          data: { occurrence_key: occKey },
        })
      ).json();
      expect(trig1.duplicate_prevented).toBe(false);

      const trig2 = await (
        await request.post(`/api/customer/schedules/${mySched.id}/trigger-now`, {
          headers: custHdr,
          data: { occurrence_key: occKey },
        })
      ).json();
      expect(trig2.duplicate_prevented).toBe(true);

      // Reload /schedules and confirm Review Changes modal renders and skips cleanly
      await page.reload();
      await expect(page.getByTestId(`review-run-${trig1.run.id}`)).toBeVisible({ timeout: 10000 });
      await page.getByTestId(`review-run-${trig1.run.id}`).click();
      await expect(page.getByTestId("review-changes-modal")).toBeVisible();
      await page.getByTestId("skip-run-btn").click();
      await expect(page.getByTestId("schedule-notice")).toContainText("skipped");

      expect((await request.post(`/api/customer/schedules/${mySched.id}/pause`, { headers: custHdr })).status()).toBe(200);
      expect((await request.post(`/api/customer/schedules/${mySched.id}/resume`, { headers: custHdr })).status()).toBe(200);
      expect(
        (
          await request.patch(`/api/customer/schedules/${mySched.id}`, {
            headers: custHdr,
            data: { title: `Edited Demo Meal ${uniq}` },
          })
        ).status(),
      ).toBe(200);
      expect((await request.post(`/api/customer/schedules/${mySched.id}/cancel`, { headers: custHdr })).status()).toBe(200);

      // 6. Delivery Partner optional wellness flow (enable, revoke, delete data)
      await dpPage.goto("/delivery/dashboard");
      await expect(dpPage.getByTestId("delivery-wellness-card")).toBeVisible();
      await expect(dpPage.getByTestId("wellness-consent-status")).toContainText("Disabled");
      await dpPage.getByTestId("wellness-opt-in-btn").click();
      await expect(dpPage.getByTestId("wellness-consent-status")).toContainText("Enabled");
      await dpPage.getByTestId("wellness-delete-data-btn").click();
      await expect(dpPage.getByTestId("wellness-consent-status")).toContainText("Disabled");
    } finally {
      await handlerCtx.close().catch(() => {});
      await ownerCtx.close().catch(() => {});
      await dpCtx.close().catch(() => {});
      await crmCtx.close().catch(() => {});
    }
  });
});
