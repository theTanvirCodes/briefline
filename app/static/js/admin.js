(function () {
  document.addEventListener("htmx:configRequest", function (event) {
    var meta = document.querySelector('meta[name="csrf-token"]');
    if (meta && meta.content) {
      event.detail.headers["X-CSRF-Token"] = meta.content;
    }
  });

  // 1-click copy handler
  document.addEventListener("click", function (event) {
    var btn = event.target.closest("[data-copy-text], [data-copy-target]");
    if (!btn) return;

    var text = btn.getAttribute("data-copy-text");
    if (!text) {
      var targetSelector = btn.getAttribute("data-copy-target");
      var el = targetSelector ? document.querySelector(targetSelector) : null;
      if (el) {
        text = el.value !== undefined ? el.value : el.textContent;
      }
    }
    if (!text) return;

    var onCopied = function () {
      var original = btn.getAttribute("data-original-label") || btn.innerHTML;
      btn.setAttribute("data-original-label", original);
      btn.textContent = btn.getAttribute("data-copied-label") || "Copied";
      clearTimeout(btn._copyTimer);
      btn._copyTimer = setTimeout(function () {
        btn.innerHTML = original;
      }, 1800);
    };

    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(onCopied).catch(function () {
        fallbackCopy(text, onCopied);
      });
    } else {
      fallbackCopy(text, onCopied);
    }
  });

  function fallbackCopy(text, cb) {
    var area = document.createElement("textarea");
    area.value = text;
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    try {
      document.execCommand("copy");
      cb();
    } catch (_) {}
    document.body.removeChild(area);
  }

  // Smooth modal open/close via .is-open class
  function openModal(modal) {
    if (!modal) return;
    modal.classList.add("is-open");
    modal.setAttribute("aria-hidden", "false");
    var firstInput = modal.querySelector("input[type='text'], input:not([type='hidden'])");
    if (firstInput) {
      setTimeout(function () {
        firstInput.focus();
      }, 60);
    }
  }

  function closeModal(modal) {
    if (!modal) return;
    modal.classList.remove("is-open");
    modal.setAttribute("aria-hidden", "true");
  }

  document.addEventListener("click", function (event) {
    var opener = event.target.closest("[data-open-modal]");
    if (opener) {
      openModal(document.getElementById(opener.getAttribute("data-open-modal")));
      return;
    }
    var closer = event.target.closest("[data-close-modal]");
    if (closer) {
      closeModal(closer.closest("[data-modal]"));
      return;
    }
    if (event.target.hasAttribute("data-modal")) {
      if (event.target.id === "confirm-modal") {
        closeConfirmDialog();
      } else if (event.target.id === "setup-modal") {
        skipFirstSetup();
      } else {
        closeModal(event.target);
      }
    }
  });

  // Themed centered confirmation dialog
  var confirmCallback = null;

  function openConfirmDialog(opts) {
    var modal = document.getElementById("confirm-modal");
    if (!modal) {
      if (window.confirm(opts.message || opts.title || "Are you sure?")) {
        if (opts.onConfirm) opts.onConfirm();
      }
      return;
    }
    var titleEl = modal.querySelector("[data-confirm-title-el]");
    var msgEl = modal.querySelector("[data-confirm-message-el]");
    var okBtn = modal.querySelector("[data-confirm-accept]");

    titleEl.textContent = opts.title || "Confirm action";
    msgEl.textContent = opts.message || "";
    msgEl.classList.toggle("hidden", !opts.message);
    okBtn.textContent = opts.confirmLabel || "Confirm";

    okBtn.classList.remove("bg-brick", "hover:bg-brick/90", "bg-accent", "hover:bg-accent-hover", "bg-ink", "hover:bg-ink/90");
    if (opts.tone === "danger") {
      okBtn.classList.add("bg-brick", "hover:bg-brick/90");
    } else if (opts.tone === "accent") {
      okBtn.classList.add("bg-accent", "hover:bg-accent-hover");
    } else {
      okBtn.classList.add("bg-ink", "hover:bg-ink/90");
    }

    confirmCallback = opts.onConfirm || null;
    modal.classList.add("is-open");
    modal.setAttribute("aria-hidden", "false");
    setTimeout(function () {
      okBtn.focus();
    }, 60);
  }

  function closeConfirmDialog() {
    var modal = document.getElementById("confirm-modal");
    if (modal) closeModal(modal);
    confirmCallback = null;
  }

  document.addEventListener("click", function (event) {
    if (event.target.closest("[data-confirm-cancel]")) {
      closeConfirmDialog();
      return;
    }
    if (event.target.closest("[data-confirm-accept]")) {
      var fn = confirmCallback;
      closeConfirmDialog();
      if (fn) fn();
    }
  });

  document.addEventListener("htmx:confirm", function (event) {
    var trigger = event.detail.elt;
    var question = event.detail.question;
    if (!question) return;
    event.preventDefault();
    openConfirmDialog({
      title: trigger.getAttribute("data-confirm-title") || question,
      message: trigger.getAttribute("data-confirm-message") || "",
      confirmLabel: trigger.getAttribute("data-confirm-label") || "Confirm",
      tone: trigger.getAttribute("data-confirm-tone") || "danger",
      onConfirm: function () {
        event.detail.issueRequest(true);
      },
    });
  });

  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (!form || !form.hasAttribute("data-confirm-title")) return;
    if (form.dataset.confirmed === "true") {
      delete form.dataset.confirmed;
      return;
    }
    event.preventDefault();
    openConfirmDialog({
      title: form.getAttribute("data-confirm-title"),
      message: form.getAttribute("data-confirm-message") || "",
      confirmLabel: form.getAttribute("data-confirm-label") || "Confirm",
      tone: form.getAttribute("data-confirm-tone") || "danger",
      onConfirm: function () {
        form.dataset.confirmed = "true";
        form.submit();
      },
    });
  });

  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape") {
      if (isTourOpen()) {
        endTour(true);
        return;
      }
      closeConfirmDialog();
      document.querySelectorAll("[data-modal].is-open").forEach(function (m) {
        if (m.id === "setup-modal") {
          skipFirstSetup();
        } else {
          closeModal(m);
        }
      });
    }
  });

  // First-time workspace setup modal + Interactive spotlight walkthrough
  function getCsrfToken() {
    var meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.content : "";
  }

  function applyLiveContactSettings(contact, whatsapp) {
    if (typeof contact === "string") {
      var settingsContact = document.getElementById("settings-agency-contact");
      if (settingsContact) settingsContact.value = contact;
    }
    if (typeof whatsapp === "string") {
      var settingsWhatsapp = document.getElementById("settings-whatsapp");
      if (settingsWhatsapp) settingsWhatsapp.value = whatsapp;
    }
  }

  function getOnboardingState() {
    return document.getElementById("onboarding-state");
  }

  function currentTourScope() {
    var state = getOnboardingState();
    return state ? state.getAttribute("data-page") || "dashboard" : "dashboard";
  }

  function skipFirstSetup() {
    var modal = document.getElementById("setup-modal");
    if (!modal || !modal.classList.contains("is-open")) return;
    closeModal(modal);
    var body = new URLSearchParams({ skip: "true", csrf_token: getCsrfToken() });
    fetch("/admin/settings", {
      method: "POST",
      headers: {
        "Accept": "application/json",
        "X-CSRF-Token": getCsrfToken(),
      },
      body: body,
    }).catch(function () {});
    var state = getOnboardingState();
    if (state && state.getAttribute("data-tour-done") !== "1") {
      setTimeout(function () {
        startTour();
      }, 260);
    }
  }

  var setupForm = null;
  function wireFirstSetup() {
    setupForm = document.getElementById("first-setup-form");
    if (!setupForm) return;
    setupForm.addEventListener("submit", function (event) {
      event.preventDefault();
      var data = new URLSearchParams(new FormData(setupForm));
      fetch("/admin/settings", {
        method: "POST",
        headers: {
          "Accept": "application/json",
          "X-CSRF-Token": getCsrfToken(),
        },
        body: data,
      })
        .then(function (r) {
          return r.json();
        })
        .then(function (res) {
          if (res && res.ok) {
            applyLiveContactSettings(res.agency_contact, res.whatsapp_number);
          }
          closeModal(document.getElementById("setup-modal"));
          var state = getOnboardingState();
          if (state && state.getAttribute("data-tour-done") !== "1") {
            setTimeout(function () {
              startTour();
            }, 260);
          }
        })
        .catch(function () {
          setupForm.submit();
        });
    });
  }

  var TOUR_STEPS_BY_PAGE = {
    dashboard: [
      {
        selectors: ['[data-tour="new-project"]'],
        padX: 8,
        padY: 6,
        title: "Create a client project",
        body: "Add a project here to automatically generate a private, no-login status link you can share with your client.",
      },
      {
        selectors: ['[data-tour="search"]', '[data-tour="search-mobile"]'],
        padX: 8,
        padY: 6,
        title: "Search projects fast",
        body: "Filter projects by title or client name as your client list grows.",
      },
      {
        selectors: ['[data-tour="tabs"]'],
        padX: 16,
        padY: 4,
        title: "Active and archived views",
        body: "Switch between current work and archived projects. Archiving a project immediately disables its client link.",
      },
      {
        selectors: ['[data-tour="project-actions"]'],
        padX: 10,
        padY: 8,
        title: "Share or manage",
        body: "Copy the client status link for WhatsApp or email, or click Manage to update milestones, notes, and deliverables.",
      },
      {
        selectors: ['[data-tour="settings"]'],
        padX: 8,
        padY: 6,
        title: "Workspace settings",
        body: "Update your contact email, optional WhatsApp number, or replay this walkthrough anytime.",
      },
    ],
    project: [
      {
        selectors: ['[data-tour="milestones"]'],
        padX: 8,
        padY: 8,
        placement: "right",
        title: "Milestones and progress",
        body: "Add steps, reorder them, or switch between Pending, Active, and Done. Your client sees the progress bar update live.",
      },
      {
        selectors: ['[data-tour="client-link"]'],
        padX: 8,
        padY: 8,
        placement: "left",
        title: "Client link and message",
        body: "Copy the private status link or pre-filled update message for WhatsApp and email. Pause, expire, or reset the link anytime.",
      },
      {
        selectors: ['[data-tour="updates"]'],
        padX: 8,
        padY: 8,
        placement: "right",
        title: "Progress updates",
        body: "Post short status notes here. They appear right near the top of the client page so clients always know what happened last.",
      },
      {
        selectors: ['[data-tour="deliverables"]'],
        padX: 8,
        padY: 8,
        placement: "left",
        title: "Deliverables and links",
        body: "Attach Figma, Google Drive, GitHub, Loom, or staging links and mark each item as Draft or Final.",
      },
      {
        selectors: ['[data-tour="project-details"]'],
        padX: 8,
        padY: 8,
        placement: "right",
        title: "Project details",
        body: "Edit the client name, status badge, target delivery date, or client-facing summary anytime from here.",
      },
    ],
  };

  var activeTourSteps = [];
  var currentTourIdx = 0;

  function isVisibleElement(el) {
    if (!el) return false;
    var rect = el.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
  }

  function resolveStepTarget(step) {
    for (var i = 0; i < step.selectors.length; i++) {
      var el = document.querySelector(step.selectors[i]);
      if (isVisibleElement(el)) return el;
    }
    return null;
  }

  function isTourOpen() {
    var layer = document.getElementById("tour-layer");
    return !!(layer && layer.classList.contains("is-open"));
  }

  function positionTourStep() {
    if (!isTourOpen() || !activeTourSteps.length) return;
    var step = activeTourSteps[currentTourIdx];
    var target = resolveStepTarget(step);
    if (!target) return;

    var rect = target.getBoundingClientRect();
    var padX = step.padX !== undefined ? step.padX : 8;
    var padY = step.padY !== undefined ? step.padY : 6;
    var spot = document.getElementById("tour-spotlight");
    var pop = document.getElementById("tour-popover");

    var spotTop = Math.max(4, rect.top - padY);
    var spotLeft = Math.max(4, rect.left - padX);
    var spotWidth = Math.min(rect.width + padX * 2, window.innerWidth - spotLeft - 4);
    var spotHeight = Math.min(rect.height + padY * 2, window.innerHeight - spotTop - 4);

    spot.style.top = spotTop + "px";
    spot.style.left = spotLeft + "px";
    spot.style.width = spotWidth + "px";
    spot.style.height = spotHeight + "px";

    var popWidth = Math.min(320, window.innerWidth - 24);
    var popHeight = pop.offsetHeight || 176;
    var gap = 14;
    var top;
    var left;

    var placedSide = false;
    if (step.placement === "right" || step.placement === "left") {
      var spaceRight = window.innerWidth - (spotLeft + spotWidth) - 12;
      var spaceLeft = spotLeft - 12;
      var side = null;

      if (step.placement === "right" && spaceRight >= popWidth + gap) {
        side = "right";
      } else if (step.placement === "left" && spaceLeft >= popWidth + gap) {
        side = "left";
      } else if (spaceRight >= popWidth + gap) {
        side = "right";
      } else if (spaceLeft >= popWidth + gap) {
        side = "left";
      }

      if (side) {
        left = side === "right" ? spotLeft + spotWidth + gap : spotLeft - popWidth - gap;
        var visTop = Math.max(16, spotTop);
        var visBottom = Math.min(window.innerHeight - 16, spotTop + spotHeight);
        top = (visTop + visBottom) / 2 - popHeight / 2;
        top = Math.max(16, Math.min(top, window.innerHeight - popHeight - 16));
        placedSide = true;
      }
    }

    if (!placedSide) {
      top = spotTop + spotHeight + 12;
      if (top + popHeight > window.innerHeight - 12) {
        top = spotTop - popHeight - 12;
      }
      if (top < 12) {
        top = Math.max(12, window.innerHeight - popHeight - 16);
      }
      left = spotLeft + spotWidth / 2 - popWidth / 2;
      left = Math.max(12, Math.min(left, window.innerWidth - popWidth - 12));
    }

    pop.style.top = top + "px";
    pop.style.left = left + "px";
  }

  function renderTourStep() {
    var step = activeTourSteps[currentTourIdx];
    if (!step) return;
    var target = resolveStepTarget(step);
    if (target) {
      target.scrollIntoView({ behavior: "smooth", block: "center" });
    }
    document.getElementById("tour-step-count").textContent =
      "Step " + (currentTourIdx + 1) + " of " + activeTourSteps.length;
    document.getElementById("tour-title").textContent = step.title;
    document.getElementById("tour-body").textContent = step.body;

    var prevBtn = document.querySelector("[data-tour-prev]");
    var nextBtn = document.querySelector("[data-tour-next]");
    if (prevBtn) prevBtn.classList.toggle("invisible", currentTourIdx === 0);
    if (nextBtn) {
      nextBtn.textContent = currentTourIdx === activeTourSteps.length - 1 ? "Done" : "Next";
    }
    positionTourStep();
    setTimeout(positionTourStep, 260);
  }

  function startTour() {
    var layer = document.getElementById("tour-layer");
    if (!layer) return;
    var scope = currentTourScope();
    var stepList = TOUR_STEPS_BY_PAGE[scope] || TOUR_STEPS_BY_PAGE.dashboard;
    activeTourSteps = stepList.filter(function (s) {
      return !!resolveStepTarget(s);
    });
    if (!activeTourSteps.length) return;
    currentTourIdx = 0;
    layer.classList.add("is-open");
    layer.setAttribute("aria-hidden", "false");
    renderTourStep();
  }

  function endTour(persist) {
    var layer = document.getElementById("tour-layer");
    if (layer) {
      layer.classList.remove("is-open");
      layer.setAttribute("aria-hidden", "true");
    }
    if (persist) {
      var scope = currentTourScope();
      var state = getOnboardingState();
      if (state) state.setAttribute("data-tour-done", "1");
      fetch("/admin/tour/complete", {
        method: "POST",
        headers: { "X-CSRF-Token": getCsrfToken() },
        body: new URLSearchParams({ scope: scope, csrf_token: getCsrfToken() }),
      }).catch(function () {});
    }
  }

  document.addEventListener("click", function (event) {
    if (event.target.closest("[data-skip-setup]")) {
      skipFirstSetup();
      return;
    }
    if (event.target.closest("[data-start-tour]")) {
      closeModal(document.getElementById("settings-modal"));
      setTimeout(function () {
        startTour();
      }, 220);
      return;
    }
    if (event.target.closest("[data-tour-skip]")) {
      endTour(true);
      return;
    }
    if (event.target.closest("[data-tour-prev]")) {
      if (currentTourIdx > 0) {
        currentTourIdx--;
        renderTourStep();
      }
      return;
    }
    if (event.target.closest("[data-tour-next]")) {
      if (currentTourIdx < activeTourSteps.length - 1) {
        currentTourIdx++;
        renderTourStep();
      } else {
        endTour(true);
      }
    }
  });

  window.addEventListener("resize", positionTourStep);
  window.addEventListener("scroll", positionTourStep, { passive: true });

  // Smooth auto-dismiss for banners & undo notices
  function scheduleAutoDismiss(root) {
    var scope = root && root.querySelectorAll ? root : document;
    var nodes = [];
    if (root && root.hasAttribute && root.hasAttribute("data-auto-dismiss")) {
      nodes.push(root);
    }
    scope.querySelectorAll("[data-auto-dismiss]").forEach(function (el) {
      nodes.push(el);
    });
    nodes.forEach(function (el) {
      if (el.dataset.dismissScheduled) return;
      el.dataset.dismissScheduled = "1";
      var ms = parseInt(el.getAttribute("data-auto-dismiss"), 10) || 4500;
      setTimeout(function () {
        if (!el.isConnected) return;
        el.classList.add("is-leaving");
        setTimeout(function () {
          if (el.isConnected) el.remove();
        }, 230);
      }, ms);
    });
  }

  function wireAccountForm() {
    var form = document.getElementById("account-settings-form");
    var feedback = document.getElementById("account-feedback");
    if (!form || !feedback) return;

    function showFeedback(text, isError) {
      feedback.textContent = text;
      feedback.classList.remove(
        "hidden",
        "border",
        "border-brick/20",
        "bg-brick-soft",
        "text-brick",
        "border-moss/20",
        "bg-moss-soft",
        "text-moss"
      );
      if (isError) {
        feedback.classList.add("border", "border-brick/20", "bg-brick-soft", "text-brick");
      } else {
        feedback.classList.add("border", "border-moss/20", "bg-moss-soft", "text-moss");
      }
    }

    form.addEventListener("submit", function (event) {
      event.preventDefault();
      var data = new URLSearchParams(new FormData(form));
      fetch("/admin/account", {
        method: "POST",
        headers: {
          "Accept": "application/json",
          "X-CSRF-Token": getCsrfToken(),
        },
        body: data,
      })
        .then(function (r) {
          return r.json().then(function (body) {
            return { ok: r.ok, body: body };
          });
        })
        .then(function (res) {
          if (!res.ok || !res.body || !res.body.ok) {
            showFeedback(
              (res.body && res.body.error) || "Could not update account.",
              true
            );
            return;
          }
          showFeedback("Account credentials updated.", false);
          var userInput = document.getElementById("account-username");
          if (userInput && res.body.username) userInput.value = res.body.username;
          ["account-current-password", "account-new-password", "account-confirm-password"].forEach(function (id) {
            var el = document.getElementById(id);
            if (el) el.value = "";
          });
        })
        .catch(function () {
          showFeedback("Could not update account. Please try again.", true);
        });
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    scheduleAutoDismiss(document);
    wireFirstSetup();
    wireAccountForm();
    var state = getOnboardingState();
    if (
      state &&
      state.getAttribute("data-setup-done") === "1" &&
      state.getAttribute("data-tour-done") !== "1"
    ) {
      setTimeout(startTour, 320);
    }
  });

  document.addEventListener("htmx:afterSwap", function (event) {
    scheduleAutoDismiss(event.detail.target || document);
  });

  document.addEventListener("htmx:oobAfterSwap", function (event) {
    scheduleAutoDismiss(event.detail.target || document);
  });
})();
