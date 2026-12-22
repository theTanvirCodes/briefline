#!/usr/bin/env python3
"""Build Briefline's interactive static demo for GitHub Pages.

Reads sample data directly from ``app.seed.seed_demo_data`` and reuses the real
compiled Tailwind stylesheet, self-hosted Instrument Sans fonts, and brand SVG
assets so the demo matches the self-hosted product 1:1.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.database import (  # noqa: E402
    get_db,
    init_db,
    list_deliverables,
    list_milestones,
    list_projects,
    list_updates,
)
from app.seed import seed_demo_data  # noqa: E402


def export_seed_payload() -> dict:
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = str(Path(tmpdir) / "demo_export.db")
        init_db(db_path)
        seed_demo_data(db_path)
        with get_db(db_path) as conn:
            raw_projects = list_projects(conn, archived=False)
            projects = []
            # Relative day/hour offsets so demo dates never go stale
            delivery_offsets = [5, 9]
            update_hour_presets = [[4, 42, 96], [9, 60]]
            for idx, p in enumerate(raw_projects):
                ups = list_updates(conn, p["id"])
                hours_list = update_hour_presets[idx] if idx < len(update_hour_presets) else []
                projects.append(
                    {
                        "id": p["id"],
                        "client_name": p["client_name"],
                        "title": p["title"],
                        "status": p["status"],
                        "est_delivery": p["est_delivery"],
                        "est_delivery_days": delivery_offsets[idx] if idx < len(delivery_offsets) else 7,
                        "summary": p["summary"],
                        "public_token": p["public_token"],
                        "link_active": bool(p["link_active"]),
                        "link_expires_at": p["link_expires_at"] or "",
                        "archived": bool(p["archived"]),
                        "updated_at": p["updated_at"],
                        "updated_hours_ago": hours_list[0] if hours_list else 4,
                        "milestones": [
                            {
                                "id": m["id"],
                                "title": m["title"],
                                "description": m["description"],
                                "status": m["status"],
                                "deleted": False,
                            }
                            for m in list_milestones(conn, p["id"])
                        ],
                        "updates": [
                            {
                                "id": u["id"],
                                "body": u["body"],
                                "created_at": u["created_at"],
                                "hours_ago": hours_list[u_idx] if u_idx < len(hours_list) else (u_idx + 1) * 24,
                                "deleted": False,
                            }
                            for u_idx, u in enumerate(ups)
                        ],
                        "deliverables": [
                            {
                                "id": d["id"],
                                "label": d["label"],
                                "url": d["url"],
                                "category": d["category"],
                                "status": d["status"],
                                "is_sample": True,
                            }
                            for d in list_deliverables(conn, p["id"])
                        ],
                    }
                )
    return {"contact": "hello@example.com", "whatsapp": "", "projects": projects}


def _safe_json_for_script(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False).replace("</", "<\\/")


DEMO_BASE_URL = "https://thetanvircodes.github.io/briefline"


def _social_meta_tags(title: str, description: str, page_path: str = "") -> str:
    page_url = f"{DEMO_BASE_URL}/{page_path}".rstrip("/") + ("/" if not page_path else "")
    image_url = f"{DEMO_BASE_URL}/static/social-preview.png"
    return f"""  <meta property="og:type" content="website" />
  <meta property="og:title" content="{title}" />
  <meta property="og:description" content="{description}" />
  <meta property="og:url" content="{page_url}" />
  <meta property="og:image" content="{image_url}" />
  <meta property="og:image:width" content="1280" />
  <meta property="og:image:height" content="640" />
  <meta name="twitter:card" content="summary_large_image" />
  <meta name="twitter:title" content="{title}" />
  <meta name="twitter:description" content="{description}" />
  <meta name="twitter:image" content="{image_url}" />"""


def _sample_file_modal_html() -> str:
    return """  <!-- Sample deliverable preview dialog -->
  <div id="sample-file-modal" data-modal aria-hidden="true" class="ui-modal fixed inset-0 z-50 flex items-center justify-center bg-ink/45 p-4" role="dialog" aria-modal="true" aria-labelledby="sample-file-title">
    <div class="ui-modal-panel w-full max-w-sm rounded-xl border border-hairline-strong bg-sheet p-5">
      <div class="flex items-center justify-between gap-3">
        <span data-sample-category class="inline-flex items-center rounded-md bg-accent-soft px-2 py-0.5 text-xs font-medium text-accent-ink">Sample file</span>
        <button type="button" data-close-modal class="ui-control flex h-7 w-7 items-center justify-center rounded-lg text-ink-muted hover:bg-raised hover:text-ink cursor-pointer" aria-label="Close">
          <svg class="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M18 6 6 18M6 6l12 12" /></svg>
        </button>
      </div>
      <h2 id="sample-file-title" data-sample-label class="mt-3 text-sm font-medium text-ink">Sample deliverable</h2>
      <p class="mt-1.5 text-xs leading-relaxed text-ink-secondary">
        This is a placeholder file for the interactive demo. In your own Briefline workspace, this opens your real Figma file, Google Drive folder, Notion doc, or staging link.
      </p>
      <div class="mt-4 flex justify-end">
        <button type="button" data-close-modal class="ui-control h-8 rounded-lg bg-ink px-3.5 text-xs font-medium text-sheet hover:bg-ink/90 cursor-pointer">Got it</button>
      </div>
    </div>
  </div>"""


def render_index_html() -> str:
    meta = _social_meta_tags(
        "Briefline — Interactive Demo",
        "Zero-login client status pages for freelancers and small agencies. Try both the client view and freelancer workspace right in your browser.",
    )
    return f"""<!DOCTYPE html>
<html lang="en" class="h-full bg-paper">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Briefline — Interactive Demo</title>
  <meta name="description" content="Try Briefline live: zero-login client status pages for freelancers and small agencies." />
{meta}
  <link rel="icon" type="image/svg+xml" href="./static/favicon.svg" />
  <link rel="stylesheet" href="./static/css/styles.css" />
</head>
<body class="min-h-full bg-paper text-ink selection:bg-ink selection:text-sheet">
  <div class="docket-enter mx-auto flex min-h-screen max-w-2xl flex-col justify-center px-4 py-10 sm:px-6">
    <div class="mb-6 flex items-center justify-between gap-4">
      <div class="flex items-center gap-2.5">
        <img src="./static/brand/logo-mark.svg" alt="" width="28" height="28" class="h-7 w-7 shrink-0" />
        <span class="text-base font-medium text-ink">Briefline</span>
      </div>
      <a
        href="https://github.com/theTanvirCodes/briefline"
        target="_blank"
        rel="noopener noreferrer"
        class="ui-control inline-flex h-8 items-center gap-1.5 rounded-lg border border-hairline bg-sheet px-3 text-xs font-medium text-ink-secondary hover:border-hairline-strong hover:text-ink"
      >
        <span>GitHub</span>
        <svg class="h-3.5 w-3.5 text-ink-muted" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
          <path d="M15 3h6v6M10 14 21 3M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6" />
        </svg>
      </a>
    </div>

    <article class="divide-y divide-hairline overflow-hidden rounded-xl border border-hairline bg-sheet">
      <section class="p-6 sm:p-8">
        <span class="inline-flex items-center rounded-md bg-accent-soft px-2.5 py-1 text-xs font-medium text-accent-ink">Interactive demo</span>
        <h1 class="mt-3 text-2xl font-medium text-ink sm:text-[30px] sm:leading-[1.15]">
          Client status pages without client logins
        </h1>
        <p class="mt-3 text-sm leading-relaxed text-ink-secondary">
          Give every client one calm, bookmarkable link showing progress, updates, deliverables, and a clear roadmap—so they stop texting "any update?" on weekends.
        </p>

        <div class="mt-6 grid gap-3 sm:grid-cols-2">
          <a
            href="./client.html"
            class="ui-control flex h-11 items-center justify-center gap-2 rounded-lg bg-accent px-4 text-sm font-medium text-sheet hover:bg-accent-hover"
          >
            <span>See what your client sees</span>
            <svg class="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
              <path d="M5 12h14m-6-6 6 6-6 6" />
            </svg>
          </a>
          <a
            href="./admin.html"
            class="ui-control flex h-11 items-center justify-center gap-2 rounded-lg border border-hairline-strong bg-sheet px-4 text-sm font-medium text-ink hover:bg-raised"
          >
            <span>Try the freelancer workspace</span>
          </a>
        </div>
      </section>

      <section class="p-6 sm:px-8 sm:py-6">
        <div class="flex items-baseline justify-between gap-2">
          <h2 class="text-xs font-medium text-ink-secondary">Quick overview</h2>
          <span class="text-xs text-ink-muted">Under 1 minute</span>
        </div>
        <div class="mt-3 overflow-hidden rounded-lg border border-hairline bg-paper">
          <video
            controls
            playsinline
            preload="metadata"
            poster="./static/social-preview.png"
            class="block w-full"
          >
            <source src="./static/intro.mp4" type="video/mp4" />
          </video>
        </div>
      </section>

      <section class="bg-paper/50 p-6 sm:px-8 sm:py-5">
        <h2 class="text-xs font-medium text-ink-secondary">Try it right in your browser</h2>
        <ul class="mt-3 grid gap-2.5 text-xs text-ink-secondary sm:grid-cols-3">
          <li class="flex items-start gap-2">
            <span class="mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded bg-moss-soft text-moss">✓</span>
            <span>Mark steps done or post an update and watch the client page update live</span>
          </li>
          <li class="flex items-start gap-2">
            <span class="mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded bg-moss-soft text-moss">✓</span>
            <span>Pause, expire, or reset the private client link in one click</span>
          </li>
          <li class="flex items-start gap-2">
            <span class="mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded bg-moss-soft text-moss">✓</span>
            <span>Everything stays local to your browser—reset anytime</span>
          </li>
        </ul>
      </section>

      <section class="flex flex-wrap items-center justify-between gap-3 px-6 py-4 text-xs text-ink-muted sm:px-8">
        <span>Free and open source (MIT)</span>
        <a
          href="https://github.com/theTanvirCodes/briefline"
          target="_blank"
          rel="noopener noreferrer"
          class="font-medium text-ink hover:text-accent-ink"
        >
          Get it on GitHub ↗
        </a>
      </section>
    </article>
  </div>
</body>
</html>
"""


def render_client_html(seed_json: str) -> str:
    meta = _social_meta_tags(
        "Client Status Page — Briefline Demo",
        "See what your client gets: one clean, bookmarkable progress page with no login required.",
        "client.html",
    )
    return f"""<!DOCTYPE html>
<html lang="en" class="h-full bg-paper">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Client Status Page — Briefline Demo</title>
{meta}
  <link rel="icon" type="image/svg+xml" href="./static/favicon.svg" />
  <link rel="stylesheet" href="./static/css/styles.css" />
  <script>window.__BRIEFLINE_SEED__ = {seed_json};</script>
  <script src="./static/js/demo.js" defer></script>
</head>
<body data-demo-page="client" class="min-h-full bg-paper text-ink selection:bg-ink selection:text-sheet">
  <div class="sticky top-0 z-30 border-b border-hairline bg-sheet">
    <div class="mx-auto flex max-w-2xl flex-wrap items-center justify-between gap-2 px-4 py-2.5 text-xs sm:px-6">
      <div class="flex items-center gap-2">
        <a href="./index.html" class="inline-flex items-center rounded-md bg-accent-soft px-2 py-0.5 font-medium text-accent-ink hover:bg-accent-soft/80">Demo</a>
        <span class="text-ink-secondary">Client view</span>
      </div>
      <div class="flex items-center gap-3">
        <button type="button" data-reset-demo class="ui-control text-ink-muted hover:text-ink cursor-pointer">Reset demo</button>
        <a href="./admin.html" class="ui-control font-medium text-ink hover:text-accent-ink">Edit in freelancer view →</a>
      </div>
    </div>
  </div>

  <div class="docket-enter mx-auto max-w-2xl px-4 py-8 sm:px-6 sm:py-10">
    <div id="demo-toast" class="mb-4"></div>
    <div id="demo-client-root"></div>
  </div>
{_sample_file_modal_html()}
</body>
</html>
"""


def render_admin_html(seed_json: str) -> str:
    meta = _social_meta_tags(
        "Freelancer Workspace — Briefline Demo",
        "Try updating milestones, posting client notes, and managing private client links right in your browser.",
        "admin.html",
    )
    return f"""<!DOCTYPE html>
<html lang="en" class="h-full bg-paper">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Freelancer Workspace — Briefline Demo</title>
{meta}
  <link rel="icon" type="image/svg+xml" href="./static/favicon.svg" />
  <link rel="stylesheet" href="./static/css/styles.css" />
  <script>window.__BRIEFLINE_SEED__ = {seed_json};</script>
  <script src="./static/js/demo.js" defer></script>
</head>
<body data-demo-page="admin" class="min-h-full bg-paper text-ink selection:bg-ink selection:text-sheet">
  <div class="border-b border-hairline bg-paper">
    <div class="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-2 px-4 py-2 text-xs text-ink-secondary sm:px-6">
      <div class="flex items-center gap-2">
        <a href="./index.html" class="inline-flex items-center rounded-md bg-accent-soft px-2 py-0.5 font-medium text-accent-ink">Demo</a>
        <span>Changes stay in your browser</span>
      </div>
      <div class="flex items-center gap-3">
        <button type="button" data-reset-demo class="ui-control text-ink-muted hover:text-ink cursor-pointer">Reset demo</button>
        <a
          href="https://github.com/theTanvirCodes/briefline"
          target="_blank"
          rel="noopener noreferrer"
          class="ui-control font-medium text-ink hover:text-accent-ink"
        >
          Get it on GitHub ↗
        </a>
      </div>
    </div>
  </div>

  <header class="sticky top-0 z-30 border-b border-hairline bg-sheet">
    <div class="mx-auto flex h-14 max-w-5xl items-center justify-between gap-4 px-4 sm:px-6">
      <a href="#dashboard" class="flex shrink-0 items-center gap-2.5">
        <img src="./static/brand/logo-mark.svg" alt="" width="24" height="24" class="h-6 w-6 shrink-0" />
        <span class="text-sm font-medium text-ink">Briefline</span>
      </a>

      <div class="hidden min-w-0 flex-1 justify-center sm:flex">
        <div id="demo-search-desktop-wrap" class="relative w-full max-w-sm">
          <svg class="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-muted" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
            <circle cx="11" cy="11" r="8" />
            <path d="m21 21-4.3-4.3" />
          </svg>
          <input
            id="demo-search-desktop"
            type="search"
            placeholder="Search projects..."
            aria-label="Search projects"
            class="h-9 w-full rounded-lg border border-hairline bg-paper pl-9 pr-3 text-xs text-ink placeholder:text-ink-muted focus:border-ink focus:bg-sheet focus:outline-none"
          />
        </div>
      </div>

      <div class="flex shrink-0 items-center gap-2">
        <a
          id="demo-open-client-nav"
          href="./client.html"
          target="_blank"
          rel="noopener noreferrer"
          class="ui-control inline-flex h-8 items-center gap-1.5 rounded-lg border border-hairline bg-sheet px-3 text-xs font-medium text-ink-secondary hover:border-hairline-strong hover:text-ink"
        >
          <span>See client view</span>
          <svg class="h-3.5 w-3.5 text-ink-muted" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
            <path d="M15 3h6v6M10 14 21 3M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6" />
          </svg>
        </a>
      </div>
    </div>

    <div id="demo-search-mobile-wrap" class="border-t border-hairline px-4 py-2.5 sm:hidden">
      <div class="relative w-full">
        <svg class="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-muted" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
          <circle cx="11" cy="11" r="8" />
          <path d="m21 21-4.3-4.3" />
        </svg>
        <input
          id="demo-search-mobile"
          type="search"
          placeholder="Search projects..."
          aria-label="Search projects"
          class="h-9 w-full rounded-lg border border-hairline bg-paper pl-9 pr-3 text-xs text-ink placeholder:text-ink-muted focus:border-ink focus:bg-sheet focus:outline-none"
        />
      </div>
    </div>
  </header>

  <div id="demo-subheader"></div>

  <main class="docket-enter mx-auto max-w-5xl px-4 py-6 sm:px-6 sm:py-8">
    <div id="demo-toast" class="mb-4"></div>
    <div id="demo-admin-root"></div>
  </main>

  <!-- New project modal -->
  <div id="new-project-modal" data-modal aria-hidden="true" class="ui-modal fixed inset-0 z-50 flex items-center justify-center bg-ink/45 p-4" role="dialog" aria-modal="true">
    <div class="ui-modal-panel w-full max-w-lg rounded-xl border border-hairline-strong bg-sheet p-6">
      <div class="flex items-center justify-between gap-4">
        <h2 class="text-base font-medium text-ink">New project</h2>
        <button type="button" data-close-modal class="ui-control flex h-8 w-8 items-center justify-center rounded-lg text-ink-muted hover:bg-raised hover:text-ink cursor-pointer" aria-label="Close">
          <svg class="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M18 6 6 18M6 6l12 12" /></svg>
        </button>
      </div>
      <form id="demo-new-project-form" class="mt-5 space-y-4">
        <div class="grid gap-4 sm:grid-cols-2">
          <div>
            <label class="block text-xs font-medium text-ink-secondary">Client name</label>
            <input name="client_name" type="text" required placeholder="Client name" class="mt-2 block h-9 w-full rounded-lg border border-hairline bg-paper px-3 text-sm text-ink placeholder:text-ink-muted focus:border-ink focus:bg-sheet focus:outline-none" />
          </div>
          <div>
            <label class="block text-xs font-medium text-ink-secondary">Status</label>
            <select name="status" class="ui-select appearance-none mt-2 block h-9 w-full rounded-lg border border-hairline bg-paper pl-3 text-sm text-ink focus:border-ink focus:bg-sheet focus:outline-none">
              <option value="on_track">On track</option>
              <option value="in_progress" selected>In progress</option>
              <option value="in_review">In review</option>
              <option value="waiting_on_client">Waiting on client</option>
              <option value="paused">Paused</option>
              <option value="completed">Completed</option>
            </select>
          </div>
        </div>
        <div>
          <label class="block text-xs font-medium text-ink-secondary">Project title</label>
          <input name="title" type="text" required placeholder="Project title" class="mt-2 block h-9 w-full rounded-lg border border-hairline bg-paper px-3 text-sm text-ink placeholder:text-ink-muted focus:border-ink focus:bg-sheet focus:outline-none" />
        </div>
        <div>
          <label class="block text-xs font-medium text-ink-secondary">Target delivery</label>
          <input name="est_delivery" type="text" placeholder="Target date" class="mt-2 block h-9 w-full rounded-lg border border-hairline bg-paper px-3 text-sm text-ink placeholder:text-ink-muted focus:border-ink focus:bg-sheet focus:outline-none" />
        </div>
        <div>
          <label class="block text-xs font-medium text-ink-secondary">Summary <span class="font-normal text-ink-muted">(visible to client)</span></label>
          <textarea name="summary" rows="2" placeholder="Brief project summary" class="mt-2 block w-full rounded-lg border border-hairline bg-paper px-3 py-2 text-sm text-ink placeholder:text-ink-muted focus:border-ink focus:bg-sheet focus:outline-none"></textarea>
        </div>
        <label class="flex items-center gap-3 rounded-lg border border-hairline bg-paper px-3 py-2.5 text-xs text-ink-secondary cursor-pointer">
          <input type="checkbox" name="add_default_steps" value="true" checked class="h-4 w-4 rounded border-hairline-strong accent-accent" />
          <span>Add 5 starter milestones</span>
        </label>
        <div class="flex items-center justify-end gap-2 pt-2">
          <button type="button" data-close-modal class="ui-control h-9 rounded-lg border border-hairline bg-sheet px-4 text-xs font-medium text-ink-secondary hover:border-hairline-strong hover:text-ink cursor-pointer">Cancel</button>
          <button type="submit" class="ui-control h-9 rounded-lg bg-accent px-4 text-xs font-medium text-sheet hover:bg-accent-hover cursor-pointer">Create project</button>
        </div>
      </form>
    </div>
  </div>

  <!-- Shared confirmation dialog -->
  <div id="confirm-modal" data-modal aria-hidden="true" class="ui-modal fixed inset-0 z-50 flex items-center justify-center bg-ink/45 p-4" role="dialog" aria-modal="true" aria-labelledby="confirm-modal-title">
    <div class="ui-modal-panel w-full max-w-sm rounded-xl border border-hairline-strong bg-sheet p-5">
      <h2 id="confirm-modal-title" data-confirm-title-el class="text-sm font-medium text-ink">Confirm action</h2>
      <p data-confirm-message-el class="mt-1.5 text-xs leading-relaxed text-ink-secondary"></p>
      <div class="mt-5 flex items-center justify-end gap-2">
        <button type="button" data-confirm-cancel class="ui-control h-8 rounded-lg border border-hairline bg-sheet px-3.5 text-xs font-medium text-ink-secondary hover:border-hairline-strong hover:text-ink cursor-pointer">Cancel</button>
        <button type="button" data-confirm-accept class="ui-control h-8 rounded-lg bg-brick px-3.5 text-xs font-medium text-sheet hover:bg-brick/90 cursor-pointer">Confirm</button>
      </div>
    </div>
  </div>
{_sample_file_modal_html()}
</body>
</html>
"""


def build(output_dir: Path) -> None:
    if output_dir.exists():
        shutil.rmtree(output_dir)
    static_out = output_dir / "static"
    (static_out / "css").mkdir(parents=True)
    (static_out / "js").mkdir(parents=True)

    # Copy real self-hosted brand, fonts, favicon, social preview card, and intro video
    shutil.copytree(ROOT / "app" / "static" / "fonts", static_out / "fonts")
    shutil.copytree(ROOT / "app" / "static" / "brand", static_out / "brand")
    shutil.copy2(ROOT / "app" / "static" / "favicon.svg", static_out / "favicon.svg")
    demo_social = ROOT / "demo" / "social-preview.png"
    fallback_social = ROOT / "docs" / "social-preview.png"
    if demo_social.exists():
        shutil.copy2(demo_social, static_out / "social-preview.png")
    elif fallback_social.exists():
        shutil.copy2(fallback_social, static_out / "social-preview.png")
    intro_video = ROOT / "demo" / "intro.mp4"
    if intro_video.exists():
        shutil.copy2(intro_video, static_out / "intro.mp4")

    # Copy compiled Tailwind CSS with relative font paths so GitHub Pages subpaths work
    css_src = (ROOT / "app" / "static" / "css" / "styles.css").read_text(encoding="utf-8")
    css_rel = re.sub(r'url\((["\']?)/static/fonts/', r'url(\1../fonts/', css_src)
    (static_out / "css" / "styles.css").write_text(css_rel, encoding="utf-8")

    # Copy demo runtime script
    shutil.copy2(ROOT / "demo" / "demo.js", static_out / "js" / "demo.js")

    seed_json = _safe_json_for_script(export_seed_payload())
    (output_dir / "index.html").write_text(render_index_html(), encoding="utf-8")
    (output_dir / "client.html").write_text(render_client_html(seed_json), encoding="utf-8")
    (output_dir / "admin.html").write_text(render_admin_html(seed_json), encoding="utf-8")
    (output_dir / ".nojekyll").write_text("", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build Briefline interactive static demo.")
    parser.add_argument("--output", default="_site", help="Output directory (default: _site)")
    args = parser.parse_args()
    out = Path(args.output)
    if not out.is_absolute():
        out = ROOT / out
    build(out)
    print(f"Built Briefline interactive demo in {out}")


if __name__ == "__main__":
    main()
