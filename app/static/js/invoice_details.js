import { money, renderDocument } from "./invoice_document.js";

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
    section.querySelector("#saved-document .number").textContent = record.reference;
    const badge = section.querySelector(".payment");
    badge.classList.add(record.payment_status);
    badge.textContent = record.payment_status === "partial" ? "Partially Paid" : record.payment_status;
    payments(record);
    message.textContent = location.hash === "#saved" ? "Invoice saved successfully." : "";
    if (location.hash === "#saved") history.replaceState(null, "", location.pathname);
    document.querySelector("#saved-document").hidden = false;
  }
} catch {
  message.textContent = "Could not load this invoice. Refresh the page to retry.";
}

function payments(record) {
  const el = id => document.getElementById(id);
  const url = "/api/invoices/" + record.invoice_id + "/payments";
  const form = el("payment-form");
  const balance = record.outstanding_balance;
  el("account").textContent = record.reference + " · " + record.customer.name;
  el("balances").textContent = "Total " + money(record.grand_total) + " · Paid " + money(record.paid_amount) + " · Outstanding " + money(balance);
  el("pay").hidden = Number(balance) <= 0;
  el("pay").onclick = () => el("payment").showModal();
  el("dismiss").onclick = () => el("payment").close();
  form.elements.payment_date.value = new Date().toLocaleDateString("sv-SE");
  el("remaining").onclick = () => form.elements.amount.value = balance;
  let key, body;
  form.onsubmit = async event => {
    event.preventDefault();
    const next = JSON.stringify(Object.fromEntries(new FormData(form)));
    if (body !== next) {
      body = next;
      key = crypto.randomUUID();
    }
    const submit = form.querySelector(".primary");
    if (submit.disabled) return;
    submit.disabled = true;
    try {
      const response = await fetch(url, {method:"POST", body,
        headers:{"Content-Type":"application/json", "Idempotency-Key":key}});
      if (response.ok) return location.replace(location.pathname);
      if (response.status !== 422) throw new Error();
      el("pay-error").textContent = "Enter a positive amount within the balance, with up to two decimal places. Check the date.";
    } catch {
      el("pay-error").textContent = "Payment unconfirmed. Retry unchanged or reload to check history.";
    }
    submit.disabled = false;
  };
  if (!record.payment_history.length) return;
  const entries = el("entries");
  entries.textContent = "Loading payments…";
  fetch(url).then(response => response.json()).then(items => {
    entries.replaceChildren(...items.map(item => {
      const link = document.createElement("a");
      link.href = location.pathname + "/receipts/" + item.receipt_id;
      for (const text of [item.reference, item.payment_date, item.method, money(item.amount), "Balance " + money(item.balance), "View Receipt"]) {
        const span = document.createElement("span");
        span.textContent = text;
        link.append(span);
      }
      return link;
    }));
  }).catch(() => entries.textContent = "Could not load payment history. Refresh to retry.");
}
