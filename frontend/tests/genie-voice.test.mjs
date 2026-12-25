import { test } from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

test("portal Genie entries retain their scope and share voice controls", async () => {
  for (const file of ["restaurant/owner-portal-shell", "restaurant/handler-portal-shell"]) {
    const source = await readFile(new URL(`../src/components/${file}.tsx`, import.meta.url), "utf8");
    assert.match(source, /<RestaurantGeniePanel/);
  }
  const delivery = await readFile(new URL("../src/components/delivery/delivery-portal-shell.tsx", import.meta.url), "utf8");
  assert.match(delivery, /<PortalPersonalGenie/);
  for (const file of ["customer/genie-side-panel", "restaurant/restaurant-genie-panel"]) {
    const source = await readFile(new URL(`../src/components/${file}.tsx`, import.meta.url), "utf8");
    assert.match(source, /useGenieVoice/);
  }
});
