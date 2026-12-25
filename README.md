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

### Upgrade existing PostgreSQL accounts for Phase 1D.1

Fresh databases get both deadlines through table creation. Existing tables
need the migration below **before starting the updated API**. Startup does
not alter existing columns. The ten-minute email code uses
`verification_expires`. The one-hour reset link uses `reset_password_expires`.
Both are UTC timestamps. A missing or reached deadline invalidates the
credential. Reissuing a credential replaces only its own previous value.

1. Back up the database and verify the backup. Stop all API workers and
   drain pending email tasks. Schedule a maintenance window for the exclusive
   table lock. Do not mix old and new workers.
2. Connect as the table owner using the intended PostgreSQL connection
   settings. Verify the database, schema and resolved users table first.
   From the repository root run the following with the same settings.

   ```sh
   psql -X -c "SELECT current_database(), current_schema(), 'users'::regclass::oid;"
   psql -X -v ON_ERROR_STOP=1 --single-transaction -f backend/migrations/001_split_verification_expiry.sql
   psql -X -c '\d users'
   ```

3. Confirm both deadline columns exist before restarting. The migration
   adds the OTP deadline and clears all legacy codes, links and shared
   deadlines atomically. The last writer of the shared deadline is unknown.
   Ask affected users to resend their code or request a fresh reset link.
   Existing verification, password hashes, blocks and session versions remain
   unchanged. The new column marks completion, so reruns preserve new requests.
   Do not add it manually.
4. If the SQL fails, keep workers stopped and correct the error before
   retrying. After a successful upgrade prefer a forward fix. If reverting,
   restore the pre-upgrade backup offline before reopening writes and
   invalidate pending credentials again to avoid reviving old requests.

### Authentication rate limits (Phase 1D.2)

For existing Phase 1D.1 databases, verify the target database and application
schema, then apply the additive migration from the repository root before
starting updated workers. Use the table owner and the same connection settings
as the preceding upgrade. Fresh databases get the table through SQLAlchemy.

```sh
psql -X -v ON_ERROR_STOP=1 --single-transaction -f backend/migrations/002_auth_attempts.sql
psql -X -c '\d auth_attempts'
```

The script creates a separate table and two indexes. Rerunning it preserves
attempts. It does not change accounts or pending credentials. If using a
separate runtime role, grant table SELECT, INSERT and DELETE plus USAGE on
the ID sequence. Leave the table in place if rolling back the API.

Settings accept positive integers. Change them consistently across workers.

| Workflow | Count setting | Rolling window setting |
|---|---|---|
| Invalid login credentials | `LOGIN_FAILURE_LIMIT=5` | `LOGIN_WINDOW_SECONDS=900` |
| Failed OTP verification | `OTP_FAILURE_LIMIT=5` | `OTP_WINDOW_SECONDS=600` |
| OTP resend | `OTP_RESEND_LIMIT=5` | `OTP_RESEND_WINDOW_SECONDS=3600` |
| Password recovery request | `RESET_REQUEST_LIMIT=3` | `RESET_REQUEST_WINDOW_SECONDS=900` |

`OTP_RESEND_COOLDOWN_SECONDS=60` applies between resends. Registration
does not consume a resend. Successful login or verification clears only
its own failures. Resending never clears verification failures. Correct
credentials denied by account policy do not clear or add login failures.
Temporary limits never change account block flags or session versions.

Requests over the limit receive HTTP 429 with whole seconds in `Retry-After`.
Denied retries do not extend the wait. Password recovery always returns the
same generic HTTP 200 for valid email inputs, including unknown addresses
and throttled requests. Throttled requests leave existing links unchanged.

Each workflow and trimmed, case-folded email maps to a keyed digest. Account
lookup rules remain unchanged. All workers must share the same SECRET_KEY
and PostgreSQL database with READ COMMITTED isolation. Key rotation starts
fresh windows. Transaction advisory locks serialize each decision through
commit, including for unknown addresses. The database supplies the time.
The scheduler removes expired rows hourly. Limits expire even without cleanup.
This is per-address protection. It does not limit traffic across many addresses.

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
- A successful password reset increments the session version in the same
  transaction as the password change. Existing tokens and sockets must
  reauthenticate. Resetting a password does not unblock an account.
- The frontend clears an expired or rejected session and keeps public pages
  available. A role-based 403 alone does not sign the user out.

The browser reads `Retry-After` on throttled requests and successful OTP
resends. The API exposes it to the existing allowed origin. A missing or
malformed value uses a 60-second fallback. The timers are local to each
mounted form. Reloading leaves server-side limits intact. Run the frontend
countdown tests with `node --test tests/*.test.js` from `frontend/`.

The existing startup table creation creates `session_versions` alongside
`users`. Deployments with restricted database permissions must provision
this table before serving requests. No user rows need backfilling. A missing
row and a legacy token without a version both mean version zero. Admin
block changes update the version and account state in the same transaction.
Use the admin endpoint for these changes. Editing the flag directly bypasses
version updates and the local disconnect callback.

### Property permissions and visibility

Public reads use the same rule for every viewer. A listing must be
`PUBLISHED` and its UTC expiry must be later than the current time. At the
cutoff it disappears even before the scheduled status update. For legacy
published listings with a null expiry, keep them visible until an explicit
date or status change. The code does not estimate expiry from creation time
or rewrite historical data.

| Operation | Before Phase 1B | Current rule |
|---|---|---|
| Search, recommendations, assistant search | Published status only | Public rule before ranking and pagination. Recommendations remain tenant-only. |
| Listing details, public reviews, assistant follow-ups | Any property ID | Public rule, including IDs supplied by the client |
| Editor and private inventory | Editor used public details, inventory filtered by owner | Landlord owner through `GET /api/properties/me/managed` or `/api/properties/me/managed/{property_id}` |
| Edit, images, delete, submit, renew | Repeated owner ID checks, status editable | Landlord owner only. Submit drafts, renew published or expired listings. |
| Moderation | Admin, broad status changes | Admin queue and decisions for pending listings only. Both approval paths use the existing 30-day approval behavior. |
| Apply, inquire, post a review | Tenant and existing listing | Tenant and public listing. Approval requires the owning landlord and current availability. |
| Favorites | Signed-in user, any listing | Public rule for adding and displaying. Existing saves can still be removed. |
| Property chat | Signed-in sender, arbitrary property link | Start by contacting the owner of a public listing. Existing participants can continue the same owner conversation after withdrawal. |

An administrator can moderate without gaining general owner edit rights.
Other landlords cannot manage another landlord's listings. Blocked accounts
cannot use privileged operations. Public browsing still works anonymously.
Missing or hidden public details and reviews return 404. Protected routes
return 401 for missing credentials and 403 for denied roles or ownership.
Create and edit reject unrecognized fields with 422, including status,
ownership and publication dates. Invalid lifecycle transitions return 400.
Rejected property chat messages return a `property_unavailable` event to
the sender without saving a message or closing an authenticated connection.

**History and product assumptions.** Tenant and landlord application history
and participant chat history remain available independently of publication.
Deleting a listing linked to applications, reviews, inquiries or messages
returns 409 to prevent losing or detaching records. Archiving and retention
rules are deferred. An unavailable favorite is hidden but its link is retained.
No new tenant-only restriction on favorites, proof-of-tenancy requirement
for reviews, or automatic delisting of a blocked landlord's inventory is
assumed. Generic messages without a property link retain their existing
behavior. The API has no separate historical inquiry or review dashboard.

The tests clear committed records between cases only after verifying the
private cluster URL. Run the full suite with the smoke test command above.

### Property integrity and legacy repair (Phase 1E)

The owner update endpoint accepts any subset of the eleven editable listing
fields. Omitted values stay unchanged. Explicit nulls return 422. Publication
and expiry dates remain nullable and server-managed. Creation and updates
validate the complete managed response before committing.

No schema change or backfill is required. Incomplete listings stay stored,
including their history and status. They are excluded from discovery, owner
inventory and moderation queues before pagination. Public detail returns 404.
Authorized owner detail and edits that leave the record incomplete return
409. Existing application and conversation history remains accessible.

Use this read-only PostgreSQL check to identify affected listing IDs:

```sql
SELECT p.id FROM properties AS p
WHERE num_nulls(p.landlord_id, p.status, p.title, p.description, p.property_type,
                p.location, p.city, p.rent, p.bedrooms, p.bathrooms, p.area,
                p.parking, p.furnished, p.created_at, p.updated_at) > 0
   OR p.rent::text IN ('Infinity', '-Infinity', 'NaN')
   OR p.area::text IN ('Infinity', '-Infinity', 'NaN')
   OR EXISTS (SELECT 1 FROM property_images AS i
              WHERE i.property_id = p.id AND i.image_url IS NULL);
```

With verified source data, the owner can supply all missing editable values
in one `PUT /api/properties/{id}`. Escalate missing ownership, status,
timestamps or image references for manual reconciliation against trusted
records. Do not invent values. Recheck the IDs after repair. A still-published,
unexpired listing can become visible immediately. Direct database writes
bypass API validation.

### Response privacy and media (Phase 1C)

Access checks select the records. Response models independently limit the
fields returned from those records. The same listing can have different
representations depending on the route, even for its owner.

| Audience and workflow | Before Phase 1C | Fields available now |
|---|---|---|
| Registration and profile | Both used the full self profile | Registration returns only the role. The authenticated owner sees ID, name, email, phone, role, verification and creation time. |
| Admin user management | Self profile plus block flag | ID, name, email, role and block flag for identification and moderation |
| Public discovery, favorites, recommendations | Shared management fields and image IDs. Assistant returned ORM objects directly. | Listing ID, title, description, type, location, city, rent, bedrooms, bathrooms, area, parking, furnished, status, landlord ID and image URLs across all discovery routes |
| Owner editor and admin pending queue | Shared public model | Listing fields plus image IDs and creation, update, publication and expiry times |
| Public reviews | Reviewer name and tenant ID | Review ID, property ID, rating, comment, creation time, reviewer name and viewer-specific `is_mine` |
| Applicant and receiving landlord | Application with both account IDs | Application and property IDs, move-in date, occupants, message, status and timestamps, including historical records |
| Chat participants | Unmodeled inbox and inconsistent read flag | Inbox has peer ID and name, latest message, property ID and unread count. History and live messages include message and participant IDs, property ID, text, creation time and read flag. |
| Notification recipient | Recipient ID in HTTP and double-encoded push without time | ID, type, message, related ID, read flag and creation time. One JSON event wraps the same object under `notification`. |

There is no public account directory. The UI needs `landlord_id` for chat
routing and self-contact prevention. It can link listings to one account.
An opaque contact handle would require a separate routing decision. Keep
contact in chat and inquiries. Any release of phone or email to another
party needs a consent policy. Review names and free text can identify
people. Display aliases, address precision and content moderation remain
product decisions. Missing or unusable authentication on public review
reads gives the anonymous view. Only the server decides review eligibility.

**Media.** Treat Cloudinary listing uploads as public, including draft
uploads. The API stores the returned HTTPS URL. Anyone with a working URL
may retain it. Hiding a listing or deleting an image row does not revoke
delivery or purge the remote asset. There is no private media workflow.
Do not use listing uploads for IDs or application documents. Private files
would require separate authorization, delivery and retention policies.
External Cloudinary settings have not been changed or verified.

**Diagnostics.** API responses request no storage. Validation errors retain
location, type and a generic message. Internal failures log the route
template and exception class. Avoid recording request bodies, credentials,
SQL parameters or complete URLs. Login tokens still carry email, role
and session version. WebSocket authentication still uses a query token.
The Uvicorn filter strips queries from standard path arguments. Configure
proxy, browser telemetry and hosting logs separately. Keep debug tracing off
when handling real data. The API cache policy does not cover CDN images.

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
