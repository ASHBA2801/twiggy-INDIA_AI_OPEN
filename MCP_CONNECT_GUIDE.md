# Connect Twiggy to ChatGPT, Google Gemini & Claude

No coding, config editing, or login header setup required. Create **one private connection link** inside Twiggy and paste it once into your favorite AI assistant.

---

## Step 1: Create Your Private Link in Twiggy

1. Sign in to **Twiggy**.
2. Open **Profile → App Settings** (or tap **Set Up in 1 Click →** right on your Profile page).
3. Choose **ChatGPT**, **Google Gemini**, or **Claude**, then click **Create 1-Click Link**.
4. Copy the private link shown on screen (it starts with `https://.../api/mcp/connect/twg_mcp_...`).

> **Keep it private:** Treat your connection link like a house key. Anyone with it can use your Twiggy customer tools. You can disconnect it anytime in **1 click** from **Active Connections** on the same page.

---

## Step 2: Paste It into Your AI App

### ChatGPT

**Option A — ChatGPT Connectors (Fastest)**
1. Open **ChatGPT** → **Settings → Apps & Connectors** (enable *Developer Mode* if you see the toggle).
2. Click **Add custom MCP server (`+`)**, name it **Twiggy**, and paste your **Personal Connection Link** into **Server URL**. Leave Authentication set to **No Authentication**.
3. Click **Create**, then try asking: *"Find top-rated vegetarian restaurants near me on Twiggy."*

**Option B — Custom GPT (Works on Standard Plus without Developer Mode)**
1. In Twiggy, switch to **Option B: Custom GPT** and click **Copy Import Link**.
2. Open **ChatGPT → Explore GPTs → Create → Configure → Actions → Create new action**.
3. Click **Import from URL**, paste your **Custom GPT Import Link**, click **Import**, and leave Authentication set to **None**.
4. Click **Create / Save** with visibility set to **Only me** so your link stays private.

---

### Google Gemini

**Gemini Web / Mobile App**
1. Open [gemini.google.com](https://gemini.google.com) (signed into a personal Google Account with Chat History turned on).
2. Click **Settings** (bottom-left) → **Connected Apps** → **Add Custom App**.
3. Paste your **Personal Connection Link** as the **MCP Server URL** and click **Save**.

**Gemini CLI (Optional)**
Run the 1-line command copied from Twiggy:
```bash
gemini mcp add --transport http twiggy "YOUR_PERSONAL_CONNECTION_LINK"
```

---

### Claude

**Claude Web (`claude.ai`) & Claude Desktop Connectors**
1. Open **Claude** → **Settings → Connectors**.
2. Click **Add custom connector**, type **Twiggy** as the Name, and paste your **Personal Connection Link** into **Remote MCP Server URL**.
3. Click **Add** and start chatting!

**Claude Desktop Free (Without Connectors)**
1. In Twiggy, click **Download Config File (Claude Free Desktop)** to save `claude_desktop_config.json`.
2. Move that file to:
   - **Windows:** `%APPDATA%\Claude\claude_desktop_config.json`
   - **Mac:** `~/Library/Application Support/Claude/claude_desktop_config.json`
3. Restart Claude Desktop. *(Note: This uses `npx -y mcp-remote`, so Node.js should be installed on your computer.)*

**Claude Code (Optional)**
Run the 1-line command copied from Twiggy:
```bash
claude mcp add --transport http twiggy "YOUR_PERSONAL_CONNECTION_LINK"
```

---

## What Your Assistant Can Do (and Safety Rules)

Your connected assistant gets access to Twiggy's 14 personal customer tools:
- **Browse & discover:** `search_restaurants`, `get_menu`
- **Cart & coupons:** `add_to_cart`, `view_cart`, `manage_cart_options`, `clear_cart`, `preview_order`
- **Orders & tracking:** `place_order`, `track_order`, `cancel_order`, `reorder_past_order`
- **Feedback, support & preferences:** `submit_review`, `report_order_issue`, `update_profile_preferences`

Safety guarantees:
- **Orders and cancellations always ask first:** `place_order` and `cancel_order` will not execute unless `confirm=true` is explicitly passed.
- **Strict account privacy:** Your link only sees **your own** personal customer data — never another user's orders or account.
- **Isolated access:** Connection links (`twg_mcp_*`) only work on Twiggy's MCP endpoints and cannot be used to sign into any Twiggy web portal.

---

## Troubleshooting

- **"Cloud AI site cannot reach localhost":** Web apps like ChatGPT, Gemini, and Claude.ai connect from the internet, so open Twiggy on its public HTTPS URL (for example, `https://twiggy-virid.vercel.app`) when creating a link for web apps. Desktop apps on the same machine can use localhost.
- **Want to disconnect or rotate a link?** Go to **Profile → App Settings → Active Connections** and click **Disconnect**. That link stops working immediately (`401`).

## Restaurant owners and handlers

Open **Connect AI** in the owner or kitchen dashboard, choose the restaurant if prompted, and create a connection. Copy the one-time link into an MCP-compatible agent's remote server settings. The connection is limited to the selected restaurant and the membership role shown when it was created; a role change or removed membership immediately stops it working. Connections expire after 90 days and can be disconnected from the same page. Each connection is private to its creator.

The link is a credential: share it only with the intended agent and use a publicly reachable HTTPS deployment for hosted agents. Configure reverse proxies, access logs, monitoring, and error reporting to redact `/api/mcp/restaurant/connect/{token}` paths; URL credentials may otherwise be recorded by infrastructure outside the application. Bearer-token clients can use `/api/mcp/restaurant` with the restaurant token instead.
