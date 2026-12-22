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
- **Single-file SQLite (WAL mode):** No external database server required—create a consistent live snapshot in one command using SQLite's online backup API (see [Backup & Restore](#production-checklist)).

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
pip install -e ".[dev]"
pytest -v
```

## Configuration (`.env`)

| Variable | Default | Description |
| :--- | :--- | :--- |
| `AGENCY_NAME` | `Briefline` | Default brand title |
| `AGENCY_CONTACT` | `contact@example.com` | Fallback contact email shown on client footer & inactive pages |
| `AGENCY_WHATSAPP` | *(empty)* | Optional fallback WhatsApp number for client footer link |
| `ADMIN_USERNAME` | *(set in UI)* | Optional `.env` username for initial headless deploys (defaults to `admin` when `ADMIN_PASSWORD` is set; once an account is saved in SQLite via setup/Settings, the database account takes precedence) |
| `ADMIN_PASSWORD` | *(set in UI)* | Optional `.env` password for headless deploys before an in-app account exists; leave blank to use `/admin/setup` |
| `SETUP_TOKEN` | *(empty)* | Optional bootstrap token required to complete `/admin/setup` on fresh public instances |
| `SECRET_KEY` | *(auto-generated)* | Session signing key (auto-generated in SQLite for local dev; **set externally in production**, ≥ 32 random bytes) |
| `APP_BASE_URL` | *(auto-detected)* | Public base URL for shareable links and HTTPS setup origin validation (e.g. `https://status.yourdomain.tld`) |
| `ALLOWED_HOSTS` | *(empty)* | Optional comma-separated Host allowlist (`127.0.0.1` and `localhost` stay allowed for health checks) |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1` | Reverse proxy IP/CIDR trusted by Uvicorn `--proxy-headers` (must be set to your Docker gateway/subnet, e.g. `172.16.0.0/12`, behind a proxy; do not use `*`) |
| `DATABASE_PATH` | `./data/portal.db` | SQLite file path (`/app/data/portal.db` in Docker) |
| `COOKIE_SECURE` | `false` | Set to `true` when serving behind HTTPS |
| `SEED_DEMO` | `false` | Set `true` to populate sample projects on an empty database (keep `false` in production) |
| `DEMO_MODE` | `false` | Optional public sandbox mode (enables 1-click demo entry, disables account edits, auto-resets sample data; keep `false` for normal use) |
| `DEMO_RESET_MINUTES` | `30` | Reset interval in minutes when `DEMO_MODE=true` |
| `BIND_ADDRESS` | `127.0.0.1` | Host interface bound by `docker-compose.yml` (set `0.0.0.0` only if testing directly over LAN) |
| `PORT` | `8000` | Host port exposed by `docker-compose.yml` |

## Production Checklist

Before exposing Briefline on a public domain (behind Caddy, Nginx, or Cloudflare Tunnel):

1. **Protect first-run setup:** Either set `ADMIN_PASSWORD` in `.env` for headless deploys, set `SETUP_TOKEN` before first boot, or complete `/admin/setup` over localhost/SSH tunnel before opening public traffic.
2. **Set an external `SECRET_KEY`:** Generate a 32-byte key (`python3 -c "import secrets; print(secrets.token_hex(32))"`) in `.env` so the signing key stays outside the SQLite database.
3. **Lock down HTTPS, Host headers & reverse proxy trust:** Set `COOKIE_SECURE=true`, `APP_BASE_URL=https://status.yourdomain.tld`, and `ALLOWED_HOSTS=status.yourdomain.tld`. Keep `BIND_ADDRESS=127.0.0.1` when your reverse proxy runs on the same host. **Required for Docker + reverse proxy:** change `FORWARDED_ALLOW_IPS` from `127.0.0.1` to your Docker gateway IP or subnet (for example `172.16.0.0/12` — verify with `docker network inspect`), and never use `*` (which allows spoofed `X-Forwarded-For` headers to bypass login rate limiting).
4. **Keep client tokens out of proxy logs:** Briefline disables Uvicorn access logs (`--no-access-log`) so `/p/<token>` is never written to container logs—configure your reverse proxy (Caddy/Nginx) to redact or disable access logging for `/p/*` as well.
5. **Keep `SEED_DEMO=false`** (the default) and add reverse-proxy rate limiting in front of `/admin/login` alongside Briefline's built-in SQLite-backed rate limiter.
6. **Take WAL-safe SQLite backups:** Because Briefline uses SQLite WAL mode, avoid copying only `portal.db` while running. Take a consistent live snapshot with SQLite's online backup API:
   ```bash
   docker compose exec briefline python3 -c "import sqlite3; src=sqlite3.connect('/app/data/portal.db'); dst=sqlite3.connect('/tmp/portal-backup.db'); src.backup(dst); dst.close(); src.close()"
   docker compose cp briefline:/tmp/portal-backup.db ./portal-backup.db
   docker compose exec briefline rm -f /tmp/portal-backup.db
   ```
   *(Treat database backups as sensitive files and store them encrypted.)*

## Tech Stack

- **Backend:** Python 3.12, FastAPI, SQLite (WAL)
- **Frontend:** Jinja2, self-hosted Tailwind CSS v4, vendored HTMX (admin only), self-hosted Instrument Sans
- **Security:** Non-root Docker user, pinned dependency lockfile, `scrypt` password hashing, signed `HttpOnly` session cookies (`itsdangerous`) with automatic session revocation on password/account change, CSRF + strict scheme-aware same-origin checks on `/admin/setup`, optional `SETUP_TOKEN` & `ALLOWED_HOSTS`, SQLite-backed login rate limiting (persists across restarts and workers), and security headers + CSP on both admin and public routes

## License

MIT — see [LICENSE](LICENSE).
