"use strict";

const body = document.body;
const sidebar = document.querySelector("#sidebar");
const collapse = document.querySelector("#collapse");
const openMenu = document.querySelector("#open-menu");
const closeMenu = document.querySelector("#close-menu");
const mobile = window.matchMedia("(max-width: 960px)");

function setCompact(compact) {
  body.classList.toggle("compact", compact);
  collapse.setAttribute("aria-expanded", String(!compact));
  collapse.title = compact ? "Expand sidebar" : "Collapse sidebar";
  collapse.setAttribute("aria-label", collapse.title);
}

// Remember the desktop layout across page loads in this tab.
try {
  setCompact(sessionStorage.getItem("compact") === "true");
} catch {
  // Storage may be disabled. The toggle still works for the current page.
}
collapse.addEventListener("click", () => {
  const compact = !body.classList.contains("compact");
  setCompact(compact);
  try {
    sessionStorage.setItem("compact", String(compact));
  } catch {
    // Keep the in-page preference only.
  }
});

function setDrawer(open) {
  body.classList.toggle("drawer-open", open);
  openMenu.setAttribute("aria-expanded", String(open));
  // Keep keyboard focus inside the drawer while it covers the workspace.
  document.querySelector(".workspace").inert = open;
  document.querySelector(".skip-link").inert = open;
  if (open) closeMenu.focus();
  else if (mobile.matches) openMenu.focus();
  else sidebar.querySelector("[aria-current]").focus();
}

openMenu.addEventListener("click", () => setDrawer(true));
closeMenu.addEventListener("click", () => setDrawer(false));
document.querySelector(".backdrop").addEventListener("click", () => setDrawer(false));
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && body.classList.contains("drawer-open")) setDrawer(false);
});
mobile.addEventListener("change", () => {
  if (body.classList.contains("drawer-open")) setDrawer(false);
});

const today = document.querySelector("#today");
today.textContent = new Intl.DateTimeFormat("en-GB", { dateStyle: "full" }).format(new Date());

const service = document.querySelector("#service");

async function checkService() {
  let online = false;
  try {
    const response = await fetch(service.dataset.url, {
      cache: "no-store",
      signal: AbortSignal.timeout(5000),
    });
    if (response.ok) {
      const health = await response.json();
      online = health.status === "ok" && health.service === "InvoiceCloud";
    }
  } catch {
    // Timeouts, network errors and invalid JSON all mean health is unconfirmed.
  }
  service.dataset.state = online ? "online" : "offline";
  service.textContent = online ? "Service Online" : "Service Unavailable";
}

checkService();
setInterval(checkService, 30000);
