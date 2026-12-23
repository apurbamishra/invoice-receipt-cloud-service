import { renderDocument } from "./invoice_document.js";

const section = document.querySelector("#preview");
const message = document.querySelector("#detail-status");
try {
  const response = await fetch("/api/invoices/" + section.dataset.id);
  if (response.status === 404) {
    message.textContent = "Invoice not found. Check the number in Invoice History.";
  } else {
    if (!response.ok) throw new Error();
    const record = await response.json();
    renderDocument(section, record, record);
    section.querySelector(".number").textContent = record.reference;
    const badge = section.querySelector(".payment");
    badge.classList.add(record.payment_status);
    badge.textContent = record.payment_status;
    message.textContent = location.hash === "#saved" ? "Invoice saved successfully." : "";
    if (location.hash === "#saved") history.replaceState(null, "", location.pathname);
    document.querySelector("#saved-document").hidden = false;
  }
} catch {
  message.textContent = "Could not load this invoice. Refresh the page to retry.";
}
