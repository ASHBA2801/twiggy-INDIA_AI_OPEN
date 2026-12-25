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
