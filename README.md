<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="app/static/brand/logo-lockup-dark.svg" />
    <source media="(prefers-color-scheme: light)" srcset="app/static/brand/logo-lockup.svg" />
    <img src="app/static/brand/logo-lockup.svg" alt="Briefline" width="216" />
  </picture>
</p>

<p align="center">
  <strong>Self-hosted, zero-login client status pages for freelancers and small agencies.</strong><br/>
  One scoped magic link per project. No client accounts, no tracking, single-file SQLite.
</p>

<p align="center">
  <code>Python 3.12+</code> · <code>FastAPI</code> · <code>SQLite</code> · <code>Docker Compose</code> · <code>MIT License</code>
</p>

https://github.com/user-attachments/assets/9489518f-0a7d-4764-9f53-e53bc67b38b0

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

### Public Client Portal
<p align="center">
  <img src="docs/screenshots/hero-client-portal.png" alt="Briefline public client status portal" width="840" />
</p>

### Admin Dashboard
<p align="center">
  <img src="docs/screenshots/admin-dashboard.png" alt="Briefline admin dashboard" width="840" />
</p>

### Project Workspace & Controls
<p align="center">
  <img src="docs/screenshots/admin-project-detail.png" alt="Briefline project detail workspace" width="840" />
</p>

### Mobile Client View (375px)
<p align="center">
  <img src="docs/screenshots/client-portal-mobile.png" alt="Briefline mobile client view" width="320" />
</p>

## Features

- **Zero-login client portal (`/p/<token>`):** Mobile-first status sheet ordered **Progress → Updates → Deliverables → Vertical Roadmap**, plus optional email and WhatsApp contact links in the footer.
- **Scoped link lifecycle:** Cryptographically random 256-bit tokens per project with 1-click **Reset link**, **Pause/Resume**, optional **UTC expiry**, and automatic deactivation when archived.
- **Built for WhatsApp & Email updates:** 1-click copy for both the portal URL and a short, human-readable status snippet.
- **Fast admin workspace (`/admin`):** Live HTMX search, project cards, milestone step toggles, soft-delete **Undo** banners for milestones/updates, themed confirmation dialogs, workspace contact settings, and a built-in 2-page interactive spotlight walkthrough.
- **Privacy & security by default:** Public `/p/<token>` routes ship with zero JavaScript, zero external fonts or CDNs, and strict HTTP headers (`Referrer-Policy: no-referrer`, `X-Robots-Tag: noindex, nofollow`, `Cache-Control: no-store, private`, `X-Frame-Options: DENY`, `CSP: script-src 'none'; style-src 'self'`).
- **Single-file SQLite (WAL mode):** No external database server required—back up your entire workspace in one command (`docker compose cp briefline:/app/data/portal.db ./portal-backup.db`).

## Quick Start (Docker Compose)

```bash
git clone https://github.com/theTanvirCodes/briefline.git
cd briefline
docker compose up --build -d
```

Open `http://localhost:8000` in your browser. On first launch, Briefline takes you straight to `/admin/setup` to create your admin username and password (hashed with `scrypt` in SQLite), plus your contact email and optional WhatsApp number. Once created, `/admin/setup` locks permanently.

Stop the container without losing data (persisted in the `briefline_data` Docker volume):

```bash
docker compose down
```

Want sample projects populated on a fresh database to try out the UI? Run `SEED_DEMO=true docker compose up --build -d`.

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
| `SEED_DEMO` | `false` | Set `true` to populate sample projects on an empty database (keep `false` in production) |
| `PORT` | `8000` | Host port exposed by `docker-compose.yml` |

## Production Checklist

Before exposing Briefline on a public domain (behind Caddy, Nginx, or Cloudflare Tunnel):

1. Complete `/admin/setup` on first visit (or set `ADMIN_PASSWORD` and `SECRET_KEY` in `.env` for headless deploys).
2. Set `COOKIE_SECURE=true` and `APP_BASE_URL` to your HTTPS domain.
3. Keep `SEED_DEMO=false` (the default).
4. Add reverse-proxy rate limiting (Caddy, Nginx, or Cloudflare) in front of `/admin/login` as an extra layer alongside Briefline's built-in SQLite-backed rate limiter.
5. Back up your SQLite database regularly (`docker compose cp briefline:/app/data/portal.db ./portal-backup.db`).

## Tech Stack

- **Backend:** Python 3.12, FastAPI, SQLite (WAL)
- **Frontend:** Jinja2, self-hosted Tailwind CSS v4, vendored HTMX (admin only), self-hosted Instrument Sans
- **Security:** Non-root Docker user, `scrypt` password hashing, signed `HttpOnly` session cookies (`itsdangerous`), CSRF + same-origin protection on `/admin/setup` and all admin mutations, SQLite-backed login rate limiting (persists across restarts and workers), timing-safe verification, and strict CSP

## License

MIT — see [LICENSE](LICENSE).
