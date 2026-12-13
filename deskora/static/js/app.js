// DESKORA Support System - Enhanced Frontend Interactions (mohamad-afifi)

(function initThemeEarly() {
  const saved = localStorage.getItem("deskora-theme");
  if (saved === "dark" || saved === "light") {
    document.documentElement.setAttribute("data-theme", saved);
  }
})();

document.addEventListener("DOMContentLoaded", () => {
  // Toast helper
  let toastTimer = null;
  function showToast(message) {
    let toast = document.getElementById("deskora-toast");
    if (!toast) {
      toast = document.createElement("div");
      toast.id = "deskora-toast";
      toast.className = "toast";
      document.body.appendChild(toast);
    }
    toast.textContent = message;
    toast.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toast.classList.remove("show"), 2200);
  }

  // Light / Dark theme toggle
  const themeBtn = document.getElementById("theme-toggle-btn");
  function syncThemeButton() {
    if (!themeBtn) return;
    const isDark = document.documentElement.getAttribute("data-theme") === "dark";
    themeBtn.textContent = isDark ? "☀" : "☾";
    themeBtn.title = isDark ? "Switch to Light Mode" : "Switch to Dark Mode";
    themeBtn.setAttribute("aria-label", themeBtn.title);
  }
  syncThemeButton();

  if (themeBtn) {
    themeBtn.addEventListener("click", () => {
      const current = document.documentElement.getAttribute("data-theme");
      const next = current === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      localStorage.setItem("deskora-theme", next);
      syncThemeButton();
      showToast(next === "dark" ? "Dark mode enabled" : "Light mode enabled");
    });
  }

  // Dismissible flash banners
  document.querySelectorAll(".alert-close").forEach((btn) => {
    btn.addEventListener("click", () => {
      const alert = btn.closest(".alert");
      if (alert) alert.remove();
    });
  });

  // Interactive FAQ accordions
  document.querySelectorAll(".faq-question").forEach((button) => {
    button.addEventListener("click", () => {
      const item = button.closest(".faq-item");
      if (!item) return;
      const isCollapsed = item.classList.toggle("collapsed");
      const icon = button.querySelector(".faq-toggle");
      if (icon) icon.textContent = isCollapsed ? "+" : "−";
      button.setAttribute("aria-expanded", String(!isCollapsed));
    });
  });

  // Click-to-copy reference codes (ORD-xxxx / TCK-xxxx)
  document.querySelectorAll(".code-pill").forEach((pill) => {
    pill.title = "Click to copy reference code";
    pill.addEventListener("click", (e) => {
      // Allow links wrapping a code-pill to still navigate unless Alt-clicked;
      // copy directly when not inside an anchor
      if (pill.closest("a")) return;
      const code = pill.textContent.trim();
      if (navigator.clipboard && code) {
        navigator.clipboard.writeText(code).then(() => {
          showToast(`Copied ${code}`);
        });
      }
    });
  });

  // Demo quick-fill buttons on Login page (with keyboard-accessible selected state)
  const demoButtons = document.querySelectorAll("[data-demo-email]");
  const demoStatus = document.getElementById("demo-status");
  const emailInput = document.getElementById("login-email");
  const passwordInput = document.getElementById("login-password");
  const emailError = document.getElementById("email-error");
  const passwordError = document.getElementById("password-error");

  function clearFieldError(input, errEl) {
    if (input) {
      input.removeAttribute("aria-invalid");
      input.removeAttribute("aria-describedby");
    }
    if (errEl) {
      errEl.textContent = "";
      errEl.hidden = true;
    }
  }

  demoButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      if (emailInput && passwordInput) {
        emailInput.value = btn.dataset.demoEmail || "";
        passwordInput.value = btn.dataset.demoPassword || "";
        clearFieldError(emailInput, emailError);
        clearFieldError(passwordInput, passwordError);

        demoButtons.forEach((other) => {
          const selected = other === btn;
          other.classList.toggle("is-selected", selected);
          other.setAttribute("aria-pressed", String(selected));
        });

        const label = btn.dataset.demoLabel || btn.textContent.trim();
        if (demoStatus) {
          demoStatus.textContent = `${label} details filled. Select Continue to sign in.`;
        } else {
          showToast("Demo credentials filled");
        }
        emailInput.focus();
      }
    });
  });

  // Clear selected demo state & inline errors when user types manually
  [emailInput, passwordInput].forEach((input) => {
    if (!input) return;
    input.addEventListener("input", () => {
      clearFieldError(input, input === emailInput ? emailError : passwordError);
      demoButtons.forEach((btn) => {
        btn.classList.remove("is-selected");
        btn.setAttribute("aria-pressed", "false");
      });
    });
  });

  // Accessible inline validation + loading state on login form submission
  const loginForm = document.getElementById("login-form");
  const loginSubmitBtn = document.getElementById("login-submit-btn");
  if (loginForm && emailInput && passwordInput) {
    loginForm.addEventListener("submit", (event) => {
      let hasError = false;
      const emailVal = emailInput.value.trim();
      const passVal = passwordInput.value;

      if (!emailVal || !emailVal.includes("@")) {
        if (emailError) {
          emailError.textContent = "Please enter a valid email address.";
          emailError.hidden = false;
        }
        emailInput.setAttribute("aria-invalid", "true");
        emailInput.setAttribute("aria-describedby", "email-error");
        hasError = true;
      }

      if (!passVal) {
        if (passwordError) {
          passwordError.textContent = "Please enter your password.";
          passwordError.hidden = false;
        }
        passwordInput.setAttribute("aria-invalid", "true");
        passwordInput.setAttribute("aria-describedby", "password-error");
        hasError = true;
      }

      if (hasError) {
        event.preventDefault();
        if (emailInput.getAttribute("aria-invalid") === "true") {
          emailInput.focus();
        } else {
          passwordInput.focus();
        }
        return;
      }

      if (loginSubmitBtn) {
        loginSubmitBtn.disabled = true;
        loginSubmitBtn.textContent = "Signing in...";
      }
    });
  }

  // Internal notes: inline edit toggle
  document.querySelectorAll("[data-edit-note]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const noteId = btn.dataset.editNote;
      const form = document.querySelector(`[data-edit-form="${noteId}"]`);
      const display = document.querySelector(`[data-note-display="${noteId}"]`);
      if (!form || !display) return;
      form.hidden = false;
      display.hidden = true;
      btn.hidden = true;
      const textarea = form.querySelector("textarea");
      if (textarea) textarea.focus();
    });
  });

  document.querySelectorAll("[data-cancel-edit]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const noteId = btn.dataset.cancelEdit;
      const form = document.querySelector(`[data-edit-form="${noteId}"]`);
      const display = document.querySelector(`[data-note-display="${noteId}"]`);
      const editBtn = document.querySelector(`[data-edit-note="${noteId}"]`);
      if (!form || !display) return;
      form.hidden = true;
      display.hidden = false;
      if (editBtn) editBtn.hidden = false;
      const err = form.querySelector(".field-error");
      if (err) err.hidden = true;
    });
  });

  // Internal notes: empty-note validation
  document.querySelectorAll("form[data-note-form]").forEach((form) => {
    form.addEventListener("submit", (event) => {
      const textarea = form.querySelector("textarea[name='body']");
      const errorBox = form.querySelector(".field-error");
      if (!textarea) return;
      if (!textarea.value.trim()) {
        event.preventDefault();
        if (errorBox) errorBox.hidden = false;
        textarea.focus();
      } else if (errorBox) {
        errorBox.hidden = true;
      }
    });
  });

  // Confirmation prompt before destructive actions
  document.querySelectorAll("form[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (event) => {
      const msg = form.dataset.confirm || "Are you sure?";
      if (!window.confirm(msg)) {
        event.preventDefault();
      }
    });
  });

  // Landing page interactive workspace preview tabs
  const previewTabs = document.querySelectorAll("[data-preview-tab]");
  const previewPanels = document.querySelectorAll("[data-preview-panel]");
  previewTabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      const target = tab.dataset.previewTab;
      previewTabs.forEach((item) => {
        const active = item === tab;
        item.classList.toggle("active", active);
        item.setAttribute("aria-selected", String(active));
      });
      previewPanels.forEach((panel) => {
        panel.classList.toggle("active", panel.dataset.previewPanel === target);
      });
    });
  });

  // Landing page quick-track sample code chips
  document.querySelectorAll("[data-sample-code]").forEach((chip) => {
    chip.addEventListener("click", () => {
      const input = document.getElementById("hero-track-code");
      if (!input) return;
      input.value = chip.dataset.sampleCode || "";
      input.focus();
    });
  });

  // Unified Inbox: show loading state and auto-submit filter dropdowns
  const filterForm = document.querySelector("[data-inbox-filters]");
  const resultsCard = document.querySelector("[data-inbox-results]");
  if (filterForm && resultsCard) {
    const showLoading = () => resultsCard.classList.add("is-loading");
    filterForm.addEventListener("submit", showLoading);
    filterForm.querySelectorAll("select").forEach((select) => {
      select.addEventListener("change", () => {
        showLoading();
        filterForm.submit();
      });
    });
  }

  // AI Sentiment Analysis widget (calls Deskora backend API only)
  const SENTIMENT_CLASS_MAP = {
    Angry: "badge-sentiment-angry",
    Neutral: "badge-sentiment-neutral",
    Happy: "badge-sentiment-happy",
  };

  function applySentimentBadge(el, sentiment) {
    if (!el || !SENTIMENT_CLASS_MAP[sentiment]) return;
    el.className = `badge ${SENTIMENT_CLASS_MAP[sentiment]}`;
    el.textContent = sentiment;
    el.hidden = false;
  }

  document.querySelectorAll("[data-sentiment-widget]").forEach((widget) => {
    const triggerBtn = widget.querySelector("[data-sentiment-trigger]");
    const badgeEl = widget.querySelector("[data-sentiment-badge]");
    const emptyEl = widget.querySelector("[data-sentiment-empty]");
    const metaEl = widget.querySelector("[data-sentiment-meta]");
    const loadingEl = widget.querySelector("[data-sentiment-loading]");
    const errorEl = widget.querySelector("[data-sentiment-error]");
    const ticketId = Number(widget.dataset.ticketId || "0");
    const analyzeUrl = widget.dataset.analyzeUrl || "/api/sentiment/analyze";
    const headerBadge = ticketId
      ? document.querySelector(`[data-sentiment-header-badge="${ticketId}"]`)
      : null;

    if (!triggerBtn || !ticketId) return;

    triggerBtn.addEventListener("click", async () => {
      const hasExisting = widget.dataset.hasSentiment === "true";

      if (errorEl) {
        errorEl.textContent = "";
        errorEl.hidden = true;
      }
      triggerBtn.disabled = true;
      if (loadingEl) loadingEl.hidden = false;

      try {
        const response = await fetch(analyzeUrl, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Accept: "application/json",
          },
          credentials: "same-origin",
          body: JSON.stringify({
            ticket_id: ticketId,
            force: hasExisting,
          }),
        });

        let payload = {};
        try {
          payload = await response.json();
        } catch {
          payload = {};
        }

        if (!response.ok || !SENTIMENT_CLASS_MAP[payload.sentiment]) {
          const message =
            payload.error ||
            "Unable to analyze sentiment right now. Please try again.";
          if (errorEl) {
            errorEl.textContent = message;
            errorEl.hidden = false;
          }
          return;
        }

        applySentimentBadge(badgeEl, payload.sentiment);
        applySentimentBadge(headerBadge, payload.sentiment);
        if (emptyEl) emptyEl.hidden = true;

        widget.dataset.hasSentiment = "true";
        triggerBtn.textContent = "Re-analyze";

        if (metaEl) {
          const ts = payload.analyzed_at ? `Updated ${payload.analyzed_at}` : "Analyzed just now";
          metaEl.textContent = payload.cached ? `${ts} (saved)` : ts;
          metaEl.hidden = false;
        }
      } catch {
        if (errorEl) {
          errorEl.textContent =
            "Network error while reaching Deskora. Please check your connection and try again.";
          errorEl.hidden = false;
        }
      } finally {
        if (loadingEl) loadingEl.hidden = true;
        triggerBtn.disabled = false;
      }
    });
  });

  // AI Auto-Category widget (calls Deskora backend API only)
  const AUTOCATEGORY_CLASS_MAP = {
    Billing: "badge-autocategory-billing",
    Delivery: "badge-autocategory-delivery",
    Technical: "badge-autocategory-technical",
    Account: "badge-autocategory-account",
    General: "badge-autocategory-general",
  };

  function applyAutoCategoryBadge(el, category, reason) {
    if (!el || !AUTOCATEGORY_CLASS_MAP[category]) return;
    el.className = `badge ${AUTOCATEGORY_CLASS_MAP[category]}`;
    el.textContent = category;
    el.title = reason || "";
    el.hidden = false;
  }

  document.querySelectorAll("[data-autocategory-widget]").forEach((widget) => {
    const triggerBtn = widget.querySelector("[data-autocategory-trigger]");
    const badgeEl = widget.querySelector("[data-autocategory-badge]");
    const reasonEl = widget.querySelector("[data-autocategory-reason]");
    const emptyEl = widget.querySelector("[data-autocategory-empty]");
    const metaEl = widget.querySelector("[data-autocategory-meta]");
    const loadingEl = widget.querySelector("[data-autocategory-loading]");
    const errorEl = widget.querySelector("[data-autocategory-error]");
    const ticketId = Number(widget.dataset.ticketId || "0");
    const analyzeUrl = widget.dataset.analyzeUrl || "/api/autocategory/analyze";
    const headerBadge = ticketId
      ? document.querySelector(`[data-autocategory-header-badge="${ticketId}"]`)
      : null;

    if (!triggerBtn || !ticketId) return;

    triggerBtn.addEventListener("click", async () => {
      const hasExisting = widget.dataset.hasAutocategory === "true";

      if (errorEl) {
        errorEl.textContent = "";
        errorEl.hidden = true;
      }
      triggerBtn.disabled = true;
      if (loadingEl) loadingEl.hidden = false;

      try {
        const response = await fetch(analyzeUrl, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Accept: "application/json",
          },
          credentials: "same-origin",
          body: JSON.stringify({
            ticket_id: ticketId,
            force: hasExisting,
          }),
        });

        let payload = {};
        try {
          payload = await response.json();
        } catch {
          payload = {};
        }

        if (!response.ok || !AUTOCATEGORY_CLASS_MAP[payload.category] || !payload.reason) {
          const message =
            payload.error ||
            "Unable to categorize ticket right now. Please try again.";
          if (errorEl) {
            errorEl.textContent = message;
            errorEl.hidden = false;
          }
          return;
        }

        applyAutoCategoryBadge(badgeEl, payload.category, payload.reason);
        applyAutoCategoryBadge(headerBadge, payload.category, payload.reason);
        if (reasonEl) {
          reasonEl.textContent = payload.reason;
          reasonEl.hidden = false;
        }
        if (emptyEl) emptyEl.hidden = true;

        widget.dataset.hasAutocategory = "true";
        triggerBtn.textContent = "Re-categorize";

        if (metaEl) {
          const ts = payload.analyzed_at ? `Updated ${payload.analyzed_at}` : "Categorized just now";
          metaEl.textContent = payload.cached ? `${ts} (saved)` : ts;
          metaEl.hidden = false;
        }
      } catch {
        if (errorEl) {
          errorEl.textContent =
            "Network error while reaching Deskora. Please check your connection and try again.";
          errorEl.hidden = false;
        }
      } finally {
        if (loadingEl) loadingEl.hidden = true;
        triggerBtn.disabled = false;
      }
    });
  });

  // AI Translation widgets (backend-only Gemini API; never auto-sends customer replies)
  const RTL_LANGUAGES = new Set(["arabic", "hebrew", "persian", "farsi", "urdu"]);

  function applyTextDirection(el, languageName) {
    if (!el) return;
    const normalized = String(languageName || "").trim().toLowerCase();
    el.setAttribute("dir", RTL_LANGUAGES.has(normalized) ? "rtl" : "auto");
  }

  // 1) Translate Customer Ticket into Agent's language
  document.querySelectorAll("[data-ticket-translate-widget]").forEach((widget) => {
    const triggerBtn = widget.querySelector("[data-ticket-translate-trigger]");
    const langSelect = widget.querySelector("[data-ticket-translate-lang]");
    const langBadge = widget.querySelector("[data-ticket-lang-badge]");
    const hintEl = widget.querySelector("[data-ticket-translate-hint]");
    const loadingEl = widget.querySelector("[data-ticket-translate-loading]");
    const resultBox = widget.querySelector("[data-ticket-translate-result]");
    const headingEl = widget.querySelector("[data-ticket-translate-heading]");
    const subjectEl = widget.querySelector("[data-ticket-translate-subject]");
    const bodyEl = widget.querySelector("[data-ticket-translate-body]");
    const hideBtn = widget.querySelector("[data-ticket-translate-hide]");
    const errorEl = widget.querySelector("[data-ticket-translate-error]");
    const ticketId = Number(widget.dataset.ticketId || "0");
    const translateUrl = widget.dataset.translateUrl || "/api/translate";

    if (!triggerBtn || !ticketId) return;

    if (hideBtn && resultBox) {
      hideBtn.addEventListener("click", () => {
        resultBox.hidden = true;
      });
    }

    triggerBtn.addEventListener("click", async () => {
      const targetLanguage = langSelect ? langSelect.value : "English";

      if (errorEl) {
        errorEl.textContent = "";
        errorEl.hidden = true;
      }
      triggerBtn.disabled = true;
      if (langSelect) langSelect.disabled = true;
      if (loadingEl) loadingEl.hidden = false;

      try {
        const response = await fetch(translateUrl, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Accept: "application/json",
          },
          credentials: "same-origin",
          body: JSON.stringify({
            ticket_id: ticketId,
            mode: "customer_message",
            target_language: targetLanguage,
          }),
        });

        let payload = {};
        try {
          payload = await response.json();
        } catch {
          payload = {};
        }

        if (!response.ok || !payload.translated_description) {
          const message =
            payload.error ||
            "Unable to translate customer message right now. Please try again.";
          if (errorEl) {
            errorEl.textContent = message;
            errorEl.hidden = false;
          }
          return;
        }

        if (langBadge && payload.source_language) {
          langBadge.textContent = `Customer language: ${payload.source_language}`;
          langBadge.hidden = false;
        }
        if (hintEl) hintEl.hidden = true;

        if (headingEl) {
          headingEl.textContent = payload.already_in_target_language
            ? `Already in ${payload.target_language}`
            : `Translated from ${payload.source_language} to ${payload.target_language}`;
        }
        if (subjectEl) {
          subjectEl.textContent = payload.translated_subject || "";
          applyTextDirection(subjectEl, payload.target_language);
        }
        if (bodyEl) {
          bodyEl.textContent = payload.translated_description || "";
          applyTextDirection(bodyEl, payload.target_language);
        }
        if (resultBox) resultBox.hidden = false;
      } catch {
        if (errorEl) {
          errorEl.textContent =
            "Network error while reaching Deskora. Please check your connection and try again.";
          errorEl.hidden = false;
        }
      } finally {
        if (loadingEl) loadingEl.hidden = true;
        triggerBtn.disabled = false;
        if (langSelect) langSelect.disabled = false;
      }
    });
  });

  // 2) Translate Agent's Reply into Customer's language (human still presses Send)
  document.querySelectorAll("[data-reply-translate-widget]").forEach((widget) => {
    const triggerBtn = widget.querySelector("[data-reply-translate-trigger]");
    const restoreBtn = widget.querySelector("[data-reply-translate-restore]");
    const langSelect = widget.querySelector("[data-reply-translate-lang]");
    const langBadge = widget.querySelector("[data-reply-lang-badge]");
    const loadingEl = widget.querySelector("[data-reply-translate-loading]");
    const statusEl = widget.querySelector("[data-reply-translate-status]");
    const errorEl = widget.querySelector("[data-reply-translate-error]");
    const replyTextarea = document.getElementById("reply-body");
    const ticketId = Number(widget.dataset.ticketId || "0");
    const translateUrl = widget.dataset.translateUrl || "/api/translate";

    if (!triggerBtn || !replyTextarea || !ticketId) return;

    let originalDraft = null;

    if (restoreBtn) {
      restoreBtn.addEventListener("click", () => {
        if (originalDraft === null) return;
        replyTextarea.value = originalDraft;
        replyTextarea.setAttribute("dir", "auto");
        originalDraft = null;
        restoreBtn.hidden = true;
        if (statusEl) {
          statusEl.textContent = "Original reply restored.";
          statusEl.hidden = false;
        }
        replyTextarea.focus();
      });
    }

    triggerBtn.addEventListener("click", async () => {
      const currentReply = replyTextarea.value.trim();

      if (errorEl) {
        errorEl.textContent = "";
        errorEl.hidden = true;
      }
      if (statusEl) {
        statusEl.textContent = "";
        statusEl.hidden = true;
      }

      if (!currentReply) {
        if (errorEl) {
          errorEl.textContent = "Write a reply first before translating.";
          errorEl.hidden = false;
        }
        replyTextarea.focus();
        return;
      }

      const targetLanguage = langSelect ? langSelect.value : "auto";
      const draftBeforeTranslate = replyTextarea.value;

      triggerBtn.disabled = true;
      if (langSelect) langSelect.disabled = true;
      if (loadingEl) loadingEl.hidden = false;

      try {
        const response = await fetch(translateUrl, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Accept: "application/json",
          },
          credentials: "same-origin",
          body: JSON.stringify({
            ticket_id: ticketId,
            mode: "reply",
            reply_text: currentReply,
            target_language: targetLanguage,
          }),
        });

        let payload = {};
        try {
          payload = await response.json();
        } catch {
          payload = {};
        }

        if (!response.ok || !payload.translated_text) {
          const message =
            payload.error ||
            "Unable to translate your reply right now. Your text was kept—please try again or send manually.";
          if (errorEl) {
            errorEl.textContent = message;
            errorEl.hidden = false;
          }
          return;
        }

        if (originalDraft === null) {
          originalDraft = draftBeforeTranslate;
        }
        replyTextarea.value = payload.translated_text;
        applyTextDirection(replyTextarea, payload.target_language);

        if (langBadge && payload.customer_language) {
          langBadge.textContent = `Customer: ${payload.customer_language}`;
          langBadge.hidden = false;
        }
        if (restoreBtn) restoreBtn.hidden = false;

        if (statusEl) {
          if (payload.already_in_target_language) {
            statusEl.textContent = `Your reply is already in ${payload.target_language}. Review it above, then click Send Public Reply.`;
          } else {
            const sourceNote =
              targetLanguage === "auto"
                ? ` (detected from customer's ticket)`
                : "";
            statusEl.textContent = `Translated to ${payload.target_language}${sourceNote}. Review or edit above, then click Send Public Reply.`;
          }
          statusEl.hidden = false;
        }
        showToast(`Translated to ${payload.target_language}`);
      } catch {
        if (errorEl) {
          errorEl.textContent =
            "Network error while reaching Deskora. Your reply was kept—please try again.";
          errorEl.hidden = false;
        }
      } finally {
        if (loadingEl) loadingEl.hidden = true;
        triggerBtn.disabled = false;
        if (langSelect) langSelect.disabled = false;
      }
    });
  });

  // 3) AI Draft Reply widget (backend-only Gemini API; human always edits & presses Send)
  document.querySelectorAll("[data-draft-reply-widget]").forEach((widget) => {
    const triggerBtn = widget.querySelector("[data-draft-trigger]");
    const restoreBtn = widget.querySelector("[data-draft-restore]");
    const toneSelect = widget.querySelector("[data-draft-tone]");
    const langBadge = widget.querySelector("[data-draft-lang-badge]");
    const loadingEl = widget.querySelector("[data-draft-loading]");
    const statusEl = widget.querySelector("[data-draft-status]");
    const errorEl = widget.querySelector("[data-draft-error]");
    const replyTextarea = document.getElementById("reply-body");
    const ticketId = Number(widget.dataset.ticketId || "0");
    const draftUrl = widget.dataset.draftUrl || "/api/draft-reply";

    if (!triggerBtn || !replyTextarea || !ticketId) return;

    let previousText = null;

    if (restoreBtn) {
      restoreBtn.addEventListener("click", () => {
        if (previousText === null) return;
        replyTextarea.value = previousText;
        replyTextarea.setAttribute("dir", "auto");
        previousText = null;
        restoreBtn.hidden = true;
        if (statusEl) {
          statusEl.textContent = "Previous reply restored.";
          statusEl.hidden = false;
        }
        replyTextarea.focus();
      });
    }

    triggerBtn.addEventListener("click", async () => {
      const tone = toneSelect ? toneSelect.value : "empathetic";
      const textBeforeDraft = replyTextarea.value;

      if (errorEl) {
        errorEl.textContent = "";
        errorEl.hidden = true;
      }
      if (statusEl) {
        statusEl.textContent = "";
        statusEl.hidden = true;
      }

      triggerBtn.disabled = true;
      if (toneSelect) toneSelect.disabled = true;
      if (loadingEl) loadingEl.hidden = false;

      try {
        const response = await fetch(draftUrl, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Accept: "application/json",
          },
          credentials: "same-origin",
          body: JSON.stringify({
            ticket_id: ticketId,
            tone,
          }),
        });

        let payload = {};
        try {
          payload = await response.json();
        } catch {
          payload = {};
        }

        if (!response.ok || !payload.draft) {
          const message =
            payload.error ||
            "Unable to generate a draft reply right now. Please write your reply manually.";
          if (errorEl) {
            errorEl.textContent = message;
            errorEl.hidden = false;
          }
          return;
        }

        if (textBeforeDraft.trim() && previousText === null) {
          previousText = textBeforeDraft;
          if (restoreBtn) restoreBtn.hidden = false;
        }

        replyTextarea.value = payload.draft;
        applyTextDirection(replyTextarea, payload.detected_language);

        if (langBadge && payload.detected_language) {
          langBadge.textContent = `${payload.detected_language} · ${payload.tone || tone}`;
          langBadge.hidden = false;
        }

        if (statusEl) {
          statusEl.textContent = `Draft generated in ${payload.detected_language} (${payload.tone || tone} tone). Review or edit above, then click Send Public Reply.`;
          statusEl.hidden = false;
        }
        triggerBtn.textContent = "Regenerate Draft";
        showToast("AI draft ready to review");
      } catch {
        if (errorEl) {
          errorEl.textContent =
            "Network error while reaching Deskora. Please check your connection or write your reply manually.";
          errorEl.hidden = false;
        }
      } finally {
        if (loadingEl) loadingEl.hidden = true;
        triggerBtn.disabled = false;
        if (toneSelect) toneSelect.disabled = false;
      }
    });
  });

  // 4) AI Ticket Summary widget (backend-only Gemini API; internal agent aid only)
  document.querySelectorAll("[data-summary-widget]").forEach((widget) => {
    const triggerBtn = widget.querySelector("[data-summary-trigger]");
    const emptyEl = widget.querySelector("[data-summary-empty]");
    const contentEl = widget.querySelector("[data-summary-content]");
    const summaryTextEl = widget.querySelector("[data-summary-text]");
    const pointsListEl = widget.querySelector("[data-summary-points]");
    const metaEl = widget.querySelector("[data-summary-meta]");
    const loadingEl = widget.querySelector("[data-summary-loading]");
    const errorEl = widget.querySelector("[data-summary-error]");
    const ticketId = Number(widget.dataset.ticketId || "0");
    const summaryUrl = widget.dataset.summaryUrl || "/api/summary/generate";

    if (!triggerBtn || !ticketId) return;

    triggerBtn.addEventListener("click", async () => {
      const hasExisting = widget.dataset.hasSummary === "true";

      if (errorEl) {
        errorEl.textContent = "";
        errorEl.hidden = true;
      }
      triggerBtn.disabled = true;
      if (loadingEl) loadingEl.hidden = false;

      try {
        const response = await fetch(summaryUrl, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Accept: "application/json",
          },
          credentials: "same-origin",
          body: JSON.stringify({
            ticket_id: ticketId,
            force: hasExisting,
          }),
        });

        let payload = {};
        try {
          payload = await response.json();
        } catch {
          payload = {};
        }

        const validSummary =
          typeof payload.summary === "string" && payload.summary.trim().length > 0;
        const validPoints =
          Array.isArray(payload.key_points) &&
          payload.key_points.some((item) => typeof item === "string" && item.trim().length > 0);

        if (!response.ok || !validSummary || !validPoints) {
          const message =
            payload.error ||
            "Unable to generate a ticket summary right now. Please try again shortly.";
          if (errorEl) {
            errorEl.textContent = message;
            errorEl.hidden = false;
          }
          return;
        }

        if (summaryTextEl) {
          summaryTextEl.textContent = payload.summary;
        }
        if (pointsListEl) {
          pointsListEl.textContent = "";
          payload.key_points.forEach((point) => {
            if (typeof point !== "string" || !point.trim()) return;
            const li = document.createElement("li");
            li.setAttribute("dir", "auto");
            li.textContent = point;
            pointsListEl.appendChild(li);
          });
        }
        if (emptyEl) emptyEl.hidden = true;
        if (contentEl) contentEl.hidden = false;

        widget.dataset.hasSummary = "true";
        triggerBtn.textContent = "Regenerate Summary";

        if (metaEl) {
          const ts = payload.updated_at ? `Updated ${payload.updated_at}` : "Updated just now";
          metaEl.textContent = payload.cached ? `${ts} (saved)` : ts;
          metaEl.hidden = false;
        }
        showToast(payload.cached ? "Loaded saved ticket summary" : "Ticket summary updated");
      } catch {
        if (errorEl) {
          errorEl.textContent =
            "Network error while reaching Deskora. Please check your connection and try again.";
          errorEl.hidden = false;
        }
      } finally {
        if (loadingEl) loadingEl.hidden = true;
        triggerBtn.disabled = false;
      }
    });
  });

  // AI Internal Action Checklist widget (calls Deskora backend API only)
  document.querySelectorAll("[data-action-checklist-widget]").forEach((widget) => {
    const generateBtn = widget.querySelector("[data-checklist-generate]");
    const loadingEl = widget.querySelector("[data-checklist-loading]");
    const progressEl = widget.querySelector("[data-checklist-progress]");
    const emptyEl = widget.querySelector("[data-checklist-empty]");
    const listEl = widget.querySelector("[data-checklist-list]");
    const errorEl = widget.querySelector("[data-checklist-error]");
    const ticketId = Number(widget.dataset.ticketId || "0");
    const generateUrl = widget.dataset.generateUrl || `/api/tickets/${ticketId}/checklist/generate`;
    const toggleUrlTemplate =
      widget.dataset.toggleUrlTemplate || `/api/tickets/${ticketId}/checklist/__ITEM_ID__`;

    if (!generateBtn || !listEl || !ticketId) return;

    const showChecklistError = (message) => {
      if (!errorEl) return;
      errorEl.textContent = message;
      errorEl.hidden = false;
    };

    const clearChecklistError = () => {
      if (!errorEl) return;
      errorEl.textContent = "";
      errorEl.hidden = true;
    };

    const updateProgress = (completedCount, totalCount) => {
      if (!progressEl) return;
      if (!totalCount) {
        progressEl.hidden = true;
        progressEl.textContent = "";
        return;
      }
      progressEl.textContent = `${completedCount} / ${totalCount} completed`;
      progressEl.hidden = false;
    };

    const renderChecklist = (items, completedCount, totalCount) => {
      listEl.innerHTML = "";
      if (!Array.isArray(items) || items.length === 0) {
        listEl.hidden = true;
        if (emptyEl) emptyEl.hidden = false;
        generateBtn.textContent = "Generate Checklist";
        updateProgress(0, 0);
        return;
      }

      items.forEach((item) => {
        const li = document.createElement("li");
        li.className = `action-checklist-item${item.done ? " is-done" : ""}`;
        li.dataset.checklistItem = String(item.id);

        const label = document.createElement("label");
        label.className = "action-checklist-label";

        const checkbox = document.createElement("input");
        checkbox.type = "checkbox";
        checkbox.className = "action-checklist-checkbox";
        checkbox.dataset.checklistCheckbox = "";
        checkbox.dataset.itemId = String(item.id);
        checkbox.checked = Boolean(item.done);

        const span = document.createElement("span");
        span.className = "action-checklist-text";
        span.textContent = item.step;

        label.appendChild(checkbox);
        label.appendChild(span);
        li.appendChild(label);
        listEl.appendChild(li);
      });

      listEl.hidden = false;
      if (emptyEl) emptyEl.hidden = true;
      generateBtn.textContent = "Regenerate";
      updateProgress(completedCount, totalCount);
    };

    generateBtn.addEventListener("click", async () => {
      clearChecklistError();
      generateBtn.disabled = true;
      if (loadingEl) loadingEl.hidden = false;

      try {
        const response = await fetch(generateUrl, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Accept: "application/json",
          },
          credentials: "same-origin",
          body: JSON.stringify({}),
        });

        let payload = {};
        try {
          payload = await response.json();
        } catch {
          payload = {};
        }

        if (!response.ok || !Array.isArray(payload.items)) {
          showChecklistError(
            payload.error || "Unable to generate an action checklist right now. Please try again."
          );
          return;
        }

        const totalCount =
          typeof payload.total_count === "number" ? payload.total_count : payload.items.length;
        const completedCount =
          typeof payload.completed_count === "number"
            ? payload.completed_count
            : payload.items.filter((i) => i.done).length;

        renderChecklist(payload.items, completedCount, totalCount);
        showToast("Action checklist generated");
      } catch {
        showChecklistError(
          "Network error while reaching Deskora. Please check your connection and try again."
        );
      } finally {
        if (loadingEl) loadingEl.hidden = true;
        generateBtn.disabled = false;
      }
    });

    listEl.addEventListener("change", async (event) => {
      const target = event.target;
      if (!(target instanceof HTMLInputElement) || !target.matches("[data-checklist-checkbox]")) {
        return;
      }

      const itemId = Number(target.dataset.itemId || "0");
      if (!itemId) return;

      const nextDone = target.checked;
      const listItem = target.closest(".action-checklist-item");
      clearChecklistError();
      target.disabled = true;

      try {
        const toggleUrl = toggleUrlTemplate.replace("__ITEM_ID__", String(itemId));
        const response = await fetch(toggleUrl, {
          method: "PATCH",
          headers: {
            "Content-Type": "application/json",
            Accept: "application/json",
          },
          credentials: "same-origin",
          body: JSON.stringify({ done: nextDone }),
        });

        let payload = {};
        try {
          payload = await response.json();
        } catch {
          payload = {};
        }

        if (!response.ok || !payload.item) {
          target.checked = !nextDone;
          if (listItem) {
            listItem.classList.toggle("is-done", target.checked);
          }
          showChecklistError(
            payload.error || "Unable to save checklist state right now. Please try again."
          );
          return;
        }

        target.checked = Boolean(payload.item.done);
        if (listItem) {
          listItem.classList.toggle("is-done", Boolean(payload.item.done));
        }

        if (typeof payload.completed_count === "number" && typeof payload.total_count === "number") {
          updateProgress(payload.completed_count, payload.total_count);
        }
      } catch {
        target.checked = !nextDone;
        if (listItem) {
          listItem.classList.toggle("is-done", target.checked);
        }
        showChecklistError(
          "Network error while saving checklist state. Please check your connection and try again."
        );
      } finally {
        target.disabled = false;
      }
    });
  });
});
