"""A4 documents derived from validated records."""
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.services.invoices import display_reference


def render(record, receipt=None):
    stream = BytesIO()
    doc = SimpleDocTemplate(stream, pagesize=A4, leftMargin=42, rightMargin=42,
                            topMargin=72, bottomMargin=52, title="InvoiceCloud")
    blue, navy = "#245bea", "#13203a"

    def page(canvas, document):
        canvas.setFillColor(blue)
        canvas.setFont("Helvetica-Bold", 16)
        canvas.drawString(48, 796, "InvoiceCloud")
        canvas.line(48, 783, 547, 783)
        canvas.setFont("Helvetica", 9)
        canvas.drawRightString(547, 30, f"Page {document.page}")

    def text(value, size=10, bold=False, right=False):
        style = ParagraphStyle("cell", fontName="Helvetica-Bold" if bold else "Helvetica",
                               fontSize=size, leading=size*1.35, textColor=blue if bold else navy,
                               alignment=2 if right else 0)
        return Paragraph(escape(str(value)).replace("\n", "<br/>"), style)

    def money(value):
        return f"NPR {value:,.2f}"

    def party(label, person):
        return [text(label, 9, True), text(person.name, 12)] + [
            text(v) for v in (person.address, person.email, person.phone) if v]

    ref = display_reference(record.invoice_id, record.invoice_date)
    title = "Receipt " + receipt.reference if receipt else "Invoice " + ref
    day = receipt.payment_date if receipt else record.invoice_date
    status = receipt.method if receipt else {"partial": "Partially Paid"}.get(record.payment_status, record.payment_status.title())
    flow = [text(title, 19, True), Spacer(1, 5),
            text(f"{day:%d %B %Y}   |   {status}" + ("   |   Invoice " + ref if receipt else "")),
            Spacer(1, 20),
            Table([[party("FROM", record.business), "", party("RECEIVED FROM" if receipt else "BILL TO", record.customer)]],
                  colWidths=[205, 89, 205], style=[("VALIGN", (0, 0), (-1, -1), "TOP")]),
            Spacer(1, 24)]
    if receipt:
        totals = [("Invoice total", record.grand_total), ("Payment received", receipt.amount),
                  ("Total paid at payment", receipt.total_paid), ("Remaining balance", receipt.balance)]
        notes = "Thank you for your payment."
        if receipt.transaction_reference:
            notes += "\nTransaction reference " + receipt.transaction_reference
    else:
        rows = [[text(label, 10, True, i > 0) for i, label in enumerate(["Description", "Qty", "Unit price", "Amount"])]]
        for item in record.items:
            rows.append([text(item.description), text(item.quantity, right=True),
                         text(money(item.unit_price), right=True), text(money(item.line_amount), right=True)])
        flow.append(Table(rows, colWidths=[192, 64, 117, 126], repeatRows=1, style=TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), "#eef4ff"), ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 9), ("LINEBELOW", (0, 0), (-1, -1), .4, "#dce3ef")])))
        totals = [("Subtotal", record.subtotal), (f"Discount ({record.discount_percentage}%)", record.discount_amount),
                  ("Taxable amount", record.taxable_amount), (f"Tax ({record.tax_percentage}%)", record.tax_amount),
                  ("Grand total", record.grand_total), ("Paid", record.paid_amount), ("Outstanding", record.outstanding_balance)]
        notes = record.notes
    flow.append(Spacer(1, 18))
    flow.append(Table([[text(k), text(money(v), 11, True, True)] for k, v in totals],
                      colWidths=[145, 180], hAlign="RIGHT"))
    if notes:
        flow.extend([Spacer(1, 20), text("Notes", 10, True), text(notes)])
    doc.build(flow, onFirstPage=page, onLaterPages=page)
    return stream.getvalue()
