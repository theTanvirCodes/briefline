(() => {
  "use strict";

  const STORAGE_KEY = "briefline_static_demo_v1";
  const STATUS_META = {
    on_track: { label: "On track", badge: "bg-moss-soft text-moss", dot: "bg-moss" },
    in_progress: { label: "In progress", badge: "bg-raised text-ink", dot: "bg-ink" },
    in_review: { label: "In review", badge: "bg-accent-soft text-accent-ink", dot: "bg-accent" },
    waiting_on_client: { label: "Waiting on client", badge: "bg-ochre-soft text-ochre", dot: "bg-ochre" },
    paused: { label: "Paused", badge: "bg-raised text-ink-secondary", dot: "bg-ink-muted" },
    completed: { label: "Completed", badge: "bg-moss-soft text-moss", dot: "bg-moss" },
  };
  const STARTER_STEPS = [
    ["Discovery", "Align on scope and deliverables.", "completed"],
    ["Initial draft", "First working version for review.", "in_progress"],
    ["Client review", "Collect feedback and edits.", "pending"],
    ["Revisions", "Apply notes and final checks.", "pending"],
    ["Final delivery", "Hand off files and launch.", "pending"],
  ];

  const SEED = window.__BRIEFLINE_SEED__ || { contact: "hello@example.com", whatsapp: "", projects: [] };

  function formatFutureDate(daysAhead) {
    const d = new Date(Date.now() + daysAhead * 86400 * 1000);
    const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    return `${months[d.getUTCMonth()]} ${d.getUTCDate()}`;
  }

  function isoHoursAgo(hoursAgo) {
    return new Date(Date.now() - hoursAgo * 3600 * 1000).toISOString().replace(/\.\d{3}Z$/, "Z");
  }

  function cloneSeed() {
    const fresh = JSON.parse(JSON.stringify(SEED));
    for (const p of fresh.projects || []) {
      if (typeof p.est_delivery_days === "number") {
        p.est_delivery = formatFutureDate(p.est_delivery_days);
      }
      if (typeof p.updated_hours_ago === "number") {
        p.updated_at = isoHoursAgo(p.updated_hours_ago);
      }
      for (const u of p.updates || []) {
        if (typeof u.hours_ago === "number") {
          u.created_at = isoHoursAgo(u.hours_ago);
        }
      }
    }
    return fresh;
  }

  function loadState() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return cloneSeed();
      const parsed = JSON.parse(raw);
      if (parsed && Array.isArray(parsed.projects)) return parsed;
    } catch (_) {}
    return cloneSeed();
  }

  function saveState(state) {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
    } catch (_) {}
  }

  function resetState() {
    const fresh = cloneSeed();
    saveState(fresh);
    return fresh;
  }

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function nowIso() {
    return new Date().toISOString().replace(/\.\d{3}Z$/, "Z");
  }

  function formatTs(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    const hh = String(d.getUTCHours()).padStart(2, "0");
    const mm = String(d.getUTCMinutes()).padStart(2, "0");
    return `${months[d.getUTCMonth()]} ${String(d.getUTCDate()).padStart(2, "0")}, ${d.getUTCFullYear()}, ${hh}:${mm} UTC`;
  }

  function randomToken() {
    const chars = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
    const arr = new Uint8Array(24);
    if (window.crypto && window.crypto.getRandomValues) {
      window.crypto.getRandomValues(arr);
    } else {
      for (let i = 0; i < arr.length; i++) arr[i] = Math.floor(Math.random() * 256);
    }
    return Array.from(arr, (b) => chars[b % chars.length]).join("");
  }

  function isExpired(expiresAt) {
    if (!expiresAt || !expiresAt.trim()) return false;
    const raw = expiresAt.trim();
    const dt = raw.length === 10 ? new Date(`${raw}T23:59:59Z`) : new Date(raw);
    if (Number.isNaN(dt.getTime())) return true;
    return Date.now() > dt.getTime();
  }

  function isLinkLive(p) {
    return !p.archived && Boolean(p.link_active) && !isExpired(p.link_expires_at);
  }

  function computeProgress(milestones) {
    const active = milestones.filter((m) => !m.deleted);
    const total = active.length;
    if (total === 0) {
      return { total: 0, completed: 0, percent: 0, step_label: null };
    }
    const completed = active.filter((m) => m.status === "completed").length;
    const inProgIdx = active.findIndex((m) => m.status === "in_progress");
    if (inProgIdx !== -1) {
      const m = active[inProgIdx];
      return {
        total,
        completed,
        percent: Math.min(99, Math.round(((completed + 0.5) / total) * 100)),
        step_label: `Step ${inProgIdx + 1} of ${total}: ${m.title}`,
      };
    }
    if (completed === total) {
      return { total, completed, percent: 100, step_label: `All ${total} of ${total} steps completed` };
    }
    const nextIdx = Math.max(0, active.findIndex((m) => m.status === "pending"));
    return {
      total,
      completed,
      percent: Math.round((completed / total) * 100),
      step_label: `Step ${nextIdx + 1} of ${total}: ${active[nextIdx].title}`,
    };
  }

  function inferCategory(urlStr) {
    try {
      const host = new URL(urlStr).hostname.toLowerCase();
      const match = (d) => host === d || host.endsWith(`.${d}`);
      if (match("figma.com")) return "Figma";
      if (match("drive.google.com") || match("docs.google.com")) return "Google Drive";
      if (match("github.com") || match("gitlab.com")) return "GitHub";
      if (match("loom.com")) return "Loom";
      if (match("notion.so") || match("notion.site")) return "Notion";
      if (match("vercel.app") || match("netlify.app") || host.includes("staging") || host.includes("preview")) return "Live Preview";
      if (match("dropbox.com")) return "Dropbox";
    } catch (_) {}
    return "External Link";
  }

  function validateHttpUrl(raw) {
    const url = (raw || "").trim();
    if (!url) return { error: "URL is required." };
    if (url.length > 2048) return { error: "URL is too long." };
    try {
      const parsed = new URL(url);
      if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
        return { error: "URL must start with http:// or https://" };
      }
      if (parsed.username || parsed.password) {
        return { error: "URL must not contain embedded credentials." };
      }
      return { url };
    } catch (_) {
      return { error: "Please enter a valid http:// or https:// URL." };
    }
  }

  function clientPageUrl(project) {
    const base = new URL("./client.html", window.location.href);
    base.searchParams.set("project", String(project.id));
    return base.toString();
  }

  function displayMagicUrl(project) {
    return `https://status.example.com/p/${project.public_token}`;
  }

  function buildSnippet(project) {
    const prog = computeProgress(project.milestones);
    const sm = STATUS_META[project.status] || STATUS_META.in_progress;
    const step = prog.step_label || sm.label;
    return `Hi ${project.client_name}, update on ${project.title}: currently on ${step}. Live link: ${clientPageUrl(project)}`;
  }

  function openSampleFileModal(label, category) {
    const modal = document.getElementById("sample-file-modal");
    if (!modal) return;
    const labelEl = modal.querySelector("[data-sample-label]");
    const catEl = modal.querySelector("[data-sample-category]");
    if (labelEl) labelEl.textContent = label || "Sample deliverable";
    if (catEl) catEl.textContent = category ? `Sample file | ${category}` : "Sample file";
    modal.classList.add("is-open");
    modal.setAttribute("aria-hidden", "false");
  }

  async function copyText(text, btn) {
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
      } else {
        const ta = document.createElement("textarea");
        ta.value = text;
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        ta.remove();
      }
      if (btn) {
        const orig = btn.innerHTML;
        btn.textContent = btn.getAttribute("data-copied-label") || "Copied";
        btn.classList.add("text-moss");
        setTimeout(() => {
          btn.innerHTML = orig;
          btn.classList.remove("text-moss");
        }, 1600);
      }
    } catch (_) {}
  }

  function showToast(msg, tone = "moss") {
    const host = document.getElementById("demo-toast");
    if (!host) return;
    const styles =
      tone === "brick"
        ? "border-brick/20 bg-brick-soft text-brick"
        : tone === "neutral"
          ? "border-hairline bg-raised text-ink-secondary"
          : "border-moss/20 bg-moss-soft text-moss";
    host.innerHTML = `<div class="ui-banner rounded-lg border px-4 py-2.5 text-xs ${styles}">${esc(msg)}</div>`;
    clearTimeout(host._t);
    host._t = setTimeout(() => {
      host.innerHTML = "";
    }, 3600);
  }

  /* ======================== CLIENT PAGE ======================== */
  function initClientPage() {
    const root = document.getElementById("demo-client-root");
    if (!root) return;

    function getSelectedId(state) {
      const params = new URLSearchParams(window.location.search);
      const qid = Number(params.get("project"));
      if (qid && state.projects.some((p) => p.id === qid)) return qid;
      const firstLive = state.projects.find((p) => isLinkLive(p));
      return firstLive ? firstLive.id : state.projects[0]?.id || null;
    }

    function render() {
      const state = loadState();
      const pid = getSelectedId(state);
      const project = state.projects.find((p) => p.id === pid);

      const switcherHtml =
        state.projects.length > 1
          ? `<div class="mb-4 flex flex-wrap items-center justify-between gap-2">
               <div class="flex items-center gap-2.5">
                 <img src="./static/brand/logo-mark.svg" alt="" width="24" height="24" class="h-6 w-6 shrink-0" />
                 <span class="text-sm font-medium text-ink">Briefline</span>
               </div>
               <div class="flex flex-wrap items-center gap-1.5">
                 ${state.projects
                   .map(
                     (p) =>
                       `<button type="button" data-select-project="${p.id}" class="ui-control rounded-lg border px-2.5 py-1 text-xs cursor-pointer ${
                         p.id === pid
                           ? "border-hairline-strong bg-sheet font-medium text-ink"
                           : "border-transparent text-ink-secondary hover:border-hairline hover:bg-sheet hover:text-ink"
                       }">${esc(p.client_name)}</button>`
                   )
                   .join("")}
               </div>
             </div>`
          : `<header class="mb-5 flex items-center gap-2.5">
               <img src="./static/brand/logo-mark.svg" alt="" width="24" height="24" class="h-6 w-6 shrink-0" />
               <span class="text-sm font-medium text-ink">Briefline</span>
             </header>`;

      if (!project || !isLinkLive(project)) {
        const reason = !project
          ? "No sample project selected."
          : project.archived
            ? "You archived this project in the freelancer workspace."
            : !project.link_active
              ? "You paused this client link in the freelancer workspace."
              : "This client link has reached its expiry date.";
        root.innerHTML = `
          ${switcherHtml}
          <article class="rounded-xl border border-hairline bg-sheet p-7 text-center sm:p-10">
            <div class="mx-auto flex h-11 w-11 items-center justify-center rounded-xl bg-raised text-ink-muted">
              <svg class="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
                <path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71" />
                <path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71" />
                <line x1="2" y1="2" x2="22" y2="22" />
              </svg>
            </div>
            <h1 class="mt-4 text-lg font-medium text-ink">This project link is no longer active</h1>
            <p class="mt-2 text-sm leading-relaxed text-ink-secondary">${esc(reason)}</p>
            <div class="mt-5 flex flex-wrap items-center justify-center gap-2.5">
              <a href="./admin.html${project ? `#project/${project.id}` : ""}" class="ui-control inline-flex h-9 items-center rounded-lg bg-accent px-4 text-xs font-medium text-sheet hover:bg-accent-hover">
                Re-enable in freelancer view →
              </a>
            </div>
          </article>`;
        return;
      }

      const sm = STATUS_META[project.status] || STATUS_META.in_progress;
      const milestones = project.milestones.filter((m) => !m.deleted);
      const updates = project.updates.filter((u) => !u.deleted);
      const deliverables = project.deliverables || [];
      const prog = computeProgress(milestones);

      root.innerHTML = `
        ${switcherHtml}
        <article class="divide-y divide-hairline overflow-hidden rounded-xl border border-hairline bg-sheet">
          <section class="p-6 sm:p-7">
            <div class="flex flex-wrap items-center justify-between gap-3">
              <span class="text-sm text-ink-secondary">${esc(project.client_name)}</span>
              <span class="inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium ${sm.badge}">
                <span class="h-1.5 w-1.5 rounded-full ${sm.dot}"></span>
                ${esc(sm.label)}
              </span>
            </div>

            <h1 class="mt-3 text-2xl font-medium text-ink sm:text-[30px] sm:leading-[1.15]">${esc(project.title)}</h1>
            ${project.summary ? `<p class="mt-2.5 text-sm leading-relaxed text-ink-secondary">${esc(project.summary)}</p>` : ""}

            <dl class="mt-5 flex flex-wrap gap-x-8 gap-y-3 border-t border-hairline pt-4">
              ${
                project.est_delivery
                  ? `<div class="flex items-start gap-2">
                       <svg class="mt-0.5 h-4 w-4 shrink-0 text-ink-muted" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><rect width="18" height="18" x="3" y="4" rx="2" /><path d="M16 2v4M8 2v4M3 10h18" /></svg>
                       <div><dt class="text-xs text-ink-muted">Target delivery</dt><dd class="mt-0.5 text-sm text-ink">${esc(project.est_delivery)}</dd></div>
                     </div>`
                  : ""
              }
              <div class="flex items-start gap-2">
                <svg class="mt-0.5 h-4 w-4 shrink-0 text-ink-muted" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10" /><path d="M12 6v6l4 2" /></svg>
                <div><dt class="text-xs text-ink-muted">Updated</dt><dd class="mt-0.5 text-sm tabular-nums text-ink">${esc(formatTs(project.updated_at))}</dd></div>
              </div>
            </dl>

            ${
              milestones.length
                ? `<div class="mt-5 border-t border-hairline pt-4">
                     <div class="flex items-baseline justify-between gap-3">
                       <div class="text-sm font-medium text-ink">${esc(prog.step_label)}</div>
                       <div class="shrink-0 text-xs tabular-nums ${prog.percent === 100 ? "text-moss" : "text-accent-ink"}">${prog.percent}%</div>
                     </div>
                     <div class="mt-2.5 flex gap-1.5" role="progressbar" aria-label="Project progress" aria-valuenow="${prog.percent}" aria-valuemin="0" aria-valuemax="100">
                       ${milestones
                         .map(
                           (m) =>
                             `<span class="ui-segment h-2 flex-1 rounded-[3px] ${
                               m.status === "completed" ? "bg-moss" : m.status === "in_progress" ? "bg-accent" : "bg-raised"
                             }" title="${esc(m.title)}"></span>`
                         )
                         .join("")}
                     </div>
                   </div>`
                : ""
            }
          </section>

          <section class="p-6 sm:p-7">
            <div class="flex items-baseline justify-between gap-3">
              <h2 class="text-sm font-medium text-ink">Updates</h2>
              ${updates.length ? `<span class="text-xs tabular-nums text-ink-muted">${updates.length}</span>` : ""}
            </div>
            ${
              updates.length
                ? `<ul class="mt-4 divide-y divide-hairline">
                     ${updates
                       .map(
                         (u) => `<li class="py-3.5 first:pt-0 last:pb-0">
                           <div class="text-xs tabular-nums text-ink-muted">${esc(formatTs(u.created_at))}</div>
                           <p class="mt-1 whitespace-pre-line text-sm leading-relaxed text-ink">${esc(u.body)}</p>
                         </li>`
                       )
                       .join("")}
                   </ul>`
                : `<p class="mt-3 text-sm text-ink-secondary">No updates posted yet</p>`
            }
          </section>

          ${
            deliverables.length
              ? `<section class="p-6 sm:p-7">
                   <div class="flex items-baseline justify-between gap-3">
                     <h2 class="text-sm font-medium text-ink">Deliverables</h2>
                     <span class="text-xs tabular-nums text-ink-muted">${deliverables.length}</span>
                   </div>
                   <div class="mt-4 space-y-2.5">
                     ${deliverables
                       .map(
                         (d) => `<a href="${esc(d.url)}" ${d.is_sample ? `data-sample-link data-sample-label="${esc(d.label)}" data-sample-category="${esc(d.category)}"` : `target="_blank" rel="noopener noreferrer"`} class="ui-control group flex items-center justify-between gap-4 rounded-lg border border-hairline bg-paper px-4 py-3 hover:border-hairline-strong hover:bg-sheet">
                           <div class="min-w-0 flex-1">
                             <div class="flex flex-wrap items-center gap-2">
                               <span class="text-sm font-medium text-ink group-hover:text-accent-ink">${esc(d.label)}</span>
                               <span class="rounded-md px-2 py-0.5 text-xs font-medium ${d.status === "final" ? "bg-moss-soft text-moss" : "bg-ochre-soft text-ochre"}">${d.status === "final" ? "Final" : "Draft"}</span>
                             </div>
                             <div class="mt-0.5 text-xs text-ink-muted">${esc(d.category)}</div>
                           </div>
                           <span class="flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-ink-muted group-hover:text-ink">
                             <svg class="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M15 3h6v6M10 14 21 3M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6" /></svg>
                           </span>
                         </a>`
                       )
                       .join("")}
                   </div>
                 </section>`
              : ""
          }

          ${
            milestones.length
              ? `<section class="p-6 sm:p-7">
                   <div class="flex items-baseline justify-between gap-3">
                     <h2 class="text-sm font-medium text-ink">Roadmap</h2>
                     <span class="text-xs tabular-nums text-ink-muted">${prog.completed}/${prog.total}</span>
                   </div>
                   <ol class="mt-5">
                     ${milestones
                       .map((m, i) => {
                         const last = i === milestones.length - 1;
                         const num = String(i + 1).padStart(2, "0");
                         const badgeCls =
                           m.status === "completed"
                             ? "bg-moss-soft text-moss"
                             : m.status === "in_progress"
                               ? "bg-accent text-sheet"
                               : "border border-hairline bg-paper text-ink-muted";
                         const icon =
                           m.status === "completed"
                             ? `<svg class="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6 9 17l-5-5" /></svg>`
                             : num;
                         return `<li class="relative flex gap-4 ${last ? "" : "pb-6"}">
                           ${last ? "" : `<span aria-hidden="true" class="absolute left-[13px] top-7 h-[calc(100%-20px)] w-px ${m.status === "completed" ? "bg-moss/40" : "bg-hairline-strong"}"></span>`}
                           <div class="relative z-10 flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-xs font-medium tabular-nums ${badgeCls}">${icon}</div>
                           <div class="min-w-0 flex-1 pt-0.5">
                             <div class="flex flex-wrap items-baseline justify-between gap-2">
                               <span class="text-sm font-medium ${m.status === "completed" ? "text-ink-muted" : "text-ink"}">${esc(m.title)}</span>
                               ${m.status === "in_progress" ? `<span class="text-xs text-accent-ink">Current</span>` : m.status === "completed" ? `<span class="text-xs text-moss">Done</span>` : ""}
                             </div>
                             ${m.description ? `<p class="mt-1 text-xs leading-relaxed text-ink-secondary">${esc(m.description)}</p>` : ""}
                           </div>
                         </li>`;
                       })
                       .join("")}
                   </ol>
                 </section>`
              : ""
          }
        </article>

        <footer class="mt-6 flex flex-wrap items-center justify-center gap-x-2.5 gap-y-1 text-center text-xs text-ink-muted">
          <span>Questions?</span>
          <a href="mailto:${esc(state.contact || "hello@example.com")}" class="text-ink-secondary underline underline-offset-2 hover:text-ink">${esc(state.contact || "hello@example.com")}</a>
        </footer>`;
    }

    root.addEventListener("click", (e) => {
      const sampleLink = e.target.closest("[data-sample-link]");
      if (sampleLink) {
        e.preventDefault();
        openSampleFileModal(
          sampleLink.getAttribute("data-sample-label"),
          sampleLink.getAttribute("data-sample-category")
        );
        return;
      }
      const btn = e.target.closest("[data-select-project]");
      if (!btn) return;
      const id = btn.getAttribute("data-select-project");
      const url = new URL(window.location.href);
      url.searchParams.set("project", id);
      window.history.replaceState({}, "", url);
      render();
    });

    document.addEventListener("click", (e) => {
      if (e.target.closest("[data-close-modal]") || e.target.id === "sample-file-modal") {
        const modal = document.getElementById("sample-file-modal");
        if (modal) {
          modal.classList.remove("is-open");
          modal.setAttribute("aria-hidden", "true");
        }
      }
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        const modal = document.getElementById("sample-file-modal");
        if (modal) {
          modal.classList.remove("is-open");
          modal.setAttribute("aria-hidden", "true");
        }
      }
    });

    document.querySelectorAll("[data-reset-demo]").forEach((btn) => {
      btn.addEventListener("click", () => {
        resetState();
        render();
        showToast("Demo reset to sample data");
      });
    });

    window.addEventListener("storage", (e) => {
      if (e.key === STORAGE_KEY) render();
    });

    render();
  }

  /* ======================== ADMIN WORKSPACE ======================== */
  function initAdminPage() {
    const appRoot = document.getElementById("demo-admin-root");
    const subheaderRoot = document.getElementById("demo-subheader");
    const searchDesktopWrap = document.getElementById("demo-search-desktop-wrap");
    const searchDesktop = document.getElementById("demo-search-desktop");
    const searchMobileWrap = document.getElementById("demo-search-mobile-wrap");
    const searchMobile = document.getElementById("demo-search-mobile");
    if (!appRoot) return;

    let state = loadState();
    let currentTab = "active";
    let searchQuery = "";
    let undoMilestone = null; // { projectId, id, title }
    let undoUpdate = null; // { projectId, id }
    let magicFlash = "";
    let deliverableError = "";
    let confirmCallback = null;

    function nextId(items) {
      return items.reduce((mx, item) => Math.max(mx, Number(item.id) || 0), 0) + 1;
    }

    function currentProjectId() {
      const m = window.location.hash.match(/^#project\/(\d+)$/);
      return m ? Number(m[1]) : null;
    }

    function navigate(hash) {
      undoMilestone = null;
      undoUpdate = null;
      magicFlash = "";
      deliverableError = "";
      window.location.hash = hash;
    }

    function commit(reRender = true) {
      saveState(state);
      if (reRender) render();
    }

    function openModal(id) {
      const el = document.getElementById(id);
      if (!el) return;
      el.classList.add("is-open");
      el.setAttribute("aria-hidden", "false");
    }

    function closeModal(id) {
      const el = document.getElementById(id);
      if (!el) return;
      el.classList.remove("is-open");
      el.setAttribute("aria-hidden", "true");
    }

    function askConfirm({ title, message, label = "Confirm", tone = "danger", onAccept }) {
      const modal = document.getElementById("confirm-modal");
      if (!modal) {
        onAccept();
        return;
      }
      modal.querySelector("[data-confirm-title-el]").textContent = title;
      modal.querySelector("[data-confirm-message-el]").textContent = message;
      const acceptBtn = modal.querySelector("[data-confirm-accept]");
      acceptBtn.textContent = label;
      acceptBtn.className =
        tone === "accent"
          ? "ui-control h-8 rounded-lg bg-accent px-3.5 text-xs font-medium text-sheet hover:bg-accent-hover cursor-pointer"
          : tone === "default"
            ? "ui-control h-8 rounded-lg bg-ink px-3.5 text-xs font-medium text-sheet hover:bg-ink/90 cursor-pointer"
            : "ui-control h-8 rounded-lg bg-brick px-3.5 text-xs font-medium text-sheet hover:bg-brick/90 cursor-pointer";
      confirmCallback = onAccept;
      openModal("confirm-modal");
    }

    function renderDashboard() {
      if (searchDesktopWrap) searchDesktopWrap.classList.remove("hidden");
      if (searchMobileWrap) searchMobileWrap.classList.remove("hidden");

      const activeCount = state.projects.filter((p) => !p.archived).length;
      const archivedCount = state.projects.filter((p) => p.archived).length;
      const q = searchQuery.trim().toLowerCase();
      const list = state.projects.filter((p) => {
        const matchTab = currentTab === "archived" ? p.archived : !p.archived;
        if (!matchTab) return false;
        if (!q) return true;
        return p.title.toLowerCase().includes(q) || p.client_name.toLowerCase().includes(q);
      });

      subheaderRoot.innerHTML = `
        <div class="border-b border-hairline bg-sheet">
          <div class="mx-auto flex h-12 max-w-5xl items-center justify-between gap-4 px-4 sm:px-6">
            <nav class="flex h-full items-center gap-6" aria-label="Project status filter">
              <button type="button" data-tab="active" class="ui-control inline-flex h-full items-center gap-2 border-b-2 text-sm cursor-pointer ${
                currentTab === "active" ? "border-accent font-medium text-ink" : "border-transparent text-ink-secondary hover:text-ink"
              }"><span>Active</span><span class="text-xs tabular-nums text-ink-muted">${activeCount}</span></button>
              <button type="button" data-tab="archived" class="ui-control inline-flex h-full items-center gap-2 border-b-2 text-sm cursor-pointer ${
                currentTab === "archived" ? "border-accent font-medium text-ink" : "border-transparent text-ink-secondary hover:text-ink"
              }"><span>Archived</span><span class="text-xs tabular-nums text-ink-muted">${archivedCount}</span></button>
            </nav>
            <button type="button" data-open-modal="new-project-modal" class="ui-control inline-flex h-8 shrink-0 items-center gap-1.5 rounded-lg bg-accent px-3 text-xs font-medium text-sheet hover:bg-accent-hover cursor-pointer">
              <svg class="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M12 5v14M5 12h14" /></svg>
              New project
            </button>
          </div>
        </div>`;

      if (!list.length) {
        appRoot.innerHTML = q
          ? `<div class="rounded-xl border border-hairline bg-sheet px-6 py-10 text-center">
               <p class="text-sm text-ink-secondary">No projects matching "${esc(searchQuery)}"</p>
               <button type="button" data-clear-search class="ui-control mt-3 inline-flex h-8 items-center rounded-lg border border-hairline bg-sheet px-3 text-xs font-medium text-ink-secondary hover:border-hairline-strong hover:text-ink cursor-pointer">Clear search</button>
             </div>`
          : `<div class="rounded-xl border border-dashed border-hairline-strong bg-sheet px-6 py-12 text-center">
               <h2 class="text-sm font-medium text-ink">${currentTab === "archived" ? "No archived projects" : "No projects yet"}</h2>
               ${
                 currentTab !== "archived"
                   ? `<button type="button" data-open-modal="new-project-modal" class="ui-control mt-4 inline-flex h-8 items-center gap-1.5 rounded-lg bg-accent px-3 text-xs font-medium text-sheet hover:bg-accent-hover cursor-pointer">New project</button>`
                   : ""
               }
             </div>`;
        return;
      }

      appRoot.innerHTML = `<div class="space-y-3.5">${list
        .map((p) => {
          const sm = STATUS_META[p.status] || STATUS_META.in_progress;
          const ms = p.milestones.filter((m) => !m.deleted);
          const prog = computeProgress(ms);
          const live = isLinkLive(p);
          return `<div class="ui-control rounded-xl border border-hairline bg-sheet p-5 hover:border-hairline-strong sm:p-6">
            <div class="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
              <div class="min-w-0 flex-1">
                <div class="flex flex-wrap items-center gap-2.5 text-xs">
                  <span class="text-ink-secondary">${esc(p.client_name)}</span>
                  <span class="inline-flex items-center gap-1.5 rounded-md px-2 py-0.5 font-medium ${sm.badge}">
                    <span class="h-1.5 w-1.5 rounded-full ${sm.dot}"></span>
                    ${esc(sm.label)}
                  </span>
                  ${p.archived ? `<span class="text-ink-muted">Archived</span>` : isExpired(p.link_expires_at) ? `<span class="text-ochre">Expired</span>` : !p.link_active ? `<span class="text-ink-muted">Paused</span>` : ""}
                </div>
                <a href="#project/${p.id}" class="mt-2 block text-base font-medium text-ink hover:text-accent-ink sm:text-lg">${esc(p.title)}</a>
                ${
                  ms.length
                    ? `<div class="mt-3.5 flex max-w-md items-center gap-3">
                         <div class="flex flex-1 gap-1.5">
                           ${ms
                             .map(
                               (m) =>
                                 `<span class="ui-segment h-1.5 flex-1 rounded-[3px] ${
                                   m.status === "completed" ? "bg-moss" : m.status === "in_progress" ? "bg-accent" : "bg-raised"
                                 }"></span>`
                             )
                             .join("")}
                         </div>
                         <span class="shrink-0 text-xs tabular-nums text-ink-muted">${prog.percent}%</span>
                       </div>`
                    : ""
                }
                <div class="mt-3.5 flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs text-ink-muted">
                  ${p.est_delivery ? `<span>Target: <span class="text-ink-secondary">${esc(p.est_delivery)}</span></span><span aria-hidden="true" class="text-hairline-strong">|</span>` : ""}
                  <span class="tabular-nums">Updated: ${esc(formatTs(p.updated_at))}</span>
                </div>
              </div>
              <div class="flex flex-wrap items-center gap-2 sm:shrink-0 sm:flex-nowrap">
                ${
                  live
                    ? `<button type="button" data-copy-text="${esc(clientPageUrl(p))}" data-copied-label="Copied" class="ui-control inline-flex h-8 items-center gap-1.5 rounded-lg border border-hairline bg-sheet px-3 text-xs font-medium text-ink-secondary hover:border-hairline-strong hover:text-ink cursor-pointer">
                         <svg class="h-4 w-4 text-ink-muted" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><rect width="14" height="14" x="8" y="8" rx="2" ry="2" /><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2" /></svg>
                         Copy link
                       </button>`
                    : ""
                }
                <a href="#project/${p.id}" class="ui-control inline-flex h-8 items-center gap-1.5 rounded-lg bg-ink px-3.5 text-xs font-medium text-sheet hover:bg-ink/90">
                  <span>Manage</span>
                  <svg class="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12h14m-6-6 6 6-6 6" /></svg>
                </a>
              </div>
            </div>
          </div>`;
        })
        .join("")}</div>`;
    }

    function renderProject(project) {
      if (searchDesktopWrap) searchDesktopWrap.classList.add("hidden");
      if (searchMobileWrap) searchMobileWrap.classList.add("hidden");

      const sm = STATUS_META[project.status] || STATUS_META.in_progress;
      const milestones = project.milestones.filter((m) => !m.deleted);
      const updates = project.updates.filter((u) => !u.deleted);
      const deliverables = project.deliverables || [];
      const prog = computeProgress(milestones);
      const live = isLinkLive(project);

      subheaderRoot.innerHTML = `
        <div class="border-b border-hairline bg-sheet">
          <div class="mx-auto flex min-h-12 max-w-5xl flex-wrap items-center justify-between gap-3 px-4 py-2.5 sm:px-6">
            <div class="flex min-w-0 flex-wrap items-center gap-2 text-sm">
              <a href="#dashboard" class="ui-control inline-flex items-center gap-1.5 text-ink-muted hover:text-ink">
                <svg class="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M19 12H5m6-6-6 6 6 6" /></svg>
                <span>Projects</span>
              </a>
              <span class="text-ink-muted">/</span>
              <h1 class="truncate font-medium text-ink">${esc(project.title)}</h1>
              <span class="inline-flex items-center gap-1.5 rounded-md px-2 py-0.5 text-xs font-medium ${sm.badge}">
                <span class="h-1.5 w-1.5 rounded-full ${sm.dot}"></span>
                ${esc(sm.label)}
              </span>
            </div>
            <div class="flex items-center gap-2">
              <button type="button" data-action="toggle-archive" class="ui-control h-8 rounded-lg border border-hairline bg-sheet px-3 text-xs font-medium text-ink-secondary hover:border-hairline-strong hover:text-ink cursor-pointer">
                ${project.archived ? "Unarchive" : "Archive"}
              </button>
              <button type="button" data-action="delete-project" class="ui-control h-8 rounded-lg border border-brick/20 bg-sheet px-3 text-xs font-medium text-brick hover:bg-brick-soft cursor-pointer">
                Delete
              </button>
            </div>
          </div>
        </div>`;

      const statusOptions = Object.entries(STATUS_META)
        .map(([k, v]) => `<option value="${k}" ${project.status === k ? "selected" : ""}>${esc(v.label)}</option>`)
        .join("");

      appRoot.innerHTML = `
        <div class="grid gap-5 lg:grid-cols-12">
          <div class="min-w-0 space-y-5 lg:col-span-7">
            <!-- Milestones -->
            <div class="rounded-lg border border-hairline bg-sheet">
              <div class="border-b border-hairline px-5 py-3.5">
                <div class="flex flex-wrap items-baseline justify-between gap-2">
                  <div class="flex items-baseline gap-2.5">
                    <h2 class="text-sm font-medium text-ink">Milestones</h2>
                    ${prog.step_label ? `<span class="text-xs text-ink-muted">${esc(prog.step_label)}</span>` : ""}
                  </div>
                  ${milestones.length ? `<span class="text-xs tabular-nums ${prog.percent === 100 ? "text-moss" : "text-ink-secondary"}">${prog.percent}%</span>` : ""}
                </div>
                ${
                  milestones.length
                    ? `<div class="mt-2.5 flex gap-1.5">
                         ${milestones
                           .map(
                             (m) =>
                               `<span class="ui-segment h-1.5 flex-1 rounded-[3px] ${
                                 m.status === "completed" ? "bg-moss" : m.status === "in_progress" ? "bg-accent" : "bg-raised"
                               }"></span>`
                           )
                           .join("")}
                       </div>`
                    : ""
                }
              </div>

              ${
                undoMilestone && undoMilestone.projectId === project.id
                  ? `<div class="ui-banner flex items-center justify-between gap-3 border-b border-hairline bg-raised px-5 py-2.5 text-xs text-ink-secondary">
                       <span>Removed "${esc(undoMilestone.title)}"</span>
                       <button type="button" data-action="undo-milestone" class="ui-control rounded-md border border-hairline bg-sheet px-2.5 py-1 font-medium text-ink hover:border-hairline-strong cursor-pointer">Undo</button>
                     </div>`
                  : ""
              }

              ${
                milestones.length
                  ? `<ul class="divide-y divide-hairline">
                       ${milestones
                         .map((m, idx) => {
                           const num = String(idx + 1).padStart(2, "0");
                           const badgeCls =
                             m.status === "completed"
                               ? "bg-moss-soft text-moss"
                               : m.status === "in_progress"
                                 ? "bg-accent text-sheet"
                                 : "border border-hairline bg-paper text-ink-muted";
                           return `<li class="ui-row flex flex-col gap-3 px-5 py-3.5 hover:bg-paper/60 sm:flex-row sm:items-center sm:justify-between">
                             <div class="flex min-w-0 flex-1 items-start gap-3">
                               <span class="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-md text-xs font-medium tabular-nums ${badgeCls}">
                                 ${m.status === "completed" ? `<svg class="h-3.5 w-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6 9 17l-5-5" /></svg>` : num}
                               </span>
                               <div class="min-w-0 flex-1">
                                 <div class="text-sm font-medium ${m.status === "completed" ? "text-ink-muted line-through decoration-hairline-strong" : "text-ink"}">${esc(m.title)}</div>
                                 ${m.description ? `<p class="mt-0.5 text-xs text-ink-secondary">${esc(m.description)}</p>` : ""}
                               </div>
                             </div>
                             <div class="flex flex-wrap items-center gap-1.5 sm:shrink-0">
                               <div class="inline-flex rounded-lg border border-hairline bg-paper p-0.5 text-xs">
                                 ${["pending", "in_progress", "completed"]
                                   .map((st) => {
                                     const lbl = st === "pending" ? "Pending" : st === "in_progress" ? "Active" : "Done";
                                     const activeCls =
                                       m.status === st
                                         ? st === "completed"
                                           ? "bg-moss text-sheet font-medium"
                                           : st === "in_progress"
                                             ? "bg-accent text-sheet font-medium"
                                             : "bg-sheet text-ink font-medium"
                                         : "text-ink-secondary hover:text-ink";
                                     return `<button type="button" data-ms-status="${st}" data-ms-id="${m.id}" class="ui-control rounded-md px-2 py-1 cursor-pointer ${activeCls}">${lbl}</button>`;
                                   })
                                   .join("")}
                               </div>
                               <button type="button" data-ms-move="up" data-ms-id="${m.id}" ${idx === 0 ? "disabled" : ""} title="Move up" class="ui-control flex h-7 w-7 items-center justify-center rounded-md text-ink-muted hover:bg-raised hover:text-ink disabled:opacity-30 cursor-pointer">
                                 <svg class="h-3.5 w-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="m18 15-6-6-6 6" /></svg>
                               </button>
                               <button type="button" data-ms-move="down" data-ms-id="${m.id}" ${idx === milestones.length - 1 ? "disabled" : ""} title="Move down" class="ui-control flex h-7 w-7 items-center justify-center rounded-md text-ink-muted hover:bg-raised hover:text-ink disabled:opacity-30 cursor-pointer">
                                 <svg class="h-3.5 w-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="m6 9 6 6 6-6" /></svg>
                               </button>
                               <button type="button" data-ms-delete="${m.id}" title="Delete milestone" class="ui-control flex h-7 w-7 items-center justify-center rounded-md text-ink-muted hover:bg-brick-soft hover:text-brick cursor-pointer">
                                 <svg class="h-3.5 w-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M3 6h18M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2" /></svg>
                               </button>
                             </div>
                           </li>`;
                         })
                         .join("")}
                     </ul>`
                  : `<p class="px-5 py-6 text-xs text-ink-muted">No milestones yet. Add a step below.</p>`
              }

              <form id="demo-add-milestone-form" class="border-t border-hairline bg-paper/50 p-4 space-y-2.5">
                <div class="grid gap-2.5 sm:grid-cols-2">
                  <input name="title" type="text" required placeholder="Step title" class="h-9 rounded-lg border border-hairline bg-sheet px-3 text-xs text-ink placeholder:text-ink-muted focus:border-ink focus:outline-none" />
                  <input name="description" type="text" placeholder="Short note (optional)" class="h-9 rounded-lg border border-hairline bg-sheet px-3 text-xs text-ink placeholder:text-ink-muted focus:border-ink focus:outline-none" />
                </div>
                <div class="flex items-center justify-between gap-2.5">
                  <select name="status" class="ui-select appearance-none h-9 rounded-lg border border-hairline bg-sheet pl-3 text-xs text-ink focus:border-ink focus:outline-none">
                    <option value="pending">Pending</option>
                    <option value="in_progress">Active</option>
                    <option value="completed">Done</option>
                  </select>
                  <button type="submit" class="ui-control inline-flex h-9 items-center gap-1.5 rounded-lg bg-ink px-4 text-xs font-medium text-sheet hover:bg-ink/90 cursor-pointer">+ Add step</button>
                </div>
              </form>
            </div>

            <!-- Updates -->
            <div class="rounded-lg border border-hairline bg-sheet">
              <div class="border-b border-hairline px-5 py-3.5">
                <h2 class="text-sm font-medium text-ink">Updates</h2>
              </div>

              ${
                undoUpdate && undoUpdate.projectId === project.id
                  ? `<div class="ui-banner flex items-center justify-between gap-3 border-b border-hairline bg-raised px-5 py-2.5 text-xs text-ink-secondary">
                       <span>Update removed</span>
                       <button type="button" data-action="undo-update" class="ui-control rounded-md border border-hairline bg-sheet px-2.5 py-1 font-medium text-ink hover:border-hairline-strong cursor-pointer">Undo</button>
                     </div>`
                  : ""
              }

              <form id="demo-add-update-form" class="border-b border-hairline p-4 space-y-2.5">
                <textarea name="body" rows="2" required placeholder="Write a short status update..." class="block w-full rounded-lg border border-hairline bg-paper px-3 py-2 text-sm text-ink placeholder:text-ink-muted focus:border-ink focus:bg-sheet focus:outline-none"></textarea>
                <div class="flex justify-end">
                  <button type="submit" class="ui-control h-8 rounded-lg bg-ink px-3.5 text-xs font-medium text-sheet hover:bg-ink/90 cursor-pointer">Post update</button>
                </div>
              </form>

              ${
                updates.length
                  ? `<ul class="divide-y divide-hairline">
                       ${updates
                         .map(
                           (u) => `<li class="ui-row flex items-start justify-between gap-3 px-5 py-3.5 hover:bg-paper/60">
                             <div class="min-w-0 flex-1">
                               <div class="text-xs tabular-nums text-ink-muted">${esc(formatTs(u.created_at))}</div>
                               <p class="mt-1 whitespace-pre-line text-sm leading-relaxed text-ink">${esc(u.body)}</p>
                             </div>
                             <button type="button" data-upd-delete="${u.id}" title="Delete update" class="ui-control flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-ink-muted hover:bg-brick-soft hover:text-brick cursor-pointer">
                               <svg class="h-3.5 w-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M3 6h18M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2" /></svg>
                             </button>
                           </li>`
                         )
                         .join("")}
                     </ul>`
                  : `<p class="px-5 py-6 text-xs text-ink-muted">No updates posted yet.</p>`
              }
            </div>

            <!-- Project details -->
            <div class="rounded-lg border border-hairline bg-sheet">
              <div class="border-b border-hairline px-5 py-3.5">
                <h2 class="text-sm font-medium text-ink">Project details</h2>
              </div>
              <form id="demo-edit-project-form" class="space-y-4 p-5">
                <div class="grid gap-4 sm:grid-cols-2">
                  <div>
                    <label class="block text-xs font-medium text-ink-secondary">Client name</label>
                    <input name="client_name" type="text" required value="${esc(project.client_name)}" class="mt-2 block h-9 w-full rounded-lg border border-hairline bg-paper px-3 text-sm text-ink focus:border-ink focus:bg-sheet focus:outline-none" />
                  </div>
                  <div>
                    <label class="block text-xs font-medium text-ink-secondary">Status</label>
                    <select name="status" class="ui-select appearance-none mt-2 block h-9 w-full rounded-lg border border-hairline bg-paper pl-3 text-sm text-ink focus:border-ink focus:bg-sheet focus:outline-none">${statusOptions}</select>
                  </div>
                </div>
                <div class="grid gap-4 sm:grid-cols-2">
                  <div>
                    <label class="block text-xs font-medium text-ink-secondary">Project title</label>
                    <input name="title" type="text" required value="${esc(project.title)}" class="mt-2 block h-9 w-full rounded-lg border border-hairline bg-paper px-3 text-sm text-ink focus:border-ink focus:bg-sheet focus:outline-none" />
                  </div>
                  <div>
                    <label class="block text-xs font-medium text-ink-secondary">Target delivery</label>
                    <input name="est_delivery" type="text" value="${esc(project.est_delivery)}" class="mt-2 block h-9 w-full rounded-lg border border-hairline bg-paper px-3 text-sm text-ink focus:border-ink focus:bg-sheet focus:outline-none" />
                  </div>
                </div>
                <div>
                  <label class="block text-xs font-medium text-ink-secondary">Summary <span class="font-normal text-ink-muted">(visible to client)</span></label>
                  <textarea name="summary" rows="2" class="mt-2 block w-full rounded-lg border border-hairline bg-paper px-3 py-2 text-sm text-ink focus:border-ink focus:bg-sheet focus:outline-none">${esc(project.summary)}</textarea>
                </div>
                <div class="flex justify-end">
                  <button type="submit" class="ui-control h-9 rounded-lg bg-ink px-4 text-xs font-medium text-sheet hover:bg-ink/90 cursor-pointer">Save changes</button>
                </div>
              </form>
            </div>
          </div>

          <div class="min-w-0 space-y-5 lg:col-span-5">
            <!-- Client link -->
            <div class="rounded-lg border border-hairline bg-sheet">
              <div class="flex items-center justify-between gap-2 border-b border-hairline px-5 py-3.5">
                <h2 class="text-sm font-medium text-ink">Client link</h2>
                <span class="inline-flex items-center gap-1.5 text-xs font-medium ${live ? "text-moss" : "text-ink-muted"}">
                  <span class="h-1.5 w-1.5 rounded-full ${live ? "bg-moss" : "bg-ink-muted"}"></span>
                  ${live ? "Live" : project.archived ? "Archived" : isExpired(project.link_expires_at) ? "Expired" : "Paused"}
                </span>
              </div>

              <div class="space-y-4 p-5">
                ${magicFlash ? `<div class="ui-banner rounded-lg border border-moss/20 bg-moss-soft px-3 py-2 text-xs text-moss">${esc(magicFlash)}</div>` : ""}

                <div>
                  <div class="flex items-center justify-between gap-2">
                    <span class="text-xs font-medium text-ink-secondary">Shareable URL</span>
                    <a href="${esc(clientPageUrl(project))}" target="_blank" rel="noopener noreferrer" class="ui-control inline-flex items-center gap-1 text-xs font-medium text-accent-ink hover:text-accent">
                      <span>Open client view</span>
                      <svg class="h-3.5 w-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M15 3h6v6M10 14 21 3M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6" /></svg>
                    </a>
                  </div>
                  <div class="mt-2 flex gap-2">
                    <input type="text" readonly value="${esc(displayMagicUrl(project))}" class="h-9 min-w-0 flex-1 rounded-lg border border-hairline bg-paper px-3 text-xs text-ink-secondary focus:outline-none" />
                    <button type="button" data-copy-text="${esc(clientPageUrl(project))}" data-copied-label="Copied" class="ui-control h-9 shrink-0 rounded-lg bg-accent px-3.5 text-xs font-medium text-sheet hover:bg-accent-hover cursor-pointer">Copy link</button>
                  </div>
                </div>

                <div class="rounded-lg border border-hairline bg-paper p-3.5">
                  <div class="flex items-center justify-between gap-2">
                    <span class="text-xs font-medium text-ink-secondary">Update message</span>
                    <button type="button" data-copy-text="${esc(buildSnippet(project))}" data-copied-label="Copied" class="ui-control inline-flex h-7 items-center gap-1 rounded-md border border-hairline bg-sheet px-2.5 text-xs font-medium text-ink-secondary hover:border-hairline-strong hover:text-ink cursor-pointer">Copy</button>
                  </div>
                  <p class="mt-2 break-words text-xs leading-relaxed text-ink-secondary">${esc(buildSnippet(project))}</p>
                </div>

                <div class="grid grid-cols-2 gap-2 border-t border-hairline pt-4">
                  <button type="button" data-action="rotate-token" class="ui-control h-9 rounded-lg border border-hairline bg-sheet px-3 text-xs font-medium text-ink-secondary hover:border-hairline-strong hover:text-ink cursor-pointer">Reset link</button>
                  <button type="button" data-action="toggle-link" class="ui-control h-9 rounded-lg border px-3 text-xs font-medium cursor-pointer ${
                    project.link_active ? "border-ochre/25 bg-ochre-soft text-ochre hover:bg-ochre-soft/80" : "border-moss/25 bg-moss-soft text-moss hover:bg-moss-soft/80"
                  }">${project.link_active ? "Pause link" : "Resume link"}</button>
                </div>

                <form id="demo-expiry-form" class="space-y-2">
                  <label class="block text-xs font-medium text-ink-secondary">Expiry date (UTC)</label>
                  <div class="flex gap-2">
                    <input name="link_expires_at" type="date" value="${esc(project.link_expires_at || "")}" class="h-9 min-w-0 flex-1 rounded-lg border border-hairline bg-paper px-3 text-xs text-ink focus:border-ink focus:bg-sheet focus:outline-none" />
                    <button type="submit" class="ui-control h-9 shrink-0 rounded-lg border border-hairline bg-sheet px-3.5 text-xs font-medium text-ink-secondary hover:border-hairline-strong hover:text-ink cursor-pointer">Save</button>
                  </div>
                </form>
              </div>
            </div>

            <!-- Deliverables -->
            <div class="rounded-lg border border-hairline bg-sheet">
              <div class="border-b border-hairline px-5 py-3.5">
                <h2 class="text-sm font-medium text-ink">Deliverables</h2>
              </div>

              ${
                deliverables.length
                  ? `<ul class="divide-y divide-hairline">
                       ${deliverables
                         .map(
                           (d) => `<li class="ui-row flex items-center justify-between gap-3 px-5 py-3 hover:bg-paper/60">
                             <div class="min-w-0 flex-1">
                               <a href="${esc(d.url)}" ${d.is_sample ? `data-sample-link data-sample-label="${esc(d.label)}" data-sample-category="${esc(d.category)}"` : `target="_blank" rel="noopener noreferrer"`} class="block truncate text-sm font-medium text-ink hover:text-accent-ink">${esc(d.label)}</a>
                               <div class="mt-0.5 text-xs text-ink-muted">${esc(d.category)}</div>
                             </div>
                             <div class="flex shrink-0 items-center gap-1.5">
                               <button type="button" data-deliv-toggle="${d.id}" class="ui-control rounded-md px-2 py-0.5 text-xs font-medium cursor-pointer ${
                                 d.status === "final" ? "bg-moss-soft text-moss" : "bg-ochre-soft text-ochre"
                               }">${d.status === "final" ? "Final" : "Draft"}</button>
                               <button type="button" data-deliv-delete="${d.id}" title="Delete link" class="ui-control flex h-7 w-7 items-center justify-center rounded-md text-ink-muted hover:bg-brick-soft hover:text-brick cursor-pointer">
                                 <svg class="h-3.5 w-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M3 6h18M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2" /></svg>
                               </button>
                             </div>
                           </li>`
                         )
                         .join("")}
                     </ul>`
                  : `<p class="px-5 py-5 text-xs text-ink-muted">No deliverable links yet.</p>`
              }

              <form id="demo-add-deliverable-form" class="border-t border-hairline bg-paper/50 p-4 space-y-2.5">
                ${deliverableError ? `<div class="rounded-lg border border-brick/20 bg-brick-soft px-3 py-2 text-xs text-brick">${esc(deliverableError)}</div>` : ""}
                <input name="label" type="text" required placeholder="Link label (e.g. Figma design)" class="h-9 w-full rounded-lg border border-hairline bg-sheet px-3 text-xs text-ink placeholder:text-ink-muted focus:border-ink focus:outline-none" />
                <div class="flex gap-2">
                  <input name="url" type="url" required placeholder="https://..." class="h-9 min-w-0 flex-1 rounded-lg border border-hairline bg-sheet px-3 text-xs text-ink placeholder:text-ink-muted focus:border-ink focus:outline-none" />
                  <select name="status" class="ui-select appearance-none h-9 rounded-lg border border-hairline bg-sheet pl-3 text-xs text-ink focus:border-ink focus:outline-none">
                    <option value="draft">Draft</option>
                    <option value="final">Final</option>
                  </select>
                </div>
                <button type="submit" class="ui-control h-9 w-full rounded-lg bg-ink px-4 text-xs font-medium text-sheet hover:bg-ink/90 cursor-pointer">+ Add link</button>
              </form>
            </div>
          </div>
        </div>`;
    }

    function render() {
      const pid = currentProjectId();
      const project = pid ? state.projects.find((p) => p.id === pid) : null;
      const clientNavBtn = document.getElementById("demo-open-client-nav");
      if (clientNavBtn) {
        const targetProj = project || state.projects.find((p) => isLinkLive(p)) || state.projects[0];
        clientNavBtn.href = targetProj ? `./client.html?project=${targetProj.id}` : "./client.html";
      }
      if (project) {
        renderProject(project);
      } else {
        renderDashboard();
      }
    }

    // Event delegation across subheader + app root
    document.addEventListener("click", (e) => {
      const sampleLink = e.target.closest("[data-sample-link]");
      if (sampleLink) {
        e.preventDefault();
        openSampleFileModal(
          sampleLink.getAttribute("data-sample-label"),
          sampleLink.getAttribute("data-sample-category")
        );
        return;
      }

      const copyBtn = e.target.closest("[data-copy-text]");
      if (copyBtn) {
        copyText(copyBtn.getAttribute("data-copy-text"), copyBtn);
        return;
      }

      const openBtn = e.target.closest("[data-open-modal]");
      if (openBtn) {
        openModal(openBtn.getAttribute("data-open-modal"));
        return;
      }

      if (
        e.target.closest("[data-close-modal]") ||
        e.target.closest("[data-confirm-cancel]") ||
        (e.target.hasAttribute && e.target.hasAttribute("data-modal"))
      ) {
        document.querySelectorAll("[data-modal].is-open").forEach((m) => closeModal(m.id));
        confirmCallback = null;
        return;
      }

      if (e.target.closest("[data-confirm-accept]")) {
        const fn = confirmCallback;
        confirmCallback = null;
        closeModal("confirm-modal");
        if (fn) fn();
        return;
      }

      const tabBtn = e.target.closest("[data-tab]");
      if (tabBtn) {
        currentTab = tabBtn.getAttribute("data-tab");
        render();
        return;
      }

      if (e.target.closest("[data-clear-search]")) {
        searchQuery = "";
        if (searchDesktop) searchDesktop.value = "";
        if (searchMobile) searchMobile.value = "";
        render();
        return;
      }

      if (e.target.closest("[data-reset-demo]")) {
        state = resetState();
        searchQuery = "";
        if (searchDesktop) searchDesktop.value = "";
        if (searchMobile) searchMobile.value = "";
        undoMilestone = null;
        undoUpdate = null;
        magicFlash = "";
        render();
        showToast("Demo reset to sample data");
        return;
      }

      const pid = currentProjectId();
      const project = pid ? state.projects.find((p) => p.id === pid) : null;
      if (!project) return;

      const msStatusBtn = e.target.closest("[data-ms-status]");
      if (msStatusBtn) {
        const msId = Number(msStatusBtn.getAttribute("data-ms-id"));
        const nextSt = msStatusBtn.getAttribute("data-ms-status");
        const m = project.milestones.find((x) => x.id === msId);
        if (m) {
          m.status = nextSt;
          project.updated_at = nowIso();
          commit();
        }
        return;
      }

      const msMoveBtn = e.target.closest("[data-ms-move]");
      if (msMoveBtn) {
        const msId = Number(msMoveBtn.getAttribute("data-ms-id"));
        const dir = msMoveBtn.getAttribute("data-ms-move");
        const active = project.milestones.filter((x) => !x.deleted);
        const idx = active.findIndex((x) => x.id === msId);
        const swapIdx = dir === "up" ? idx - 1 : idx + 1;
        if (idx >= 0 && swapIdx >= 0 && swapIdx < active.length) {
          const a = project.milestones.indexOf(active[idx]);
          const b = project.milestones.indexOf(active[swapIdx]);
          [project.milestones[a], project.milestones[b]] = [project.milestones[b], project.milestones[a]];
          project.updated_at = nowIso();
          commit();
        }
        return;
      }

      const msDelBtn = e.target.closest("[data-ms-delete]");
      if (msDelBtn) {
        const msId = Number(msDelBtn.getAttribute("data-ms-delete"));
        const m = project.milestones.find((x) => x.id === msId);
        if (m) {
          askConfirm({
            title: "Delete this milestone?",
            message: `Remove "${m.title}" from the project roadmap?`,
            label: "Delete",
            tone: "danger",
            onAccept: () => {
              m.deleted = true;
              undoMilestone = { projectId: project.id, id: m.id, title: m.title };
              project.updated_at = nowIso();
              commit();
            },
          });
        }
        return;
      }

      const updDelBtn = e.target.closest("[data-upd-delete]");
      if (updDelBtn) {
        const uId = Number(updDelBtn.getAttribute("data-upd-delete"));
        const u = project.updates.find((x) => x.id === uId);
        if (u) {
          askConfirm({
            title: "Delete this update?",
            message: "This update will be removed from the client timeline.",
            label: "Delete",
            tone: "danger",
            onAccept: () => {
              u.deleted = true;
              undoUpdate = { projectId: project.id, id: u.id };
              project.updated_at = nowIso();
              commit();
            },
          });
        }
        return;
      }

      const delivTogBtn = e.target.closest("[data-deliv-toggle]");
      if (delivTogBtn) {
        const dId = Number(delivTogBtn.getAttribute("data-deliv-toggle"));
        const d = project.deliverables.find((x) => x.id === dId);
        if (d) {
          d.status = d.status === "draft" ? "final" : "draft";
          project.updated_at = nowIso();
          commit();
        }
        return;
      }

      const delivDelBtn = e.target.closest("[data-deliv-delete]");
      if (delivDelBtn) {
        const dId = Number(delivDelBtn.getAttribute("data-deliv-delete"));
        askConfirm({
          title: "Delete this deliverable link?",
          message: "Clients will no longer see this link on their status page.",
          label: "Delete",
          tone: "danger",
          onAccept: () => {
            project.deliverables = project.deliverables.filter((x) => x.id !== dId);
            project.updated_at = nowIso();
            commit();
          },
        });
        return;
      }

      const actionBtn = e.target.closest("[data-action]");
      if (!actionBtn) return;
      const act = actionBtn.getAttribute("data-action");
      if (act === "undo-milestone" && undoMilestone) {
        const m = project.milestones.find((x) => x.id === undoMilestone.id);
        if (m) m.deleted = false;
        undoMilestone = null;
        project.updated_at = nowIso();
        commit();
      } else if (act === "undo-update" && undoUpdate) {
        const u = project.updates.find((x) => x.id === undoUpdate.id);
        if (u) u.deleted = false;
        undoUpdate = null;
        project.updated_at = nowIso();
        commit();
      } else if (act === "rotate-token") {
        askConfirm({
          title: "Reset client link?",
          message: "Generates a new private link and immediately deactivates the previous one.",
          label: "Reset link",
          tone: "accent",
          onAccept: () => {
            project.public_token = randomToken();
            project.updated_at = nowIso();
            magicFlash = "New client link generated. Previous link is inactive";
            commit();
          },
        });
      } else if (act === "toggle-link") {
        project.link_active = !project.link_active;
        project.updated_at = nowIso();
        magicFlash = project.link_active ? "Client link re-enabled" : "Client link paused";
        commit();
      } else if (act === "toggle-archive") {
        if (project.archived) {
          project.archived = false;
          project.updated_at = nowIso();
          showToast("Project unarchived. Re-enable the client link when ready");
          commit();
        } else {
          askConfirm({
            title: "Archive this project?",
            message: "Its public client link will be disabled immediately.",
            label: "Archive",
            tone: "default",
            onAccept: () => {
              project.archived = true;
              project.link_active = false;
              project.updated_at = nowIso();
              showToast("Project archived. Client link is inactive", "neutral");
              commit();
            },
          });
        }
      } else if (act === "delete-project") {
        askConfirm({
          title: "Delete this project?",
          message: "Removes this sample project from your browser demo (use Reset demo anytime to restore).",
          label: "Delete",
          tone: "danger",
          onAccept: () => {
            state.projects = state.projects.filter((p) => p.id !== project.id);
            commit(false);
            navigate("#dashboard");
            showToast("Project deleted", "neutral");
          },
        });
      }
    });

    // Form submissions
    document.addEventListener("submit", (e) => {
      const form = e.target;
      if (form.id === "demo-new-project-form") {
        e.preventDefault();
        const fd = new FormData(form);
        const client_name = String(fd.get("client_name") || "").trim();
        const title = String(fd.get("title") || "").trim();
        if (!client_name || !title) return;
        const pid = nextId(state.projects);
        const ts = nowIso();
        const addSteps = fd.get("add_default_steps") === "true";
        const newProj = {
          id: pid,
          client_name,
          title,
          status: String(fd.get("status") || "in_progress"),
          est_delivery: String(fd.get("est_delivery") || "").trim(),
          summary: String(fd.get("summary") || "").trim(),
          public_token: randomToken(),
          link_active: true,
          link_expires_at: "",
          archived: false,
          updated_at: ts,
          milestones: addSteps
            ? STARTER_STEPS.map(([t, d, s], i) => ({ id: i + 1, title: t, description: d, status: s, deleted: false }))
            : [],
          updates: [],
          deliverables: [],
        };
        state.projects.unshift(newProj);
        form.reset();
        closeModal("new-project-modal");
        commit(false);
        navigate(`#project/${pid}`);
        showToast("Project created");
        return;
      }

      const pid = currentProjectId();
      const project = pid ? state.projects.find((p) => p.id === pid) : null;
      if (!project) return;

      if (form.id === "demo-add-milestone-form") {
        e.preventDefault();
        const fd = new FormData(form);
        const title = String(fd.get("title") || "").trim();
        if (!title) return;
        project.milestones.push({
          id: nextId(project.milestones),
          title,
          description: String(fd.get("description") || "").trim(),
          status: String(fd.get("status") || "pending"),
          deleted: false,
        });
        project.updated_at = nowIso();
        commit();
      } else if (form.id === "demo-add-update-form") {
        e.preventDefault();
        const fd = new FormData(form);
        const body = String(fd.get("body") || "").trim();
        if (!body) return;
        const ts = nowIso();
        project.updates.unshift({ id: nextId(project.updates), body, created_at: ts, deleted: false });
        project.updated_at = ts;
        commit();
        showToast("Update posted — live on client page");
      } else if (form.id === "demo-edit-project-form") {
        e.preventDefault();
        const fd = new FormData(form);
        project.client_name = String(fd.get("client_name") || "").trim() || project.client_name;
        project.title = String(fd.get("title") || "").trim() || project.title;
        project.status = String(fd.get("status") || project.status);
        project.est_delivery = String(fd.get("est_delivery") || "").trim();
        project.summary = String(fd.get("summary") || "").trim();
        project.updated_at = nowIso();
        commit();
        showToast("Changes saved");
      } else if (form.id === "demo-expiry-form") {
        e.preventDefault();
        const fd = new FormData(form);
        project.link_expires_at = String(fd.get("link_expires_at") || "").trim();
        project.updated_at = nowIso();
        magicFlash = project.link_expires_at ? `Expiry set to ${project.link_expires_at}` : "Link expiry cleared";
        commit();
      } else if (form.id === "demo-add-deliverable-form") {
        e.preventDefault();
        const fd = new FormData(form);
        const label = String(fd.get("label") || "").trim();
        const urlCheck = validateHttpUrl(String(fd.get("url") || ""));
        if (!label || urlCheck.error) {
          deliverableError = urlCheck.error || "Label is required.";
          render();
          return;
        }
        deliverableError = "";
        project.deliverables.unshift({
          id: nextId(project.deliverables),
          label,
          url: urlCheck.url,
          category: inferCategory(urlCheck.url),
          status: String(fd.get("status") || "draft"),
          is_sample: false,
        });
        project.updated_at = nowIso();
        commit();
      }
    });

    [searchDesktop, searchMobile].forEach((input) => {
      if (!input) return;
      input.addEventListener("input", () => {
        searchQuery = input.value;
        if (searchDesktop && input !== searchDesktop) searchDesktop.value = searchQuery;
        if (searchMobile && input !== searchMobile) searchMobile.value = searchQuery;
        if (currentProjectId() !== null) {
          window.history.replaceState({}, "", "#dashboard");
        }
        renderDashboard();
      });
    });

    window.addEventListener("hashchange", render);
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        document.querySelectorAll("[data-modal].is-open").forEach((m) => closeModal(m.id));
        confirmCallback = null;
      }
    });

    render();
  }

  document.addEventListener("DOMContentLoaded", () => {
    const page = document.body.getAttribute("data-demo-page");
    if (page === "client") initClientPage();
    if (page === "admin") initAdminPage();
  });
})();
