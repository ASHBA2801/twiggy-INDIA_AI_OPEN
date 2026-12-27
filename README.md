# Twiggy

Food ordering platform with the Genie AI assistant. The backend is a FastAPI modular monolith (`backend/`); the frontend uses Next.js App Router (`frontend/`). See [ARCHITECTURE.md](ARCHITECTURE.md) for implemented workflows, API contracts, and deployment details.

Accounts have exactly one type: `CUSTOMER`, `RESTAURANT`, or `DELIVERY_PARTNER`. All inherit customer capabilities; restaurant and delivery privileges never coexist. Public registration creates customer accounts only. Workspace switching does not grant permissions; the backend authorizes each request.

## Run locally

Configure the backend using `backend/.env.example`, including `DATABASE_URL` and a private `TWIGGY_SECRET_KEY`. Then:

```bash
cd backend
pip install -r requirements.txt
python scripts/db.py migrate
uvicorn app.main:app --reload
```

In a separate terminal:

```bash
cd frontend
npm install
npm run dev
```

Run backend tests with `python -m pytest tests` from `backend/`, and frontend checks with `npm test`, `npm run typecheck`, and `npm run build` from `frontend/`.

## Platform administration

1. Sign in as the intended existing user and obtain that user's UUID from the authenticated `GET /api/auth/me` response. Verify the identity before granting access.
2. Set `TWIGGY_ADMIN_USER_IDS` on the backend to a comma-separated list of those UUIDs and restart the service. An active portal session and backend allowlist check are required; this setting does not create another account type.
3. Apply pending migrations with `cd backend && python scripts/db.py migrate` before deploying the application, including `20261223_020000_admin_ai_controls.sql` for existing PostgreSQL databases.
4. For administrator-managed provider keys, generate a Fernet key in a secure environment using `python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'`. Store it as `TWIGGY_AI_KEY_ENCRYPTION_KEY` in the deployment secret manager, keep it private and backed up separately from the database, and use the same key across backend instances and restarts. Losing or changing it makes existing managed credentials unreadable; restore the original or re-enter provider keys. Never commit the key or provider credentials.

Allowlisted users can open `/admin` to manage account activation, reviews and support complaints, inspect system health, and control the server-run Genie and MCP agents and their supported AI providers. Admin complaint updates appear on the customer's ticket timeline. Provider keys can use environment settings, encrypted managed values, or be removed; provider responses do not expose the stored key. These controls govern Twiggy's server-run integrations, not external clients' own AI configuration.

Genie voice is available in the personal Genie panel and Studio, including the restaurant owner and handler Genie and from the delivery workspace. Tap the microphone and review the transcript before sending; tap the speaker on a response to hear it. Voice uses browser speech where available. If recognition is unavailable, enable cloud voice to record and send audio to Gemini. Speech playback falls back to Gemini when browser playback fails, sending the response text. Cloud voice requires the existing enabled Genie agent and configured Gemini provider. Microphone use requires permission and HTTPS (or localhost); browser speech services may also process audio remotely.

## Test logins

Open [the hosted login page](https://twiggy-virid.vercel.app/login) and select a demo account. For a disposable local demo, configure both [backend](backend/.env.example) and [frontend](frontend/.env.example) environment files, migrate, then run the following from backend:

```bash
python -c "from app.database.seed import seed_db; seed_db()"
```

The default demo password is `TwiggyPass123!`. If the operator sets `TWIGGY_DEMO_PASSWORD`, use the configured password. Keep demo accounts on isolated data.

| Workspace | Email | What to try |
| --- | --- | --- |
| Customer | arjun@twiggy.local | Browse kitchens and preview a cart with Genie |
| Restaurant owner | owner.dakshin@twiggy.local | Review kitchen orders and payouts |
| Restaurant handler | handler.kiran@twiggy.local | Inspect the assigned cooking station |
| Delivery partner | partner.karthik@twiggy.local | View assigned deliveries |

## Feature status

| Feature | Implementation and verification |
| --- | --- |
| Customer sign-in and discovery | Verified in a fresh Chrome session on the hosted app. The customer saw seven kitchens in Indiranagar. |
| Cart, checkout and tracking | Implemented. Two payment tests passed with Razorpay credentials cleared after failing with configured keys. Hosted checkout remains unverified. |
| Restaurant, delivery and support | Workspaces implemented. A complete hosted handoff from kitchen to courier remains unverified. |
| Genie and MCP | Order preview and confirmation tools implemented. Browser speech is the default. Gemini playback fallback and optional cloud recording require provider configuration. Live audio remains unverified. |

## AI usage log

| Work | AI contribution | Verification |
| --- | --- | --- |
| Voice controls | OpenAI Codex revised microphone icons, touch targets and cloud disclosure in three Genie panels. The shared hook retained browser-first speech. | Frontend tests, typecheck and production build passed. |
| Submission review | Codex inspected repository history, exercised the hosted login with Playwright and drafted the architecture diagram and trade-offs. | Compared the diagram with deployment settings and schema. Checked the customer session in a new browser context. |

At runtime, Genie uses configured models to interpret requests. The API checks permissions and requires confirmation before order placement. See [architecture and tool contracts](ARCHITECTURE.md) for the authorization rules.

## Challenge data

Set TWIGGY_CHALLENGE_CATALOG=1 before starting the backend with a migrated disposable database. Startup adds the challenge restaurants and dishes to the demo fixtures. Run python -m pytest tests/test_challenge_catalog.py from backend to check the import. The 40 sample intents are evaluation fixtures. Their expected outcomes have not been scored against a live model.
