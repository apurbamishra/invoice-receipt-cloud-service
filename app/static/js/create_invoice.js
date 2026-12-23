import { money, totals, renderDocument } from "./invoice_document.js";

const form = document.querySelector("#invoice-form");
const rows = document.querySelector("#item-rows");
const preview = document.querySelector("#preview");
const previewButton = document.querySelector("#preview-button");
const status = document.querySelector("#calculation-status");
const date = form.elements.invoice_date;
const rates = [...form.querySelectorAll(".rates input")];
const fields = () => [...form.querySelectorAll("input[name], textarea")];

function localDate() {
  const now = new Date();
  return [now.getFullYear(), String(now.getMonth() + 1).padStart(2, "0"),
    String(now.getDate()).padStart(2, "0")].join("-");
}

date.defaultValue = localDate();

function problem(field) {
  const value = field.value.trim();
  if (field === date && (!value || !field.validity.valid)) return "Choose a valid invoice date.";
  if (!value) return field.required ? "This field is required." : "";
  if (field.type === "email" && (field.validity.typeMismatch || !/^[^.@]+(\.[^.@]+)*@.+\.[^.]+$/.test(value))) {
    return "Enter a valid email address.";
  }
  if (field.type === "tel") {
    const digits = value.replace(/\D/g, "");
    const phone = /^\+?(?:\d|\(\d+\))(?:[ -]?(?:\d|\(\d+\)))*$/;
    if (!phone.test(value) || digits.length < 7 || digits.length > 15) {
      return "Enter a phone number with 7 to 15 digits.";
    }
  }
  if (field.name === "quantity") {
    if (!/^\d+$/.test(value) || Number(value) < 1) return "Use a whole number above 0.";
    if (Number(value) > 999999999) return "Maximum quantity is 999,999,999.";
  }
  if (field.name === "unit_price") {
    if (!/^(?:\d+(?:\.\d*)?|\.\d+)$/.test(value) || Number(value) <= 0) return "Enter a price above 0.";
    if (/\.\d{3}/.test(value)) return "Use up to two decimal places.";
    if (Number(value) >= 1e12) return "Maximum price is NPR 999,999,999,999.99.";
  }
  if (rates.includes(field)) {
    if (/\.\d{13}/.test(value)) return "Use up to 12 decimal places.";
    if (!/^(?:\d+(?:\.\d*)?|\.\d+)$/.test(value) || Number(value) > 100) return "Enter 0 to 100.";
  }
  return "";
}

let errorId = 0;
function mark(field, message) {
  let error = field.closest("label").querySelector(".field-error");
  if (!error && message) {
    error = document.createElement("span");
    error.className = "field-error";
    error.id = "error-" + ++errorId;
    field.setAttribute("aria-describedby", error.id);
    field.closest("label").append(error);
  }
  if (error) error.textContent = message;
  field.setAttribute("aria-invalid", String(Boolean(message)));
}

function feedback(message, error = false) {
  status.textContent = message;
  status.classList.toggle("error", error);
}

function serverErrors(errors, included) {
  for (const { loc, msg } of errors) {
    const [, group, index, name] = loc;
    let field;
    if (group === "items") field = included[index]?.querySelector('[name="' + name + '"]');
    else if (group === "preview") field = form.elements[name ? index + "_" + name : index];
    else field = form.elements[group];
    if (field?.closest("label")) mark(field, msg.replace(/^Value error, /, ""));
  }
  feedback("");
  form.querySelector('[aria-invalid="true"]')?.focus();
}

function itemInputs(row) {
  return [...row.querySelectorAll("input")];
}

function readItem(row) {
  const [description, quantity, price] = itemInputs(row);
  return {
    description: description.value.trim(),
    quantity: Number(quantity.value),
    unit_price: price.value.trim(),
  };
}

function readContact(person) {
  const contact = {};
  for (const key of ["name", "email", "phone", "address"]) {
    contact[key] = form.elements[person + "_" + key].value.trim();
  }
  return contact;
}

// Group server-formatted decimal strings without passing amounts through a float.
let debounce;
let pending;
let editingPosition = 0;

function cancelPending() {
  clearTimeout(debounce);
  pending?.abort();
  pending = null;
  previewButton.disabled = false;
}

function clearAmounts() {
  for (const output of rows.querySelectorAll("output")) output.textContent = "—";
  totals(form, null);
}

function scheduleCalculation() {
  cancelPending();
  clearAmounts();
  feedback("");
  debounce = setTimeout(() => calculate(false), 300);
}

async function calculate(forPreview) {
  cancelPending();
  const included = [...rows.rows].filter(row => itemInputs(row).every(field => !problem(field)));
  const partial = included.length !== rows.rows.length;
  if (rates.some(problem) || !included.length || (forPreview && partial)) {
    feedback("Complete an item and both percentages to see totals.");
    return;
  }
  const payload = {
    items: included.map(readItem),
    discount_percentage: form.elements.discount_percentage.value.trim(),
    tax_percentage: form.elements.tax_percentage.value.trim(),
  };
  if (forPreview) {
    payload.preview = {
      business: readContact("business"),
      customer: readContact("customer"),
      invoice_date: date.value,
      notes: form.elements.notes.value.trim(),
    };
  }

  const request = new AbortController();
  pending = request;
  const timeout = setTimeout(() => request.abort(), 8000);
  previewButton.disabled = forPreview;
  feedback(forPreview ? "Checking draft…" : "Calculating…");
  try {
    const response = await fetch(form.getAttribute("action"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      signal: request.signal,
    });
    const result = await response.json();
    // Only the current request can update either the totals or the draft.
    if (request !== pending) return;
    if (response.status === 422) {
      clearAmounts();
      serverErrors(result.detail, included);
      return;
    }
    if (!response.ok || result.items.length !== included.length) throw new Error();
    included.forEach((row, i) => {
      row.querySelector("output").textContent = money(result.items[i].line_amount);
    });
    totals(form, result);
    feedback(partial ? "Totals include complete items only." : "");
    if (forPreview) showPreview(payload, result);
  } catch {
    if (request !== pending) return;
    clearAmounts();
    feedback("Calculation service unavailable. Check your connection and try Preview Invoice again.", true);
  } finally {
    clearTimeout(timeout);
    if (request === pending) {
      previewButton.disabled = false;
      pending = null;
    }
  }
}

const save = document.querySelector("#save");
const edit = document.querySelector("#edit");
const saveStatus = document.querySelector("#save-status");
let body;
let submissionKey;

function showPreview(payload, result) {
  const next = JSON.stringify(payload);
  if (body !== next) {
    body = next;
    submissionKey = crypto.randomUUID();
    saveStatus.textContent = "";
  }
  renderDocument(preview, payload.preview, result);
  editingPosition = window.scrollY;
  form.hidden = true;
  preview.hidden = false;
  preview.querySelector("h1").focus();
  window.scrollTo(0, 0);
}

edit.addEventListener("click", () => {
  preview.hidden = true;
  form.hidden = false;
  previewButton.focus({ preventScroll: true });
  window.scrollTo(0, editingPosition);
});

form.addEventListener("input", ({ target }) => {
  if (target.matches('[aria-invalid="true"]') || (target.inputMode && target.value)) {
    mark(target, problem(target));
  }
  if (target.closest(".items, .rates") || previewButton.disabled) scheduleCalculation();
});
form.addEventListener("focusout", ({ target }) => {
  if (target.matches("input, textarea")) mark(target, problem(target));
});
form.addEventListener("submit", event => {
  event.preventDefault();
  for (const field of fields()) mark(field, problem(field));
  const invalid = form.querySelector('[aria-invalid="true"]');
  if (invalid) {
    invalid.focus();
    return;
  }
  calculate(true);
});

document.querySelector("#add-item").addEventListener("click", () => {
  rows.append(document.querySelector("#new-item").content.cloneNode(true));
  rows.lastElementChild.querySelector("input").focus();
  scheduleCalculation();
});
rows.addEventListener("click", event => {
  const button = event.target.closest(".remove");
  if (!button || rows.rows.length === 1) return;
  const row = button.closest("tr");
  const next = row.nextElementSibling || row.previousElementSibling;
  row.remove();
  next.querySelector("input").focus();
  scheduleCalculation();
});

function hasChanges() {
  return rows.rows.length > 1 || fields().some(field => field.value !== field.defaultValue);
}

document.querySelector("#reset-form").addEventListener("click", () => {
  if (hasChanges() && !confirm("Reset this form and discard all entered information?")) return;
  cancelPending();
  while (rows.rows.length > 1) rows.deleteRow(-1);
  date.defaultValue = localDate();
  form.reset();
  for (const field of fields()) mark(field, "");
  clearAmounts();
  feedback("");
  form.elements.business_name.focus();
});

function warnOnExit(event) {
  if (!hasChanges()) return;
  event.preventDefault();
  event.returnValue = true;
}
window.addEventListener("beforeunload", warnOnExit);
document.querySelector("#cancel").addEventListener("click", event => {
  if (hasChanges() && !confirm("Discard this unsaved invoice and return to the dashboard?")) {
    event.preventDefault();
    return;
  }
  window.removeEventListener("beforeunload", warnOnExit);
});

save.addEventListener("click", async () => {
  if (save.disabled) return;
  save.disabled = edit.disabled = true;
  saveStatus.textContent = "Saving invoice…";
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 30000);
  try {
    const response = await fetch("/api/invoices", {
      method: "POST",
      headers: { "Content-Type": "application/json", "Idempotency-Key": submissionKey },
      body, signal: controller.signal,
    });
    const result = await response.json();
    if (!response.ok) {
      saveStatus.textContent = response.status === 422
        ? "Check the invoice details using Back to Edit."
        : "Save unconfirmed. Check Invoice History or retry this unchanged draft.";
    } else {
      window.removeEventListener("beforeunload", warnOnExit);
      location.replace("/invoices/" + encodeURIComponent(result.invoice_id) + "#saved");
      return;
    }
  } catch {
    saveStatus.textContent = "Connection lost. Retry this unchanged draft to confirm the save.";
  } finally {
    clearTimeout(timer);
  }
  save.disabled = edit.disabled = false;
});
