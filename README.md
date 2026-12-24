# 🏠 DreamHomes — AI-Powered Real Estate Rental Platform

DreamHomes is a full-stack real estate rental platform built with **React**, **FastAPI**, and **PostgreSQL**, featuring three integrated Machine Learning and NLP systems to help tenants find fair-priced homes and landlords list properties effectively.

---

## Local setup

Use CPython 3.11 (baseline 3.11.3), Node.js 22.12 or newer within 22.x
(baseline 22.21.0), npm 10 and PostgreSQL 16. The locked Vite version
declares Node `^20.19.0 || >=22.12.0`. These instructions target macOS
and Linux shells. Run each section from the repository root.

### Backend dependencies

```sh
cd backend
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pip check
```

The development file includes the runtime and training dependencies from
`requirements.txt` plus pytest and HTTPX2 for FastAPI TestClient. For an
API-only install use `python -m pip install -r requirements.txt` instead.
The tracked model is loaded by the API. Training is unnecessary for setup
and running `train_model.py` replaces that artifact.

### Smoke tests

Use a regular user with permission to create PostgreSQL shared memory.
No running service or .env file is needed. Start in the repository root.

```sh
cd backend
source .venv/bin/activate
```

The fixture needs PostgreSQL 16 server tools, including `initdb`,
`pg_ctl` and `postgres`. The Python database driver alone is insufficient.
If those programs are already on PATH, skip to the version checks.
For an existing Homebrew postgresql@16 installation, use
`export PATH="$(brew --prefix postgresql@16)/bin:$PATH"`.

On Intel macOS with Python 3.11, another option is to install the bundled
server binaries locally inside this virtual environment. Run the install
once per new environment. This uses only the binaries from the wheel.

```sh
python -m pip install --only-binary=:all: --no-deps --target "$VIRTUAL_ENV/pg-tools" pgserver==0.1.4
export PATH="$VIRTUAL_ENV/pg-tools/pgserver/pginstall/bin:$PATH"
```

Repeat your chosen PATH export after activation in each new shell.
Run these checks from the same backend directory.

```sh
initdb --version
pg_ctl --version
postgres --version
python -m pytest -q tests
```

Each test session starts a new cluster in a private temporary directory,
uses a local Unix socket with TCP disabled, and stops and removes the
cluster during teardown. Tests supply their own settings before importing
the API, which creates tables at import time. Do not import app modules
at test collection time. The fixture disables the scheduler, blocks SMTP
and Cloudinary uploads, and captures registration codes in memory.

### Account access and session revocation

Public signup accepts `TENANT` (the default) and `LANDLORD`. Other roles
return HTTP 422. Existing administrators retain access to the admin API.
Only administrators can toggle a non-admin account's block status. The
dashboard reads `is_blocked` from the admin list and from the toggle response.

- Missing or invalid credentials, expired tokens and revoked sessions return
  HTTP 401. Valid credentials for a blocked account return HTTP 403 with
  `ACCOUNT_BLOCKED`. An unverified account still receives `NOT_VERIFIED`.
- Blocking denies authenticated requests and closes live chat sockets.
  The handling worker rechecks local sockets after commit. Other workers
  check before sending or accepting messages and every five seconds while
  idle. Established sockets close with policy code 1008.
- Unblocking permits a fresh login after email verification. An old session
  stays revoked even if its token has not expired. Closed sockets must
  reconnect with the new token. Public browsing remains available.

The existing startup table creation creates `session_versions` alongside
`users`. Deployments with restricted database permissions must provision
this table before serving requests. No user rows need backfilling. A missing
row and a legacy token without a version both mean version zero. Admin
block changes update the version and account state in the same transaction.
Use the admin endpoint for these changes. Editing the flag directly bypasses
version updates and the local disconnect callback.

### Initialize a new local development database

This section is for manual development only. Skip it for smoke tests.
Start your local PostgreSQL service and connect to a **new development
instance** as a role with permission to create roles and databases.
Replace `LOCAL_ADMIN` with that instance's administrator name.

```sh
psql -X -h 127.0.0.1 -p 5432 -U LOCAL_ADMIN -d postgres
```

Check the connection with `\conninfo` before proceeding. For a fresh
installation, run these commands in psql once. The password prompt keeps
the password out of command history.

```sql
CREATE ROLE dreamhomes LOGIN;
\password dreamhomes
CREATE DATABASE dreamhomes_dev OWNER dreamhomes;
\q
```

Verify the new connection with
`psql -h 127.0.0.1 -U dreamhomes -d dreamhomes_dev -c 'SELECT current_database(), current_user;'`.
Do not reuse an existing application database. The API creates missing
tables automatically on import. It does not migrate existing tables.

### Configure and start the API

```sh
cd backend
source .venv/bin/activate
test -e .env || cp .env.example .env
```

For a new installation, set DATABASE_URL to the new local database,
URL-encoding any special characters in the password. Generate a unique
SECRET_KEY locally with `openssl rand -hex 32` and store it privately.
Keep .env out of Git. Cloudinary placeholders allow startup but uploads
require a configured account. Empty SMTP credentials skip delivery,
so manual OTP registration and password resets need a working mail service.
Check the target database before starting the API.

```sh
python -m uvicorn app.main:app --reload
```

Open [API documentation](http://127.0.0.1:8000/docs) or
[health status](http://127.0.0.1:8000/api/health).

### Frontend

In another terminal, use a fresh checkout for a clean installation.
`npm ci` replaces that checkout's node_modules using package-lock.json.

```sh
cd frontend
npm ci
npm run build
npm run lint
npm run dev
```

Open [http://localhost:5173](http://localhost:5173), the origin allowed by
the backend. The optional `frontend/.env.example` documents the navbar
WebSocket setting. The Axios client and chat window still use local
addresses directly. Never put credentials in browser environment variables.

## ✨ Key Features

### 🤖 AI & Machine Learning Modules
1. **AI Fair Rent Predictor (Supervised ML — Random Forest Regressor)**
   - Predicts fair market rent and a confidence range (min–max) based on city, area, bedrooms, bathrooms, furnishing, and parking.
   - Served via a pre-trained Scikit-Learn model (`ai_rent_model.pkl`) loaded directly on FastAPI startup.
2. **Property Recommendation Engine (Unsupervised ML — K-Nearest Neighbors)**
   - Dynamically trains a KNN model (`metric='cosine'`) on live published PostgreSQL inventory.
   - Builds a normalized **User Profile Vector** from a tenant's favorited properties to recommend the most mathematically similar listings in real time.
3. **Smart AI Assistant Chatbot (NLP & Context Memory)**
   - Floating chat widget supporting natural language queries in English and Roman Urdu (e.g., *"Karachi mein 50k tak ka 3 bed ghr chahiye"*).
   - Extracts city aliases, budgets (`k`, `lac`, `lakh`), bedroom counts, property types, and sorting intent (`cheap`/`sasta` vs. `luxury`).
   - Maintains conversation context (`context_ids`) to answer follow-up questions like *"in mein se sab se behtar konsa hai?"*.

### 👥 Role-Based Platform Capabilities
- **Tenant:** Register/login with OTP verification, search & filter listings, view property details, check AI fair rent, save favorites, receive personalized KNN recommendations, send inquiries, and chat with landlords.
- **Landlord:** Add/edit/delete properties, upload multiple images via Cloudinary, get AI fair-rent estimates, submit listings for admin review, renew 30-day listings, and manage tenant inquiries.
- **Admin:** Review, approve (with automatic 30-day expiry), or reject submitted properties, manage users, and oversee platform activity.

---

## 🛠️ Tech Stack

| Layer | Technologies |
| :--- | :--- |
| **Frontend** | React (Vite), Tailwind CSS, React Router, Axios, Lucide Icons |
| **Backend** | Python, FastAPI, SQLAlchemy, Pydantic, Uvicorn |
| **Database** | PostgreSQL |
| **AI / ML** | Scikit-Learn (`RandomForestRegressor`, `NearestNeighbors`), NumPy, Joblib, Python Regex (NLP) |
| **Media & Auth** | Cloudinary (Image Hosting), JWT Authentication, OTP Email Verification |

---

## 📁 Project Structure

```text
rental-platform/
├── backend/
│   ├── app/
│   │   ├── core/           # Database & config setup
│   │   ├── routers/        # Auth, Properties, AI/ML, Chat endpoints
│   │   ├── main.py         # FastAPI entry point
│   │   ├── models.py       # SQLAlchemy ORM models
│   │   └── schemas.py      # Pydantic validation schemas
│   ├── ai_rent_model.pkl   # Trained Random Forest model
│   └── .venv/              # Local Python virtual environment
├── frontend/
│   ├── src/
│   │   ├── components/     # Navbar, Layout, AIChatbotWidget, etc.
│   │   ├── pages/          # Home, Dashboard, Register, PropertyDetails, Admin
│   │   └── App.jsx         # Application routes
│   └── package.json
├── ml/                     # Reserved for standalone ML experiments/datasets
└── README.md
