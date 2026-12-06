// DESKORA Support System - Client Interactions

document.addEventListener("DOMContentLoaded", () => {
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

  // Demo quick-fill buttons on Login page
  document.querySelectorAll("[data-demo-email]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const emailInput = document.getElementById("login-email");
      const passwordInput = document.getElementById("login-password");
      if (emailInput && passwordInput) {
        emailInput.value = btn.dataset.demoEmail || "";
        passwordInput.value = btn.dataset.demoPassword || "";
        emailInput.focus();
      }
    });
  });
});
