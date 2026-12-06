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
});
