export function money(amount, currency = "NPR ") {
  return currency + amount.replace(/\B(?=(\d{3})+\.)/g, ",");
}

export function totals(section, result) {
  for (const node of section.querySelectorAll("[data-total]")) {
    node.textContent = result ? money(result[node.dataset.total]) : "—";
  }
  for (const node of section.querySelectorAll("[data-rate]")) {
    node.textContent = result ? "(" + result[node.dataset.rate] + "%)" : "";
  }
}

export function renderDocument(preview, details, result) {
  for (const node of preview.querySelectorAll("[data-field]")) {
    const [person, field] = node.dataset.field.split("_");
    node.textContent = field ? details[person][field] : details.notes;
  }
  preview.querySelector("#preview-notes").hidden = !details.notes;
  const issued = preview.querySelector("time");
  issued.dateTime = details.invoice_date;
  issued.textContent = new Date(details.invoice_date).toLocaleDateString("en-GB", {
    dateStyle: "long", timeZone: "UTC",
  });
  const table = preview.querySelector("tbody");
  table.replaceChildren();
  const labels = preview.querySelectorAll("th");
  for (const item of result.items) {
    const row = table.insertRow();
    const cells = [item.description, item.quantity, money(item.unit_price), money(item.line_amount)];
    cells.forEach((value, index) => {
      const cell = row.insertCell();
      cell.dataset.label = labels[index].textContent;
      cell.textContent = value;
    });
  }
  totals(preview, result);
}
