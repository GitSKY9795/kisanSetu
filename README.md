# KisanSetu  🌾

**Strengthening Market Linkages and Price Discovery for Farmers**
Smart India Hackathon 2026 — Problem Statement **SIH26132** (Government of Maharashtra)
Team **Wireless** · IIT Madras BS Degree Programme

> KisanSetu is an **agentic agricultural assistant** that tells farmers not just *what* the price is,
> but *when, where, and to whom* to sell for the best net realization — combining real-time market
> intelligence, an AI sell-decision engine, verified buyer discovery, FPO-based aggregation, and a
> voice-first multilingual interface (BHASHINI) for farmers with low digital literacy.

---

## 1. Problem Statement

Farmers — especially smallholders and FPOs — have limited visibility of prices, demand, and
buyer credentials across nearby markets. They often sell immediately after harvest due to
liquidity/storage constraints, with weak bargaining power. See [`docs/PROBLEM_STATEMENT.md`](docs/PROBLEM_STATEMENT.md)
for the full official PS text.

## 2. What We're Building

| Module | What it does |
|---|---|
| **Market Intelligence** | Aggregates mandi prices, arrivals & demand (Agmarknet, e-NAM) |
| **Sell-Decision AI** | SELL NOW / WAIT / STORE / AGGREGATE recommendation with confidence score |
| **Net-Realization Engine** | Price − Transport − Storage − Costs → true payout |
| **Buyer Discovery & FPO Aggregation** | Matches verified buyers to farmer/FPO lots |
| **Agentic Voice Assistant** | BHASHINI (voice/language) + LLM agent (orchestrator) + ML tools → one spoken, contextual answer |
| **Logistics Optimization** | Route planning for pickup/delivery (OR-Tools style via OpenRouteService) |
| **Payments & Trust** | Transaction tracking, dispute/grievance workflow (Razorpay test mode) |

See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for the full system diagram and data flow.

## 3. Tech Stack

| Layer | Tech |
|---|---|
| **Frontend (Web)** | React.js + Vite + Tailwind CSS |
| **Mobile** | Flutter (Android-first) |
| **Backend** | Python, FastAPI, SQLAlchemy, WebSockets |
| **Database** | SQLite (local dev default) / PostgreSQL + PostGIS (production) |
| **AI/ML** | Pandas, NumPy, Prophet, XGBoost, Scikit-learn, YOLOv8, SHAP |
| **AI assistant** | Gemini API (one grounded request per question, model failover), **BHASHINI** (voice/ASR/NMT/TTS) |
| **Data / External APIs** | AGMARKNET (data.gov.in), e-NAM, Open-Meteo, OpenRouteService |
| **Auth** | Firebase Authentication (email link verification + password) — sole identity provider for every role (Farmer/Buyer/FPO/Admin); backend verifies ID tokens via `firebase-admin` |
| **Payments** | Razorpay (test mode) |
| **Deployment** | GitHub Actions (CI/CD), Vercel (frontend), Render/Railway (backend), Firebase (Auth) |

No AWS — everything runs on generous free tiers so any team member can spin up the full stack locally or on a free cloud deployment.

## 4. Repository Structure

```
kisansetu-ai/
├── backend/            # FastAPI service — APIs, ML models, agent orchestrator
│   └── app/
│       ├── core/        # config, db session, Firebase auth verification + role guards
│       ├── models/      # SQLAlchemy models (Farmer, Buyer, Crop, Transaction, FPO)
│       ├── api/          # route handlers (auth, farmers, buyers, prices, decision, agent, transactions)
│       ├── services/     # business logic: price forecast, decision engine, net realization,
│       │                 #   bhashini voice service, data_ingestion/ (Agmarknet, weather, routing)
│       ├── agents/        # AI assistant: grounded Gemini answers + offline fallback
│       └── ml/            # training scripts + saved model artifacts
├── frontend/            # React + Tailwind web dashboard (farmer/buyer/FPO/admin views)
├── docs/                 # architecture, API reference, problem statement, team roles
└── .github/workflows/    # CI pipelines for backend & frontend
```

## 5. Getting Started (Local Dev — macOS)

These steps assume the setup this repo actually ships with: **SQLite locally** (no
Docker/Postgres needed to run the prototype) and a Python venv. If you later want to
run against Postgres, everything is already parameterized via `DATABASE_URL`
in `.env` — just point it at your instance.

### Prerequisites
- Python 3.11+ (`python3 --version`)
- Node.js 18+ (`node --version`)
- [Homebrew](https://brew.sh) (for `libomp`, needed by XGBoost on macOS)
- Docker is **optional** — only needed if you want local Postgres instead of SQLite.

### 5.1 Clone & configure
```bash
git checkout -b feature/<your-name>-<short-topic>   # work on a feature branch, not main
cp backend/.env.example backend/.env                 # fill in optional keys later — SQLite needs none
```
`.env` holds secrets and is already in `.gitignore` — never commit it.

**Auth needs a Firebase service-account key** (everything else in `.env` is optional):
1. Firebase Console → this project (`kisan-setu-3bbf5`) → ⚙️ Project Settings → Service Accounts →
   **Generate new private key**.
2. Save the downloaded JSON into `backend/` (e.g. `backend/firebase-adminsdk.json`) — it's
   gitignored, never commit it.
3. `backend/.env.example` already has `GOOGLE_APPLICATION_CREDENTIALS=./firebase-adminsdk.json`
   pointing at that exact filename, so `cp backend/.env.example backend/.env` just works once
   the key file is in place.
4. Auth is email-based: Register → verify email (Firebase sends a real sign-in link,
   click it to continue) → set a username + password → choose a role → fill role
   details. Subsequent logins use that email + password. No SMS, no phone quota, no
   Blaze plan required — Email Link sign-in is free on the Spark plan.
5. Admin accounts are seeded, not self-service: sign in once through the app (verify
   email + set a password is enough — no role details needed), then run
   `python -m scripts.promote_admin --email <email>` (see 5.3) to flip that account to ADMIN.

### 5.2 macOS system dependency: libomp (required by XGBoost)
```bash
brew install libomp
```
Without this, `import xgboost` will crash with an `OMP` / `libomp.dylib not found` error on macOS.

### 5.3 Backend
```bash
cd backend
python3 -m venv venv
source venv/bin/activate                 # you'll see (venv) in your prompt

pip install --upgrade pip
pip install -r requirements-dev.txt      # ~3–5 min first time (compiles nothing; all wheels)
                                         # (requirements.txt = runtime-only set that Vercel installs)
```

**Prophet needs a compiled CmdStan backend, installed separately, once:**
```bash
python -c "import cmdstanpy; cmdstanpy.install_cmdstan()"   # ~5–10 min, one-time; needs internet
```
> `requirements.txt` already pins `cmdstanpy<1.3.0` — required for compatibility with
> `prophet==1.1.6`. Don't bump either independently.

Now seed some demo data and run the test suite as a sanity check:
```bash
python -m scripts.seed_data       # seeds a demo farmer/buyers/FPO pool/listing into SQLite
python -m pytest tests/ -q        # should show: 23 passed
```
The seeded profiles are browsing data only (placeholder Firebase UIDs) — you can't log in
as them. To exercise the real flow, sign in through the app UI and register a role; see
`backend/scripts/promote_admin.py` to make any signed-in account an ADMIN.

Generate synthetic training data and train the ML models (optional — the app runs
fine with rule-based fallbacks if you skip this, but training gives you the real
XGBoost + SHAP-explained decisions and Prophet-forecasted prices):
```bash
python -m app.ml.generate_sample_data     # writes backend/data/*.csv
python -m app.ml.train_decision_model     # trains XGBoost sell-decision classifier (~10s)
python -m app.ml.train_price_model        # trains Prophet per crop (~1–3 min per crop, needs cmdstan installed above)
```

Demand model (XGBoost trained on **real AGMARKNET mandi prices**; needs `AGMARKNET_API_KEY`):
```bash
python -m app.ml.agmarknet_history        # ~12 regular mandis per crop, up to 2 years of their prices, into backend/data/agmarknet/ (~11 min)
python -m app.ml.train_demand_model       # trains the 14-day demand model (~10 s) and prints its test scores vs simple baselines
```
While the backend runs it tops up `data/agmarknet/` with the latest days every 6 hours
(`python -m app.ml.agmarknet_history --top-up 21` does the same by hand), so predictions stay
current; retrain occasionally (e.g. monthly) to learn from the new data.

Start the API:
```bash
uvicorn app.main:app --reload --port 8000
```
API docs (interactive) at `http://localhost:8000/docs`. Health check at `/health`.

> **What needs an API key vs. what doesn't:** authentication needs the Firebase
> service-account key from 5.1 — every role signs in through it, so nothing role-specific
> works without it. Every other route in `docs/API_ENDPOINTS.md` works out of the box with
> no keys — services fall back to realistic simulated data (weather, demand, mandi prices,
> quality grading) when an external API key isn't set. The one thing that needs
> `GEMINI_API_KEY` in `.env` to give real LLM answers is the agentic assistant
> (`app/agents/orchestrator.py`); without it, `/agent/query` still responds using its
> rule-based tool-calling fallback, so the UI keeps working.

### 5.4 Frontend
```bash
cd frontend
npm install
cp .env.example .env              # VITE_API_BASE_URL=http://localhost:8000 (default is already correct)
npm run dev
```
Runs at `http://localhost:5173` — with the backend running on port 8000, every
dashboard (Farmer, Buyer, FPO, Marketplace, Admin, AI Assistant) is live-wired to
real API calls, not mock data.

### 5.5 Mobile (Flutter)

## 6. macOS Troubleshooting

| Symptom | Fix |
|---|---|
| `import xgboost` → `libomp.dylib not found` | `brew install libomp` (see 5.2) |
| `cmdstanpy` install hangs or fails with a GitHub connection error | Re-run `python -c "import cmdstanpy; cmdstanpy.install_cmdstan()"` — it retries on transient network errors; check you're not on a restrictive network/VPN blocking `github.com` |
| Training `train_price_model.py` fails / very slow | Make sure `cmdstanpy.install_cmdstan()` finished successfully first (5.3). First fit per crop is slower; subsequent ones are faster. |
| Frontend pages show "Could not reach the KisanSetu backend" | Make sure `uvicorn` is running on port 8000 in another terminal, and `frontend/.env` has `VITE_API_BASE_URL=http://localhost:8000` |
| `sqlite3.OperationalError` on a fresh clone | Delete `backend/kisansetu.db` if present and re-run `python -m scripts.seed_data` — SQLite will recreate all tables automatically on first import of `app.core.database` |
| Every authenticated request returns `401 Invalid or expired token` | `GOOGLE_APPLICATION_CREDENTIALS` in `backend/.env` isn't pointing at a real key file, or `FIREBASE_PROJECT_ID` doesn't match — redo step 5.1 |
| Verification email never arrives | Check spam; Firebase's default email-link rate limit is generous but not instant — wait a minute and try again. This is free on Spark, no billing needed (unlike phone/SMS auth) |
| Register.jsx shows "An account with this email already exists" right after clicking the emailed link | You already finished registration with that email before — go to `/login` instead |

## 7. Team & Ownership

See [`docs/TEAM_ROLES.md`](docs/TEAM_ROLES.md) for who owns which folder — pushed here so
everyone knows exactly where to start contributing on day 1.

## 8. Contributing

See [`CONTRIBUTING.md`](CONTRIBUTING.md) for branch naming, commit style, and PR checklist.
Short version: **branch off `main`, never push directly to it** — e.g. `git checkout -b feature/vinay-marketplace-ui`.

## 9. License

MIT — see [`LICENSE`](LICENSE).
