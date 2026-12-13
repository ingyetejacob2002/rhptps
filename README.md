# RHPTPS — Ride-Hailing Payment Transaction Processing System

A working implementation of the system designed in Chapters One–Four of
the accompanying project report: a JWT-authenticated, role-based REST
API and web front end that computes fares, captures payments
idempotently against a simulated sandbox gateway, screens every
transaction with rules-based fraud detection, and gives administrators
a fraud-review and payout dashboard.

This directly implements Section 3.9 (three-tier / microservice
architecture), Section 3.11 (database schema), Section 3.14 (security
mechanisms), Section 4.3 (module-by-module implementation), and the
API table in Section 4.5. Where the project report describes something
at the architecture level (e.g. Django *and* Flask as separate
microservices behind Docker), this codebase realises it as a single,
modularly-organised Flask application — the same modules, endpoints,
schema, and idempotency/locking behaviour the report specifies, packaged
in a form one person can actually run and grade end to end. Swapping in
real separate microservices later is a deployment change, not a
redesign, since each module (`app/auth`, `app/payments`, `app/fraud`,
...) is already an independent blueprint with its own routes.

## Interface

The frontend is a real multi-page app — every screen is its own Flask
route rendering its own template (`templates/`), so navigating between
pages is an ordinary browser navigation, not a client-side router.
Each page still talks to the API dynamically via `fetch` (form
submits, live chart, fraud-alert actions) so it doesn't feel static —
it just doesn't fake page changes with JavaScript.

Design system (`static/css/tokens.css`, `components.css`): a real
color system instead of monochrome — indigo for rider pages, teal for
driver pages, violet for admin pages (set automatically per page),
with amber reserved specifically for money regardless of role. Auth
pages (`/login`, `/register`) use a split-screen layout with a
gradient hero panel; every authenticated page uses a sidebar shell
with a role-appropriate multi-section nav (rider: 3 sections, driver:
2, admin: 4) and colored stat cards.

Routes:

| Page | Route(s) |
|---|---|
| Login / Register | `/login`, `/register` |
| Rider | `/ride`, `/receipts`, `/history` |
| Driver | `/driver`, `/driver/trips` |
| Admin | `/admin`, `/admin/fraud-alerts`, `/admin/payouts`, `/admin/transactions` |

Each dashboard page's `<head>` runs a small guard script before the
body paints: it compares the page's required role (baked into the
route) against what's in `localStorage`, and redirects to `/login` on
any mismatch — so a rider can't land on an admin page even briefly.
Registering redirects straight to `/login?registered=1`, which shows a
confirmation banner rather than leaving you on the register form.

Interactive moments worth trying:
- **Ride page**: submitting a trip reveals the fare as a large
  counting-up number, then "Pay now" walks a three-step progress
  indicator (Requested → Authorising → Captured) instead of a spinner.
- **Admin fraud-alerts page**: clearing or confirming an alert updates
  the list immediately and confirms with a toast, no page reload.
- **Driver overview**: shows the driver's ID as an FYI (riders now
  find drivers from a dropdown, not by copying an ID) plus live trip
  stats and recent activity.

Chart.js is vendored locally (`static/js/vendor/`) rather than loaded
from a CDN, so the admin dashboard's chart works offline too. Google
Fonts (Space Grotesk / IBM Plex) are the only external request the UI
makes; everything else is self-contained.

## Landing page video

The hero card on `/` is filled edge to edge by a looping video
(`static/media/hero.webm` and `hero.mp4`, with `hero-poster.jpg` shown
while it loads). The bundled clip is an original animation made for this
project. To use your own footage, replace those files with your own clip
of any length (keep the same file names, ideally under 3 MB, muted). The
page pauses the video automatically for visitors who prefer reduced
motion, and a pause button sits in the card's corner.

## Real payment gateway (Paystack)

Card and mobile-wallet payments go through a real Paystack integration
(`app/paystack_gateway.py`) when configured — not a simulation. Bank
transfer keeps using the sandbox virtual-account flow regardless
(Paystack's real dedicated-account product needs business KYC, which
is out of scope for a student project).

**Why a redirect, not a card form on our own site:** the app never
collects raw card numbers. It calls Paystack's `/transaction/initialize`
endpoint, gets back a one-time checkout URL, and sends the browser
there — the rider enters card details on Paystack's own secure page.
Paystack redirects back to `/api/payments/callback`, and only then
does the app call `/transaction/verify` server-to-server (using the
secret key, never trusting the browser) to confirm what actually
happened. This is the standard, PCI-safe way to integrate a payment
gateway.

To turn it on:

1. Create a free account at <https://dashboard.paystack.com> (no
   business verification needed for test mode).
2. Copy your **Test** secret and public keys from Settings → API Keys & Webhooks.
3. Set them as environment variables before running the app:

   ```bash
   # Windows PowerShell
   $env:PAYSTACK_SECRET_KEY="sk_test_xxxxxxxx"
   $env:PAYSTACK_PUBLIC_KEY="pk_test_xxxxxxxx"
   python run.py

   # macOS/Linux
   export PAYSTACK_SECRET_KEY="sk_test_xxxxxxxx"
   export PAYSTACK_PUBLIC_KEY="pk_test_xxxxxxxx"
   python run.py
   ```

4. Book a ride with payment method "Card", click "Pay now" — you'll be
   redirected to Paystack's real test checkout. Use one of
   [Paystack's published test cards](https://paystack.com/docs/payments/test-payments/)
   (e.g. `4084 0840 8408 4081`, any future expiry, CVV `408`, PIN `0000`,
   OTP `123456`) — this never moves real money.

Leave the environment variables unset and everything falls back to the
original simulated gateway — the app and its test suite work
identically either way, and the test suite (`tests/test_paystack_gateway.py`)
verifies the real-gateway code paths with mocked HTTP calls rather
than hitting Paystack's live API.

## Quick start (local, zero setup — SQLite)

```bash
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt

python seed.py        # creates a demo rider, driver and admin account
python run.py          # starts the dev server on http://localhost:5000
```

`requirements.txt` deliberately excludes `psycopg2-binary` (the
PostgreSQL driver) — it's not needed for the SQLite default, and on
some Windows/Python setups it fails to build from source unless the
Microsoft C++ Build Tools are installed. Only install it if you're
pointing `DATABASE_URL` at a real PostgreSQL server outside Docker:
`pip install -r requirements-postgres.txt`. The Docker image below
installs it automatically, since prebuilt wheels are always available
in the Linux container.

Open `http://localhost:5000` and log in as `rider@demo.com` /
`password123` (or `driver@demo.com`, `admin@demo.com` — same
password). The driver account's `driver_id` is printed by `seed.py`;
paste it into the "Driver ID" field on the ride screen.

## Quick start (Docker, PostgreSQL — matches the Section 4.2 environment table)

```bash
docker compose up --build
```

This builds the app image, brings up a PostgreSQL 15 container, creates
the tables, and serves the app on `http://localhost:5000` via
Gunicorn. Run `docker compose exec web python seed.py` once the stack
is up if you want the demo accounts.

## Running the tests

```bash
pip install -r requirements.txt
pytest -v
```

The suite (`tests/`) exercises the same scenarios as the test tables
in Sections 3.16 and 4.7: idempotent capture and retry-without-duplicate,
RBAC rejection of a rider hitting an admin endpoint, the HIGH_VELOCITY
and GEO_MISMATCH fraud rules (individually and combined past the
risk threshold), and the fare-computation formula.

**Note on a discrepancy with the report:** Section 4.7's test table
states the fare for a 7.4 km / 18-minute trip as ₦1,196.00. Applying
the report's own formula (`200 + 7.4×90 + 18×15`) gives **₦1,136.00** —
the ₦1,196.00 figure in the document is an arithmetic error, not a bug
in this implementation. Worth correcting in the write-up.

## Project layout

```
app/
  config.py          Env-driven config (SQLite default, Postgres via DATABASE_URL)
  extensions.py       Shared db / jwt instances
  models.py            SQLAlchemy models = the Section 3.11 schema
  fare.py               Fare computation (Section 4.3.2)
  gateway.py           Simulated sandbox payment gateway (Section 3.15)
  security.py          RBAC decorator (Section 3.14)
  auth/                 POST /api/auth/register, /api/auth/login
  rides/                 POST /api/rides, GET /api/rides/<id>/fare
  payments/            POST /api/payments/<ride_id>/capture,
                        GET /api/payments/<id>/status, GET /api/transactions
  fraud/                  Fraud-detection rules (Section 4.3.4)
  receipts/            GET /api/receipts/<transaction_id>
  admin/                 GET/PATCH /api/admin/fraud-alerts, GET /api/admin/payouts
  frontend/              One route per page — auth, rider, driver, admin (Section 4.6)
templates/, static/    Multi-page app: sidebar dashboards, custom design system, no framework
tests/                  pytest suite mirroring Sections 3.16 / 4.7
seed.py                  Demo data
run.py                   Dev server entry point
Dockerfile, docker-compose.yml   Containerised deployment (Postgres)
```

## API summary (Section 4.5)

| Method | Endpoint | Access |
|---|---|---|
| POST | /api/auth/register | Public |
| POST | /api/auth/login | Public |
| POST | /api/rides | Rider |
| GET | /api/rides/{id}/fare | Rider, Driver |
| POST | /api/payments/{ride_id}/capture | Rider |
| GET | /api/payments/{id}/status | Rider, Driver |
| GET | /api/transactions | Rider, Driver, Admin |
| GET | /api/receipts/{transaction_id} | Rider |
| GET | /api/admin/fraud-alerts | Admin |
| PATCH | /api/admin/fraud-alerts/{id} | Admin |
| GET | /api/admin/payouts | Admin |

Every protected endpoint requires `Authorization: Bearer <access_token>`
from `/api/auth/login`.

## Known scope limitations (honest, matching Section 4.9 / 1.6 of the report)

- Card/wallet payments use a real Paystack integration when configured
  (see above); bank transfer still uses a simulated sandbox virtual
  account, since Paystack's real dedicated-account product requires
  business KYC verification that's out of scope for a student project.
- `SELECT ... FOR UPDATE` row locking only provides real concurrency
  protection under PostgreSQL; SQLite (the zero-setup default) does not
  enforce it the same way. Use `docker compose up` to exercise the
  actual isolation guarantee described in Section 4.3.3.
- Promo-code abuse detection (`promo_abuse_check`) is stubbed to always
  return `False` — the report scopes a full `PromoRedemptions` table
  out of this project; the hook is in place for it.
- Driver payouts are reported (`GET /api/admin/payouts`) but payout
  *settlement* (moving money out) is not implemented, matching the
  report's scope.
- Admin account reactivation (via the support-tickets page) lifts a
  suspension but doesn't reverse the original refund/chargeback side —
  there's no refund-on-confirm-fraud step yet, so a wrongly-confirmed
  case needs manual follow-up on the money, not just the account.
