<p align="center">
  <img src="app/static/brand/logo-lockup.svg" alt="Briefline" width="216" />
</p>

<p align="center">
  <strong>Self-hosted, zero-login client status pages for freelancers and small agencies.</strong><br/>
  One scoped magic link per project. No client accounts, no tracking, single-file SQLite.
</p>

<p align="center">
  <code>Python 3.12+</code> · <code>FastAPI</code> · <code>SQLite</code> · <code>Docker Compose</code> · <code>MIT License</code>
</p>

<!-- Capture these screenshots from your running instance and save them in docs/screenshots/ -->
<p align="center">
  <img src="docs/screenshots/hero-client-portal.png" alt="Briefline public client status portal" width="860" />
</p>

## Why Briefline

Most repetitive *"any update?"* messages happen after hours when clients simply want reassurance that work is moving. Traditional client portals either force logins that clients ignore or charge $90–$200/month.

Briefline gives each client a calm, bookmarkable status page (`/p/<token>`) showing current progress, recent updates, deliverable links, and a visual milestone roadmap—self-hosted in one Docker command.

| | Briefline | Paid Client Portals | PM Guest Seats |
| :--- | :--- | :--- | :--- |
| **Client login required** | No (scoped magic link) | Usually yes | Yes (account + password) |
| **Monthly cost** | $0 (self-hosted, MIT) | $90–$200/mo | Per-seat pricing |
| **Client page JS & trackers** | Zero JS, zero third-party CDNs | Heavy SPA + analytics | Heavy workspace app |
| **Deployment** | Single Docker container + SQLite | Hosted SaaS only | Hosted SaaS only |

## Screenshots

| Admin Dashboard | Project Workspace & Controls | Mobile Client View (375px) |
| :---: | :---: | :---: |
| <img src="docs/screenshots/admin-dashboard.png" alt="Admin dashboard" width="280" /> | <img src="docs/screenshots/admin-project-detail.png" alt="Project detail workspace" width="280" /> | <img src="docs/screenshots/client-portal-mobile.png" alt="Mobile client view" width="200" /> |

## Features

- **Zero-login client portal (`/p/<token>`):** Mobile-first status sheet ordered **Progress → Updates → Deliverables → Vertical Roadmap**, plus optional email and WhatsApp contact links in the footer.
- **Scoped link lifecycle:** Cryptographically random 256-bit tokens per project with 1-click **Reset link**, **Pause/Resume**, optional **UTC expiry**, and automatic deactivation when archived.
- **Built for WhatsApp & Email updates:** 1-click copy for both the portal URL and a short, human-readable status snippet.
- **Fast admin workspace (`/admin`):** Live HTMX search, project cards, milestone step toggles, soft-delete **Undo** banners for milestones/updates, themed confirmation dialogs, workspace contact settings, and a built-in 2-page interactive spotlight walkthrough.
- **Privacy & security by default:** Public `/p/<token>` routes ship with zero JavaScript, zero external fonts or CDNs, and strict HTTP headers (`Referrer-Policy: no-referrer`, `X-Robots-Tag: noindex, nofollow`, `Cache-Control: no-store, private`, `X-Frame-Options: DENY`, `CSP: script-src 'none'; style-src 'self'`).
- **Single-file SQLite (WAL mode):** No external database server required—back up your entire workspace by copying `./data/portal.db`.

## Quick Start (Docker Compose)

```bash
git clone https://github.com/theTanvirCodes/briefline.git
cd briefline
docker compose up --build -d
```

Open `http://localhost:8000` in your browser. On first launch, Briefline takes you straight to `/admin/setup` to create your admin username and password (hashed with `scrypt` in SQLite), plus your contact email and optional WhatsApp number. Once created, `/admin/setup` locks permanently.

Stop the container without losing data (persisted in `./data/portal.db`):

```bash
docker compose down
```

## Local Development (Without Docker)

Requires Python 3.12+.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
SEED_DEMO=true uvicorn app.main:app --reload --port 8000
```

Run the test suite (auth, first-run setup, CSRF, CRUD, search/undo, settings/tour, and portal security headers):

```bash
pytest -v
```

## Configuration (`.env`)

| Variable | Default | Description |
| :--- | :--- | :--- |
| `AGENCY_NAME` | `Briefline` | Default brand title |
| `AGENCY_CONTACT` | `contact@example.com` | Fallback contact email shown on client footer & inactive pages |
| `AGENCY_WHATSAPP` | *(empty)* | Optional fallback WhatsApp number for client footer link |
| `ADMIN_USERNAME` | *(set in UI)* | Optional `.env` override for headless deploys (defaults to `admin` when `ADMIN_PASSWORD` is set) |
| `ADMIN_PASSWORD` | *(set in UI)* | Optional `.env` override; leave blank to use the browser first-run setup (`/admin/setup`) |
| `SECRET_KEY` | *(auto-generated)* | Session signing key (auto-generated and stored in SQLite if left blank) |
| `APP_BASE_URL` | *(auto-detected)* | Public base URL for shareable links (e.g. `https://status.yourdomain.tld`) |
| `DATABASE_PATH` | `./data/portal.db` | SQLite file path (`/app/data/portal.db` in Docker) |
| `COOKIE_SECURE` | `false` | Set to `true` when serving behind HTTPS |
| `SEED_DEMO` | `true` (Docker) | Populate realistic sample projects on an empty database; set `false` in production |
| `PORT` | `8000` | Host port exposed by `docker-compose.yml` |

## Production Checklist

Before exposing Briefline on a public domain (behind Caddy, Nginx, or Cloudflare Tunnel):

1. Complete `/admin/setup` on first visit (or set `ADMIN_PASSWORD` and `SECRET_KEY` in `.env` for headless deploys).
2. Set `COOKIE_SECURE=true` and `APP_BASE_URL` to your HTTPS domain.
3. Set `SEED_DEMO=false`.
4. Back up `./data/portal.db` regularly.

## Tech Stack

- **Backend:** Python 3.12, FastAPI, SQLite (WAL)
- **Frontend:** Jinja2, self-hosted Tailwind CSS v4, vendored HTMX (admin only), self-hosted Instrument Sans
- **Security:** Signed `HttpOnly` cookies (`itsdangerous`), timing-safe credential & CSRF verification, strict CSP

## License

MIT — see [LICENSE](LICENSE).
