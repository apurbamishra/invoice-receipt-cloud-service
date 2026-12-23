import { money } from "./invoice_document.js";

const filters = document.querySelector("#filters");
const table = document.querySelector(".records");
const message = document.querySelector("#list-status");
const empty = document.querySelector("#no-records");
const pagination = document.querySelector("#pagination");
const count = document.querySelector("#count");
let page = 1;
let pending;
let delay;

function addRow(invoice) {
  const row = table.tBodies[0].insertRow();
  function cell(text = "") {
    const td = row.insertCell();
    td.dataset.label = table.tHead.rows[0].cells[td.cellIndex].textContent;
    td.textContent = text;
    return td;
  }
  const number = cell(invoice.reference);
  if (invoice.ambiguous) {
    const identifier = document.createElement("small");
    identifier.textContent = invoice.invoice_id;
    number.append(identifier);
  }
  if (invoice.synthetic) {
    const flag = document.createElement("small");
    flag.textContent = "Synthetic test data";
    number.append(flag);
  }
  cell(invoice.customer_name);
  cell(new Date(invoice.invoice_date).toLocaleDateString("en-GB", {
    dateStyle: "medium", timeZone: "UTC",
  }));
  cell(money(invoice.grand_total));
  if (filters) {
    cell(money(invoice.paid_amount));
    cell(money(invoice.outstanding_balance));
  }
  const badge = document.createElement("span");
  badge.classList.add("payment", invoice.payment_status);
  badge.textContent = invoice.payment_status === "partial" ? "Partially Paid" : invoice.payment_status;
  cell().append(badge);
  const link = document.createElement("a");
  link.href = "/invoices/" + encodeURIComponent(invoice.invoice_id);
  link.textContent = "View";
  link.setAttribute("aria-label", "View invoice " + (invoice.ambiguous ? invoice.invoice_id : invoice.reference));
  cell().append(link);
}

async function load(number = 1) {
  pending?.abort();
  const request = new AbortController();
  pending = request;
  const params = new URLSearchParams();
  table.hidden = empty.hidden = true;
  if (filters) {
    pagination.hidden = true;
    count.textContent = "";
    for (const [name, value] of new FormData(filters)) {
      if (value.trim()) params.set(name, value.trim());
    }
    if (params.has("end") && params.get("start") > params.get("end")) {
      message.textContent = "Choose an end date on or after the start date.";
      return;
    }
  }
  const filtered = params.size > 0;
  params.set("page", number);
  params.set("page_size", filters ? 10 : 5);
  message.textContent = "Loading invoices…";
  try {
    const response = await fetch("/api/invoices?" + params, { signal: request.signal });
    if (!response.ok) throw new Error();
    const data = await response.json();
    if (pending !== request) return;
    page = data.page;
    table.tBodies[0].replaceChildren();
    data.items.forEach(addRow);
    if (filters) {
      count.textContent = data.total + (data.total === 1 ? " invoice" : " invoices") + " · Newest first";
      const pages = Math.ceil(data.total / data.page_size);
      pagination.hidden = pages <= 1;
      document.querySelector("#page").textContent = "Page " + page + " of " + pages;
      document.querySelector("#previous").disabled = page <= 1;
      document.querySelector("#next").disabled = page >= pages;
    } else {
      const values = [data.total, data.invoiced, data.paid, data.outstanding];
      document.querySelectorAll(".metric dd").forEach((node, i) => {
        if (i === 0) {
          node.textContent = values[i];
          return;
        }
        const currency = document.createElement("span");
        currency.className = "currency";
        currency.textContent = "NPR";
        node.replaceChildren(currency, money(values[i], " "));
      });
    }
    table.hidden = !data.total;
    empty.hidden = filtered || data.total > 0;
    message.textContent = filtered && !data.total ? "No matching invoices. Try clearing the filters." : "";
  } catch {
    if (pending === request) message.textContent = "Could not load invoices. Refresh the page to retry.";
  }
}

if (filters) {
  function refresh() {
    clearTimeout(delay);
    load();
  }
  filters.addEventListener("input", () => {
    clearTimeout(delay);
    delay = setTimeout(refresh, 350);
  });
  filters.addEventListener("submit", event => {
    event.preventDefault();
    refresh();
  });
  filters.addEventListener("reset", () => setTimeout(refresh, 0));
  document.querySelector("#previous").addEventListener("click", () => load(page - 1));
  document.querySelector("#next").addEventListener("click", () => load(page + 1));
}
window.addEventListener("pageshow", event => {
  if (event.persisted) load();
});
load();
