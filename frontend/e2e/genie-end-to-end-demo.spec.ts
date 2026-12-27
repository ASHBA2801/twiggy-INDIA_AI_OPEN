import { expect, test } from "@playwright/test";

test.describe("Twiggy Genie End-to-End Cross-Role Hackathon Demo", () => {
  test("Full lifecycle: Genie order -> QR handoff -> Delivery tracking -> Complaint/CRM/Refund -> Schedules -> Wellness", async ({
    page,
    request,
  }, testInfo) => {
    const uniq = `${testInfo.project.name}-${Date.now()}`;

    // 1. Customer signs in, sets dietary preferences, asks Genie for a meal, and confirms checkout
    await page.goto("/login");
    await page.getByTestId("fill-demo-credentials").click();
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page).toHaveURL(/\/restaurants$/);

    const custToken = await page.evaluate(() => localStorage.getItem("twiggy:access_token"));
    expect(custToken).toBeTruthy();
    const custHdr = { Authorization: `Bearer ${custToken}` };

    // Set dietary preferences via profile API
    await request.patch("/api/customer/profile", {
      headers: custHdr,
      data: { diet_preference: "VEG", default_budget: 350 },
    });

    // Ensure empty cart before Genie recommendation
    await request.delete("/api/customer/cart", { headers: custHdr });

    // Open Genie FAB and ask for a high-protein vegetarian meal
    await page.getByTestId("genie-toggle-btn").click();
    const chatRes = await request.post("/api/customer/genie/chat", {
      headers: custHdr,
      data: { message: "Recommend a high-protein vegetarian meal under ₹250" },
    });
    expect(chatRes.status()).toBe(200);
    const chatBody = await chatRes.json();
    expect(chatBody.recommendations.length).toBeGreaterThan(0);

    // Place order via cart + simulated payment snapshot flow
    await request.put("/api/customer/cart/items", {
      headers: custHdr,
      data: { menu_item_id: chatBody.recommendations[0].dish_id, quantity: 2 },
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
    expect(orderId).toMatch(/^TWG-/);

    // 2. Restaurant Handler starts cooking, packs, generates QR, marks ready
    const handlerLogin = await (
      await request.post("/api/auth/login", {
        data: { email: "handler.kiran@twiggy.local", password: "TwiggyPass123!" },
      })
    ).json();
    const handlerHdr = { Authorization: `Bearer ${handlerLogin.access_token}` };

    await request.post(`/api/restaurant/rest-vidyarthi-tiffin/orders/${orderId}/status`, {
      headers: handlerHdr,
      data: { status: "PREPARING" },
    });
    const qrRes = await (
      await request.post(`/api/restaurant/rest-vidyarthi-tiffin/orders/${orderId}/qr-label`, {
        headers: handlerHdr,
      })
    ).json();
    const qrKey = qrRes.qr_key as string;
    expect(qrKey).toMatch(/^[A-Z0-9]{6}$/);

    await request.post(`/api/restaurant/rest-vidyarthi-tiffin/orders/${orderId}/status`, {
      headers: handlerHdr,
      data: { status: "ORDER_READY", label_attached: true },
    });

    // 3. Delivery partner verifies QR pickup & delivers while customer tracks
    const dpLogin = await (
      await request.post("/api/auth/login", {
        data: { email: "partner.karthik@twiggy.local", password: "TwiggyPass123!" },
      })
    ).json();
    const dpHdr = { Authorization: `Bearer ${dpLogin.access_token}` };

    // Ensure assigned partner executes pickup (assign fallback partner if needed)
    let pickupRes = await request.post(`/api/delivery/orders/${orderId}/pickup`, {
      headers: dpHdr,
      data: { qr_key: qrKey },
    });
    let activeDpHdr = dpHdr;
    if (pickupRes.status() === 403) {
      const dp2Login = await (
        await request.post("/api/auth/login", {
          data: { email: "partner.rohan@twiggy.local", password: "TwiggyPass123!" },
        })
      ).json();
      activeDpHdr = { Authorization: `Bearer ${dp2Login.access_token}` };
      pickupRes = await request.post(`/api/delivery/orders/${orderId}/pickup`, {
        headers: activeDpHdr,
        data: { qr_key: qrKey },
      });
    }
    expect(pickupRes.status()).toBe(200);

    await request.post(`/api/delivery/orders/${orderId}/on-the-way`, { headers: activeDpHdr });

    // Customer sees live tracking page
    await page.goto(`/orders/${orderId}`);
    await expect(page.getByText(orderId)).toBeVisible();

    await request.post(`/api/delivery/orders/${orderId}/deliver`, { headers: activeDpHdr });

    // 4. Customer reports missing item escalated to CRM; CRM agent issues simulated refund & resolves
    const ticketRes = await request.post("/api/customer/support/tickets", {
      headers: custHdr,
      data: {
        order_id: orderId,
        issue_category: "MISSING_ITEM",
        requested_resolution: "PARTIAL_REFUND",
        description: `Missing item on E2E order ${orderId}`,
        idempotency_key: `e2e-tkt-${uniq}`,
        conversation_summary: "Reported via Genie demo flow",
        escalate_to_crm: true,
      },
    });
    expect(ticketRes.status()).toBe(201);
    const ticket = await ticketRes.json();
    expect(ticket.conversation_id).toBeTruthy();

    const agentLogin = await (
      await request.post("/api/auth/login", {
        data: { email: "crm.agent1@twiggy.local", password: "TwiggyPass123!" },
      })
    ).json();
    const agentHdr = { Authorization: `Bearer ${agentLogin.access_token}` };

    // Post private internal note (must stay hidden from customer)
    await request.post(`/api/crm/agent/conversations/${ticket.conversation_id}/messages`, {
      headers: agentHdr,
      data: { content: "INTERNAL_DEMO_NOTE_HIDDEN", is_internal: true },
    });

    // Issue simulated partial refund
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

    await request.post(`/api/crm/agent/conversations/${ticket.conversation_id}/resolve`, {
      headers: agentHdr,
      data: { note: "Issued ₹50 simulated partial refund for missing item." },
    });

    // Customer verifies outcome and simulated refund on /support
    await page.goto(`/support?ticket=${ticket.id}`);
    await expect(page.getByTestId("ticket-refunds-box")).toBeVisible();
    await expect(page.getByTestId("ticket-refunds-box")).toContainText("Simulated");
    const convView = await (
      await request.get(`/api/customer/support/conversations/${ticket.conversation_id}`, {
        headers: custHdr,
      })
    ).json();
    expect(JSON.stringify(convView.messages)).not.toContain("INTERNAL_DEMO_NOTE_HIDDEN");

    // 5. Customer creates recurring meal via /schedules UI, triggers once, retries duplicate, skips, pauses, resumes, edits, cancels
    await page.goto("/schedules");
    await expect(page.getByRole("heading", { name: "Recurring Meal Schedules" })).toBeVisible();
    await expect(page.getByTestId("schedule-dish-select")).not.toHaveValue("", { timeout: 10000 });
    await page.getByTestId("schedule-title-input").fill(`Hackathon Demo Meal ${uniq}`);
    await page.getByTestId("schedule-limit-input").fill("350");
    const prevResp = page.waitForResponse(
      (r) => r.url().includes("/api/customer/schedules/preview") && r.request().method() === "POST",
    );
    await page.getByTestId("preview-schedule-btn").click();
    const pr = await prevResp;
    expect(pr.status(), await pr.text()).toBe(200);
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

    expect((await request.post(`/api/customer/schedules/${mySched.id}/skip`, { headers: custHdr })).status()).toBe(200);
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

    // 6. Delivery Partner logs in and tests optional wellness flow with consent enabled & disabled
    await page.evaluate(() => localStorage.clear());
    await page.goto("/login");
    await page.getByLabel("Email").fill("partner.karthik@twiggy.local");
    await page.getByLabel("Password").fill("TwiggyPass123!");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expect(page).toHaveURL(/\/delivery\/dashboard$/);

    const wellnessCard = page.getByTestId("delivery-wellness-card");
    await expect(wellnessCard).toBeVisible();
    await expect(page.getByTestId("wellness-consent-status")).toContainText("Disabled");

    await page.getByTestId("wellness-opt-in-btn").click();
    await expect(page.getByTestId("wellness-consent-status")).toContainText("Enabled");

    await page.getByTestId("wellness-delete-data-btn").click();
    await expect(page.getByTestId("wellness-consent-status")).toContainText("Disabled");
  });
});
