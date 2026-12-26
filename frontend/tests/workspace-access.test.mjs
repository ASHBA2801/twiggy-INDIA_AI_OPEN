import assert from "node:assert/strict";
import { test } from "node:test";
import {
  WORKSPACE_ACCESS_MATRIX,
  canAccessWorkspace,
  getAllowedWorkspaces,
  hasPermission,
} from "../src/types/permissions.ts";

const expected = {
  CUSTOMER: {
    CUSTOMER: true,
    RESTAURANT: false,
    DELIVERY: false,
    SUPPORT_AGENT: false,
    SUPPORT_MANAGER: false,
  },
  RESTAURANT: {
    CUSTOMER: false,
    RESTAURANT: true,
    DELIVERY: false,
    SUPPORT_AGENT: false,
    SUPPORT_MANAGER: false,
  },
  DELIVERY_PARTNER: {
    CUSTOMER: true,
    RESTAURANT: false,
    DELIVERY: true,
    SUPPORT_AGENT: false,
    SUPPORT_MANAGER: false,
  },
  CUSTOMER_RELATIONSHIP_AGENT: {
    CUSTOMER: false,
    RESTAURANT: false,
    DELIVERY: false,
    SUPPORT_AGENT: true,
    SUPPORT_MANAGER: false,
  },
  CUSTOMER_RELATIONSHIP_MANAGER: {
    CUSTOMER: false,
    RESTAURANT: false,
    DELIVERY: false,
    SUPPORT_AGENT: false,
    SUPPORT_MANAGER: true,
  },
};

test("workspace access matrix", () => {
  for (const [account, row] of Object.entries(expected)) {
    for (const [ws, ok] of Object.entries(row)) {
      assert.equal(canAccessWorkspace(account, ws), ok, `${account}/${ws}`);
    }
  }
  assert.equal(Object.keys(WORKSPACE_ACCESS_MATRIX).length, 5);
});

test("restaurant and delivery never coexist", () => {
  for (const account of Object.keys(expected)) {
    const ws = getAllowedWorkspaces(account);
    assert.ok(!(ws.includes("RESTAURANT") && ws.includes("DELIVERY")));
  }
  assert.deepEqual(getAllowedWorkspaces("UNKNOWN"), []);
});

test("permissions", () => {
  assert.ok(hasPermission("CUSTOMER", "customer:manage_cart"));
  assert.ok(hasPermission("DELIVERY_PARTNER", "customer:manage_cart"));
  assert.ok(!hasPermission("RESTAURANT", "customer:manage_cart"));
  assert.ok(!hasPermission("CUSTOMER_RELATIONSHIP_AGENT", "customer:manage_cart"));
  assert.ok(!hasPermission("CUSTOMER_RELATIONSHIP_MANAGER", "customer:manage_cart"));
  assert.ok(!hasPermission("RESTAURANT", "restaurant:view_orders"));
  assert.ok(hasPermission("RESTAURANT", "restaurant:view_orders", "HANDLER"));
  assert.ok(!hasPermission("RESTAURANT", "restaurant:manage_staff", "HANDLER"));
  assert.ok(hasPermission("RESTAURANT", "restaurant:manage_staff", "OWNER"));
  assert.ok(!hasPermission("DELIVERY_PARTNER", "restaurant:manage_menu", "OWNER"));
  assert.ok(!hasPermission("RESTAURANT", "delivery:view_earnings"));
  assert.ok(hasPermission("DELIVERY_PARTNER", "delivery:view_earnings"));
  assert.ok(hasPermission("CUSTOMER_RELATIONSHIP_AGENT", "support_agent:chat"));
  assert.ok(!hasPermission("CUSTOMER_RELATIONSHIP_AGENT", "support_manager:manage_agents"));
  assert.ok(hasPermission("CUSTOMER_RELATIONSHIP_MANAGER", "support_agent:chat"));
  assert.ok(hasPermission("CUSTOMER_RELATIONSHIP_MANAGER", "support_manager:manage_agents"));
  assert.ok(hasPermission("CUSTOMER_RELATIONSHIP_MANAGER", "support_manager:legal_assistance"));
});
